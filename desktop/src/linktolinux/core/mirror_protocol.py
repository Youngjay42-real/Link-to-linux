"""Side-channel frames for phone screen sharing.

Control messages stay newline-delimited JSON on the paired session. Picture
frames use this length-prefixed format on a separate TLS connection.
"""

from __future__ import annotations

FRAME_MAGIC = b"L2LF"
FRAME_VERSION = 1
FRAME_JPEG = 1
HEADER_LENGTH = 10
MAX_FRAME_BYTES = 1_500_000


def encode_frame(payload: bytes) -> bytes:
    if not _is_jpeg(payload):
        raise ValueError("Frame is not a JPEG.")
    if len(payload) > MAX_FRAME_BYTES:
        raise ValueError("Frame is too large.")
    return FRAME_MAGIC + bytes((FRAME_VERSION, FRAME_JPEG)) + len(payload).to_bytes(4, "big") + payload


def feed_frames(buffer: bytes, chunk: bytes) -> tuple[list[bytes], bytes]:
    data = buffer + chunk
    frames: list[bytes] = []
    while len(data) >= HEADER_LENGTH:
        if data[:4] != FRAME_MAGIC or data[4] != FRAME_VERSION or data[5] != FRAME_JPEG:
            raise ValueError("Invalid frame header.")
        length = int.from_bytes(data[6:10], "big")
        if length <= 0 or length > MAX_FRAME_BYTES:
            raise ValueError("Invalid frame length.")
        if len(data) < HEADER_LENGTH + length:
            break
        payload = data[HEADER_LENGTH:HEADER_LENGTH + length]
        if not _is_jpeg(payload):
            raise ValueError("Frame is not a JPEG.")
        frames.append(payload)
        data = data[HEADER_LENGTH + length:]
    if len(data) > HEADER_LENGTH + MAX_FRAME_BYTES:
        raise ValueError("Frame is too large.")
    return frames, data


def _is_jpeg(payload: bytes) -> bool:
    return len(payload) >= 4 and payload.startswith(b"\xff\xd8") and payload.endswith(b"\xff\xd9")
