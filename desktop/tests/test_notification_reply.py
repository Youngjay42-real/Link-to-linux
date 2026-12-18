from __future__ import annotations

import pytest

from linktolinux.transports import pairing_server
from linktolinux.transports.pairing_server import DesktopPairingServer


def _server(tmp_path, monkeypatch) -> DesktopPairingServer:
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    server = DesktopPairingServer(lambda _device_id, _name: None)
    server._server = object()
    server._tls_context = object()
    return server


def test_reply_command_keeps_key_and_text(tmp_path, monkeypatch) -> None:
    server = _server(tmp_path, monkeypatch)
    server.session_connected = True
    key = "com.google.android.apps.messaging:42:0|com.google.android.apps.messaging|42|null|10123"

    assert server.reply_to_notification(key, "  on my way  ") is True
    command = server.pending_notification_command
    assert command is not None
    assert command["action"] == "reply"
    assert command["key"] == key
    assert command["text"] == "on my way"
    assert len(command["id"]) == 32


def test_dismiss_command_and_validation(tmp_path, monkeypatch) -> None:
    server = _server(tmp_path, monkeypatch)
    server.session_connected = True

    assert server.dismiss_notification("pkg:1:tag") is True
    assert server.pending_notification_command["action"] == "dismiss"

    assert server.reply_to_notification("pkg:1:tag", "   ") is False
    assert server.reply_to_notification("pkg:1:tag", "x" * 513) is False
    assert server.reply_to_notification("line\nbreak", "hi") is False
    assert server.dismiss_notification("") is False
    assert server.dismiss_notification("bad\tid") is False

    server.session_connected = False
    assert server.reply_to_notification("pkg:1:tag", "hi") is False


def test_notification_identifier_regex() -> None:
    assert pairing_server._valid_notification_id("pkg:1:tag")
    assert pairing_server._valid_notification_id("a/b-c_d.e")
    assert pairing_server._valid_notification_id("pkg:1:some tag")
    assert not pairing_server._valid_notification_id("")
    assert not pairing_server._valid_notification_id("line\nbreak")
    assert not pairing_server._valid_notification_id("x" * 201)
    assert not pairing_server._valid_notification_id(None)


def test_notification_sync_forwards_the_id(tmp_path, monkeypatch) -> None:
    server = _server(tmp_path, monkeypatch)
    seen: list[dict] = []
    server.add_notification_listener(seen.append)

    reply = server._process_session_message(
        "device-1",
        "Phone",
        {
            "kind": "notification.sync",
            "app_name": "Messages",
            "title": "Sam",
            "body": "Are you free?",
            "id": "pkg:7:tag",
        },
        {},
    )
    assert reply == {"kind": "notification.accept"}
    assert seen[0]["id"] == "pkg:7:tag"
    assert seen[0]["body"] == "Are you free?"

    with pytest.raises(ValueError):
        server._process_session_message(
            "device-1",
            "Phone",
            {"kind": "notification.sync", "app_name": "A", "title": "B", "id": "bad\tid"},
            {},
        )
