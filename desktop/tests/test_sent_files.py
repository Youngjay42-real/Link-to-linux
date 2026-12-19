from pathlib import Path

from linktolinux.services.sent_files import file_key, load_sent_files, remember_sent_file
from linktolinux.transports.pairing_server import DesktopPairingServer


def test_repeat_send_is_detected_after_the_file_was_sent(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    source = tmp_path / "notes.txt"
    source.write_text("hello", encoding="utf-8")
    server = DesktopPairingServer(lambda *_args: None)
    assert server.desktop_file_repeat_reason(str(source)) == ""
    server.queue_desktop_file(str(source))
    assert server.desktop_file_repeat_reason(str(source)) == "queued"

    server._sent_file_keys = remember_sent_file("notes.txt", source.stat().st_size)
    server.pending_desktop_files.clear()
    assert server.desktop_file_repeat_reason(str(source)) == "sent"
    assert file_key("notes.txt", source.stat().st_size) in load_sent_files()
    assert Path(tmp_path / "linktolinux" / "sent-files.json").is_file()
