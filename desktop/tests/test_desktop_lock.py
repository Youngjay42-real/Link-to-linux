from __future__ import annotations

from linktolinux.transports import pairing_server
from linktolinux.transports.pairing_server import DesktopPairingServer


class _Result:
    def __init__(self, returncode: int, stdout: str = "") -> None:
        self.returncode = returncode
        self.stdout = stdout


def test_lock_uses_the_graphical_session_and_requires_success(monkeypatch) -> None:
    monkeypatch.delenv("XDG_SESSION_ID", raising=False)
    calls: list[list[str]] = []

    def fake_run(args, **_kwargs):
        calls.append(list(args))
        if args[:2] == ["loginctl", "show-user"]:
            return _Result(0, "Display=7\n")
        if args[-1:] == ["org.gnome.ScreenSaver.Lock"]:
            return _Result(0)
        if args[:3] == ["loginctl", "lock-session", "7"]:
            return _Result(0)
        return _Result(1)

    monkeypatch.setattr(pairing_server.subprocess, "run", fake_run)
    monkeypatch.setattr(pairing_server.shutil, "which", lambda _name: "/usr/bin/tool")
    assert pairing_server._lock_current_desktop() is True
    lock_calls = [call for call in calls if call[:2] != ["loginctl", "show-user"]]
    assert lock_calls[0][-1] == "org.gnome.ScreenSaver.Lock"
    assert ["loginctl", "lock-session", "7"] not in lock_calls


def test_lock_reports_failure_when_every_command_fails(monkeypatch) -> None:
    monkeypatch.setenv("XDG_SESSION_ID", "4")
    monkeypatch.setattr(pairing_server.subprocess, "run", lambda *_args, **_kwargs: _Result(1))
    monkeypatch.setattr(pairing_server.shutil, "which", lambda _name: "/usr/bin/tool")
    server = DesktopPairingServer(lambda *_args: None)
    server.session_connected = True
    try:
        server._process_session_message("phone", "Phone", {"kind": "device.lock"}, {})
    except ValueError as error:
        assert "could not be locked" in str(error)
    else:
        raise AssertionError("A failed lock was accepted.")
