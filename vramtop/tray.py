"""An icon in the panel's tray, spoken over D-Bus.

GTK 4 has no tray API and the AppIndicator libraries need GTK 3, so this exports a
StatusNotifierItem and its com.canonical.dbusmenu menu directly with Gio. On Ubuntu
the AppIndicator extension of GNOME Shell shows it; without a tray host nothing
appears and the app works as before.
"""

from __future__ import annotations

from collections.abc import Callable

from gi.repository import Gio, GLib

ITEM_PATH = "/StatusNotifierItem"
MENU_PATH = "/MenuBar"
WATCHER = "org.kde.StatusNotifierWatcher"

XML = """
<node>
  <interface name="org.kde.StatusNotifierItem">
    <property name="Category" type="s" access="read"/>
    <property name="Id" type="s" access="read"/>
    <property name="Title" type="s" access="read"/>
    <property name="Status" type="s" access="read"/>
    <property name="IconName" type="s" access="read"/>
    <property name="ItemIsMenu" type="b" access="read"/>
    <property name="Menu" type="o" access="read"/>
    <method name="Activate"><arg type="i" direction="in"/><arg type="i" direction="in"/></method>
    <method name="SecondaryActivate">
      <arg type="i" direction="in"/><arg type="i" direction="in"/>
    </method>
    <method name="ContextMenu"><arg type="i" direction="in"/><arg type="i" direction="in"/></method>
    <method name="Scroll"><arg type="i" direction="in"/><arg type="s" direction="in"/></method>
  </interface>
  <interface name="com.canonical.dbusmenu">
    <property name="Version" type="u" access="read"/>
    <property name="TextDirection" type="s" access="read"/>
    <property name="Status" type="s" access="read"/>
    <property name="IconThemePath" type="as" access="read"/>
    <method name="GetLayout">
      <arg type="i" direction="in"/><arg type="i" direction="in"/><arg type="as" direction="in"/>
      <arg type="u" direction="out"/><arg type="(ia{sv}av)" direction="out"/>
    </method>
    <method name="GetGroupProperties">
      <arg type="ai" direction="in"/><arg type="as" direction="in"/>
      <arg type="a(ia{sv})" direction="out"/>
    </method>
    <method name="GetProperty">
      <arg type="i" direction="in"/><arg type="s" direction="in"/><arg type="v" direction="out"/>
    </method>
    <method name="Event">
      <arg type="i" direction="in"/><arg type="s" direction="in"/>
      <arg type="v" direction="in"/><arg type="u" direction="in"/>
    </method>
    <method name="EventGroup">
      <arg type="a(isvu)" direction="in"/><arg type="ai" direction="out"/>
    </method>
    <method name="AboutToShow">
      <arg type="i" direction="in"/><arg type="b" direction="out"/>
    </method>
    <method name="AboutToShowGroup">
      <arg type="ai" direction="in"/>
      <arg type="ai" direction="out"/><arg type="ai" direction="out"/>
    </method>
    <signal name="LayoutUpdated"><arg type="u"/><arg type="i"/></signal>
    <signal name="ItemsPropertiesUpdated">
      <arg type="a(ia{sv})"/><arg type="a(ias)"/>
    </signal>
  </interface>
</node>
"""


