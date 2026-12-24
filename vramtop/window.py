"""Main window: header bar, one tab per host, tab status icons and tooltips."""

from __future__ import annotations

import html
import io
import math
import threading
import time

import cairo
import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, Gio, GLib, Gtk

from . import APP_ID, __version__, session, update
from .config import Config, Host, load_state, save_config, save_state
from .dialogs import ServerDialog
from .host_view import HostView
from .layout import MIN_WIDTH, HostState, tooltip
from .preferences import Preferences
from .session import Session


def shortcuts(config: Config) -> list[tuple[str, str | None, list[str]]]:
    """(title, action, accelerators): one table for the accelerators and both shortcut lists."""
    return [
        ("Next tab", "win.next-tab", config.shortcuts["next_tab"]),
        ("Previous tab", "win.prev-tab", config.shortcuts["prev_tab"]),
        ("Go to tab 1–9", None, ["<Control>1...9"]),
        ("Add server", "win.add-server", ["<Control>n"]),
        ("Edit current server", "win.edit-server", ["<Control>e"]),
        ("Reconnect", "win.reconnect", ["<Control>r"]),
        ("Preferences", "win.preferences", ["<Control>comma"]),
        ("Keyboard shortcuts", "win.shortcuts", ["<Control>question"]),
        ("Quit", "app.quit", ["<Control>q"]),
    ]


def _status_icon(state: str) -> Gio.Icon:
    """Connection state as a shape, not only a colour: disc, ring or cross."""
    surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, 32, 32)
    cr = cairo.Context(surface)
    if state == "connected":
        cr.set_source_rgb(0.18, 0.76, 0.49)
        cr.arc(16, 16, 9, 0, 2 * math.pi)
        cr.fill()
    elif state == "connecting":
        cr.set_source_rgb(0.90, 0.65, 0.04)
        cr.set_line_width(4)
        cr.arc(16, 16, 8, 0, 2 * math.pi)
        cr.stroke()
    else:
        cr.set_source_rgb(0.88, 0.11, 0.14)
        cr.set_line_width(5)
        for x in (8, 24):
            cr.move_to(x, 8)
            cr.line_to(32 - x, 24)
        cr.stroke()
    png = io.BytesIO()
    surface.write_to_png(png)
    return Gio.BytesIcon.new(GLib.Bytes.new(png.getvalue()))


class TabHover:
    """Summary of the tab under the pointer, so servers can be checked without switching.

    A plain GTK tooltip takes half a second to appear and goes away again when its text
    is updated, so this is a popover driven by the pointer instead. It shows at once,
    stays for as long as the pointer rests on the tab, moves at once to another tab, and
    lingers for a moment when the pointer drifts off the tab bar.
    """

    LINGER_MS = 100

    def __init__(self, win: Window, bar: Adw.TabBar):
        self.win = win
        self.bar = bar
        self.tab: HostTab | None = None
        self._timer = 0
        self.label = Gtk.Label(use_markup=True)
        self.popover = Gtk.Popover(
            child=self.label,
            autohide=False,  # never takes focus or clicks away from the window
            can_focus=False,
            can_target=False,
            position=Gtk.PositionType.BOTTOM,
        )
        self.popover.set_parent(bar)
        motion = Gtk.EventControllerMotion()
        motion.connect("motion", self._on_motion)
        motion.connect("leave", self._on_leave)
        bar.add_controller(motion)

    def update(self, tab: HostTab, state: HostState) -> None:
        """New data for `tab`: refresh the popover if it is the one being shown."""
        if tab is self.tab:
            self.label.set_markup(tooltip(state))

    def _on_motion(self, _controller, x: float, y: float) -> None:
        widget = self.bar.pick(x, y, Gtk.PickFlags.DEFAULT)
        while widget and widget.get_css_name() != "tab":
            widget = widget.get_parent()
        tab = None
        if widget:
            widget.set_has_tooltip(False)  # libadwaita's own tooltip would repeat the title
            if widget.find_property("page"):
                page = widget.get_property("page")
                tab = next((t for t in self.win.tab_list if t.page == page), None)
        if not tab:
            self._hide_later()
            return
        self._cancel()
        if tab is not self.tab:
            self.tab = tab
            tab.refresh()
            _ok, bounds = widget.compute_bounds(self.bar)
            spot = Gdk.Rectangle()
            spot.x, spot.y = int(bounds.get_x()), int(bounds.get_y())
            spot.width, spot.height = int(bounds.get_width()), int(bounds.get_height())
            self.popover.set_pointing_to(spot)
            self.popover.popup()

    def _on_leave(self, _controller) -> None:
        # Out of the window altogether: gone at once. Still inside: linger briefly.
        seat = self.bar.get_display().get_default_seat()
        pointer = seat.get_pointer() if seat else None
        if not pointer:
            self.hide()
            return
        inside = any(
            surface and surface.get_device_position(pointer)[0]
            for surface in (self.win.get_surface(), self.popover.get_surface())
        )
        if inside:
            self._hide_later()
        else:
            self.hide()

    def _hide_later(self) -> None:
        if not self._timer and self.tab:
            self._timer = GLib.timeout_add(self.LINGER_MS, self.hide)

    def _cancel(self) -> None:
        if self._timer:
            GLib.source_remove(self._timer)
            self._timer = 0

    def hide(self) -> bool:
        self._cancel()
        self.tab = None
        if self.popover.get_parent():
            self.popover.popdown()
        return GLib.SOURCE_REMOVE

    def destroy(self) -> None:
        self.hide()
        if self.popover.get_parent():
            self.popover.unparent()


