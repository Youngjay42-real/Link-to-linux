"""Tray icon with phone telemetry, as in Smart Connect.

GTK4 has no tray API, so this module registers a StatusNotifierItem (the
freedesktop tray standard) on the session bus. GNOME needs the AppIndicator
extension, KDE Plasma, XFCE and most other desktops show it directly. When no
tray host listens, the icon quietly does nothing and the app keeps working.
"""

from __future__ import annotations

import os

try:
    from gi.repository import Gio, GLib
except Exception:  # pragma: no cover - GTK is optional for tests
    Gio = None
    GLib = None

ITEM_PATH = "/StatusNotifierItem"
MENU_PATH = "/MenuBar"
ITEM_IFACE = "org.kde.StatusNotifierItem"
MENU_IFACE = "com.canonical.dbusmenu"
WATCHER_IFACE = "org.kde.StatusNotifierWatcher"
WATCHER_PATH = "/StatusNotifierWatcher"

ITEM_XML = """
<node>
  <interface name="org.kde.StatusNotifierItem">
    <method name="ContextMenu"><arg type="i" direction="in"/><arg type="i" direction="in"/></method>
    <method name="Activate"><arg type="i" direction="in"/><arg type="i" direction="in"/></method>
    <method name="SecondaryActivate"><arg type="i" direction="in"/><arg type="i" direction="in"/></method>
    <method name="Scroll"><arg type="i" direction="in"/><arg type="s" direction="in"/></method>
    <property name="Category" type="s" access="read"/>
    <property name="Id" type="s" access="read"/>
    <property name="Title" type="s" access="read"/>
    <property name="Status" type="s" access="read"/>
    <property name="WindowId" type="i" access="read"/>
    <property name="IconName" type="s" access="read"/>
    <property name="IconPixmap" type="a(iiay)" access="read"/>
    <property name="OverlayIconName" type="s" access="read"/>
    <property name="AttentionIconName" type="s" access="read"/>
    <property name="AttentionMovieName" type="s" access="read"/>
    <property name="ToolTip" type="(sa(iiay)ss)" access="read"/>
    <property name="ItemIsMenu" type="b" access="read"/>
    <property name="Menu" type="o" access="read"/>
  </interface>
</node>
"""

MENU_XML = """
<node>
  <interface name="com.canonical.dbusmenu">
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
      <arg type="i" direction="in"/><arg type="s" direction="in"/><arg type="v" direction="in"/><arg type="u" direction="in"/>
    </method>
    <method name="AboutToShow"><arg type="i" direction="in"/><arg type="b" direction="out"/></method>
    <signal name="LayoutUpdated"><arg type="u"/><arg type="i"/></signal>
  </interface>
</node>
"""


