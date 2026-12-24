import subprocess

import pytest

pytest.importorskip("gi")  # CI's test job has no python3-gi
from gi.repository import Gio, GLib

from vramtop.tray import ITEM_PATH, MENU_PATH, Tray


@pytest.fixture
def bus():
    """A private session bus, so the test never touches the desktop's tray."""
    try:
        daemon = subprocess.Popen(
            ["dbus-daemon", "--session", "--print-address", "--nofork"],
            stdout=subprocess.PIPE,
            text=True,
        )
    except FileNotFoundError:
        pytest.skip("dbus-daemon is not installed")
    address = daemon.stdout.readline().strip()
    flags = (
        Gio.DBusConnectionFlags.AUTHENTICATION_CLIENT
        | Gio.DBusConnectionFlags.MESSAGE_BUS_CONNECTION
    )
    server = Gio.DBusConnection.new_for_address_sync(address, flags, None, None)
    client = Gio.DBusConnection.new_for_address_sync(address, flags, None, None)
    yield server, client
    server.close_sync(None)
    client.close_sync(None)
    daemon.terminate()
    daemon.wait()


def call(client, server, path, interface, method, args, reply_type):
    # Both ends live in this thread: call async and spin the loop the server answers on.
    results = []
    client.call(
        server.get_unique_name(),
        path,
        interface,
        method,
        args,
        GLib.VariantType.new(reply_type),
        Gio.DBusCallFlags.NONE,
        5000,
        None,
        lambda conn, res: results.append(_finish(conn, res)),
    )
    context = GLib.MainContext.default()
    while not results:
        context.iteration(True)
    while context.iteration(False):
        pass  # run the idle callbacks the call queued
    if isinstance(results[0], GLib.Error):
        raise results[0]
    return results[0].unpack()


def _finish(conn, res):
    try:
        return conn.call_finish(res)
    except GLib.Error as error:
        return error  # raised by call(), so a failing call fails the test, never hangs


def test_click_shows_and_menu_runs_its_items(bus):
    server, client = bus
    done = []
    tray = Tray(
        server,
        "app.id",
        lambda: done.append("show"),
        lambda: done.append("prefs"),
        lambda: done.append("quit"),
    )
    item = "org.kde.StatusNotifierItem"
    menu = "com.canonical.dbusmenu"
    prop = "org.freedesktop.DBus.Properties"
    assert call(
        client, server, ITEM_PATH, prop, "Get", GLib.Variant("(ss)", (item, "Menu")), "(v)"
    ) == (MENU_PATH,)
    assert call(
        client, server, ITEM_PATH, prop, "Get", GLib.Variant("(ss)", (item, "IconName")), "(v)"
    ) == ("app.id",)

    call(client, server, ITEM_PATH, item, "Activate", GLib.Variant("(ii)", (0, 0)), "()")
    assert done == ["show"]

    _rev, (root, _props, children) = call(
        client,
        server,
        MENU_PATH,
        menu,
        "GetLayout",
        GLib.Variant("(iias)", (0, -1, [])),
        "(u(ia{sv}av))",
    )
    assert root == 0
    labels = {n: props["label"] for n, props, _ in children}
    assert labels == {1: "Show vramtop", 2: "Preferences", 3: "Quit"}

    for n in (1, 2, 3):
        args = GLib.Variant("(isvu)", (n, "clicked", GLib.Variant("s", ""), 0))
        call(client, server, MENU_PATH, menu, "Event", args, "()")
    assert done == ["show", "show", "prefs", "quit"]

    def labels():
        args = GLib.Variant("(iias)", (0, -1, []))
        _rev, (_root, _props, children) = call(
            client, server, MENU_PATH, menu, "GetLayout", args, "(u(ia{sv}av))"
        )
        return [props["label"] for _n, props, _ in children]

    tray.set_update("Update to 9.9.9", lambda: done.append("update"))
    assert labels() == ["Show vramtop", "Preferences", "Update to 9.9.9", "Quit"]
    args = GLib.Variant("(isvu)", (4, "clicked", GLib.Variant("s", ""), 0))
    call(client, server, MENU_PATH, menu, "Event", args, "()")
    assert done[-1] == "update"
    tray.set_update(None)
    assert labels() == ["Show vramtop", "Preferences", "Quit"]

    tray.close()
