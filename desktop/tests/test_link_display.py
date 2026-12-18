from __future__ import annotations

from linktolinux.services.link_display import (
    DisplayPreferences,
    DisplayStats,
    LinkDisplayController,
    PROFILES,
    profile_for,
)
from linktolinux.storage.state import DesktopSettings
from linktolinux.transports import pairing_server
from linktolinux.transports.pairing_server import DesktopPairingServer


def test_profiles_and_validation_match_the_display_table() -> None:
    assert PROFILES["Battery Saver"].fps == 24
    assert PROFILES["Balanced"].width == 1280
    assert PROFILES["High Quality"].bitrate_mbps == 12
    assert PROFILES["Ultra"].height == 1440
    prefs = DisplayPreferences(mode="not-a-mode", width=10, height=99999, fps=500, scale=133, side="up")
    value = prefs.validated()
    assert value.mode == "extend"
    assert value.width >= 480 and value.height <= 1600
    assert value.fps == 60
    assert value.scale in {100.0, 125.0, 150.0, 175.0, 200.0}
    assert value.side == "right"

    portrait = DisplayPreferences(width=1920, height=1080, orientation="portrait").validated()
    assert portrait.width == 1080 and portrait.height == 1920
    assert DisplayPreferences().with_profile("High Quality").width == 1920
    assert profile_for("unknown").name == "Balanced"


def test_wire_configuration_has_stable_keys_and_bounds() -> None:
    wire = DisplayPreferences(profile="Balanced", bitrate_mbps=99).as_configuration()
    assert wire["codec"] == "h264"
    assert wire["bitrate_mbps"] == 25
    assert wire["mode"] == "extend"
    for key in ("profile", "width", "height", "fps", "audio", "touch", "hardware", "scale", "orientation", "latency", "transport"):
        assert key in wire


def test_usb_transport_uses_fast_mode_and_keeps_resolution() -> None:
    wire = DisplayPreferences(profile="Balanced", transport="usb").as_configuration()
    assert wire["transport"] == "usb"
    assert wire["fps"] == 60
    assert wire["bitrate_mbps"] == 12
    assert wire["latency"] == "low"
    assert wire["width"] == 1280 and wire["height"] == 720

    saver = DisplayPreferences(profile="Battery Saver", transport="usb").as_configuration()
    assert saver["fps"] == 30 and saver["bitrate_mbps"] == 4
    high = DisplayPreferences(profile="High Quality", transport="usb").as_configuration()
    assert high["fps"] == 60 and high["bitrate_mbps"] == 20


def test_usb_address_is_offered_only_when_usb_is_allowed(monkeypatch) -> None:
    server = DesktopPairingServer(lambda *_args: None, screen_share_enabled=lambda: True)
    server._server = object()
    server._tls_context = object()
    server.session_connected = True
    server.connected_device_id = "phone-1"
    server.connected_device_name = "Phone"
    monkeypatch.setattr(pairing_server, "local_addresses", lambda: [
        pairing_server.LocalAddress("192.168.1.20", "wlp2s0", "wifi"),
        pairing_server.LocalAddress("192.168.42.2", "usb0", "usb"),
    ])

    server.display_config = DisplayPreferences(mode="mirror_android", transport="usb").as_configuration()
    reply = server._process_session_message("phone-1", "Phone", {"kind": "device.status"}, {})
    assert reply["usb_host"] == "192.168.42.2"
    assert reply["display_config"]["fps"] == 60

    server.display_config = DisplayPreferences(mode="mirror_android", transport="wifi").as_configuration()
    reply = server._process_session_message("phone-1", "Phone", {"kind": "device.status"}, {})
    assert "usb_host" not in reply

    server.display_config = DisplayPreferences(mode="mirror_android", transport="auto").as_configuration()
    reply = server._process_session_message("phone-1", "Phone", {"kind": "device.status"}, {})
    assert reply["usb_host"] == "192.168.42.2"


