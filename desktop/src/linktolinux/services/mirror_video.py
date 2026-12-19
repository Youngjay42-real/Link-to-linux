"""Reads phone screen and audio frames from the paired TLS port.

The phone opens a second connection to TCP 44888, the same port as the
control session, so no extra firewall port is required. The first line is
`mirror.hello`. The rest of the connection is length-prefixed JPEG and PCM
frames. The desktop can write newline-delimited JSON input events back over
the same connection when the phone allows desktop control.
"""

from __future__ import annotations

import hmac
import json
import threading
import time
from typing import Callable

from linktolinux.core.mirror_protocol import (
    FRAME_EVENT,
    FRAME_H264,
    FRAME_JPEG,
    FRAME_PCM,
    encode_frame,
    feed_frames,
)
from linktolinux.services.h264_decode import H264Decoder


class MirrorVideoSession:
    def __init__(
        self,
        token: str,
        on_frame: Callable[[bytes], None],
        on_audio: Callable[[bytes], None] | None = None,
        on_event: Callable[[dict], None] | None = None,
        codec: str = "jpeg",
        width: int = 0,
        height: int = 0,
        on_video: Callable[[bytes, int, int], None] | None = None,
    ) -> None:
        self.token = token
        self.attached = False
        self.codec = codec
        self._on_frame = on_frame
        self._on_audio = on_audio
        self._on_event = on_event
        self._on_video = on_video
        self._decoder: H264Decoder | None = None
        if codec == "h264":
            self._decoder = H264Decoder(width, height, self._deliver_rgb)
        self._stop = threading.Event()
        self._connection = None
        self._stream = None
        self._write_lock = threading.Lock()

    def matches(self, token: object) -> bool:
        return isinstance(token, str) and hmac.compare_digest(token, self.token)

    def read_until_stopped(self, stream, connection) -> None:
        self._stream = stream
        self._connection = connection
        pending = b""
        while not self._stop.is_set():
            try:
                chunk = stream.read(65536)
            except (OSError, ValueError):
                break
            if not chunk:
                break
            try:
                frames, pending = feed_frames(pending, chunk)
            except ValueError:
                break
            for frame_type, payload in frames:
                if self._stop.is_set():
                    break
                if frame_type == FRAME_JPEG:
                    self._on_frame(payload)
                elif frame_type == FRAME_H264:
                    if self._decoder is not None:
                        self._decoder.feed(payload)
                elif frame_type == FRAME_PCM and self._on_audio is not None:
                    self._on_audio(payload)
                elif frame_type == FRAME_EVENT and self._on_event is not None:
                    try:
                        event = json.loads(payload.decode("utf-8"))
                    except (UnicodeDecodeError, json.JSONDecodeError):
                        continue
                    if isinstance(event, dict):
                        self._on_event(event)

    def send_control(self, event: dict) -> bool:
        """Send one input event to the phone over the video connection."""
        connection = self._connection
        if connection is None or self._stop.is_set():
            return False
        try:
            payload = (json.dumps(event, separators=(",", ":")) + "\n").encode("utf-8")
        except (TypeError, ValueError):
            return False
        if len(payload) > 8192:
            return False
        try:
            with self._write_lock:
                connection.sendall(payload)
            return True
        except (OSError, ValueError):
            return False

    def _deliver_rgb(self, frame: bytes, width: int, height: int) -> None:
        if self._on_video is None or self._stop.is_set():
            return
        try:
            self._on_video(frame, width, height)
        except Exception:
            pass

    def stop(self) -> None:
        self._stop.set()
        if self._decoder is not None:
            self._decoder.stop()
            self._decoder = None
        connection = self._connection
        if connection is not None:
            try:
                connection.close()
            except OSError:
                pass


