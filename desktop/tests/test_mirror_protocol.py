import os

from linktolinux.core.mirror_protocol import encode_frame, feed_frames
from linktolinux.services.mirror_video import MirrorVideoSession
from linktolinux.transports.pairing_server import DesktopPairingServer


JPEG = b"\xff\xd8\xff\xd9"


def test_frame_round_trip_and_limits():
    encoded = encode_frame(JPEG)
    frames, rest = feed_frames(b"", encoded + encoded[:4])
    assert frames == [JPEG]
    assert rest == encoded[:4]
    try:
        feed_frames(b"", b"nope" + b"\x00" * 6)
    except ValueError as error:
        assert "header" in str(error)
    else:
        raise AssertionError("bad header was accepted")


def test_screen_share_stays_off_until_enabled():
    server = DesktopPairingServer(lambda *_args: None, screen_share_enabled=lambda: False)
    reply = server._process_session_message(
        "phone", "Phone", {"kind": "mirror.start", "width": 800, "height": 600}, {}
    )
    assert reply["kind"] == "mirror.reject"


def test_video_session_reads_one_jpeg():
    received: list[bytes] = []
    session = MirrorVideoSession("test-token", received.append)
    assert session.matches("test-token")
    assert not session.matches("other-token")
    read_fd, write_fd = os.pipe()
    os.write(write_fd, encode_frame(JPEG))
    os.close(write_fd)
    with os.fdopen(read_fd, "rb") as stream:
        session.read_until_stopped(stream, stream)
    assert received == [JPEG]