def test_stats_only_report_measured_frames_and_decay_when_stale() -> None:
    now = [0.0]
    stats = DisplayStats(clock=lambda: now[0])
    assert stats.snapshot()["fps"] == 0.0
    stats.mark_frame(1000, 1280, 720)
    for _ in range(29):
        now[0] += 1.0 / 30.0
        stats.mark_frame(1000, 1280, 720)
    snap = stats.snapshot()
    assert snap["frames"] == 30
    assert snap["width"] == 1280 and snap["height"] == 720
    assert 20.0 <= snap["fps"] <= 40.0
    assert snap["bitrate_mbps"] > 0
    stats.mark_dropped()
    assert stats.snapshot()["dropped"] == 1
    now[0] += 5.0
    assert stats.snapshot()["fps"] == 0.0
    assert stats.snapshot()["bitrate_mbps"] == 0.0


def test_controller_moves_through_states_and_tracks_stream_events() -> None:
    controller = LinkDisplayController(DisplayPreferences(mode="extend"))
    assert controller.snapshot()["session"]["state"] == "idle"
    controller.begin("mirror_android")
    assert controller.snapshot()["session"]["state"] == "connecting"
    controller.mark_frame(5000, 1280, 720)
    assert controller.snapshot()["session"]["state"] == "connected"
    controller.mark_event({"kind": "stream.stats", "fps": 24.5, "mbps": 3.75, "width": 1280, "height": 720})
    stats = controller.snapshot()["stats"]
    assert stats["fps"] == 24.5
    assert stats["bitrate_mbps"] == 3.75
    controller.mark_round_trip(18.4)
    snap = controller.snapshot()
    assert snap["stats"]["round_trip_ms"] == 18.4
    assert snap["stats"]["estimated_latency_ms"] is not None
    controller.set_paused(True)
    assert controller.snapshot()["session"]["paused"] is True
    controller.fail("Phone is not connected.")
    assert controller.snapshot()["session"]["state"] == "error"
    controller.end("bye")
    assert controller.snapshot()["session"]["state"] == "idle"


def test_arrangement_remember_and_revert() -> None:
    controller = LinkDisplayController(DisplayPreferences(side="right", orientation="landscape"))
    controller.set_preferences(DisplayPreferences(side="left", orientation="portrait", width=1080, height=1920))
    controller.remember_layout()
    controller.set_preferences(DisplayPreferences(side="bottom", orientation="landscape", width=1920, height=1080))
    restored = controller.revert_layout()
    assert restored is not None
    assert restored.side == "left"
    assert restored.orientation == "portrait"
    assert restored.width == 1080


def test_settings_round_trip(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    settings = DesktopSettings()
    settings.display_mode = "mirror_linux"
    settings.display_codec = "auto"
    settings.display_bitrate_mbps = 9
    settings.display_audio = False
    settings.display_input_mode = "trackpad"
    settings.display_transport = "usb"
    settings.save()
    loaded = DesktopSettings.load()
    assert loaded.display_mode == "mirror_linux"
    assert loaded.display_codec == "auto"
    assert loaded.display_bitrate_mbps == 9
    assert loaded.display_audio is False
    assert loaded.display_input_mode == "trackpad"
    assert loaded.display_transport == "usb"


def test_status_reply_carries_display_config_and_desktop_request_uses_it(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    server = DesktopPairingServer(lambda *_args: None, screen_share_enabled=lambda: True)
    server._server = object()
    server._tls_context = object()
    server.session_connected = True
    server.connected_device_id = "phone-1"
    server.connected_device_name = "Phone"
    server.display_config = DisplayPreferences(mode="extend", profile="High Quality").as_configuration()
    reply = server._process_session_message("phone-1", "Phone", {"kind": "device.status"}, {})
    assert reply["kind"] == "status.accept"
    assert reply["display_config"]["mode"] == "extend"
    assert reply["display_config"]["profile"] == "High Quality"

    assert server.request_desktop_share(server.display_config) is True
    request = server.pending_desktop_share_request
    assert request is not None
    assert request["config"]["width"] == 1280

    stats: list[dict] = []
    server.add_desktop_mirror_stats_listener(stats.append)
    accepted = server._begin_mirror({"direction": "desktop_to_phone", "width": 1280, "height": 720})
    assert accepted["kind"] == "mirror.accept"
    session = server._desktop_mirror
    assert session is not None
    assert session.profile == "High Quality"
    assert session.target_fps == 30
    session.stop()
    server.stop_mirror()
