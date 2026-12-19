"""Screen capture and virtual monitors through the desktop portal.

GNOME has its own Mutter path. Other Wayland desktops, including KDE Plasma,
can share a monitor or add a virtual one through
``org.freedesktop.portal.ScreenCast``. The portal may ask the user to allow
the share the first time. This module does not open a VNC port.
"""

from __future__ import annotations

import os
import secrets
import threading
import time
from typing import Any

PORTAL = "org.freedesktop.portal.Desktop"
PORTAL_PATH = "/org/freedesktop/portal/desktop"
SCREENCAST = "org.freedesktop.portal.ScreenCast"
REQUEST = "org.freedesktop.portal.Request"
SESSION = "org.freedesktop.portal.Session"

SOURCE_MONITOR = 1
SOURCE_VIRTUAL = 4


def portal_source_types() -> int:
    try:
        import gi

        gi.require_version("Gio", "2.0")
        from gi.repository import Gio, GLib
    except (ImportError, ValueError):
        return 0
    try:
        proxy = Gio.DBusProxy.new_for_bus_sync(
            Gio.BusType.SESSION,
            Gio.DBusProxyFlags.NONE,
            None,
            PORTAL,
            PORTAL_PATH,
            "org.freedesktop.DBus.Properties",
            None,
        )
        value = proxy.call_sync(
            "Get",
            GLib.Variant("(ss)", (SCREENCAST, "AvailableSourceTypes")),
            Gio.DBusCallFlags.NONE,
            3000,
            None,
        )
        unpacked = value.unpack()[0]
        return int(unpacked)
    except Exception:
        return 0


def portal_virtual_available() -> bool:
    return bool(portal_source_types() & SOURCE_VIRTUAL)


def portal_monitor_available() -> bool:
    return bool(portal_source_types() & SOURCE_MONITOR)


class PortalCast:
    """One portal ScreenCast session that yields JPEG frames."""

    def __init__(self) -> None:
        self.output = ""
        self.geometry: tuple[int, int, int, int] | None = None
        self._session_path = ""
        self._pipeline = None
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self._lock = threading.Lock()
        self._jpeg = b""
        self._size = (0, 0)
        self._fd = -1

    def grab(self) -> tuple[bytes, int, int] | None:
        with self._lock:
            if not self._jpeg:
                return None
            return self._jpeg, self._size[0], self._size[1]

    def start_virtual(self, config: Any) -> tuple[bool, str]:
        width = int(config.width)
        height = int(config.height)
        if not portal_virtual_available():
            return False, "This desktop portal cannot add a virtual monitor."
        try:
            node, props = self._open(SOURCE_VIRTUAL)
            self._start_jpeg_pipeline(node, width, height, _quality(getattr(config, "profile", "Balanced")), fix_source_size=True)
        except Exception as error:
            self.stop()
            return False, _short(error)
        if not self._wait_for_frame():
            self.stop()
            return False, "The desktop portal opened a virtual monitor, but no frame arrived."
        stream_width, stream_height = _pair(props.get("size"), width, height)
        left, top = _pair(props.get("position"), 0, 0)
        self.output = str(props.get("mapping_id") or "Virtual")
        self.geometry = (left, top, stream_width, stream_height)
        return True, f"Added a virtual monitor at {stream_width}x{stream_height}+{left}+{top}."

    def start_monitor(self, width: int, height: int, profile: str) -> tuple[bool, str]:
        width = max(480, min(2560, int(width)))
        height = max(360, min(1600, int(height)))
        if not portal_monitor_available():
            return False, "This desktop portal cannot share the screen."
        try:
            node, _props = self._open(SOURCE_MONITOR)
            self._start_jpeg_pipeline(node, width, height, _quality(profile), fix_source_size=False)
        except Exception as error:
            self.stop()
            return False, _short(error)
        if not self._wait_for_frame():
            self.stop()
            return False, "The desktop portal started, but no screen frame arrived."
        self.output = "portal"
        return True, "Sharing this desktop through the desktop portal."

    def stop(self) -> None:
        self._stop.set()
        pipeline = self._pipeline
        self._pipeline = None
        if pipeline is not None:
            try:
                from gi.repository import Gst

                pipeline.set_state(Gst.State.NULL)
            except Exception:
                pass
        thread = self._thread
        if thread is not None and thread is not threading.current_thread():
            thread.join(timeout=2.0)
        self._thread = None
        session_path = self._session_path
        self._session_path = ""
        if session_path:
            try:
                _session_proxy(session_path).call_sync("Close", None, 0, 3000, None)
            except Exception:
                pass
        if self._fd >= 0:
            try:
                os.close(self._fd)
            except OSError:
                pass
            self._fd = -1
        with self._lock:
            self._jpeg = b""
            self._size = (0, 0)
        self.output = ""
        self.geometry = None

    def _open(self, source_type: int) -> tuple[int, dict]:
        from gi.repository import Gio, GLib

        created = _portal_request(
            "CreateSession",
            GLib.Variant("(a{sv})", ({
                "handle_token": GLib.Variant("s", _token()),
                "session_handle_token": GLib.Variant("s", _token()),
            },)),
        )
        session_path = str(created.get("session_handle", ""))
        if not session_path:
            raise RuntimeError("The desktop portal did not create a screen-cast session.")
        self._session_path = session_path
        _portal_request(
            "SelectSources",
            GLib.Variant("(oa{sv})", (session_path, {
                "handle_token": GLib.Variant("s", _token()),
                "types": GLib.Variant("u", int(source_type)),
                "multiple": GLib.Variant("b", False),
                "cursor_mode": GLib.Variant("u", 2),
            })),
        )
        started = _portal_request(
            "Start",
            GLib.Variant("(osa{sv})", (session_path, "", {
                "handle_token": GLib.Variant("s", _token()),
            })),
            timeout_ms=120000,
        )
        streams = started.get("streams") or []
        if not streams:
            raise RuntimeError("The desktop portal did not return a screen stream.")
        node_id, props = streams[0]
        proxy = _screencast_proxy()
        result, fd_list = proxy.call_with_unix_fd_list_sync(
            "OpenPipeWireRemote",
            GLib.Variant("(oa{sv})", (session_path, {})),
            Gio.DBusCallFlags.NONE,
            5000,
            None,
            None,
        )
        handle = int(result.unpack()[0])
        self._fd = int(fd_list.get(handle))
        return int(node_id), dict(props)

    def _start_jpeg_pipeline(self, node_id: int, width: int, height: int, quality: int, *, fix_source_size: bool) -> None:
        import gi

        gi.require_version("Gst", "1.0")
        from gi.repository import Gst

        Gst.init(None)
        source = f"pipewiresrc fd={int(self._fd)} path={int(node_id)} do-timestamp=true ! "
        if fix_source_size:
            launch = (
                source
                + f"video/x-raw,width={int(width)},height={int(height)} ! "
                + f"videoconvert ! jpegenc quality={int(quality)} ! "
                + "appsink name=sink max-buffers=1 drop=true sync=false"
            )
        else:
            launch = (
                source
                + "videoconvert ! videoscale ! "
                + f"video/x-raw,width={int(width)},height={int(height)} ! "
                + f"jpegenc quality={int(quality)} ! "
                + "appsink name=sink max-buffers=1 drop=true sync=false"
            )
        pipeline = Gst.parse_launch(launch)
        sink = pipeline.get_by_name("sink")
        self._pipeline = pipeline
        self._stop.clear()

        def pull() -> None:
            pipeline.set_state(Gst.State.PLAYING)
            while not self._stop.is_set():
                sample = sink.emit("try-pull-sample", 500 * Gst.MSECOND)
                if sample is None:
                    continue
                buffer = sample.get_buffer()
                success, info = buffer.map(Gst.MapFlags.READ)
                if not success:
                    continue
                try:
                    payload = bytes(info.data)
                finally:
                    buffer.unmap(info)
                if len(payload) < 4 or not payload.startswith(b"\xff\xd8") or not payload.endswith(b"\xff\xd9"):
                    continue
                with self._lock:
                    self._jpeg = payload
                    self._size = (width, height)
            pipeline.set_state(Gst.State.NULL)

        self._thread = threading.Thread(target=pull, name="linktolinux-portal-cast", daemon=True)
        self._thread.start()

    def _wait_for_frame(self) -> bool:
        deadline = time.monotonic() + 8.0
        while time.monotonic() < deadline:
            if self.grab() is not None:
                return True
            time.sleep(0.05)
        return False