class HostTab:
    """One tab: a host (None = this computer), its session, its view and its tab page."""

    def __init__(self, win: Window, host: Host | None):
        self.win = win
        self.host = host
        self.session: Session | None = None
        self.view = HostView(self._on_action)
        self.page = win.tabs.append(self.view)
        self.restart()

    @property
    def key(self) -> str:
        return self.host.target if self.host else "@local"

    def restart(self) -> None:
        """(Re)start collecting, with the current host settings and interval."""
        if self.session:
            self.session.stop()
        self.session = Session(self.host, self.win.config.interval_seconds, self.refresh)
        self.session.start()

    def is_fresh(self) -> bool:
        s = self.session
        return (
            s is not None
            and s.state == "connected"
            and s.sample_time is not None
            and time.monotonic() - s.sample_time <= 3 * s.interval
        )

    def refresh(self) -> None:
        s = self.session
        if s is None:
            return
        now = time.monotonic()
        state = HostState(
            name=self.host.name if self.host else "Local",
            target=self.host.target if self.host else "this computer",
            interval=s.interval,
            state=s.state,
            sample=s.sample,
            age=now - s.sample_time if s.sample_time is not None else None,
            error=s.error,
            error_kind=s.error_kind,
            attempt=s.attempt,
            retry_in=max(0, math.ceil(s.retry_at - now)) if s.retry_at is not None else None,
            cores_shown=self.win.config.cores_shown,
            expanded=self.key in self.win.expanded,
            local=self.host is None,
        )
        self.view.update(state)
        self.page.set_title(state.name)
        self.page.set_icon(self.win.icons[s.state])
        self.win.hover.update(self, state)

    def _on_action(self, action: str) -> None:
        if action == "cores":
            self.win.expanded ^= {self.key}
            self.refresh()
        elif action == "reconnect":
            self.session.reconnect()
        elif action == "edit":
            self.win.edit_host(self)