class DesktopMirrorSenderSession:
    """Capture one Linux output and exchange bounded video/input frames."""

    def __init__(
        self,
        token: str,
        on_stop: "Callable[[], None] | None" = None,
        region: tuple[int, int, int, int] | None = None,
        on_input: "Callable[[dict], None] | None" = None,
        profile: str = "Balanced",
        target_width: int = 1280,
        target_height: int = 720,
        target_fps: int = 30,
        fast_usb: bool = False,
        on_stats: "Callable[[dict], None] | None" = None,
        frame_source: "Callable[[], tuple[bytes, int, int] | None] | None" = None,
    ) -> None:
        self.token = token
        self.attached = False
        self._stop = threading.Event()
        self._connection = None
        self._on_stop = on_stop
        self._on_input = on_input
        self._on_stats = on_stats
        self.fast_usb = bool(fast_usb)
        self.frame_source = frame_source
        self.profile = profile
        self.target_width = max(480, min(2560, int(target_width)))
        self.target_height = max(360, min(1600, int(target_height)))
        self.target_fps = max(15, min(60, int(target_fps)))
        self._write_lock = threading.Lock()
        # (left, top, width, height) of a second monitor, or None for the
        # primary monitor.
        self.region = region

    def matches(self, token: object) -> bool:
        return isinstance(token, str) and hmac.compare_digest(token, self.token)

    def run(self, connection, stream=None) -> None:
        self._connection = connection
        self.attached = True
        owned_cast = None

        try:
            if self.frame_source is None and self.region is None:
                from linktolinux.services.virtual_display import detect_desktop

                desktop = detect_desktop()
                if desktop == "gnome":
                    from linktolinux.services.gnome_display import GnomeCast

                    owned_cast = GnomeCast()
                    opened, reason = owned_cast.start_monitor(self.target_width, self.target_height, self.profile)
                    if not opened:
                        self._send_event({"kind": "control.error", "message": reason})
                        owned_cast.stop()
                        owned_cast = None
                        return
                    self.frame_source = owned_cast.grab
                elif desktop != "x11":
                    from linktolinux.services.portal_display import PortalCast, portal_monitor_available

                    if portal_monitor_available():
                        owned_cast = PortalCast()
                        opened, reason = owned_cast.start_monitor(self.target_width, self.target_height, self.profile)
                        if not opened:
                            self._send_event({"kind": "control.error", "message": reason})
                            owned_cast.stop()
                            owned_cast = None
                            return
                        self.frame_source = owned_cast.grab
                    else:
                        # mss returns a black frame on Wayland, including KDE Plasma.
                        self._send_event({
                            "kind": "control.error",
                            "message": "This Wayland desktop needs the screen-cast portal to share the screen.",
                        })
                        return
            if stream is not None and self._on_input is not None:
                threading.Thread(
                    target=self._read_input,
                    args=(stream,),
                    name="linktolinux-desktop-input",
                    daemon=True,
                ).start()
            quality = {"Battery Saver": 55, "Balanced": 68, "High Quality": 78, "Ultra": 84}.get(self.profile, 68)
            if self.fast_usb:
                quality = min(90, quality + 10)
            frame_interval = 1.0 / self.target_fps
            last_signature = b""
            last_sent_at = 0.0
            frames_sent = 0
            bytes_sent = 0
            stats_started = time.monotonic()
            encoder = "PipeWire JPEG" if self.frame_source is not None else "mss JPEG"

            while not self._stop.is_set():
                started = time.monotonic()
                if self.frame_source is not None:
                    grabbed = self.frame_source()
                    if grabbed is None:
                        time.sleep(min(0.05, frame_interval))
                        continue
                    payload, image_width, image_height = grabbed
                else:
                    payload, image_width, image_height = _grab_mss_jpeg(
                        self.region,
                        self.target_width,
                        self.target_height,
                        quality,
                    )
                now = time.monotonic()
                signature = payload[:48] + payload[-16:] + str(len(payload)).encode("ascii")
                if signature == last_signature and now - last_sent_at < 1.0:
                    remaining = frame_interval - (now - started)
                    if remaining > 0:
                        time.sleep(remaining)
                    continue
                frame = encode_frame(payload)
                try:
                    with self._write_lock:
                        connection.sendall(frame)
                except (OSError, ValueError):
                    break
                last_signature = signature
                last_sent_at = time.monotonic()
                frames_sent += 1
                bytes_sent += len(frame)
                elapsed = last_sent_at - stats_started
                if elapsed >= 2.0:
                    stats_event = {
                        "kind": "stream.stats",
                        "fps": round(frames_sent / elapsed, 1),
                        "mbps": round((bytes_sent * 8 / 1_000_000) / elapsed, 2),
                        "width": image_width,
                        "height": image_height,
                        "profile": self.profile,
                        "codec": "JPEG",
                        "encoder": encoder,
                    }
                    self._send_event(stats_event)
                    if self._on_stats is not None:
                        try:
                            self._on_stats(dict(stats_event))
                        except Exception:
                            pass
                    frames_sent = 0
                    bytes_sent = 0
                    stats_started = last_sent_at
                spent = time.monotonic() - started
                if spent < frame_interval:
                    time.sleep(frame_interval - spent)
        except Exception as error:
            self._send_event({"kind": "control.error", "message": str(error) or "Screen sharing stopped."})
        finally:
            if owned_cast is not None:
                owned_cast.stop()
            self.stop()
            if self._on_stop is not None:
                try:
                    self._on_stop()
                except Exception:
                    pass

    def _send_event(self, event: dict) -> None:
        connection = self._connection
        if connection is None or self._stop.is_set():
            return
        try:
            payload = json.dumps(event, separators=(",", ":")).encode("utf-8")
            frame = encode_frame(payload, FRAME_EVENT)
            with self._write_lock:
                connection.sendall(frame)
        except (OSError, TypeError, ValueError):
            pass

    def _read_input(self, stream) -> None:
        while not self._stop.is_set():
            try:
                raw = stream.readline(8193)
            except (OSError, ValueError):
                return
            if not raw or len(raw) > 8192 or not raw.endswith(b"\n"):
                return
            try:
                event = json.loads(raw.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError):
                continue
            if not isinstance(event, dict) or event.get("kind") != "desktop.input":
                continue
            try:
                if self._on_input is not None:
                    self._on_input(event)
            except Exception:
                continue

    def stop(self) -> None:
        self._stop.set()
        connection = self._connection
        if connection is not None:
            try:
                connection.close()
            except OSError:
                pass