class Tray:
    """Activate (a left click on KDE, a double click on Ubuntu) shows the window."""

    def __init__(
        self,
        connection: Gio.DBusConnection,
        app_id: str,
        show: Callable[[], None],
        preferences: Callable[[], None],
        quit: Callable[[], None],
    ):
        self.connection = connection
        self.app_id = app_id
        self.show = show
        # Menu item id -> (label, action). Id 0 is the root. Ubuntu's AppIndicator
        # extension opens this menu on a single left click and sends Activate only on a
        # double click, so the menu offers Show as well.
        self.items = {1: ("Show vramtop", show), 2: ("Preferences", preferences), 3: ("Quit", quit)}
        self.revision = 1
        node = Gio.DBusNodeInfo.new_for_xml(XML)
        self._objects = [
            connection.register_object(path, node.interfaces[i], self._on_call, self._on_get)
            for i, path in ((0, ITEM_PATH), (1, MENU_PATH))
        ]
        # The tray host can come later or restart (GNOME Shell under X11): register each time.
        self._watch = Gio.bus_watch_name_on_connection(
            connection, WATCHER, Gio.BusNameWatcherFlags.NONE, self._register, None
        )

    def close(self) -> None:
        Gio.bus_unwatch_name(self._watch)
        for obj in self._objects:
            self.connection.unregister_object(obj)
        self._objects.clear()

    def set_update(self, label: str | None, action: Callable[[], None] | None = None) -> None:
        """Offer an update above Quit (label is "Update to X.Y.Z"), or take the item away."""
        quit_item = self.items.pop(3)
        self.items.pop(4, None)
        if label and action:
            self.items[4] = (label, action)
        self.items[3] = quit_item
        self.revision += 1
        _ignore_errors(
            self.connection.emit_signal,
            None,
            MENU_PATH,
            "com.canonical.dbusmenu",
            "LayoutUpdated",
            GLib.Variant("(ui)", (self.revision, 0)),
        )

    def _register(self, connection, name, _owner) -> None:
        connection.call(
            name,
            "/StatusNotifierWatcher",
            WATCHER,
            "RegisterStatusNotifierItem",
            GLib.Variant("(s)", (ITEM_PATH,)),  # an object path: the host uses our bus name
            None,
            Gio.DBusCallFlags.NONE,
            -1,
            None,
            lambda conn, result: _ignore_errors(conn.call_finish, result),
        )

    def layout(self) -> GLib.Variant:
        children = [
            GLib.Variant("(ia{sv}av)", (n, {"label": GLib.Variant("s", label)}, []))
            for n, (label, _action) in self.items.items()
        ]
        root = (0, {"children-display": GLib.Variant("s", "submenu")}, children)
        return GLib.Variant("(u(ia{sv}av))", (self.revision, root))

    def _on_get(self, _conn, _sender, _path, interface, prop) -> GLib.Variant | None:
        if interface == "com.canonical.dbusmenu":
            return {
                "Version": GLib.Variant("u", 3),
                "TextDirection": GLib.Variant("s", "ltr"),
                "Status": GLib.Variant("s", "normal"),
                "IconThemePath": GLib.Variant("as", []),
            }.get(prop)
        return {
            "Category": GLib.Variant("s", "ApplicationStatus"),
            "Id": GLib.Variant("s", "vramtop"),
            "Title": GLib.Variant("s", "vramtop"),
            "Status": GLib.Variant("s", "Active"),
            "IconName": GLib.Variant("s", self.app_id),
            "ItemIsMenu": GLib.Variant("b", False),
            "Menu": GLib.Variant("o", MENU_PATH),
        }.get(prop)

    def _on_call(self, _conn, _sender, _path, _interface, method, params, invocation) -> None:
        args = params.unpack()
        reply = None
        if method == "Activate":
            GLib.idle_add(_once(self.show))
        elif method == "GetLayout":
            reply = self.layout()
        elif method == "GetGroupProperties":
            props = [
                (n, {"label": GLib.Variant("s", label)})
                for n, (label, _action) in self.items.items()
                if not args[0] or n in args[0]
            ]
            reply = GLib.Variant("(a(ia{sv}))", (props,))
        elif method == "GetProperty":
            item = self.items.get(args[0])
            if not item or args[1] != "label":
                invocation.return_dbus_error("com.canonical.dbusmenu.Error", "No such property")
                return
            reply = GLib.Variant("(v)", (GLib.Variant("s", item[0]),))
        elif method == "Event":
            self._event(args[0], args[1])
        elif method == "EventGroup":
            for n, event, _data, _time in args[0]:
                self._event(n, event)
            reply = GLib.Variant("(ai)", ([],))
        elif method == "AboutToShow":
            reply = GLib.Variant("(b)", (False,))
        elif method == "AboutToShowGroup":
            reply = GLib.Variant("(aiai)", ([], []))
        invocation.return_value(reply)  # SecondaryActivate, ContextMenu, Scroll: nothing

    def _event(self, n: int, event: str) -> None:
        item = self.items.get(n)
        if item and event == "clicked":
            GLib.idle_add(_once(item[1]))  # answer the host first, then act


def _once(func: Callable[[], None]) -> Callable[[], bool]:
    def run() -> bool:
        func()
        return GLib.SOURCE_REMOVE

    return run


def _ignore_errors(func, *args) -> None:
    try:
        func(*args)
    except GLib.Error:
        pass  # no tray host after all: the window is still there
