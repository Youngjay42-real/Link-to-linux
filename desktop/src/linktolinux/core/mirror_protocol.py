"""Side-channel frames for phone screen sharing.

Control messages stay newline-delimited JSON on the paired session. Picture
and audio frames use this length-prefixed format on a separate TLS connection.

The frame header is 10 bytes: the ``L2LF`` magic, one version byte, one frame
type byte, and a big-endian payload length. Video frames carry JPEG data and
audio frames carry signed 16-bit little-endian PCM.
"""

from __future__ import annotations

FRAME_MAGIC = b"L2LF"
FRAME_VERSION = 1
FRAME_JPEG = 1
FRAME_PCM = 2
FRAME_H264 = 3
FRAME_EVENT = 9
HEADER_LENGTH = 10
MAX_FRAME_BYTES = 1_500_000
MAX_H264_FRAME_BYTES = 4 * 1024 * 1024
MAX_AUDIO_FRAME_BYTES = 64 * 1024
MAX_EVENT_FRAME_BYTES = 4 * 1024
AUDIO_SAMPLE_RATE = 48_000
AUDIO_CHANNELS = 2
AUDIO_SAMPLE_BYTES = 2


def encode_frame(payload: bytes, frame_type: int = FRAME_JPEG) -> bytes:
    """Wrap one payload in the side-channel frame header."""
    if frame_type == FRAME_JPEG:
        if not _is_jpeg(payload):
            raise ValueError("Frame is not a JPEG.")
        if len(payload) > MAX_FRAME_BYTES:
            raise ValueError("Frame is too large.")
    elif frame_type == FRAME_H264:
        _validate_h264(payload)
    elif frame_type == FRAME_PCM:
        _validate_pcm(payload)
    elif frame_type == FRAME_EVENT:
        _validate_event(payload)
    else:
        raise ValueError("Unsupported frame type.")
    return (
        FRAME_MAGIC
        + bytes((FRAME_VERSION, frame_type))
        + len(payload).to_bytes(4, "big")
        + payload
    )


def encode_audio_frame(payload: bytes) -> bytes:
    return encode_frame(payload, FRAME_PCM)


def feed_frames(buffer: bytes, chunk: bytes) -> tuple[list[tuple[int, bytes]], bytes]:
    """Return complete ``(frame_type, payload)`` pairs and the leftover bytes."""
    data = buffer + chunk
    frames: list[tuple[int, bytes]] = []
    while len(data) >= HEADER_LENGTH:
        if data[:4] != FRAME_MAGIC or data[4] != FRAME_VERSION:
            raise ValueError("Invalid frame header.")
        frame_type = data[5]
        if frame_type == FRAME_JPEG:
            limit = MAX_FRAME_BYTES
        elif frame_type == FRAME_H264:
            limit = MAX_H264_FRAME_BYTES
        elif frame_type == FRAME_PCM:
            limit = MAX_AUDIO_FRAME_BYTES
        elif frame_type == FRAME_EVENT:
            limit = MAX_EVENT_FRAME_BYTES
        else:
            raise ValueError("Invalid frame type.")
        length = int.from_bytes(data[6:10], "big")
        if length <= 0 or length > limit:
            raise ValueError("Invalid frame length.")
        if len(data) < HEADER_LENGTH + length:
            break
        payload = data[HEADER_LENGTH:HEADER_LENGTH + length]
        if frame_type == FRAME_JPEG:
            if not _is_jpeg(payload):
                raise ValueError("Frame is not a JPEG.")
        elif frame_type == FRAME_H264:
            _validate_h264(payload)
        elif frame_type == FRAME_PCM:
            _validate_pcm(payload)
        else:
            _validate_event(payload)
        frames.append((frame_type, payload))
        data = data[HEADER_LENGTH + length:]
    if len(data) > HEADER_LENGTH + MAX_FRAME_BYTES:
        raise ValueError("Frame is too large.")
    return frames, data


def _validate_event(payload: bytes) -> None:
    if not payload or len(payload) > MAX_EVENT_FRAME_BYTES:
        raise ValueError("Invalid status frame.")


def _validate_pcm(payload: bytes) -> None:
    if not payload or len(payload) % (AUDIO_CHANNELS * AUDIO_SAMPLE_BYTES):
        raise ValueError("Invalid audio frame.")
    if len(payload) > MAX_AUDIO_FRAME_BYTES:
        raise ValueError("Audio frame is too large.")


def _validate_h264(payload: bytes) -> None:
    if not payload or len(payload) > MAX_H264_FRAME_BYTES:
        raise ValueError("Invalid video frame.")
    if not payload.startswith(b"\x00\x00\x00\x01") and not payload.startswith(b"\x00\x00\x01"):
        raise ValueError("Video frame is not H.264 data.")


def _is_jpeg(payload: bytes) -> bool:
    return len(payload) >= 4 and payload.startswith(b"\xff\xd8") and payload.endswith(b"\xff\xd9")
