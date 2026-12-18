from __future__ import annotations

import pytest

from linktolinux.transports.pairing_server import DesktopPairingServer


def _server(tmp_path, monkeypatch) -> DesktopPairingServer:
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    server = DesktopPairingServer(lambda _device_id, _name: None)
    server._server = object()
    server._tls_context = object()
    return server


def test_request_lists_media_and_stores_entries(tmp_path, monkeypatch) -> None:
    server = _server(tmp_path, monkeypatch)
    seen: list[list[dict]] = []
    server.add_phone_files_listener(seen.append)

    with pytest.raises(ValueError):
        server.request_phone_files("applications")
    server.request_phone_files("documents")
    assert server._phonefs_request is not None and server._phonefs_request["media"] == "documents"
    report = server._process_session_message(
        "device-1",
        "Phone",
        {
            "kind": "phonefs.page",
            "media": "documents",
            "entries": [
                {"id": "7", "name": "report.pdf", "size": 1200, "mime": "application/pdf", "folder": "Download/"},
            ],
        },
        {},
    )
    assert report == {"kind": "phonefs.accept", "received": 1}
    assert server.latest_phone_files[0]["media"] == "documents"

    server.request_phone_files("video")
    request = server._phonefs_request
    assert request is not None and request["media"] == "video"

    reply = server._process_session_message(
        "device-1",
        "Phone",
        {
            "kind": "phonefs.page",
            "media": "video",
            "entries": [
                {"id": "42", "name": "clip.mp4", "size": 2048, "mime": "video/mp4", "folder": "DCIM/Camera/"},
            ],
        },
        {},
    )
    assert reply == {"kind": "phonefs.accept", "received": 1}
    assert server._phonefs_request is None
    assert server.latest_phone_files[0]["name"] == "clip.mp4"
    assert seen[-1][0]["media"] == "video"

    server.request_phone_file("42")
    assert server._phonefs_download_id == "42"
    assert server._phonefs_download_media == "video"


def test_phone_file_entries_are_validated(tmp_path, monkeypatch) -> None:
    server = _server(tmp_path, monkeypatch)
    for entry in (
        {"id": "abc", "name": "x", "size": 1},
        {"id": "1", "name": "", "size": 1},
        {"id": "1", "name": "x", "size": -1},
        {"id": "1", "name": "x" * 121, "size": 1},
    ):
        with pytest.raises(ValueError):
            server._process_session_message(
                "device-1", "Phone", {"kind": "phonefs.page", "media": "image", "entries": [entry]}, {}
            )
    with pytest.raises(ValueError):
        server._process_session_message(
            "device-1", "Phone", {"kind": "phonefs.page", "media": "image", "entries": [{}] * 201}, {}
        )
    with pytest.raises(ValueError):
        server.request_phone_file("../etc")
    with pytest.raises(ValueError):
        server.request_phone_file("7")  # not in the last listing


def test_phone_files_unavailable_message(tmp_path, monkeypatch) -> None:
    server = _server(tmp_path, monkeypatch)
    server.request_phone_files("image")
    reply = server._process_session_message(
        "device-1", "Phone", {"kind": "phonefs.unavailable", "message": "Allow media access."}, {}
    )
    assert reply["kind"] == "phonefs.unavailable.accept"
    assert server.phone_files_message == "Allow media access."
    assert server._phonefs_request is None
