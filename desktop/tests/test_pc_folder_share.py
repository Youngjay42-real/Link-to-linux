from __future__ import annotations

import pytest
from pathlib import Path

from linktolinux.transports.pairing_server import DesktopPairingServer


def _server(tmp_path, monkeypatch, shared: Path) -> DesktopPairingServer:
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    server = DesktopPairingServer(lambda _device_id, _name: None, shared_folder=lambda: str(shared))
    server._server = object()
    server._tls_context = object()
    return server


@pytest.fixture()
def shared(tmp_path) -> Path:
    root = tmp_path / "shared"
    (root / "docs").mkdir(parents=True)
    (root / "docs" / "notes.txt").write_text("hello", encoding="utf-8")
    (root / "photo.jpg").write_bytes(b"jpeg")
    (root / ".hidden").write_text("no", encoding="utf-8")
    (tmp_path / "secret.txt").write_text("no", encoding="utf-8")
    return root


def test_listing_shows_folders_first_and_skips_hidden(tmp_path, monkeypatch, shared) -> None:
    server = _server(tmp_path, monkeypatch, shared)
    reply = server._pcfs_list({"path": ""})
    assert reply["kind"] == "pcfs.entries"
    assert reply["path"] == ""
    names = [entry["name"] for entry in reply["entries"]]
    assert names == ["docs", "photo.jpg"]
    assert reply["entries"][0]["dir"] is True
    assert reply["entries"][1]["size"] == 4
    assert reply["folder_name"] == "shared"


def test_subfolder_listing_and_parent(tmp_path, monkeypatch, shared) -> None:
    server = _server(tmp_path, monkeypatch, shared)
    reply = server._pcfs_list({"path": "docs"})
    assert reply["path"] == "docs"
    assert reply["parent"] == ""
    assert [entry["name"] for entry in reply["entries"]] == ["notes.txt"]


def test_paths_outside_the_shared_folder_are_rejected(tmp_path, monkeypatch, shared) -> None:
    server = _server(tmp_path, monkeypatch, shared)
    for bad in ("../secret.txt", "/etc/passwd", "docs/../../secret.txt", ".."):
        with pytest.raises(ValueError):
            server._pcfs_list({"path": bad})
        with pytest.raises(ValueError):
            server._pcfs_get({"path": bad})


def test_symlink_escape_is_rejected(tmp_path, monkeypatch, shared) -> None:
    (shared / "link").symlink_to(tmp_path / "secret.txt")
    server = _server(tmp_path, monkeypatch, shared)
    with pytest.raises(ValueError):
        server._pcfs_get({"path": "link"})


def test_get_queues_a_file_offer(tmp_path, monkeypatch, shared) -> None:
    server = _server(tmp_path, monkeypatch, shared)
    reply = server._pcfs_get({"path": "docs/notes.txt"})
    assert reply["kind"] == "pcfs.offered"
    assert reply["name"] == "notes.txt"
    offer = server.pending_desktop_files[reply["transfer_id"]]
    assert offer["size_bytes"] == 5
    assert offer["filename"] == "notes.txt"


def test_no_shared_folder_offers_standard_categories(tmp_path, monkeypatch) -> None:
    import linktolinux.transports.pairing_server as pairing_server

    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    docs = tmp_path / "Documents"
    music = tmp_path / "Music"
    docs.mkdir()
    music.mkdir()
    (docs / "resume.pdf").write_bytes(b"pdf")
    (music / "song.mp3").write_bytes(b"mp3")
    monkeypatch.setattr(
        pairing_server,
        "_pcfs_category_roots",
        lambda: {
            "documents": ("Documents", docs.resolve()),
            "music": ("Music", music.resolve()),
        },
    )
    server = DesktopPairingServer(lambda _device_id, _name: None)
    reply = server._pcfs_list({"path": ""})
    assert [entry["name"] for entry in reply["entries"]] == ["Documents", "Music"]
    assert reply["entries"][0]["path"] == "@documents"
    listing = server._pcfs_list({"path": "@documents"})
    assert [entry["name"] for entry in listing["entries"]] == ["resume.pdf"]
    assert listing["parent"] == ""
    offered = server._pcfs_get({"path": "@documents/resume.pdf"})
    assert offered["kind"] == "pcfs.offered"
    for bad in ("@unknown/x", "@documents/../secret", "@music", "/etc/passwd"):
        if bad == "@music":
            continue
        with pytest.raises(ValueError):
            server._pcfs_list({"path": bad})
        with pytest.raises(ValueError):
            server._pcfs_get({"path": bad})
