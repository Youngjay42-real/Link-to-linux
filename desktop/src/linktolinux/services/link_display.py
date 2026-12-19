"""State, settings, capability checks and live measurements for Link Display.

Link Display is the display-sharing part of Link to Linux.  It does not invent
its own transport: it drives the existing pairing server, virtual monitor
backend, desktop capture and phone screen mirroring.  This module keeps the
shared rules in one testable place:

* the four display modes and their settings;
* a small session state machine;
* honest desktop and phone capability checks;
* live counters that are measured from real frames (never made up).

The UI reads snapshots from here.  Long-running work stays in the window and
the pairing server.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
import shutil
import threading
import time
from typing import Callable

MODES: dict[str, str] = {
    "extend": "Extend display",
    "mirror_linux": "Mirror Linux",
    "mirror_android": "Mirror Android",
    "remote_desktop": "Remote desktop",
}


@dataclass(frozen=True)
class QualityProfile:
    name: str
    width: int
    height: int
    fps: int
    bitrate_mbps: int


PROFILES: dict[str, QualityProfile] = {
    "Battery Saver": QualityProfile("Battery Saver", 854, 480, 24, 2),
    "Balanced": QualityProfile("Balanced", 1280, 720, 30, 4),
    "High Quality": QualityProfile("High Quality", 1920, 1080, 60, 12),
    "Ultra": QualityProfile("Ultra", 2560, 1440, 60, 20),
}


def profile_for(name: str) -> QualityProfile:
    return PROFILES.get(name, PROFILES["Balanced"])


@dataclass(frozen=True)
class DisplayPreferences:
    mode: str = "extend"
    profile: str = "Balanced"
    width: int = 1280
    height: int = 720
    fps: int = 30
    bitrate_mbps: int = 4
    codec: str = "h264"
    audio: bool = True
    touch: bool = True
    hardware: bool = True
    scale: float = 100.0
    side: str = "right"
    orientation: str = "landscape"
    primary: bool = False
    latency: str = "balanced"
    auto_recover: bool = True
    input_mode: str = "direct"
    sensitivity: float = 1.0
    transport: str = "auto"

    def validated(self) -> "DisplayPreferences":
        mode = self.mode if self.mode in MODES else "extend"
        profile = self.profile if self.profile in PROFILES else "Balanced"
        codec = self.codec if self.codec in {"auto", "h264"} else "h264"
        side = self.side if self.side in {"left", "right", "top", "bottom"} else "right"
        orientation = self.orientation if self.orientation in {"landscape", "portrait"} else "landscape"
        latency = self.latency if self.latency in {"low", "balanced", "smooth"} else "balanced"
        input_mode = self.input_mode if self.input_mode in {"direct", "trackpad"} else "direct"
        transport = self.transport if self.transport in {"auto", "wifi", "usb"} else "auto"
        # Scaling choices map to the values the compositor backends accept.
        scale = min(200.0, max(100.0, float(self.scale)))
        scale = min((100.0, 125.0, 150.0, 175.0, 200.0), key=lambda value: abs(value - scale))
        width = max(480, min(2560, int(self.width)))
        height = max(360, min(1600, int(self.height)))
        if orientation == "portrait" and width > height:
            width, height = height, width
        elif orientation == "landscape" and height > width:
            width, height = height, width
        return replace(
            self,
            mode=mode,
            profile=profile,
            width=width,
            height=height,
            fps=max(15, min(60, int(self.fps))),
            bitrate_mbps=max(1, min(25, int(self.bitrate_mbps))),
            codec=codec,
            audio=bool(self.audio),
            touch=bool(self.touch),
            hardware=bool(self.hardware),
            scale=scale,
            side=side,
            orientation=orientation,
            primary=bool(self.primary),
            latency=latency,
            auto_recover=bool(self.auto_recover),
            input_mode=input_mode,
            sensitivity=max(0.2, min(3.0, float(self.sensitivity))),
            transport=transport,
        )

    def with_profile(self, name: str) -> "DisplayPreferences":
        if name == "Custom" or name not in PROFILES:
            return self.validated()
        profile = PROFILES[name]
        return replace(
            self,
            profile=name,
            width=profile.width,
            height=profile.height,
            fps=profile.fps,
            bitrate_mbps=profile.bitrate_mbps,
        ).validated()

    def as_configuration(self) -> dict:
        """Wire format sent to the phone and the desktop capture sender."""
        value = self.validated()
        fps = value.fps
        bitrate = value.bitrate_mbps
        latency = value.latency
        if value.transport == "usb":
            # USB tethering has much more stable bandwidth than Wi-Fi. Use it
            # for a faster stream without changing the chosen resolution.
            usb_rates = {
                "Battery Saver": (30, 4),
                "Balanced": (60, 12),
                "High Quality": (60, 20),
                "Ultra": (60, 25),
            }
            fps, bitrate = usb_rates.get(value.profile, (60, 12))
            if value.profile == "Custom":
                fps = max(fps, 60)
                bitrate = max(bitrate, 12)
            latency = "low"
        return {
            "mode": value.mode,
            "profile": value.profile,
            "width": value.width,
            "height": value.height,
            "fps": fps,
            "bitrate_mbps": bitrate,
            "codec": value.codec,
            "audio": value.audio,
            "touch": value.touch,
            "hardware": value.hardware,
            "scale": value.scale,
            "orientation": value.orientation,
            "latency": latency,
            "transport": value.transport,
        }


class DisplayStats:
    """Counters measured from frames that actually arrived or left."""

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._lock = threading.Lock()
        self.session_started = 0.0
        self.frames = 0
        self.bytes = 0
        self.dropped = 0
        self._window_started = clock()
        self._window_frames = 0
        self._window_bytes = 0
        self.fps = 0.0
        self.bitrate_mbps = 0.0
        self.width = 0
        self.height = 0
        self.codec = ""
        self.encoder = ""
        self.round_trip_ms: float | None = None
        self._last_frame_at = 0.0

    def reset(self) -> None:
        with self._lock:
            now = self._clock()
            self.session_started = now
            self._window_started = now
            self.frames = self.bytes = self.dropped = 0
            self._window_frames = self._window_bytes = 0
            self.fps = self.bitrate_mbps = 0.0
            self.width = self.height = 0
            self.round_trip_ms = None
            self._last_frame_at = 0.0

    def mark_frame(self, size: int, width: int = 0, height: int = 0) -> None:
        with self._lock:
            now = self._clock()
            if self.session_started == 0.0:
                self.session_started = now
                self._window_started = now
            if self._last_frame_at and now - self._last_frame_at > 1.0:
                # A long stall is a measurement gap, not a burst of frames.
                self._window_started = now
                self._window_frames = 0
                self._window_bytes = 0
            self._last_frame_at = now
            self.frames += 1
            self.bytes += max(0, int(size))
            self._window_frames += 1
            self._window_bytes += max(0, int(size))
            if width > 0 and height > 0:
                self.width, self.height = int(width), int(height)
            elapsed = now - self._window_started
            if elapsed >= 0.5:
                self.fps = round(self._window_frames / elapsed, 1)
                self.bitrate_mbps = round((self._window_bytes * 8 / 1_000_000) / elapsed, 2)
                self._window_started = now
                self._window_frames = 0
                self._window_bytes = 0

    def mark_event(self, event: dict) -> None:
        """Apply a measured stats event sent by the capture sender."""
        with self._lock:
            fps = event.get("fps")
            mbps = event.get("mbps")
            if isinstance(fps, (int, float)) and fps >= 0:
                self.fps = round(float(fps), 1)
            if isinstance(mbps, (int, float)) and mbps >= 0:
                self.bitrate_mbps = round(float(mbps), 2)
            width = event.get("width")
            height = event.get("height")
            if isinstance(width, int) and isinstance(height, int) and width > 0 and height > 0:
                self.width, self.height = width, height
            codec = event.get("codec")
            encoder = event.get("encoder")
            if isinstance(codec, str) and codec:
                self.codec = codec[:40]
            if isinstance(encoder, str) and encoder:
                self.encoder = encoder[:80]

    def mark_dropped(self) -> None:
        with self._lock:
            self.dropped += 1

    def mark_round_trip(self, milliseconds: float) -> None:
        with self._lock:
            self.round_trip_ms = round(max(0.0, milliseconds), 1)

    def snapshot(self) -> dict:
        with self._lock:
            now = self._clock()
            duration = 0.0
            if self.session_started and self.frames:
                duration = max(0.0, now - self.session_started)
            # Stale rates are not shown as live values.
            fps = self.fps if self._last_frame_at and now - self._last_frame_at < 2.0 else 0.0
            bitrate = self.bitrate_mbps if fps else 0.0
            return {
                "fps": fps,
                "width": self.width,
                "height": self.height,
                "bitrate_mbps": bitrate,
                "frames": self.frames,
                "bytes": self.bytes,
                "dropped": self.dropped,
                "codec": self.codec,
                "encoder": self.encoder,
                "round_trip_ms": self.round_trip_ms,
                # This is an estimate derived from a measured frame rate, not a probe.
                "estimated_latency_ms": round(self.round_trip_ms + (1000.0 / fps if fps else 0.0), 1)
                if self.round_trip_ms is not None and fps
                else None,
                "duration_seconds": int(duration),
            }


@dataclass
class DesktopCapabilities:
    desktop: str
    session_type: str
    virtual_display: str
    capture: str
    hardware_encode: list[str]
    audio: bool
    reason: str = ""


def detect_capabilities() -> DesktopCapabilities:
    from linktolinux.services.virtual_display import detect_desktop

    desktop = detect_desktop()
    import os

    session_type = os.environ.get("XDG_SESSION_TYPE", "wayland" if desktop != "x11" else "x11")
    if desktop == "hyprland":
        virtual = "ready" if shutil.which("hyprctl") else "missing hyprctl"
    elif desktop == "sway":
        virtual = "ready" if shutil.which("swaymsg") else "missing swaymsg"
    elif desktop == "x11":
        virtual = "ready (xrandr)" if shutil.which("xrandr") else "missing xrandr"
    elif desktop == "gnome":
        from linktolinux.services.gnome_display import mutter_screencast_available

        virtual = "ready (Mutter virtual monitor)" if mutter_screencast_available() else "Mutter ScreenCast unavailable"
    elif desktop == "kde":
        from linktolinux.services.portal_display import portal_virtual_available

        virtual = "ready (desktop portal)" if portal_virtual_available() else "desktop portal cannot add a monitor"
    elif desktop == "wayland":
        from linktolinux.services.portal_display import portal_virtual_available

        if shutil.which("wlr-randr"):
            virtual = "ready (wlr-randr)"
        elif portal_virtual_available():
            virtual = "ready (desktop portal)"
        else:
            virtual = "unsupported compositor"
    else:
        virtual = "unsupported"
    from linktolinux.services.gnome_display import pipewire_jpeg_available

    if desktop == "gnome" and pipewire_jpeg_available():
        capture = "ready (PipeWire)"
    elif desktop != "x11":
        from linktolinux.services.portal_display import portal_monitor_available

        if portal_monitor_available():
            capture = "ready (desktop portal)"
        else:
            capture = "desktop portal cannot share the screen"
    elif _module_available("mss"):
        capture = "ready"
    else:
        capture = "missing screen capture"
    encoders: list[str] = []
    if _gst_element("x264enc") or _gst_element("openh264enc"):
        encoders.append("H.264 (software)")
    if _gst_element("vah264enc") or _gst_element("vaapih264enc"):
        encoders.append("H.264 (VA-API)")
    if _gst_element("nvh264enc"):
        encoders.append("H.264 (NVENC)")
    audio = _has_audio()
    reason = ""
    if not encoders:
        encoders = []
        reason = "No H.264 encoder was found. Install GStreamer ugly plugins or the VA-API plugin."
    return DesktopCapabilities(
        desktop=desktop,
        session_type=session_type,
        virtual_display=virtual,
        capture=capture,
        hardware_encode=encoders,
        audio=audio,
        reason=reason,
    )


def _module_available(name: str) -> bool:
    import importlib.util

    return importlib.util.find_spec(name) is not None


def _gst_element(name: str) -> bool:
    gst_inspect = shutil.which("gst-inspect-1.0")
    if gst_inspect is None:
        return False
    try:
        import subprocess

        done = subprocess.run([gst_inspect, name], capture_output=True, timeout=5, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return False
    return done.returncode == 0


def _has_audio() -> bool:
    return all(shutil.which(tool) for tool in ("pw-record", "parec", "ffmpeg")) or bool(
        shutil.which("parec") or shutil.which("pw-record") or shutil.which("pactl")
    )


@dataclass
class DisplaySession:
    mode: str = "extend"
    state: str = "idle"
    message: str = ""
    started_at: float = 0.0
    paused: bool = False
    error: str = ""


class LinkDisplayController:
    """Coordinates Link Display state, settings and measured statistics."""

    def __init__(
        self,
        prefs: DisplayPreferences | None = None,
        on_change: Callable[[], None] | None = None,
    ) -> None:
        self._lock = threading.Lock()
        self.prefs = (prefs or DisplayPreferences()).validated()
        self.on_change = on_change
        self.session = DisplaySession(mode=self.prefs.mode)
        self.stats = DisplayStats()
        self.phone_capabilities: dict = {}
        self._capabilities: DesktopCapabilities | None = None
        self._saved_layout: dict | None = None

    @property
    def capabilities(self) -> DesktopCapabilities:
        if self._capabilities is None:
            self._capabilities = detect_capabilities()
        return self._capabilities

    def refresh_capabilities(self) -> DesktopCapabilities:
        self._capabilities = detect_capabilities()
        return self._capabilities

    def set_preferences(self, prefs: DisplayPreferences) -> DisplayPreferences:
        with self._lock:
            self.prefs = prefs.validated()
            changed = self.prefs.mode != self.session.mode and self.session.state == "idle"
            if changed:
                self.session.mode = self.prefs.mode
            value = self.prefs
        self._notify()
        return value

    def update_phone_capabilities(self, status: dict) -> None:
        caps = {}
        for key in ("model", "android_version", "wifi_connected", "screen_share_active", "screen_share_active"):
            if key in status:
                caps[key] = status[key]
        caps["h264"] = True  # The bundled phone encoder always supports AVC.
        caps["audio"] = True
        with self._lock:
            self.phone_capabilities = caps

    def set_state(self, state: str, message: str = "", error: str = "") -> None:
        with self._lock:
            if self.session.state != state or message:
                self.session.state = state
                self.session.message = message
                self.session.error = error
                if state == "connected":
                    if not self.session.started_at:
                        self.session.started_at = time.monotonic()
                elif state in {"idle", "disconnecting", "error"}:
                    self.session.started_at = 0.0
                    self.session.paused = False
            self.session.mode = self.prefs.mode
        self._notify()

    def set_paused(self, paused: bool) -> None:
        with self._lock:
            self.session.paused = bool(paused)
        self._notify()

    def begin(self, mode: str | None = None) -> DisplayPreferences:
        """Move to connecting and reset counters for a new session."""
        with self._lock:
            if mode and mode in MODES:
                self.prefs = replace(self.prefs, mode=mode).validated()
            self.session = DisplaySession(mode=self.prefs.mode, state="connecting", message="Starting session…")
            self.stats.reset()
            self.stats.codec = ""
            self.stats.encoder = ""
            value = self.prefs
        self._notify()
        return value

    def end(self, message: str = "Session ended.") -> None:
        with self._lock:
            self.session.state = "idle"
            self.session.message = message
            self.session.started_at = 0.0
            self.session.paused = False
            self.session.error = ""
        self._notify()

    def fail(self, message: str) -> None:
        with self._lock:
            self.session.state = "error"
            self.session.message = message
            self.session.error = message
            self.session.started_at = 0.0
        self._notify()

    def mark_frame(self, size: int, width: int = 0, height: int = 0) -> None:
        self.stats.mark_frame(size, width, height)
        with self._lock:
            if self.session.state == "connecting":
                self.session.state = "connected"
                self.session.started_at = self.session.started_at or time.monotonic()
                self.session.message = "Streaming."
            elif self.session.state == "reconnecting":
                self.session.state = "connected"
                self.session.message = "Reconnected."

    def mark_dropped(self) -> None:
        self.stats.mark_dropped()

    def mark_event(self, event: dict) -> None:
        if event.get("kind") == "control.error":
            message = event.get("message")
            if isinstance(message, str) and message:
                with self._lock:
                    self.session.message = message[:200]
            return
        if event.get("kind") == "stream.stats":
            self.stats.mark_event(event)
            with self._lock:
                if self.session.state == "connecting":
                    self.session.state = "connected"
                    self.session.started_at = self.session.started_at or time.monotonic()
                    self.session.message = "Streaming."

    def mark_round_trip(self, milliseconds: float) -> None:
        self.stats.mark_round_trip(milliseconds)

    def remember_layout(self) -> None:
        with self._lock:
            self._saved_layout = {
                "width": self.prefs.width,
                "height": self.prefs.height,
                "fps": self.prefs.fps,
                "scale": self.prefs.scale,
                "side": self.prefs.side,
                "orientation": self.prefs.orientation,
                "primary": self.prefs.primary,
            }

    def revert_layout(self) -> DisplayPreferences | None:
        with self._lock:
            if self._saved_layout is None:
                return None
            self.prefs = replace(self.prefs, **self._saved_layout).validated()
            value = self.prefs
        self._notify()
        return value

    def snapshot(self) -> dict:
        with self._lock:
            prefs = self.prefs
            session = replace(self.session)
        capabilities = self.capabilities
        stats = self.stats.snapshot()
        duration = 0
        paused = session.paused
        if session.started_at:
            duration = max(0, int(time.monotonic() - session.started_at))
        return {
            "prefs": prefs,
            "session": {
                "mode": session.mode,
                "state": session.state,
                "message": session.message,
                "error": session.error,
                "paused": paused,
                "duration_seconds": duration,
            },
            "stats": stats,
            "capabilities": capabilities,
            "phone": dict(self.phone_capabilities),
            "configuration": prefs.as_configuration(),
        }

    def _notify(self) -> None:
        if self.on_change is not None:
            try:
                self.on_change()
            except Exception:
                pass
