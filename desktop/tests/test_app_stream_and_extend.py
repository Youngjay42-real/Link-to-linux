from __future__ import annotations

from linktolinux.services import virtual_display
from linktolinux.transports.pairing_server import DesktopPairingServer

XRANDR_QUERY = """
Screen 0: minimum 8 x 8, current 1920 x 1080, maximum 16384 x 16384
eDP-1 connected primary 1920x1080+0+0 (normal left inverted right x axis y axis) 344mm x 194mm
VIRTUAL1 disconnected (normal left inverted right x axis y axis)
VIRTUAL1 connected 1280x800+1920+0 (normal left inverted right x axis y axis) 0mm x 0mm
"""

HYPR_MONITORS = """
[{"name":"eDP-1","width":1920,"height":1080,"x":0,"y":0,"scale":1.0,"focused":true,"disabled":false},
 {"name":"LINK-1","width":1280,"height":800,"x":1920,"y":0,"scale":1.0,"focused":false,"disabled":false}]
"""

SWAY_OUTPUTS = """
[{"name":"eDP-1","active":true,"focused":true,"rect":{"x":0,"y":0,"width":1920,"height":1080},"scale":1.0},
 {"name":"HEADLESS-1","active":true,"focused":false,"rect":{"x":1920,"y":0,"width":1280,"height":800},"scale":1.0}]
"""


def _server(tmp_path, monkeypatch) -> DesktopPairingServer:
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    server = DesktopPairingServer(lambda _device_id, _name: None)
    server.screen_share_enabled = lambda: True
    server._server = object()
    server._tls_context = object()
    return server


def test_app_launch_carries_the_stream_flag(tmp_path, monkeypatch) -> None:
    server = _server(tmp_path, monkeypatch)
    server.session_connected = True
    server.latest_apps = [{"package": "com.example.app", "label": "App"}]

    assert server.launch_app("com.example.app", stream=True) is True
    assert server.pending_app_launch["stream"] is True
    assert server.pending_app_launch["package"] == "com.example.app"

    assert server.launch_app("com.example.app") is True
    assert server.pending_app_launch["stream"] is False


def test_app_mirror_is_routed_to_its_own_session(tmp_path, monkeypatch) -> None:
    server = _server(tmp_path, monkeypatch)
    frames: list[tuple[str, bytes]] = []
    states: list[tuple[str, str, bool]] = []
    server.add_app_stream_listener(lambda package, frame: frames.append((package, frame)))
    server.add_app_stream_state_listener(
        lambda package, message, active: states.append((package, message, active))
    )

    accepted = server._begin_mirror({
        "direction": "phone_to_desktop",
        "width": 720,
        "height": 1280,
        "app_package": "com.example.app",
    })
    assert accepted["kind"] == "mirror.accept"
    assert accepted["mode"] == "app"
    assert server._app_mirror is not None
    assert server._mirror is None

    server._publish_app_stream_frame(b"jpeg-bytes")
    assert frames == [("com.example.app", b"jpeg-bytes")]
    assert server.app_mirror_active("com.example.app") is True
    assert server.app_mirror_active("com.other") is False

    # Input only goes to the stream that matches the package.
    event = {"kind": "input.key", "key": "back"}
    assert server.send_app_mirror_input("com.other", event) is False
    assert server.send_app_mirror_input("com.example.app", event) is False  # no socket yet

    assert server.stop_app_mirror() is True
    assert server._app_mirror is None
    assert states[-1][2] is False


def test_bad_app_package_is_rejected(tmp_path, monkeypatch) -> None:
    server = _server(tmp_path, monkeypatch)
    rejected = server._begin_mirror({
        "width": 720,
        "height": 1280,
        "app_package": "../not-a-package",
    })
    assert rejected["kind"] == "mirror.reject"
    assert server._app_mirror is None


