"""Widgets that stay usable on the libadwaita versions Debian ships.

Debian 12 provides libadwaita 1.2 and Debian 13 provides 1.7. The desktop
window prefers newer widgets when they exist, and falls back to the older
ones so the window can still open.
"""

from __future__ import annotations

from typing import Any

try:
    import gi

    gi.require_version("Gtk", "4.0")
    gi.require_version("Adw", "1")
    from gi.repository import Adw, Gtk
except (ImportError, ValueError):  # pragma: no cover - depends on system GTK packages
    Adw = None
    Gtk = None


def adw_has(name: str) -> bool:
    return Adw is not None and hasattr(Adw, name)


def make_toolbar_view() -> Any:
    if adw_has("ToolbarView"):
        return Adw.ToolbarView()
    return _ToolbarFallback()


def make_navigation_page(title: str, tag: str) -> Any:
    if adw_has("NavigationPage"):
        return Adw.NavigationPage(title=title, tag=tag)
    return _NavigationPageFallback(title)


def make_split_view() -> Any:
    if adw_has("NavigationSplitView"):
        return Adw.NavigationSplitView()
    return _SplitViewFallback()


def make_switch_row(title: str, subtitle: str = "") -> Any:
    if adw_has("SwitchRow"):
        return Adw.SwitchRow(title=title, subtitle=subtitle)
    return _SwitchRowFallback(title, subtitle)


def make_page_switcher(stack: Any, pages: tuple[tuple[str, str, str], ...]) -> Any:
    if adw_has("ViewSwitcherSidebar"):
        switcher = Adw.ViewSwitcherSidebar()
        switcher.set_stack(stack)
        return switcher
    return _PageSwitcherFallback(stack, pages)


def add_narrow_breakpoint(window: Any, split_view: Any, switcher: Any) -> None:
    if not adw_has("Breakpoint") or not hasattr(window, "add_breakpoint"):
        return
    breakpoint = Adw.Breakpoint.new(Adw.BreakpointCondition.parse("max-width: 520sp"))
    breakpoint.add_setter(split_view, "collapsed", True)
    if adw_has("SidebarMode") and hasattr(switcher, "set_mode"):
        breakpoint.add_setter(switcher, "mode", Adw.SidebarMode.PAGE)
    window.add_breakpoint(breakpoint)


class _ToolbarFallback(Gtk.Box if Gtk is not None else object):
    def __init__(self) -> None:
        super().__init__(orientation=Gtk.Orientation.VERTICAL)

    def add_top_bar(self, bar: Any) -> None:
        self.append(bar)

    def set_content(self, child: Any) -> None:
        child.set_vexpand(True)
        child.set_hexpand(True)
        self.append(child)


class _NavigationPageFallback(Gtk.Box if Gtk is not None else object):
    def __init__(self, title: str) -> None:
        super().__init__(orientation=Gtk.Orientation.VERTICAL)
        self._title = title

    def set_child(self, child: Any) -> None:
        current = self.get_first_child()
        while current is not None:
            nxt = current.get_next_sibling()
            self.remove(current)
            current = nxt
        if child is not None:
            child.set_vexpand(True)
            child.set_hexpand(True)
            self.append(child)

    def set_title(self, title: str) -> None:
        self._title = title


class _SplitViewFallback(Gtk.Box if Gtk is not None else object):
    def __init__(self) -> None:
        super().__init__(orientation=Gtk.Orientation.HORIZONTAL)
        self._sidebar = None
        self._content = None
        self._show_content = True

    def set_min_sidebar_width(self, _width: float) -> None:
        return

    def set_max_sidebar_width(self, _width: float) -> None:
        return

    def set_sidebar_width_fraction(self, _fraction: float) -> None:
        return

    def set_sidebar(self, sidebar: Any) -> None:
        if self._sidebar is not None:
            self.remove(self._sidebar)
        self._sidebar = sidebar
        if sidebar is not None:
            sidebar.set_hexpand(False)
            self.prepend(sidebar)

    def set_content(self, content: Any) -> None:
        if self._content is not None:
            self.remove(self._content)
        self._content = content
        if content is not None:
            content.set_hexpand(True)
            content.set_vexpand(True)
            self.append(content)

    def get_collapsed(self) -> bool:
        return False

    def get_show_content(self) -> bool:
        return self._show_content

    def set_show_content(self, show_content: bool) -> None:
        self._show_content = bool(show_content)

    def connect(self, signal: str, callback: Any, *args: Any) -> int:
        if signal == "notify::collapsed":
            return 0
        return super().connect(signal, callback, *args)


class _SwitchRowFallback(Adw.ActionRow if Adw is not None else object):
    def __init__(self, title: str, subtitle: str = "") -> None:
        super().__init__(title=title, subtitle=subtitle)
        self._switch = Gtk.Switch()
        self._switch.set_valign(Gtk.Align.CENTER)
        self.add_suffix(self._switch)
        self.set_activatable_widget(self._switch)

    def set_active(self, active: bool) -> None:
        self._switch.set_active(bool(active))

    def get_active(self) -> bool:
        return bool(self._switch.get_active())

    def set_sensitive(self, sensitive: bool) -> None:
        super().set_sensitive(sensitive)
        self._switch.set_sensitive(sensitive)

    def connect(self, signal: str, callback: Any, *args: Any) -> int:
        if signal == "notify::active":
            return self._switch.connect(
                "notify::active",
                lambda _switch, _pspec: callback(self, _pspec, *args),
            )
        return super().connect(signal, callback, *args)


class _PageSwitcherFallback(Gtk.ScrolledWindow if Gtk is not None else object):
    def __init__(self, stack: Any, pages: tuple[tuple[str, str, str], ...]) -> None:
        super().__init__()
        self.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self.set_hexpand(True)
        self.set_vexpand(True)
        self._stack = stack
        self._list = Gtk.ListBox()
        self._list.add_css_class("navigation-sidebar")
        self._list.set_selection_mode(Gtk.SelectionMode.SINGLE)
        self._rows: dict[str, Any] = {}
        for name, title, icon_name in pages:
            row = Gtk.ListBoxRow()
            row._page_name = name
            line = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
            line.set_margin_top(8)
            line.set_margin_bottom(8)
            line.set_margin_start(10)
            line.set_margin_end(10)
            icon = Gtk.Image.new_from_icon_name(icon_name)
            label = Gtk.Label(label=title, xalign=0)
            label.set_hexpand(True)
            line.append(icon)
            line.append(label)
            row.set_child(line)
            self._list.append(row)
            self._rows[name] = row
        self._list.connect("row-selected", self._on_row_selected)
        stack.connect("notify::visible-child-name", self._on_stack_changed)
        self.set_child(self._list)
        self._on_stack_changed(stack, None)

    def _on_row_selected(self, _list: Any, row: Any) -> None:
        if row is None:
            return
        name = getattr(row, "_page_name", "")
        if name and self._stack.get_visible_child_name() != name:
            self._stack.set_visible_child_name(name)

    def _on_stack_changed(self, stack: Any, _property: Any) -> None:
        name = stack.get_visible_child_name()
        row = self._rows.get(name or "")
        if row is not None and self._list.get_selected_row() is not row:
            self._list.select_row(row)