class Window(Adw.ApplicationWindow):
    def __init__(self, app, config: Config, recovered: bool):
        super().__init__(application=app, title="vramtop")
        self.config = config
        self.set_opacity(config.opacity_percent / 100)
        state = load_state()

        def saved(key: str, default: int, minimum: int = 0) -> int:
            value = state.get(key)
            if isinstance(value, int) and not isinstance(value, bool):
                return max(value, minimum)
            return default

        raw_expanded = state.get("expanded", [])
        self.expanded = (
            {key for key in raw_expanded if isinstance(key, str)}
            if isinstance(raw_expanded, list)
            else set()
        )
        width = saved("width", 920, MIN_WIDTH)
        height = saved("height", 600, 200)
        self.set_default_size(width, height)
        HostView.size = (float(width), float(height))  # until the first real allocation
        self.icons = {s: _status_icon(s) for s in ("connected", "connecting", "disconnected")}

        header = Adw.HeaderBar()
        header.pack_start(
            Gtk.Button(
                icon_name="list-add-symbolic",
                tooltip_text="Add server",
                action_name="win.add-server",
            )
        )
        menu = Gio.Menu()
        menu.append("Preferences", "win.preferences")
        menu.append("Keyboard Shortcuts", "win.shortcuts")
        menu.append("About vramtop", "win.about")
        menu.append("Quit", "app.quit")
        header.pack_end(Gtk.MenuButton(icon_name="open-menu-symbolic", menu_model=menu))
        # Hidden until a newer release is found; packed second, so left of the menu.
        self.update_button = Gtk.Button(label="Update", visible=False)
        self.update_button.add_css_class("suggested-action")
        self.update_button.connect("clicked", self._confirm_update)
        header.pack_end(self.update_button)
        self._update: update.Update | None = None
        self._update_busy = False  # installing, or installed and waiting for the restart

        self.tabs = Adw.TabView(vexpand=True)
        self.tabs.connect("close-page", self._on_close_page)
        self.tabs.connect("page-reordered", self._on_reordered)
        self.tabs.connect("setup-menu", self._on_tab_menu)
        tab_menu = Gio.Menu()
        tab_menu.append("Edit…", "win.tab-edit")
        tab_menu.append("Reconnect", "win.tab-reconnect")
        tab_menu.append("Remove", "win.tab-remove")
        self.tabs.set_menu_model(tab_menu)
        self._menu_tab: HostTab | None = None  # the tab that was right-clicked
        self._closing = None
        self._reorder_queued = False
        self._preferences: Preferences | None = None
        self.toasts = Adw.ToastOverlay(child=self.tabs)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        box.append(header)
        bar = Adw.TabBar(view=self.tabs, autohide=False)
        self.tab_list: list[HostTab] = []
        self.hover = TabHover(self, bar)
        box.append(bar)
        box.append(self.toasts)
        self.set_content(box)

        actions = {
            "add-server": lambda: ServerDialog(self, None, self.add_host).present(),
            "edit-server": lambda: self.edit_host(self.current()),
            "reconnect": lambda: self.current().session.reconnect(),
            "preferences": self._show_preferences,
            "shortcuts": self._show_shortcuts,
            "about": self._show_about,
            "tab-edit": lambda: self.edit_host(self._menu_tab),
            "tab-reconnect": self._reconnect_menu_tab,
            "tab-remove": lambda: self.confirm_remove(self._menu_tab),
            "next-tab": lambda: self._select(self._position() + 1),
            "prev-tab": lambda: self._select(self._position() - 1),
        }
        for name, callback in actions.items():
            action = Gio.SimpleAction.new(name, None)
            action.connect("activate", lambda _action, _param, run=callback: run())
            self.add_action(action)
        goto = Gio.SimpleAction.new("goto-tab", GLib.VariantType.new("i"))
        goto.connect("activate", self._on_goto_tab)
        self.add_action(goto)

        # Local is always the first tab; servers follow in config order. Every tab keeps
        # collecting while hidden, so switching shows current values at once.
        self.tab_list = [HostTab(self, None)] + [HostTab(self, host) for host in config.hosts]
        GLib.idle_add(self._mark_local_tab, bar)
        self._select(min(saved("tab", 0, 0), len(self.tab_list) - 1))

        self._tick_source = GLib.timeout_add_seconds(1, self._tick)
        self._update_source = GLib.timeout_add_seconds(24 * 60 * 60, self.check_updates)
        self.check_updates()
        self._style_handler = Adw.StyleManager.get_default().connect("notify::dark", self._redraw)
        self.connect("notify::visible", self._on_visible)
        # Closing the window only hides it: the connections stay up and starting vramtop
        # again brings it back with current values. Quit (Ctrl+Q, the menu) ends the app.
        self.set_hide_on_close(True)
        self.connect("close-request", self._on_close_request)
        if recovered:
            self.toasts.add_toast(
                Adw.Toast(
                    title="Could not read config.json. Started with defaults; "
                    "the old file was kept as config.json.bak.",
                    timeout=0,
                )
            )

    # Tabs

    def current(self) -> HostTab:
        return self.tab_list[self._position()]

    def _position(self) -> int:
        return self.tabs.get_page_position(self.tabs.get_selected_page())

    def _select(self, position: int) -> None:
        """Select a tab; stepping past either end wraps around."""
        self.tabs.set_selected_page(self.tab_list[position % len(self.tab_list)].page)

    def _on_goto_tab(self, _action, param) -> None:
        index = param.get_int32()
        if 0 <= index < len(self.tab_list):
            self._select(index)

    def _reconnect_menu_tab(self) -> None:
        if self._menu_tab and self._menu_tab in self.tab_list and self._menu_tab.session:
            self._menu_tab.session.reconnect()

    def _on_visible(self, *_args) -> None:
        if self.get_visible():
            for tab in self.tab_list:
                tab.refresh()

    def _tick(self) -> bool:
        """Once a second: retry countdowns and "data Ns old" move without new samples."""
        if not self.get_visible():
            return GLib.SOURCE_CONTINUE
        for tab in self.tab_list:
            if not tab.is_fresh():
                tab.refresh()
        return GLib.SOURCE_CONTINUE

    def teardown(self) -> None:
        """Release timers, signals, popover and collector sessions before shutdown."""
        if self._tick_source:
            GLib.source_remove(self._tick_source)
            self._tick_source = 0
        if self._update_source:
            GLib.source_remove(self._update_source)
            self._update_source = 0
        if self._style_handler:
            Adw.StyleManager.get_default().disconnect(self._style_handler)
            self._style_handler = 0
        self.hover.destroy()
        for tab in self.tab_list:
            if tab.session:
                tab.session.stop()

    def _redraw(self, *_args) -> None:
        for tab in self.tab_list:
            tab.view.area.queue_draw()

    def _on_close_page(self, view, page) -> bool:
        # A tab only goes away when its server is removed, so its close button asks first.
        confirmed = page == self._closing
        if confirmed:
            self._closing = None
        view.close_page_finish(page, confirmed)
        if not confirmed:
            self.confirm_remove(self._tab_of(page))
        return True

    def _tab_of(self, page) -> HostTab | None:
        return next((tab for tab in self.tab_list if tab.page == page), None)

    def _on_tab_menu(self, _view, page) -> None:
        """A tab was right-clicked (page is None when the menu closes again)."""
        if page:
            self._menu_tab = self._tab_of(page)
            has_host = bool(self._menu_tab and self._menu_tab.host)
            for name in ("tab-edit", "tab-remove"):  # not for Local
                self.lookup_action(name).set_enabled(has_host)

    def _mark_local_tab(self, bar: Adw.TabBar) -> bool:
        """Give Local's tab a CSS class: it cannot be removed, so it shows no close button.

        Caveat: walks the tab bar's widgets, as libadwaita 1.1 has no per-page switch for
        the close button. If a later version renames the "tab" node, Local merely shows a
        close button that does nothing.
        """
        todo = [bar]
        while todo:
            widget = todo.pop()
            if widget.get_css_name() == "tab" and widget.find_property("page"):
                if widget.get_property("page") == self.tab_list[0].page:
                    widget.add_css_class("local")
            child = widget.get_first_child()
            while child:
                todo.append(child)
                child = child.get_next_sibling()
        return GLib.SOURCE_REMOVE

    def _on_reordered(self, *_args) -> None:
        # Moving a page from inside this signal leaves the tab bar out of step with the
        # view, so tidy up once the drag has finished.
        if not self._reorder_queued:
            self._reorder_queued = True
            GLib.idle_add(self._after_reorder)

    def _after_reorder(self) -> bool:
        """A tab was dragged: keep Local first and store the new server order."""
        self._reorder_queued = False
        self.tabs.reorder_first(self.tab_list[0].page)
        self.tab_list.sort(key=lambda tab: self.tabs.get_page_position(tab.page))
        self._save_hosts()
        return GLib.SOURCE_REMOVE

    def _on_close_request(self, _window) -> bool:
        self.hover.hide()
        self.save_state()
        return False

    def save_state(self) -> None:
        width, height = self.get_default_size()
        if width <= 0 or height <= 0:
            width, height = self.get_width(), self.get_height()
        state: dict = {"tab": self._position(), "expanded": sorted(self.expanded)}
        if width >= MIN_WIDTH and height >= 200:
            state["width"] = width
            state["height"] = height
        save_state(state)

    # Servers. Changes apply at once; nothing needs a restart.

    def _save_hosts(self) -> None:
        self.config.hosts = [tab.host for tab in self.tab_list[1:]]
        save_config(self.config)
        if self._preferences:
            self._preferences.fill_servers()

    def add_host(self, host: Host) -> None:
        tab = HostTab(self, host)
        self.tab_list.append(tab)
        self._save_hosts()
        self.tabs.set_selected_page(tab.page)

    def edit_host(self, tab: HostTab | None, parent: Gtk.Window | None = None) -> None:
        if not tab or not tab.host:  # Local cannot be edited
            return

        def done(host: Host) -> None:
            if tab not in self.tab_list or not tab.host:
                return
            old_login = tab.host.login_id
            old_target = tab.host.target
            if old_target in self.expanded and old_target != host.target:
                self.expanded.discard(old_target)
                self.expanded.add(host.target)
            tab.host = host
            if old_login != host.login_id:
                self._forget_if_unused(old_login)
            self._save_hosts()
            tab.restart()

        ServerDialog(parent or self, tab.host, done).present()

    def _forget_if_unused(self, target: str) -> None:
        if session.broker and not any(t.host and t.host.login_id == target for t in self.tab_list):
            session.broker.forget(target)

    def tab_for_session(self, session_) -> HostTab | None:
        return next((t for t in self.tab_list if session_ and t.session is session_), None)

    def confirm_remove(self, tab: HostTab | None, parent: Gtk.Window | None = None) -> None:
        if not tab or not tab.host:  # Local cannot be removed
            return
        dialog = Gtk.MessageDialog(
            transient_for=parent or self,
            modal=True,
            message_type=Gtk.MessageType.QUESTION,
            text=f"Remove {tab.host.name}?",
            secondary_text="Only the tab goes away. Nothing changes on the server.",
        )
        dialog.add_button("Cancel", Gtk.ResponseType.CANCEL)
        dialog.add_button("Remove", Gtk.ResponseType.ACCEPT).add_css_class("destructive-action")

        def answered(dialog, response):
            dialog.destroy()
            if response == Gtk.ResponseType.ACCEPT and tab in self.tab_list:
                self.remove_host(tab)

        dialog.connect("response", answered)
        dialog.present()

    def remove_host(self, tab: HostTab) -> None:
        if tab.session:
            tab.session.stop()
        old_target = tab.host.login_id if tab.host else None
        self.tab_list.remove(tab)
        if old_target:
            self._forget_if_unused(old_target)
        if self._menu_tab is tab:
            self._menu_tab = None
        self._save_hosts()
        if self.hover.tab is tab:
            self.hover.hide()
        self._closing = tab.page
        self.tabs.close_page(tab.page)

    def apply_settings(self, restart: bool) -> None:
        """Preferences changed. A new interval needs new collectors; the rest is a redraw."""
        save_config(self.config)
        self.set_opacity(self.config.opacity_percent / 100)
        for tab in self.tab_list:
            if restart:
                tab.restart()
            else:
                tab.refresh()

    # Updates. Only a .deb install looks for them; --smoke never touches the network.

    def check_updates(self) -> bool:
        """At start, once a day and when the setting changes. Never blocks: a thread asks."""
        if not self.config.check_updates:
            self._set_update(None)
        elif update.installed_from_deb() and not self.get_application().smoke:

            def work():
                GLib.idle_add(self._set_update, update.check(__version__))

            threading.Thread(target=work, daemon=True).start()
        return GLib.SOURCE_CONTINUE

    def _set_update(self, found: update.Update | None) -> None:
        if self._update_busy:
            return
        if not self.config.check_updates:
            found = None  # switched off while the answer was on its way
        self._update = found
        label = f"Update to {found.version}" if found else None
        self.update_button.set_visible(bool(found))
        self.update_button.set_tooltip_text(label)
        self.get_application().set_tray_update(label, self._confirm_update)

    def _confirm_update(self, *_args) -> None:
        found = self._update
        if not found or self._update_busy:
            return
        self.present()  # from the tray, the window may be hidden
        dialog = Gtk.MessageDialog(
            transient_for=self,
            modal=True,
            text=f"Update vramtop to {found.version}?",
            secondary_text=f"Version {__version__} is installed. "
            "Installing asks for your password.",
        )
        if found.notes:
            notes = Gtk.Label(label=found.notes, xalign=0, yalign=0, wrap=True, selectable=True)
            scroller = Gtk.ScrolledWindow(
                child=notes,
                hscrollbar_policy=Gtk.PolicyType.NEVER,
                propagate_natural_height=True,
                max_content_height=300,
            )
            dialog.get_message_area().append(scroller)
        dialog.add_button("Cancel", Gtk.ResponseType.CANCEL)
        dialog.add_button("Update", Gtk.ResponseType.ACCEPT).add_css_class("suggested-action")
        dialog.set_default_response(Gtk.ResponseType.ACCEPT)

        def answered(dialog, response):
            dialog.destroy()
            if response == Gtk.ResponseType.ACCEPT:
                self._install_update(found)

        dialog.connect("response", answered)
        dialog.present()

    def _install_update(self, found: update.Update) -> None:
        if self._update_busy:
            return
        self._update_busy = True
        self.update_button.set_sensitive(False)
        progress = Adw.Toast(title=f"Updating to {found.version}…", timeout=0)
        self.toasts.add_toast(progress)

        def work():
            try:
                status = update.install(found.url)
            except Exception:  # download failed, pkexec missing: all the same to the user
                status = 1
            GLib.idle_add(self._update_installed, status, progress)

        threading.Thread(target=work, daemon=True).start()

    def _update_installed(self, status: int, progress: Adw.Toast) -> None:
        progress.dismiss()
        if status == 0:
            # Stays busy: the running code is the old version until the restart.
            self.update_button.set_visible(False)
            self.get_application().set_tray_update(None)
            self.toasts.add_toast(
                Adw.Toast(
                    title="Restart to finish updating",
                    button_label="Restart",
                    action_name="app.restart",
                    timeout=0,
                )
            )
            return
        self._update_busy = False
        self.update_button.set_sensitive(True)
        title = "Update cancelled" if status == update.CANCELLED else "Update failed"
        self.toasts.add_toast(Adw.Toast(title=title))

    # Menu

    def _show_preferences(self) -> None:
        if not self._preferences:  # one window, however often Ctrl+, is pressed
            self._preferences = Preferences(self)
            self._preferences.connect("close-request", self._on_preferences_closed)
        self._preferences.present()

    def _on_preferences_closed(self, _window) -> bool:
        self._preferences = None
        return False

    def _show_shortcuts(self) -> None:
        rows = "".join(
            '<child><object class="GtkShortcutsShortcut">'
            f'<property name="title">{html.escape(title)}</property>'
            f'<property name="accelerator">{html.escape(" ".join(accels))}</property>'
            "</object></child>"
            for title, _action, accels in shortcuts(self.config)
        )
        # GTK 4.6 can only build a shortcuts window from XML.
        builder = Gtk.Builder.new_from_string(
            '<interface><object class="GtkShortcutsWindow" id="window">'
            '<property name="modal">1</property>'
            '<child><object class="GtkShortcutsSection">'
            '<property name="section-name">shortcuts</property>'
            '<property name="max-height">12</property>'
            '<child><object class="GtkShortcutsGroup">'
            f'<property name="title">vramtop</property>{rows}'
            "</object></child></object></child></object></interface>",
            -1,
        )
        window = builder.get_object("window")
        window.set_transient_for(self)
        window.present()

    def _show_about(self) -> None:
        Gtk.AboutDialog(
            transient_for=self,
            modal=True,
            program_name="vramtop",
            logo_icon_name=APP_ID,
            version=__version__,
            comments="CPU, memory and NVIDIA GPU usage of this PC and SSH servers, in tabs.",
            website="https://github.com/HyeonJaeGil/vramtop",
            license_type=Gtk.License.MIT_X11,
        ).present()
