import hashlib

from linktolinux.transports.pairing_server import DesktopPairingServer


def test_transfer_progress_tracks_outgoing_bytes_and_clears(tmp_path) -> None:
    server = DesktopPairingServer(lambda _device_id, _name: None, download_directory=lambda: str(tmp_path))
    payload = b"a" * 3000
    source = tmp_path / "notes.txt"
    source.write_bytes(payload)
    transfer_id = server.queue_desktop_file(str(source))
    updates: list[dict | None] = []
    server.add_transfer_progress_listener(updates.append)

    transfer: dict = {}
    ready = server._process_session_message(
        "android-phone",
        "Phone",
        {"kind": "file.get.begin", "transfer_id": transfer_id},
        transfer,
    )
    assert ready["kind"] == "file.get.ready"
    assert updates[-1]["direction"] == "outgoing"
    assert updates[-1]["transferred"] == 0
    assert updates[-1]["total"] == len(payload)

    chunk = server._process_session_message(
        "android-phone",
        "Phone",
        {"kind": "file.get.chunk", "transfer_id": transfer_id, "index": 0},
        transfer,
    )
    assert chunk["kind"] == "file.get.data"
    assert server.transfer_progress()["transferred"] == len(payload)

    finished = server._process_session_message(
        "android-phone",
        "Phone",
        {
            "kind": "file.get.finish",
            "transfer_id": transfer_id,
            "sha256": hashlib.sha256(payload).hexdigest(),
        },
        transfer,
    )
    assert finished["kind"] == "file.get.saved"
    assert server.transfer_progress() is None
    assert updates[-1] is None


def test_incoming_transfer_progress_clears_on_cancel(tmp_path) -> None:
    server = DesktopPairingServer(lambda _device_id, _name: None, download_directory=lambda: str(tmp_path))
    transfer: dict = {}
    ready = server._process_session_message(
        "android-phone",
        "Phone",
        {
            "kind": "file.begin",
            "transfer_id": "11111111-1111-1111-1111-111111111111",
            "filename": "photo.jpg",
            "size_bytes": 4,
            "category": "file",
            "mime_type": "image/jpeg",
        },
        transfer,
    )
    assert ready["kind"] == "file.ready"
    progress = server.transfer_progress()
    assert progress is not None
    assert progress["direction"] == "incoming"
    assert progress["filename"] == "photo.jpg"
    assert progress["transferred"] == 0

    cancelled = server._process_session_message(
        "android-phone",
        "Phone",
        {"kind": "file.cancel", "transfer_id": progress["transfer_id"]},
        transfer,
    )
    assert cancelled["kind"] == "file.cancelled"
    assert server.transfer_progress() is None
