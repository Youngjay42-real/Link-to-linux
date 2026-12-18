from __future__ import annotations

import base64

import pytest

from linktolinux.services.notifications import NotificationSyncService
from linktolinux.storage.state import DesktopSettings
from linktolinux.transports.pairing_server import DesktopPairingServer


def _status() -> dict:
    return {
        "kind": "device.status",
        "model": "Android phone",
        "battery_percent": 75,
        "charging": False,
        "storage_total_bytes": 128_000,
        "storage_free_bytes": 64_000,
    }


def test_photo_search_request_is_bounded_and_sent_with_status(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    server = DesktopPairingServer(lambda *_args: None)
    server.session_connected = True

    server.request_phone_photos("holiday", "screenshots")
    response = server._process_session_message("device-1", "Phone", _status(), {})

    assert response["photos_requested"] is True
    assert response["photos_query"] == "holiday"
    assert response["photos_collection"] == "screenshots"

    with pytest.raises(ValueError, match="80 characters"):
        server.request_phone_photos("x" * 81)
    with pytest.raises(ValueError, match="Unsupported"):
        server.request_phone_photos(collection="everything")


def test_photo_search_response_is_validated_and_published(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    server = DesktopPairingServer(lambda *_args: None)
    received: list[list[dict]] = []
    server.add_phone_photos_listener(received.append)
    server.request_phone_photos("cat", "camera")

    response = server._process_session_message(
        "device-1",
        "Phone",
        {
            "kind": "photos.page",
            "query": "cat",
            "collection": "camera",
            "photos": [{
                "id": "42",
                "name": "cat.jpg",
                "date_added": 123,
                "thumbnail": base64.b64encode(b"small preview").decode("ascii"),
            }],
        },
        {},
    )

    assert response == {"kind": "photos.page.accept", "count": 1}
    assert received[0][0]["name"] == "cat.jpg"
    assert "matching" in server.phone_photos_message


def test_notification_mute_filter_and_settings_persist(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    service = NotificationSyncService()
    service.enable({"Noisy app"})

    assert service.filter.should_sync("Messages") is True
    assert service.filter.should_sync("Noisy app") is False
    service.filter.set_muted("Noisy app", False)
    assert service.filter.should_sync("Noisy app") is True

    settings = DesktopSettings(notifications_enabled=True, muted_notification_apps={"Noisy app"})
    settings.save()
    restored = DesktopSettings.load()
    assert restored.notifications_enabled is True
    assert restored.muted_notification_apps == {"Noisy app"}


def test_photo_layout_persists_and_rejects_unknown_values(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    settings = DesktopSettings(photo_layout="list")
    settings.save()
    assert DesktopSettings.load().photo_layout == "list"

    path = DesktopSettings.path()
    path.write_text(path.read_text(encoding="utf-8").replace('"list"', '"mosaic"'), encoding="utf-8")
    assert DesktopSettings.load().photo_layout == "grid"
