"""The application: single instance, style sheet, keyboard shortcuts."""

from __future__ import annotations

import signal
import sys
from pathlib import Path

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, Gio, GLib, Gtk

from . import APP_ID, session
from .askpass import Broker
from .config import load_config
from .window import Window, shortcuts


class App(Adw.Application):
    def __init__(self, smoke: bool = False):
        # A second launch activates the running instance, which presents its window.
        flags = Gio.ApplicationFlags.NON_UNIQUE if smoke else Gio.ApplicationFlags.FLAGS_NONE
        super().__init__(application_id=APP_ID, flags=flags)
        self.smoke = smoke
        self.failed = False

    def do_startup(self):
        Adw.Application.do_startup(self)
        css = Gtk.CssProvider()
        css.load_from_path(str(Path(__file__).with_name("style.css")))
        Gtk.StyleContext.add_provider_for_display(
            Gdk.Display.get_default(), css, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
        )
        Gtk.Window.set_default_icon_name(APP_ID)
        session.broker = Broker(self._prompt)
        session.broker.serve()
        self.connect("shutdown", lambda _app: session.broker.close())
        quit_action = Gio.SimpleAction.new("quit", None)
        quit_action.connect("activate", self._on_quit)
        self.add_action(quit_action)
        # Logging out or `kill` ends the app with a signal: close properly then too.
        for number in (signal.SIGTERM, signal.SIGINT):
            GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, number, self._on_signal)

    def _prompt(self, name: str, prompt: str, done) -> None:
        """ssh wants a password, a key passphrase or a verification code for a server."""
        parent = self.get_active_window()
        if not parent or not parent.get_visible():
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
        dialog.add_button("Cancel", Gtk.ResponseType.CANCEL)
        dialog.add_button("Connect", Gtk.ResponseType.ACCEPT).add_css_class("suggested-action")
        dialog.set_default_response(Gtk.ResponseType.ACCEPT)

        def answered(dialog, response):
            text = entry.get_text()
            dialog.destroy()
            done(text if response == Gtk.ResponseType.ACCEPT else None)

        dialog.connect("response", answered)
        dialog.present()
        entry.grab_focus()

    def _on_quit(self, *_args) -> None:
        for window in self.get_windows():
            if isinstance(window, Window):
                window.save_state()
        self.quit()

    def _on_signal(self) -> bool:
        self.activate_action("quit", None)
        return GLib.SOURCE_CONTINUE

    def do_activate(self):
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

        def hook(*exc_info):
            self.failed = True
            sys.__excepthook__(*exc_info)

        sys.excepthook = hook  # PyGObject reports exceptions in callbacks through this
        steps = ["preferences", "add-server", "shortcuts", "about", "next-tab", "reconnect"]

        def step():
            if steps:
                win.lookup_action(steps.pop(0)).activate(None)
                return GLib.SOURCE_CONTINUE
            self.quit()
            return GLib.SOURCE_REMOVE

        GLib.timeout_add(600, step)


def run(smoke: bool = False) -> int:
    app = App(smoke)
    return app.run(None) or int(app.failed)
