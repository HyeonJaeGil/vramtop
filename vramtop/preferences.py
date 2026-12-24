"""Preferences window: general settings, the server list and the shortcut list."""

from __future__ import annotations

import html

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
        start.connect("notify::active", self._on_autostart_toggled)
        row = Adw.ActionRow(
            title="Start at login",
            subtitle="Open vramtop when you log in to Ubuntu",
            activatable_widget=start,
        )
        row.add_suffix(start)
        general.add(row)
        updates = Gtk.Switch(active=win.config.check_updates, valign=Gtk.Align.CENTER)
        updates.connect("notify::active", self._on_updates_toggled)
        row = Adw.ActionRow(
            title="Check for updates",
            subtitle="Look for a new version on GitHub once a day",
            activatable_widget=updates,
        )
        row.add_suffix(updates)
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
        general.add(self._opacity_row())

        self.servers = Adw.PreferencesGroup(title="Servers")
        page.add(self.servers)
        self._server_rows: list[Gtk.Widget] = []
        self.fill_servers()

        from .window import shortcuts

        keys = Adw.PreferencesGroup(title="Keyboard shortcuts")
        page.add(keys)
        hidden = {"win.preferences", "win.shortcuts", "app.quit"}
        for title, action, accels in shortcuts(win.config):
            if action in hidden:
                continue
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

    def _on_autostart_toggled(self, switch: Gtk.Switch, _param) -> None:
        desired = switch.get_active()
        try:
            autostart.set_enabled(desired)
        except OSError:
            switch.set_active(not desired)

    def _on_updates_toggled(self, switch: Gtk.Switch, _param) -> None:
        self.win.config.check_updates = switch.get_active()
        self.win.apply_settings(restart=False)
        self.win.check_updates()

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

    def _opacity_row(self) -> Adw.ActionRow:
        scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 30, 100, 5)
        scale.set_value(self.win.config.opacity_percent)
        scale.set_draw_value(True)
        scale.set_value_pos(Gtk.PositionType.LEFT)
        scale.set_size_request(200, -1)
        scale.set_valign(Gtk.Align.CENTER)

        def changed(scale):
            # A drag reports every pixel: snap to the step, and save only on a new step.
            percent = round(scale.get_value() / 5) * 5
            scale.set_value(percent)
            if percent != self.win.config.opacity_percent:
                self.win.config.opacity_percent = percent
                self.win.apply_settings(restart=False)

        scale.connect("value-changed", changed)
        row = Adw.ActionRow(title="Window opacity", subtitle="30 to 100 percent")
        row.add_suffix(scale)
        row.add_suffix(Gtk.Label(label="%"))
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
            if not host:
                continue
            # Adw.ActionRow parses title and subtitle as Pango markup on libadwaita 1.1+.
            row = Adw.ActionRow(title=html.escape(host.name), subtitle=html.escape(host.target))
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
        self.win.confirm_remove(tab, parent=self)