class TrayIcon:
    """StatusNotifierItem with a small menu and a live tooltip."""

    def __init__(self, on_show=None, on_quit=None) -> None:
        self.on_show = on_show
        self.on_quit = on_quit
        self._registered = False
        self._phone_connected = False
        self._connection = None
        self._bus_name = ""
        self._revision = 1
        self._title = "Link to Linux"
        self._detail = "No phone connected"
        self._status = "Passive"
        self._item_registration = None
        self._menu_registration = None
        self._attempted = False

    def start(self) -> bool:
        """Register on the session bus. Returns False when no tray is possible."""
        if Gio is None or GLib is None:
            return False
        if self._attempted:
            return self._registered
        self._attempted = True
        try:
            self._connection = Gio.bus_get_sync(Gio.BusType.SESSION, None)
            self._bus_name = f"org.kde.StatusNotifierItem-{os.getpid()}-1"
            Gio.bus_own_name_on_connection(
                self._connection, self._bus_name, Gio.BusNameOwnerFlags.NONE, None, None
            )
            self._register_item()
            self._register_menu()
            self._connection.call_sync(
                WATCHER_IFACE,
                WATCHER_PATH,
                WATCHER_IFACE,
                "RegisterStatusNotifierItem",
                GLib.Variant("(s)", (self._bus_name,)),
                None,
                Gio.DBusCallFlags.NONE,
                1500,
                None,
            )
            self._registered = True
            self._emit("NewIcon")
            self._emit("NewToolTip")
            self._emit("NewStatus", GLib.Variant("(s)", (self._status,)))
            return True
        except Exception:
            self._connection = None
            self._registered = False
            return False

    def update(self, connected: bool, title: str = "", detail: str = "") -> None:
        """Change the tooltip, the title and the item status."""
        self._phone_connected = connected
        self._title = title or "Link to Linux"
        self._detail = detail or ("Connected" if connected else "No phone connected")
        self._status = "Active" if connected else "Passive"
        if not self._registered or self._connection is None:
            return
        self._emit("NewTitle")
        self._emit("NewToolTip")
        self._emit("NewStatus", GLib.Variant("(s)", (self._status,)))

    def _emit(self, signal: str, parameters=None) -> None:
        if self._connection is None:
            return
        try:
            self._connection.emit_signal(None, ITEM_PATH, ITEM_IFACE, signal, parameters)
        except Exception:
            pass

    # -- StatusNotifierItem object ---------------------------------------

    def _register_item(self) -> None:
        node = Gio.DBusNodeInfo.new_for_xml(ITEM_XML)
        self._item_registration = self._connection.register_object(
            ITEM_PATH, node.interfaces[0], self._item_call, self._item_property, None
        )

    def _item_property(self, _connection, _sender, _path, _iface, name):
        values = {
            "Category": GLib.Variant("s", "ApplicationStatus"),
            "Id": GLib.Variant("s", "linktolinux"),
            "Title": GLib.Variant("s", self._title),
            "Status": GLib.Variant("s", self._status),
            "WindowId": GLib.Variant("i", 0),
            "IconName": GLib.Variant("s", "phone-symbolic"),
            "IconPixmap": GLib.Variant("a(iiay)", []),
            "OverlayIconName": GLib.Variant("s", ""),
            "AttentionIconName": GLib.Variant("s", ""),
            "AttentionMovieName": GLib.Variant("s", ""),
            "ToolTip": GLib.Variant(
                "(sa(iiay)ss)",
                ("phone-symbolic", [], self._title, self._detail),
            ),
            "ItemIsMenu": GLib.Variant("b", False),
            "Menu": GLib.Variant("o", MENU_PATH),
        }
        return values.get(name)

    def _item_call(self, _connection, _sender, _path, _iface, method, _parameters, invocation):
        if method in {"Activate", "SecondaryActivate"}:
            self._activate()
        invocation.return_value(None)

    # -- dbusmenu object --------------------------------------------------

    def _register_menu(self) -> None:
        node = Gio.DBusNodeInfo.new_for_xml(MENU_XML)
        self._menu_registration = self._connection.register_object(
            MENU_PATH, node.interfaces[0], self._menu_call, None, None
        )

    def _items(self) -> dict[int, dict]:
        title = f"{self._title} - {self._detail}"[:120]
        return {
            0: {"children-display": GLib.Variant("s", "submenu")},
            1: {"label": GLib.Variant("s", "Show Link to Linux"), "enabled": GLib.Variant("b", True)},
            2: {"label": GLib.Variant("s", title), "enabled": GLib.Variant("b", False)},
            3: {"label": GLib.Variant("s", "Quit"), "enabled": GLib.Variant("b", True)},
        }

    def _child(self, item_id: int) -> object:
        return GLib.Variant("(ia{sv}av)", (item_id, self._items()[item_id], []))

    def _layout_variant(self, parent: int) -> object:
        children = [self._child(item_id) for item_id in (1, 2, 3)] if parent == 0 else []
        items = self._items()
        return GLib.Variant("(ia{sv}av)", (parent, items.get(parent, {}), children))

    def _menu_call(self, _connection, _sender, _path, _iface, method, parameters, invocation):
        try:
            if method == "GetLayout":
                parent, _depth, _names = parameters.unpack()
                invocation.return_value(
                    GLib.Variant("(u(ia{sv}av))", (self._revision, self._layout_variant(parent)))
                )
                return
            if method == "GetGroupProperties":
                ids, _names = parameters.unpack()
                known = self._items()
                items = [(item_id, known[item_id]) for item_id in ids if item_id in known]
                invocation.return_value(GLib.Variant("(a(ia{sv}))", (items,)))
                return
            if method == "GetProperty":
                item_id, name = parameters.unpack()
                value = self._items().get(item_id, {}).get(name, GLib.Variant("s", ""))
                invocation.return_value(GLib.Variant("(v)", (value,)))
                return
            if method == "AboutToShow":
                invocation.return_value(GLib.Variant("(b)", (False,)))
                return
            if method == "Event":
                item_id, event_id, _data, _timestamp = parameters.unpack()
                if event_id == "clicked":
                    if item_id == 1:
                        self._activate()
                    elif item_id == 3 and self.on_quit is not None:
                        self.on_quit()
                invocation.return_value(None)
                return
        except Exception:
            pass
        invocation.return_value(None)

    def _activate(self) -> None:
        if self.on_show is not None:
            try:
                self.on_show()
            except Exception:
                pass
