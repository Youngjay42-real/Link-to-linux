import os
import socket

from linktolinux.core.mirror_protocol import (
    FRAME_EVENT,
    FRAME_JPEG,
    FRAME_PCM,
    encode_audio_frame,
    encode_frame,
    feed_frames,
)
from linktolinux.services.mirror_video import MirrorVideoSession
from linktolinux.transports.pairing_server import DesktopPairingServer


JPEG = b"\xff\xd8\xff\xd9"
PCM = b"\x00\x01" * 16


def test_frame_round_trip_and_limits():
    encoded = encode_frame(JPEG)
    frames, rest = feed_frames(b"", encoded + encoded[:4])
    assert frames == [(FRAME_JPEG, JPEG)]
    assert rest == encoded[:4]
    try:
        feed_frames(b"", b"nope" + b"\x00" * 6)
    except ValueError as error:
        assert "header" in str(error)
    else:
        raise AssertionError("bad header was accepted")


def test_audio_frame_round_trip_and_limits():
    encoded = encode_audio_frame(PCM)
    frames, rest = feed_frames(b"", encoded + encoded[:3])
    assert frames == [(FRAME_PCM, PCM)]
    assert rest == encoded[:3]

    # Audio frames must be a whole number of stereo 16-bit samples.
    try:
        encode_audio_frame(b"\x00\x00\x01")
    except ValueError:
        pass
    else:
        raise AssertionError("odd-length audio frame was accepted")

    try:
        encode_frame(b"\x00" * 8, frame_type=99)
    except ValueError:
        pass
    else:
        raise AssertionError("unknown frame type was accepted")


def test_mixed_video_and_audio_stream():
    blob = (
        encode_frame(JPEG)
        + encode_audio_frame(PCM)
        + encode_frame(JPEG)
        + encode_audio_frame(PCM)
    )
    frames, rest = feed_frames(b"", blob + b"\x00")
    assert rest == b"\x00"
    assert frames == [
        (FRAME_JPEG, JPEG),
        (FRAME_PCM, PCM),
        (FRAME_JPEG, JPEG),
        (FRAME_PCM, PCM),
    ]


def test_screen_share_stays_off_until_enabled():
    server = DesktopPairingServer(lambda *_args: None, screen_share_enabled=lambda: False)
    reply = server._process_session_message(
        "phone", "Phone", {"kind": "mirror.start", "width": 800, "height": 600}, {}
    )
    assert reply["kind"] == "mirror.reject"


def test_video_session_reads_status_frames():
    events: list[dict] = []
    session = MirrorVideoSession("event-token", lambda _frame: None, on_event=events.append)
    read_fd, write_fd = os.pipe()
    payload = b'{"kind":"control.error","message":"No focused text field."}'
    os.write(write_fd, encode_frame(payload, FRAME_EVENT))
    os.close(write_fd)
    with os.fdopen(read_fd, "rb") as stream:
        session.read_until_stopped(stream, stream)
    assert events == [{"kind": "control.error", "message": "No focused text field."}]


def test_video_session_reads_jpeg_and_audio_and_sends_input():
    video: list[bytes] = []
    audio: list[bytes] = []
    session = MirrorVideoSession("test-token", video.append, on_audio=audio.append)
    assert session.matches("test-token")
    assert not session.matches("other-token")
    read_fd, write_fd = os.pipe()
    os.write(write_fd, encode_frame(JPEG) + encode_audio_frame(PCM))
    os.close(write_fd)
    with os.fdopen(read_fd, "rb") as stream:
        session.read_until_stopped(stream, stream)
    assert video == [JPEG]
    assert audio == [PCM]

    # Input events are serialized over the same connection.
    client, server_end = socket.socketpair()
    session._connection = server_end
    assert session.send_control({"kind": "input.tap", "x": 0.5, "y": 0.5, "duration": 10}) is True
    assert session.send_control({"kind": "x" * 9000}) is False
    assert session.send_control({"not": "serializable", "value": object()}) is False
    data = client.recv(4096)
    assert b"input.tap" in data
    client.close()
    server_end.close()

    # A session without a connection cannot send.
    idle = MirrorVideoSession("token-2", video.append)
    assert idle.send_control({"kind": "input.tap"}) is False
