"""Preferences window: general settings, the server list and the shortcut list."""

from __future__ import annotations

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gtk

from . import autostart
from .dialogs import ServerDialog


class Preferences(Adw.PreferencesWindow):
    def __init__(self, win):
        super().__init__(transient_for=win, search_enabled=False)
        self.win = win
        page = Adw.PreferencesPage()
        self.add(page)

        general = Adw.PreferencesGroup(title="General")
        page.add(general)
        start = Gtk.Switch(active=autostart.is_enabled(), valign=Gtk.Align.CENTER)
        start.connect(
            "notify::active", lambda switch, _p: autostart.set_enabled(switch.get_active())
        )
        row = Adw.ActionRow(
            title="Start at login",
            subtitle="Open vramtop when you log in to Ubuntu",
            activatable_widget=start,
        )
        row.add_suffix(start)
        general.add(row)
        general.add(
            self._number_row("Refresh interval", "1 to 10 seconds", "interval_seconds", 1, 10, "s")
        )
        general.add(
            self._number_row(
                "CPU cores shown",
                "Hosts with more cores get a Show all button",
                "cores_shown",
                4,
                256,
            )
        )

        self.servers = Adw.PreferencesGroup(title="Servers")
        page.add(self.servers)
        self._server_rows: list[Gtk.Widget] = []
        self.fill_servers()

        from .window import shortcuts

        keys = Adw.PreferencesGroup(title="Keyboard shortcuts")
        page.add(keys)
        for title, _action, accels in shortcuts(win.config)[:6]:
            row = Adw.ActionRow(title=title)
            row.add_suffix(Gtk.ShortcutLabel(accelerator=" ".join(accels), valign=Gtk.Align.CENTER))
            keys.add(row)
        note = Gtk.Label(
            label="Tab-switching shortcuts can be changed in ~/.config/vramtop/config.json.",
            xalign=0,
            wrap=True,
            margin_top=12,
        )
        note.add_css_class("dim-label")
        keys.add(note)

    def _number_row(self, title, subtitle, field, low, high, unit="") -> Adw.ActionRow:
        spin = Gtk.SpinButton.new_with_range(low, high, 1)
        spin.set_value(getattr(self.win.config, field))
        spin.set_valign(Gtk.Align.CENTER)

        def changed(button):
            setattr(self.win.config, field, button.get_value_as_int())
            self.win.apply_settings(restart=field == "interval_seconds")

        spin.connect("value-changed", changed)
        row = Adw.ActionRow(title=title, subtitle=subtitle)
        row.add_suffix(spin)
        if unit:
            row.add_suffix(Gtk.Label(label=unit))
        return row

    def fill_servers(self) -> None:
        """(Re)build the server rows. Local is not a server and is not listed.

        The window calls this again whenever servers are added, changed or reordered.
        """
        for row in self._server_rows:
            self.servers.remove(row)
        self._server_rows = []
        for tab in self.win.tab_list[1:]:
            host = tab.host
            row = Adw.ActionRow(title=host.name, subtitle=host.target)
            row.add_css_class("server-target")
            for icon, tip, handler in (
                ("document-edit-symbolic", f"Edit {host.name}", self._edit),
                ("user-trash-symbolic", f"Remove {host.name}", self._remove),
            ):
                button = Gtk.Button(icon_name=icon, tooltip_text=tip, valign=Gtk.Align.CENTER)
                button.add_css_class("flat")
                button.connect("clicked", handler, tab)
                row.add_suffix(button)
            self._server_rows.append(row)
        add = Adw.ActionRow(title="+ Add server", activatable=True)
        add.connect("activated", lambda _row: ServerDialog(self, None, self.win.add_host).present())
        self._server_rows.append(add)
        for row in self._server_rows:
            self.servers.add(row)

    def _edit(self, _button, tab) -> None:
        self.win.edit_host(tab, parent=self)

    def _remove(self, _button, tab) -> None:
        dialog = Gtk.MessageDialog(
            transient_for=self,
            modal=True,
            message_type=Gtk.MessageType.QUESTION,
            text=f"Remove {tab.host.name}?",
        )
        dialog.add_button("Cancel", Gtk.ResponseType.CANCEL)
        dialog.add_button("Remove", Gtk.ResponseType.ACCEPT).add_css_class("destructive-action")

        def answered(dialog, response):
            dialog.destroy()
            if response == Gtk.ResponseType.ACCEPT:
                self.win.remove_host(tab)

        dialog.connect("response", answered)
        dialog.present()