def _portal_request(method: str, parameters: Any, timeout_ms: int = 15000) -> dict:
    from gi.repository import Gio, GLib

    bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
    token = None
    # The request path is derived from the handle_token already inside parameters.
    unpacked = parameters.unpack()
    options = unpacked[-1]
    token = str(options.get("handle_token", ""))
    sender = bus.get_unique_name()[1:].replace(".", "_")
    request_path = f"/org/freedesktop/portal/desktop/request/{sender}/{token}"
    done = threading.Event()
    outcome: dict[str, Any] = {"response": 2, "results": {}}

    def on_signal(_connection, _sender, _path, _iface, _signal, params) -> None:
        response, results = params.unpack()
        outcome["response"] = int(response)
        outcome["results"] = dict(results)
        done.set()

    subscription = bus.signal_subscribe(
        PORTAL,
        REQUEST,
        "Response",
        request_path,
        None,
        Gio.DBusSignalFlags.NONE,
        on_signal,
    )
    try:
        _screencast_proxy().call_sync(method, parameters, Gio.DBusCallFlags.NONE, timeout_ms, None)
        context = GLib.MainContext.default()
        deadline = time.monotonic() + (timeout_ms / 1000.0)
        while time.monotonic() < deadline and not done.is_set():
            while context.pending():
                context.iteration(False)
            done.wait(0.05)
    finally:
        bus.signal_unsubscribe(subscription)
    if not done.is_set():
        raise RuntimeError("The desktop portal did not answer the screen-cast request.")
    if outcome["response"] != 0:
        raise RuntimeError("The desktop portal screen share was cancelled or refused.")
    return outcome["results"]


def _screencast_proxy() -> Any:
    from gi.repository import Gio

    return Gio.DBusProxy.new_for_bus_sync(
        Gio.BusType.SESSION,
        Gio.DBusProxyFlags.NONE,
        None,
        PORTAL,
        PORTAL_PATH,
        SCREENCAST,
        None,
    )


def _session_proxy(path: str) -> Any:
    from gi.repository import Gio

    return Gio.DBusProxy.new_for_bus_sync(
        Gio.BusType.SESSION,
        Gio.DBusProxyFlags.NONE,
        None,
        PORTAL,
        path,
        SESSION,
        None,
    )


def _token() -> str:
    return "l2l" + secrets.token_hex(8)


def _pair(value: object, fallback_a: int, fallback_b: int) -> tuple[int, int]:
    if isinstance(value, (tuple, list)) and len(value) == 2:
        try:
            return int(value[0]), int(value[1])
        except (TypeError, ValueError):
            pass
    return fallback_a, fallback_b


def _quality(profile: str) -> int:
    return {"Battery Saver": 55, "Balanced": 68, "High Quality": 78, "Ultra": 84}.get(profile, 68)


def _short(error: Exception) -> str:
    text = str(error).strip().replace("\n", " ")
    return text[:240] or "The desktop portal screen share failed."
