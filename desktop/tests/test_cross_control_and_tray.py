from __future__ import annotations

from linktolinux.services import cross_control


def test_edges_are_detected_at_the_margin() -> None:
    width, height = 1920, 1080
    assert cross_control.edge_at(1919, 500, width, height) == "right"
    assert cross_control.edge_at(1, 500, width, height) == "left"
    assert cross_control.edge_at(500, 1079, width, height) == "bottom"
    assert cross_control.edge_at(500, 1, width, height) == "top"
    assert cross_control.edge_at(960, 540, width, height) == ""
    assert cross_control.edge_at(10, 10, 0, 0) == ""


def test_move_point_stays_on_the_phone_screen() -> None:
    assert cross_control.move_point(0.5, 0.5, 0, 0) == (0.5, 0.5)
    nx, ny = cross_control.move_point(0.5, 0.5, 100, 100)
    assert 0.5 < nx < 1.0 and 0.5 < ny < 1.0
    assert cross_control.move_point(0.99, 0.99, 500, 500) == (1.0, 1.0)
    assert cross_control.move_point(0.01, 0.01, -500, -500) == (0.0, 0.0)


def test_pressed_buttons_parsing() -> None:
    text = """
    Virtual core pointer
        ButtonClass
            button[1]=up
            button[2]=down
            button[3]=up
    """
    assert cross_control.pressed_buttons(text) == {2}
    assert cross_control.pressed_buttons("nothing here") == set()


def test_watcher_forwards_only_while_grabbed() -> None:
    sent: list[dict] = []
    watcher = cross_control.CrossControlWatcher(send_input=lambda event: sent.append(event) or True)
    assert watcher.click(1) is False
    assert watcher.scroll(0, 1) is False
    watcher._grabbed = True
    assert watcher.click(1) is True
    assert sent[-1]["kind"] == "input.tap"
    assert watcher.scroll(0, -2) is True
    assert sent[-1]["kind"] == "input.scroll"
    assert sent[-1]["dy"] == -2
    assert sent[-1]["dx"] == 0
    assert watcher.click(3) is True
    assert watcher.grabbed is False


def test_tray_icon_is_inert_without_a_host() -> None:
    from linktolinux.services.tray import TrayIcon

    tray = TrayIcon()
    tray.update(False)
    assert tray._registered is False
    assert tray._status == "Passive"
    tray.update(True, "Link to Linux", "Pixel · 80%")
    assert tray._status == "Active"


def test_tray_menu_layout() -> None:
    from linktolinux.services.tray import TrayIcon

    tray = TrayIcon()
    tray.update(True, "Link to Linux", "Pixel · 80%")
    items = tray._items()
    assert "Show Link to Linux" in items[1]["label"].print_(False)
    assert "Pixel" in items[2]["label"].print_(False)
    children = tray._layout_variant(0)
    assert children is not None
