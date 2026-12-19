from __future__ import annotations

import os

import pytest

gi = pytest.importorskip("gi")
gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gtk

from linktolinux.ui import adw_compat


def _require_display() -> None:
    if not os.environ.get("WAYLAND_DISPLAY") and not os.environ.get("DISPLAY"):
        pytest.skip("GTK display is required")
    Adw.init()


class _MissingAdw:
    def __init__(self, hidden: set[str]) -> None:
        self._hidden = hidden

    def __getattr__(self, name: str):
        if name in self._hidden:
            raise AttributeError(name)
        return getattr(Adw, name)


def test_debian_13_sidebar_falls_back_without_view_switcher(monkeypatch) -> None:
    monkeypatch.setattr(adw_compat, "Adw", _MissingAdw({"ViewSwitcherSidebar", "SidebarMode"}))
    _require_display()
    stack = Adw.ViewStack()
    stack.add_titled_with_icon(Gtk.Label(label="Home"), "home", "Home", "go-home-symbolic")
    switcher = adw_compat.make_page_switcher(stack, (("home", "Home", "go-home-symbolic"),))
    assert not isinstance(switcher, Adw.ViewSwitcherSidebar)
    stack.set_visible_child_name("home")


def test_debian_12_widgets_fall_back(monkeypatch) -> None:
    hidden = {
        "ViewSwitcherSidebar",
        "SidebarMode",
        "ToolbarView",
        "NavigationSplitView",
        "NavigationPage",
        "Breakpoint",
        "BreakpointCondition",
        "SwitchRow",
    }
    monkeypatch.setattr(adw_compat, "Adw", _MissingAdw(hidden))
    _require_display()

    toolbar = adw_compat.make_toolbar_view()
    header = Gtk.HeaderBar()
    toolbar.add_top_bar(header)
    toolbar.set_content(Gtk.Label(label="content"))

    page = adw_compat.make_navigation_page("Home", "content")
    page.set_child(Gtk.Label(label="page"))
    page.set_title("Files")

    split = adw_compat.make_split_view()
    split.set_min_sidebar_width(220)
    split.set_sidebar(page)
    split.set_content(Gtk.Label(label="main"))
    assert split.get_collapsed() is False
    split.connect("notify::collapsed", lambda *_args: None)

    row = adw_compat.make_switch_row("Enable sharing", "Off until you turn it on")
    row.set_active(True)
    assert row.get_active() is True
    seen: list[bool] = []
    row.connect("notify::active", lambda widget, _pspec: seen.append(widget.get_active()))
    row.set_active(False)
    assert seen == [False]


def test_wayland_capture_does_not_report_mss(monkeypatch) -> None:
    from linktolinux.services import link_display

    monkeypatch.setattr(link_display, "_module_available", lambda _name: True)
    monkeypatch.setattr(
        "linktolinux.services.virtual_display.detect_desktop",
        lambda: "kde",
    )
    monkeypatch.setattr(
        "linktolinux.services.portal_display.portal_monitor_available",
        lambda: False,
    )
    monkeypatch.setattr(
        "linktolinux.services.portal_display.portal_virtual_available",
        lambda: False,
    )
    monkeypatch.setattr(
        "linktolinux.services.gnome_display.pipewire_jpeg_available",
        lambda: False,
    )
    caps = link_display.detect_capabilities()
    assert caps.desktop == "kde"
    assert caps.capture == "desktop portal cannot share the screen"
