"""Add Server / Edit Server dialog."""

from __future__ import annotations

import os
import time

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gio, Gtk

from .config import Host, validate_target
from .session import Session
from .sshconfig import host_aliases


class ServerDialog(Adw.Window):
    """Asks for one server. `on_done(host)` is called when the user confirms."""

    def __init__(self, parent: Gtk.Window, host: Host | None, on_done):
        super().__init__(
            transient_for=parent,
            modal=True,
            title="Edit Server" if host else "Add Server",
            default_width=600,
        )
        self.on_done = on_done
        self._probe: Session | None = None

        header = Adw.HeaderBar(show_start_title_buttons=False, show_end_title_buttons=False)
        cancel = Gtk.Button(label="Cancel")
        cancel.connect("clicked", lambda _button: self.close())
        header.pack_start(cancel)
        self.confirm = Gtk.Button(label="Save" if host else "Add")
        self.confirm.add_css_class("suggested-action")
        self.confirm.connect("clicked", self._on_confirm)
        header.pack_end(self.confirm)
        self.set_default_widget(self.confirm)

        self.name = Gtk.Entry(text=host.name if host else "")
        self.target = Gtk.Entry(text=host.target if host else "")
        self.target.add_css_class("server-target")
        aliases = host_aliases()
        self.target.set_completion(self._alias_completion(aliases))
        self.target.connect("changed", self._on_target_changed)
        self.port = Gtk.Entry(
            text=str(host.port) if host and host.port else "",
            placeholder_text="22 (default)",
            input_purpose=Gtk.InputPurpose.DIGITS,
        )
        self.key = Gtk.Entry(
            text=(host.identity_file or "") if host else "",
            placeholder_text="Use ssh defaults",
        )
        browse = Gtk.Button(label="Browse…", valign=Gtk.Align.CENTER)
        browse.connect("clicked", self._on_browse)

        group = Adw.PreferencesGroup()
        rows = [
            ("Name", "", self.name, None),
            (
                "SSH target",
                "Host alias from your SSH config, or user@host",
                self.target,
                self._alias_picker(aliases),
            ),
            ("Port", "", self.port, None),
            ("Key file", "", self.key, browse),
        ]
        for title, subtitle, entry, extra in rows:
            entry.set_valign(Gtk.Align.CENTER)
            entry.set_hexpand(True)
            entry.set_size_request(230, -1)
            entry.set_activates_default(True)
            # Tab moves from field to field, not through the rows around them.
            row = Adw.ActionRow(title=title, subtitle=subtitle, focusable=False)
            row.add_suffix(entry)
            if extra:
                row.add_suffix(extra)
            group.add(row)

        test = Gtk.Button(label="Test Connection")
        test.connect("clicked", self._on_test)
        self.result = Gtk.Label(xalign=0, wrap=True, hexpand=True, selectable=True)
        test_row = Gtk.Box(spacing=12)
        test_row.append(test)
        test_row.append(self.result)

        note = Gtk.Label(
            label="If the server asks for a password, vramtop asks you when it connects and "
            "keeps it until you quit, or in the keyring if you tick Remember.",
            xalign=0,
            wrap=True,
        )
        note.add_css_class("dim-label")

        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=18)
        for side in ("top", "bottom", "start", "end"):
            getattr(body, f"set_margin_{side}")(18)
        for child in (group, test_row, note):
            body.append(child)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        box.append(header)
        box.append(body)
        self.set_content(box)

        escape = Gtk.ShortcutController()
        escape.add_shortcut(
            Gtk.Shortcut.new(
                Gtk.ShortcutTrigger.parse_string("Escape"),
                Gtk.CallbackAction.new(lambda *_args: self.close() or True),
            )
        )
        self.add_controller(escape)
        self.connect("close-request", self._on_close_request)
        self._on_target_changed(self.target)
        self.set_focus(self.target)

    def _alias_completion(self, aliases: list[tuple[str, str]]) -> Gtk.EntryCompletion:
        """Suggest Host aliases from the SSH config, with the file each one comes from."""
        store = Gtk.ListStore(str, str)
        for alias, path in aliases:
            store.append([alias, path])
        completion = Gtk.EntryCompletion(model=store, minimum_key_length=0)
        completion.set_text_column(0)
        # Match anywhere in the alias: "71" finds "server71".
        completion.set_match_func(
            lambda _completion, key, row: key.strip().lower() in store[row][0].lower()
        )
        source = Gtk.CellRendererText(xalign=1, foreground="#888888", scale=0.9)
        completion.pack_end(source, True)
        completion.add_attribute(source, "text", 1)
        return completion

    def _alias_picker(self, aliases: list[tuple[str, str]]) -> Gtk.MenuButton | None:
        """A button that lists every alias found, to pick one without typing."""
        if not aliases:
            return None
        rows = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE)
        for alias, path in aliases:
            line = Gtk.Box(spacing=24)
            name = Gtk.Label(label=alias, xalign=0, hexpand=True)
            name.add_css_class("server-target")
            source = Gtk.Label(label=path, xalign=1)
            source.add_css_class("dim-label")
            line.append(name)
            line.append(source)
            row = Gtk.ListBoxRow(child=line)
            row.alias = alias
            rows.append(row)
        scroll = Gtk.ScrolledWindow(
            child=rows,
            hscrollbar_policy=Gtk.PolicyType.NEVER,
            propagate_natural_height=True,
            max_content_height=320,
        )
        popover = Gtk.Popover(child=scroll)
        button = Gtk.MenuButton(
            icon_name="pan-down-symbolic",
            popover=popover,
            valign=Gtk.Align.CENTER,
            tooltip_text="Hosts from your SSH config",
        )

        def picked(_rows, row):
            popover.popdown()
            self.target.set_text(row.alias)
            if not self.name.get_text().strip():
                self.name.set_text(row.alias)
            self.target.grab_focus()
            self.target.set_position(-1)

        rows.connect("row-activated", picked)
        return button

    def _on_target_changed(self, entry: Gtk.Entry) -> None:
        self.confirm.set_sensitive(bool(entry.get_text().strip()))

    def _on_browse(self, _button) -> None:
        self._chooser = Gtk.FileChooserNative.new(
            "Select Key File", self, Gtk.FileChooserAction.OPEN, "Select", "Cancel"
        )
        ssh_dir = os.path.expanduser("~/.ssh")
        if os.path.isdir(ssh_dir):
            self._chooser.set_current_folder(Gio.File.new_for_path(ssh_dir))

        def chosen(chooser, response):
            self._chooser = None
            if response == Gtk.ResponseType.ACCEPT:
                file = chooser.get_file()
                path = file.get_path() if file else None
                if path:
                    home = os.path.expanduser("~")
                    if home != "/" and path.startswith(home + "/"):
                        path = "~" + path[len(home) :]
                    self.key.set_text(path)
            chooser.destroy()

        self._chooser.connect("response", chosen)
        self._chooser.show()

    def _host(self) -> Host | None:
        """The host as entered, or None (with the reason shown) if it cannot be used."""
        target = self.target.get_text().strip()
        port = self.port.get_text().strip()
        problem = ""
        # The target becomes an ssh argument: it must be one word and not look like an option.
        if not validate_target(target):
            problem = "SSH target must be a Host alias or user@host."
        elif port and not (port.isascii() and port.isdigit() and 0 < int(port) < 65536):
            problem = "Port must be a number from 1 to 65535."
        if problem:
            self._show_result(problem, "error")
            return None
        return Host(
            name=self.name.get_text().strip() or target,
            target=target,
            port=int(port) if port else None,
            identity_file=self.key.get_text().strip() or None,
        )

    def _show_result(self, text: str, css_class: str = "dim-label") -> None:
        self.result.set_css_classes([css_class])
        self.result.set_text(text)

    def _on_close_request(self, _window) -> bool:
        self._stop_probe()
        return False

    def _stop_probe(self) -> None:
        if self._probe:
            self._probe.stop()
            self._probe = None

    def _on_test(self, _button) -> None:
        """Connect for real and fetch one sample."""
        host = self._host()
        if not host:
            return
        self._stop_probe()
        self._show_result("Connecting…")
        started = time.monotonic()
        probe: Session | None = None

        def changed():
            if probe is None or probe is not self._probe:
                return
            if probe.state == "connecting":
                return
            if probe.state == "connected" and probe.sample is not None:
                count = len(probe.sample.gpus or [])
                suffix = "s" if count != 1 else ""
                gpus = f"{count} NVIDIA GPU{suffix} found" if count else "no NVIDIA GPU"
                seconds = time.monotonic() - started
                self._show_result(f"✓ Connected · {gpus} · {seconds:.1f}s", "success")
            else:
                self._show_result(probe.error, "error")
            self._stop_probe()

        probe = Session(host, 2, changed)
        self._probe = probe
        probe.start()

    def _on_confirm(self, _button) -> None:
        host = self._host()
        if host:
            self._stop_probe()
            self.close()
            self.on_done(host)