def _grab_mss_jpeg(
    region: tuple[int, int, int, int] | None,
    target_width: int,
    target_height: int,
    quality: int,
) -> tuple[bytes, int, int]:
    import io

    import mss
    from PIL import Image

    with mss.mss() as sct:
        if region is not None:
            left, top, width, height = region
            monitor = {"left": left, "top": top, "width": width, "height": height}
        else:
            monitor = sct.monitors[1]
        raw = sct.grab(monitor)
        image = Image.frombytes("RGB", raw.size, raw.bgra, "raw", "BGRX")
    scale = min(target_width / image.width, target_height / image.height, 1.0)
    if scale < 1.0:
        image = image.resize(
            (max(1, int(image.width * scale)), max(1, int(image.height * scale))),
            Image.Resampling.BILINEAR,
        )
    buffer = io.BytesIO()
    image.save(buffer, format="JPEG", quality=quality, optimize=False)
    return buffer.getvalue(), image.width, image.height


def _grab_mss_jpeg(
    region: tuple[int, int, int, int] | None,
    target_width: int,
    target_height: int,
    quality: int,
) -> tuple[bytes, int, int]:
    import io

    import mss
    from PIL import Image

    with mss.mss() as sct:
        if region is not None:
            left, top, width, height = region
            monitor = {"left": left, "top": top, "width": width, "height": height}
        else:
            monitor = sct.monitors[1]
        raw = sct.grab(monitor)
        image = Image.frombytes("RGB", raw.size, raw.bgra, "raw", "BGRX")
    scale = min(target_width / image.width, target_height / image.height, 1.0)
    if scale < 1.0:
        image = image.resize(
            (max(1, int(image.width * scale)), max(1, int(image.height * scale))),
            Image.Resampling.BILINEAR,
        )
    buffer = io.BytesIO()
    image.save(buffer, format="JPEG", quality=quality, optimize=False)
    return buffer.getvalue(), image.width, image.height
