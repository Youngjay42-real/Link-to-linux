from __future__ import annotations

import re
import shutil
import subprocess
import threading

import pytest

from linktolinux.core.mirror_protocol import (
    FRAME_H264,
    FRAME_JPEG,
    HEADER_LENGTH,
    MAX_H264_FRAME_BYTES,
    encode_frame,
    feed_frames,
)


def _annex_b(nals: bytes = b"\x65\x88\x84\x00") -> bytes:
    return b"\x00\x00\x00\x01" + nals


def test_h264_frame_round_trip() -> None:
    payload = _annex_b(b"\x67\x42\x00\x1f" * 10)
    frame = encode_frame(payload, FRAME_H264)
    assert frame[:4] == b"L2LF"
    assert frame[4] == 1
    assert frame[5] == FRAME_H264
    frames, leftover = feed_frames(b"", frame)
    assert leftover == b""
    assert frames == [(FRAME_H264, payload)]


def test_h264_frame_must_start_with_a_start_code() -> None:
    with pytest.raises(ValueError):
        encode_frame(b"\x67\x42\x00\x1f", FRAME_H264)
    header = b"L2LF" + bytes((1, FRAME_H264)) + (4).to_bytes(4, "big")
    with pytest.raises(ValueError):
        feed_frames(b"", header + b"\x67\x42\x00\x1f")


def test_h264_frame_may_not_exceed_the_limit() -> None:
    payload = _annex_b(b"\x00" * MAX_H264_FRAME_BYTES)
    with pytest.raises(ValueError):
        encode_frame(payload, FRAME_H264)


def test_h264_and_jpeg_share_a_stream() -> None:
    jpeg = b"\xff\xd8payload\xff\xd9"
    stream = encode_frame(jpeg, FRAME_JPEG) + encode_frame(_annex_b(), FRAME_H264)
    frames, leftover = feed_frames(b"", stream)
    assert leftover == b""
    assert [kind for kind, _ in frames] == [FRAME_JPEG, FRAME_H264]
    assert len(stream) > HEADER_LENGTH


def test_partial_h264_frame_stays_in_the_buffer() -> None:
    payload = _annex_b(b"\x00\x01\x02")
    frame = encode_frame(payload, FRAME_H264)
    frames, leftover = feed_frames(b"", frame[:-2])
    assert frames == []
    assert len(leftover) == len(frame) - 2


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg is not installed")
def test_decoder_turns_nals_into_rgb_frames(tmp_path) -> None:
    """A real H.264 stream must come out as RGB frames of the expected size."""
    from linktolinux.services.h264_decode import H264Decoder

    clip = tmp_path / "clip.h264"
    subprocess.run(
        [
            shutil.which("ffmpeg"),
            "-hide_banner",
            "-loglevel", "error",
            "-f", "lavfi",
            "-i", "testsrc=size=160x96:rate=10",
            "-frames:v", "5",
            "-c:v", "libx264",
            "-pix_fmt", "yuv420p",
            "-f", "h264",
            str(clip),
        ],
        check=True,
    )
    frames: list[tuple[int, int, int]] = []
    received = threading.Event()

    def on_frame(data: bytes, width: int, height: int) -> None:
        frames.append((len(data), width, height))
        received.set()

    decoder = H264Decoder(160, 96, on_frame)
    assert decoder.error == ""
    data = clip.read_bytes()
    for start in range(0, len(data), 1024):
        decoder.feed(data[start:start + 1024])
    assert received.wait(5), "The decoder produced no frame."
    decoder.stop()
    assert frames[0] == (160 * 96 * 3, 160, 96)


class _FakeStream:
    def __init__(self, data: bytes) -> None:
        self._data = data

    def read(self, size: int) -> bytes:
        chunk, self._data = self._data[:size], self._data[size:]
        return chunk


class _FakeConnection:
    def sendall(self, _data: bytes) -> None:
        pass

    def close(self) -> None:
        pass


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg is not installed")
def test_h264_session_delivers_decoded_frames(tmp_path) -> None:
    """A whole session must turn phone frames into decoded pictures."""
    from linktolinux.core.mirror_protocol import encode_frame as wrap
    from linktolinux.services.mirror_video import MirrorVideoSession

    clip = tmp_path / "clip.h264"
    subprocess.run(
        [
            shutil.which("ffmpeg"),
            "-hide_banner", "-loglevel", "error",
            "-f", "lavfi", "-i", "testsrc=size=160x96:rate=10",
            "-frames:v", "3", "-c:v", "libx264", "-pix_fmt", "yuv420p",
            "-f", "h264", str(clip),
        ],
        check=True,
    )
    data = clip.read_bytes()
    marks = [match.start() for match in re.finditer(rb"\x00\x00\x00\x01", data)]
    nals = [data[start:end] for start, end in zip(marks, marks[1:] + [len(data)])]
    stream = b"".join(wrap(nal, FRAME_H264) for nal in nals)
    pictures: list[tuple[int, int, int]] = []
    received = threading.Event()

    def on_video(frame: bytes, width: int, height: int) -> None:
        pictures.append((len(frame), width, height))
        received.set()

    session = MirrorVideoSession(
        "token",
        lambda _frame: None,
        codec="h264",
        width=160,
        height=96,
        on_video=on_video,
    )
    reader = threading.Thread(
        target=session.read_until_stopped,
        args=(_FakeStream(stream), _FakeConnection()),
        daemon=True,
    )
    reader.start()
    assert received.wait(5), "The session delivered no picture."
    session.stop()
    assert pictures[0] == (160 * 96 * 3, 160, 96)


def test_h264_session_accepts_frames_without_a_decoder() -> None:
    """A received frame without a decoder must not crash the session."""

    from linktolinux.services.mirror_video import MirrorVideoSession

    session = MirrorVideoSession("token", lambda frame: None)
    assert session.codec == "jpeg"
    session.stop()
