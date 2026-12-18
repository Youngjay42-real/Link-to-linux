from __future__ import annotations

import base64
import os

from linktolinux.transports.pairing_server import DesktopPairingServer


def _app_page(offset: int, total: int, packages: list[tuple[str, str]]) -> dict:
    entries = []
    for package, label in packages:
        icon = base64.b64encode(b"\xff\xd8\xff" + b"jpegdata").decode("ascii")
        entries.append({"package": package, "label": label, "icon": icon, "system": False})
    return {"kind": "apps.page", "page_token": "token-1", "offset": offset, "total": total, "apps": entries}


def test_app_catalog_pages_are_validated_and_merged(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    server = DesktopPairingServer(lambda _device_id, _name: None)
    received: list[list[dict]] = []
    server.add_apps_listener(received.append)

    # No request outstanding: pages must be rejected.
    try:
        server._process_session_message("device", "Phone", _app_page(0, 2, [("com.a", "App A")]), {})
        raise AssertionError("Expected an expired request rejection")
    except ValueError:
        pass

    server.session_connected = True
    server.request_apps()
    token = server._apps_request["id"]
    page = _app_page(0, 2, [("com.a", "App A")])
    page["page_token"] = token
    accepted = server._process_session_message("device", "Phone", page, {})
    assert accepted["kind"] == "apps.page.accept"
    assert [app["package"] for app in server.latest_apps] == ["com.a"]
    assert server.latest_apps[0]["icon"].startswith("eyJ") or server.latest_apps[0]["icon"]
    assert received and received[0][0]["label"] == "App A"

    # Second page continues the same paginated request.
    request = server._apps_request
    assert request is not None and request["offset"] == 1
    page2 = _app_page(request["offset"], 2, [("com.b", "App B")])
    page2["page_token"] = request["id"]
    server._process_session_message("device", "Phone", page2, {})
    assert [app["package"] for app in server.latest_apps] == ["com.a", "com.b"]
    assert server._apps_request is None
    assert "Loaded 2 apps" in server.apps_message


def test_app_catalog_drops_bad_icons_and_rejects_bad_packages(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    server = DesktopPairingServer(lambda _device_id, _name: None)
    server.session_connected = True
    server.request_apps()
    token = server._apps_request["id"]

    # A malformed icon is dropped so the app list itself still arrives.
    bad_icon = _app_page(0, 1, [("com.bad", "Bad Icon")])
    bad_icon["apps"][0]["icon"] = base64.b64encode(b"<html>").decode("ascii")
    bad_icon["page_token"] = token
    accepted = server._process_session_message("device", "Phone", bad_icon, {})
    assert accepted["kind"] == "apps.page.accept"
    assert server.latest_apps[0]["package"] == "com.bad"
    assert server.latest_apps[0]["icon"] == ""

    server.request_apps()
    token = server._apps_request["id"]
    bad_package = _app_page(0, 1, [("com.ok", "Ok")])
    bad_package["apps"][0]["package"] = "bad package!"
    bad_package["page_token"] = token
    try:
        server._process_session_message("device", "Phone", bad_package, {})
        raise AssertionError("Expected a package rejection")
    except ValueError:
        pass
    assert [app["package"] for app in server.latest_apps] == ["com.bad"]


def test_app_launch_is_queued_and_acked(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    server = DesktopPairingServer(lambda _device_id, _name: None)
    server.latest_apps = [{"package": "com.launch", "label": "Launch", "icon": "", "system": False}]

    try:
        server.launch_app("bad package!")
        raise AssertionError("Expected a package validation error")
    except ValueError:
        pass
    assert server.launch_app("com.launch") is False

    server.session_connected = True
    try:
        server.launch_app("com.unknown")
        raise AssertionError("Expected a stale-list rejection")
    except ValueError:
        pass
    assert server.launch_app("com.launch") is True
    assert server.pending_app_launch is not None

    response = server._process_session_message(
        "device", "Phone", {"kind": "device.status", "model": "Android", "battery_percent": 50,
                            "storage_total_bytes": 10, "storage_free_bytes": 5}, {},
    )
    assert response["app_launch"] == dict(server.pending_app_launch)
    acked = server._process_session_message(
        "device", "Phone", {"kind": "device.status", "app_launch_ack": server.pending_app_launch["id"]}, {},
    )
    assert acked["app_launch"] is None
    assert server.pending_app_launch is None


def test_screen_share_request_is_queued_and_acked(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    server = DesktopPairingServer(lambda _device_id, _name: None)
    assert server.request_screen_share() is False

    server.session_connected = True
    assert server.request_screen_share() is True
    assert server.pending_screen_request is not None

    response = server._process_session_message(
        "device", "Phone", {"kind": "device.status", "model": "Android", "battery_percent": 50,
                            "storage_total_bytes": 10, "storage_free_bytes": 5}, {},
    )
    assert response["screen_request"] == dict(server.pending_screen_request)
    acked = server._process_session_message(
        "device", "Phone", {"kind": "device.status",
                            "screen_request_ack": server.pending_screen_request["id"]}, {},
    )
    assert acked["screen_request"] is None
    assert server.pending_screen_request is None


def test_mirror_audio_frames_reach_listeners(tmp_path, monkeypatch) -> None:
    from linktolinux.core.mirror_protocol import encode_audio_frame
    from linktolinux.services.mirror_video import MirrorVideoSession

    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    server = DesktopPairingServer(
        lambda _device_id, _name: None,
        screen_share_enabled=lambda: True,
    )
    server._server = object()
    server._tls_context = object()
    audio: list[bytes] = []
    server.add_mirror_audio_listener(audio.append)
    server.video: list[bytes] = []
    server.add_mirror_listener(server.video.append)

    accepted = server._process_session_message(
        "device", "Phone",
        {"kind": "mirror.start", "direction": "phone_to_desktop", "width": 800, "height": 600}, {},
    )
    assert accepted["kind"] == "mirror.accept"
    session = server.take_mirror(accepted["token"])
    assert session is not None

    pcm = b"\x00\x01" * 16
    blob = encode_audio_frame(pcm)
    read_fd, write_fd = os.pipe()
    os.write(write_fd, blob)
    os.close(write_fd)
    with os.fdopen(read_fd, "rb") as stream:
        session.read_until_stopped(stream, stream)
    assert audio == [pcm]
    assert server.video == []


def test_full_catalog_merges_across_pages(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    server = DesktopPairingServer(lambda _device_id, _name: None)
    server.session_connected = True
    server.request_apps()

    total = 100
    icon = base64.b64encode(b"\xff\xd8\xff" + b"x" * 3000).decode("ascii")
    offset = 0
    while server._apps_request is not None:
        request = server._apps_request
        slice_packages = [
            (f"com.example.app{index}", f"App {index:03d}")
            for index in range(offset, min(offset + request["limit"], total))
        ]
        page = {
            "kind": "apps.page",
            "page_token": request["id"],
            "offset": request["offset"],
            "total": total,
            "apps": [
                {"package": package, "label": label, "icon": icon, "system": False}
                for package, label in slice_packages
            ],
        }
        reply = server._process_session_message("device", "Phone", page, {})
        assert reply["kind"] == "apps.page.accept"
        offset += len(slice_packages)
    assert offset == total
    assert len(server.latest_apps) == total
    labels = [app["label"] for app in server.latest_apps]
    assert labels == sorted(labels, key=str.lower)


def test_apps_pending_tracks_request_lifecycle(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    server = DesktopPairingServer(lambda _device_id, _name: None)
    assert server.apps_pending is False
    server.session_connected = True
    server.request_apps()
    assert server.apps_pending is True
    request = server._apps_request
    page = _app_page(0, 1, [("com.only", "Only")])
    page["page_token"] = request["id"]
    server._process_session_message("device", "Phone", page, {})
    assert server.apps_pending is False


def test_status_reports_apps_capability(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    server = DesktopPairingServer(lambda _device_id, _name: None)
    server.session_connected = True
    server._process_session_message(
        "device", "Phone", {"kind": "device.status", "model": "Android",
                            "battery_percent": 60, "charging": False,
                            "storage_total_bytes": 10, "storage_free_bytes": 5,
                            "apps_supported": True}, {},
    )
    assert server.latest_status["apps_supported"] is True


def test_status_reply_carries_apps_request(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    server = DesktopPairingServer(lambda _device_id, _name: None)
    server.session_connected = True
    response = server._process_session_message(
        "device", "Phone", {"kind": "device.status", "model": "Android",
                            "battery_percent": 80, "storage_total_bytes": 10, "storage_free_bytes": 5}, {},
    )
    assert "apps_request" not in response
    server.request_apps()
    response = server._process_session_message(
        "device", "Phone", {"kind": "device.status", "model": "Android",
                            "battery_percent": 80, "storage_total_bytes": 10, "storage_free_bytes": 5}, {},
    )
    assert response["apps_request"]["limit"] == 36
    assert response["apps_request"]["offset"] == 0
