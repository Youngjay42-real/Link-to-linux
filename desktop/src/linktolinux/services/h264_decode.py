"""Decodes the phone's H.264 stream into RGB frames for the GTK windows.

The phone sends hardware-encoded H.264, so the desktop does not have to unpack
JPEG pictures for every frame. GStreamer does the decoding: the phone's NAL
units go into an ``appsrc``, and whole RGB frames come out of an ``appsink``.
Frames arrive on a GStreamer thread, so the caller must move them to the main
loop before showing them.

If GStreamer has no H.264 decoder, the decoder reports the reason in ``error``
and the window shows it instead of a picture.
"""

from __future__ import annotations

import logging
from typing import Callable

try:
    import gi

    gi.require_version("Gst", "1.0")
    from gi.repository import Gst
except (ImportError, ValueError):  # pragma: no cover - depends on system GStreamer
    Gst = None

_LOGGER = logging.getLogger(__name__)
_initialised = False


def _init_gst() -> bool:
    global _initialised
    if Gst is None:
        return False
    if not _initialised:
        Gst.init(None)
        _initialised = True
    return True


def _decoder_element() -> str | None:
    if Gst is None:
        return None
    for name in ("avdec_h264", "openh264dec", "vah264dec"):
        if Gst.ElementFactory.find(name) is not None:
            return name
    return None


_START_CODES = (b"\x00\x00\x00\x01", b"\x00\x00\x01")


def _split_nals(payload: bytes) -> list[bytes]:
    """Split an Annex-B payload into single NAL units with their start code."""
    positions: list[int] = []
    index = 0
    while index < len(payload) - 2:
        if payload.startswith(_START_CODES[0], index):
            positions.append(index)
            index += 4
            continue
        if payload.startswith(_START_CODES[1], index):
            positions.append(index)
            index += 3
            continue
        index += 1
    if not positions:
        return [payload]
    return [payload[start:end] for start, end in zip(positions, positions[1:] + [len(payload)])]


class H264Decoder:
    """Turns an H.264 byte stream into ``RGB`` frames of the phone's size."""

    def __init__(
        self,
        width: int,
        height: int,
        on_frame: Callable[[bytes, int, int], None],
    ) -> None:
        self.width = int(width)
        self.height = int(height)
        self.error = ""
        self._on_frame = on_frame
        self._pipeline = None
        self._source = None
        self._sink = None
        if self.width <= 0 or self.height <= 0:
            self.error = "The phone did not say how big the screen is."
            return
        if not _init_gst():
            self.error = "GStreamer is not installed, so the video cannot be decoded."
            return
        decoder = _decoder_element()
        if decoder is None:
            self.error = "GStreamer has no H.264 decoder. Install gstreamer1.0-libav."
            return
        description = (
            "appsrc name=source is-live=true do-timestamp=true format=time "
            "caps=video/x-h264,stream-format=byte-stream,alignment=au ! "
            "h264parse ! "
            f"{decoder} ! videoconvert ! video/x-raw,format=RGB ! "
            "appsink name=sink sync=false max-buffers=1 drop=true emit-signals=true"
        )
        try:
            pipeline = Gst.parse_launch(description)
        except Exception as error:
            self.error = f"The video pipeline could not start: {error}"
            return
        self._pipeline = pipeline
        self._source = pipeline.get_by_name("source")
        self._sink = pipeline.get_by_name("sink")
        if self._sink is None or self._source is None:
            self.error = "The video pipeline is incomplete."
            self._pipeline = None
            return
        self._sink.connect("new-sample", self._on_sample)
        if pipeline.set_state(Gst.State.PLAYING) == Gst.StateChangeReturn.FAILURE:
            self.error = "The video pipeline could not start."
            pipeline.set_state(Gst.State.NULL)
            self._pipeline = None

    @property
    def ready(self) -> bool:
        return self._pipeline is not None and not self.error

    def feed(self, payload: bytes) -> None:
        """Give the decoder one H.264 payload from the phone.

        h264parse only groups a picture when it sees the next NAL unit, so
        each NAL goes into its own buffer. A payload may hold more than one.
        """
        if self._pipeline is None or not payload:
            return
        for nal in _split_nals(payload):
            try:
                buffer = Gst.Buffer.new_wrapped(nal)
                self._source.emit("push-buffer", buffer)
            except Exception:
                _LOGGER.debug("The video frame could not be queued.", exc_info=True)
                return

    def stop(self) -> None:
        pipeline, self._pipeline = self._pipeline, None
        self._source = None
        self._sink = None
        if pipeline is not None:
            try:
                pipeline.set_state(Gst.State.NULL)
            except Exception:
                pass

    def _on_sample(self, sink) -> int:
        try:
            sample = sink.emit("pull-sample")
            if sample is None:
                return 0
            buffer = sample.get_buffer()
            caps = sample.get_caps()
            structure = caps.get_structure(0) if caps is not None else None
            if buffer is None or structure is None:
                return 0
            width = structure.get_value("width")
            height = structure.get_value("height")
            success, mapinfo = buffer.map(Gst.MapFlags.READ)
            if not success:
                return 0
            try:
                data = bytes(mapinfo.data)
            finally:
                buffer.unmap(mapinfo)
            self._on_frame(data, int(width), int(height))
        except Exception:
            _LOGGER.debug("A decoded frame could not be read.", exc_info=True)
        return 0