def test_extend_server_removes_the_monitor_when_the_viewer_closes(tmp_path, monkeypatch) -> None:
    server = _server(tmp_path, monkeypatch)
    manager = virtual_display.VirtualDisplayManager()
    manager._geometry = (1920, 0, 1280, 800)
    manager.output = "LINK-1"
    manager._backend = "hyprland"
    manager._created = True
    stopped: list[bool] = []
    monkeypatch.setattr(manager, "stop", lambda: stopped.append(True))
    monkeypatch.setattr(virtual_display, "get_virtual_display_manager", lambda: manager)

    accepted = server._begin_mirror({"direction": "desktop_to_phone", "width": 1280, "height": 800})
    assert accepted["mode"] == "extend"
    session = server._desktop_mirror
    assert session is not None and session.region == (1920, 0, 1280, 800)

    # The sender calls this when the phone viewer goes away.
    assert session._on_stop is not None
    session._on_stop()
    assert stopped == [True]


def test_xrandr_parsing_finds_virtual_output() -> None:
    assert virtual_display._primary_output(XRANDR_QUERY) == "eDP-1"
    assert virtual_display._geometry_of(XRANDR_QUERY, "VIRTUAL1") == (1920, 0, 1280, 800)
    assert virtual_display._geometry_of(XRANDR_QUERY, "eDP-1") == (0, 0, 1920, 1080)


def test_hyprland_monitor_parsing_and_placement() -> None:
    assert virtual_display._hyprland_geometry(HYPR_MONITORS, "LINK-1") == (1920, 0, 1280, 800)
    monitors = virtual_display._json_list(HYPR_MONITORS) or []
    primary = virtual_display._pick_primary(monitors)
    assert primary == (0, 0, 1920, 1080)
    assert virtual_display._position(primary, "right") == (1920, 0)
    assert virtual_display._position(primary, "left") == (-1280, 0)
    assert virtual_display._position(primary, "bottom") == (0, 1080)


def test_sway_output_parsing() -> None:
    assert virtual_display._sway_geometry(SWAY_OUTPUTS, "HEADLESS-1") == (1920, 0, 1280, 800)
    outputs = virtual_display._json_list(SWAY_OUTPUTS) or []
    assert virtual_display._pick_primary(outputs) == (0, 0, 1920, 1080)
    assert virtual_display._monitor_geometry({"name": "HDMI-A-1", "active": False, "rect": {"x": 0, "y": 0, "width": 0, "height": 0}}) is None


def test_desktop_detection(monkeypatch) -> None:
    for key in ("NIRI_SOCKET", "HYPRLAND_INSTANCE_SIGNATURE", "SWAYSOCK", "WAYLAND_DISPLAY", "LINKTOLINUX_DESKTOP"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("XDG_SESSION_TYPE", "x11")
    monkeypatch.setenv("XDG_CURRENT_DESKTOP", "ubuntu:GNOME")
    assert virtual_display.detect_desktop() == "x11"
    monkeypatch.setenv("XDG_SESSION_TYPE", "wayland")
    assert virtual_display.detect_desktop() == "gnome"
    monkeypatch.setenv("XDG_CURRENT_DESKTOP", "KDE")
    assert virtual_display.detect_desktop() == "kde"
    monkeypatch.setenv("XDG_SESSION_TYPE", "x11")
    monkeypatch.setenv("XDG_CURRENT_DESKTOP", "XFCE")
    assert virtual_display.detect_desktop() == "x11"
    monkeypatch.setenv("HYPRLAND_INSTANCE_SIGNATURE", "abc")
    assert virtual_display.detect_desktop() == "hyprland"
    monkeypatch.delenv("HYPRLAND_INSTANCE_SIGNATURE")
    monkeypatch.setenv("SWAYSOCK", "/run/sway.sock")
    assert virtual_display.detect_desktop() == "sway"
    monkeypatch.setenv("LINKTOLINUX_DESKTOP", "x11")
    assert virtual_display.detect_desktop() == "x11"


def test_virtual_display_region_lifecycle(monkeypatch) -> None:
    monkeypatch.setattr(virtual_display, "_run", lambda args: None)
    manager = virtual_display.VirtualDisplayManager()
    assert manager.region() is None
    assert manager.active is False
    assert isinstance(manager.describe(), str) and manager.describe()
    manager._geometry = (1920, 0, 1280, 800)
    manager.output = "LINK-1"
    manager._backend = "hyprland"
    manager._created = True
    assert manager.region() == (1920, 0, 1280, 800)
    assert manager.active is True
    manager.stop()
    assert manager.region() is None
    assert manager.output == ""
