"""The application: single instance, style sheet, keyboard shortcuts."""

from __future__ import annotations

import os
import signal
import sys
from pathlib import Path

import gi

# The window is drawn with Cairo anyway; GTK's GL renderer gains nothing here and
# stutters on window drags under X11 with the NVIDIA driver. A user value still wins.
os.environ.setdefault("GSK_RENDERER", "cairo")

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, Gio, GLib, Gtk

from . import APP_ID, session
from .askpass import Broker, open_keyring, storable
from .config import load_config
from .tray import Tray
from .window import Window, shortcuts


class App(Adw.Application):
    def __init__(self, smoke: bool = False):
        # A second launch activates the running instance, which presents its window.
        flags = Gio.ApplicationFlags.NON_UNIQUE if smoke else Gio.ApplicationFlags.FLAGS_NONE
        super().__init__(application_id=APP_ID, flags=flags)
        self.smoke = smoke
        self.failed = False
        self._quitting = False
        self.restarting = False
        self._signal_sources: list[int] = []
        self._orig_excepthook = None
        self._tray: Tray | None = None

    def do_startup(self):
        Adw.Application.do_startup(self)
        display = Gdk.Display.get_default()
        if display:
            css = Gtk.CssProvider()
            css.load_from_path(str(Path(__file__).with_name("style.css")))
            Gtk.StyleContext.add_provider_for_display(
                display, css, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
            )
        Gtk.Window.set_default_icon_name(APP_ID)
        session.broker = Broker(self._prompt, open_keyring(APP_ID))
        session.broker.serve()
        quit_action = Gio.SimpleAction.new("quit", None)
        quit_action.connect("activate", self._on_quit)
        self.add_action(quit_action)
        restart_action = Gio.SimpleAction.new("restart", None)
        restart_action.connect("activate", self._on_restart)
        self.add_action(restart_action)
        connection = self.get_dbus_connection()
        if connection:
            self._tray = Tray(
                connection,
                f"{APP_ID}-symbolic",  # one colour, recoloured to suit the top bar
                self.activate,
                self._show_preferences,
                self._on_quit,
            )
        # Logging out or `kill` ends the app with a signal: close properly then too.
        for number in (signal.SIGTERM, signal.SIGINT):
            self._signal_sources.append(
                GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, number, self._on_signal)
            )

    def do_shutdown(self):
        for source in self._signal_sources:
            GLib.source_remove(source)
        self._signal_sources.clear()
        if self._tray:
            self._tray.close()
            self._tray = None
        if self._orig_excepthook is not None:
            sys.excepthook = self._orig_excepthook
            self._orig_excepthook = None
        for window in list(self.get_windows()):
            if isinstance(window, Window):
                window.teardown()
        if session.broker:
            session.broker.close()
            session.broker = None
        Adw.Application.do_shutdown(self)

    def _prompt(self, name: str, prompt: str, done, owner=None) -> None:
        """ssh wants a password, a key passphrase or a verification code for a server."""
        parent = self.get_active_window()
        if not parent or not parent.get_visible():
            parent = next(
                (w for w in self.get_windows() if isinstance(w, Window) and w.get_visible()),
                None,
            )
        if not parent:
            done(None)  # closed to the background: no window out of nowhere
            return
        dialog = Gtk.MessageDialog(
            transient_for=parent,
            modal=True,
            text=name,
            secondary_text=prompt.strip(),
        )
        entry = Gtk.PasswordEntry(show_peek_icon=True, activates_default=True)
        dialog.get_message_area().append(entry)
        # The main window, even when the prompt sits on Preferences. Without a tab (a
        # Test Connection probe) nothing could later clear a stored password, so
        # Remember is not offered.
        win = next((w for w in self.get_windows() if isinstance(w, Window)), None)
        tab = win.tab_for_session(owner) if win else None
        remember = None
        if tab and session.broker and session.broker.keyring and storable(prompt):
            remember = Gtk.CheckButton(label="Remember in the keyring")
            dialog.get_message_area().append(remember)
        dialog.add_button("Cancel", Gtk.ResponseType.CANCEL)
        dialog.add_button("Connect", Gtk.ResponseType.ACCEPT).add_css_class("suggested-action")
        dialog.set_default_response(Gtk.ResponseType.ACCEPT)
        settled = False

        def finish(answer: str | None, keep: bool = False) -> None:
            nonlocal settled
            if settled:
                return
            settled = True
            done(answer, keep)

        def answered(dialog, response):
            # Read everything first, and settle before destroy() can emit "destroy".
            text = entry.get_text() if response == Gtk.ResponseType.ACCEPT else None
            keep = bool(remember and remember.get_active())
            finish(text, keep)
            dialog.destroy()

        dialog.connect("response", answered)
        dialog.connect("destroy", lambda _dialog: finish(None))
        dialog.present()
        entry.grab_focus()

    def _show_preferences(self) -> None:
        self.activate()
        win = next(w for w in self.get_windows() if isinstance(w, Window))
        win.lookup_action("preferences").activate(None)

    def _on_quit(self, *_args) -> None:
        for window in self.get_windows():
            if isinstance(window, Window):
                window.save_state()
        self.quit()

    def _on_restart(self, *_args) -> None:
        """After an update: quit as usual, then run() starts the new version."""
        self.restarting = True
        self._on_quit()

    def set_tray_update(self, label: str | None, action=None) -> None:
        if self._tray:
            self._tray.set_update(label, action)

    def _on_signal(self) -> bool:
        if not self._quitting:
            self._quitting = True
            self.activate_action("quit", None)
        return GLib.SOURCE_CONTINUE

    def do_activate(self):
        if self.smoke and self._orig_excepthook is None:
            self._orig_excepthook = sys.excepthook

            def hook(*exc_info):
                self.failed = True
                sys.__excepthook__(*exc_info)
                self.quit()

            sys.excepthook = hook  # PyGObject reports exceptions in callbacks through this
        win = next((w for w in self.get_windows() if isinstance(w, Window)), None)
        if not win:
            config, recovered = load_config()
            win = Window(self, config, recovered)
            for _title, action, accels in shortcuts(config):
                if action:
                    # config.json is hand-editable: skip accelerators GTK cannot parse.
                    valid = [a for a in accels if Gtk.accelerator_parse(a)[0]]
                    self.set_accels_for_action(action, valid)
            for n in range(9):
                self.set_accels_for_action(f"win.goto-tab({n})", [f"<Control>{n + 1}"])
            if self.smoke:
                self._run_smoke(win)
        win.present()

    def _run_smoke(self, win: Window) -> None:
        """Open every window once, then quit. Catches API that an older GTK does not have."""
        steps = ["preferences", "add-server", "shortcuts", "about", "next-tab", "reconnect"]

        def step():
            if steps:
                action = win.lookup_action(steps.pop(0))
                if action:
                    action.activate(None)
                return GLib.SOURCE_CONTINUE
            self.quit()
            return GLib.SOURCE_REMOVE

        GLib.timeout_add(600, step)


def run(smoke: bool = False) -> int:
    app = App(smoke)
    status = app.run(None) or int(app.failed)
    if app.restarting:
        # Everything is torn down and the bus name is free again. Only the installed
        # launcher updates itself, so argv[0] is /usr/bin/vramtop.
        try:
            os.execv(sys.argv[0], [sys.argv[0]])
        except OSError:
            pass  # nothing to start: the user opens vramtop again
    return status
