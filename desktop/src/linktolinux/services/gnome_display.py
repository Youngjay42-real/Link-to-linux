"""GNOME Wayland virtual monitor and screen capture.

GNOME Shell exposes a real extra monitor through Mutter's private screen-cast
API. ``RecordVirtual`` only becomes a monitor the desktop can place windows on
after a PipeWire client connects and fixes the stream size. Stopping the
session removes that monitor.

This was checked on GNOME Shell 50.1 (Ubuntu Wayland): the new output is named
``Meta-0``, windows can be placed on it, and ``Stop`` returns the previous
layout. Making that output the primary display restarted the shell, so this
module never asks for that.

Negative monitor coordinates are rejected. Placing the phone to the left or
above the built-in display shifts the existing monitors instead.
"""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass

BUS = "org.gnome.Mutter.ScreenCast"
DISPLAY_BUS = "org.gnome.Mutter.DisplayConfig"
VIRTUAL_PREFIXES = ("Meta-", "Virtual-")


@dataclass(frozen=True)
class LogicalMonitor:
    x: int
    y: int
    scale: float
    transform: int
    primary: bool
    connector: str
    mode: str
    pixel_width: int
    pixel_height: int

    def logical_size(self) -> tuple[int, int]:
        width = max(1, int(round(self.pixel_width / self.scale)))
        height = max(1, int(round(self.pixel_height / self.scale)))
        if self.transform in {1, 3}:
            return height, width
        return width, height


def snap_scale(requested: float, supported: list[float]) -> float:
    """Pick the closest scale the compositor actually lists for this mode."""
    choices = [float(value) for value in supported if float(value) > 0]
    if not choices:
        return 1.0
    return min(choices, key=lambda value: abs(value - float(requested)))


def arrange_monitors(
    physical: list[LogicalMonitor],
    *,
    side: str,
    pixel_width: int,
    pixel_height: int,
    scale: float,
    connector: str,
    mode: str,
) -> list[LogicalMonitor]:
    """Place a virtual monitor beside the current physical monitors.

    The virtual monitor is never primary. Left and top placements shift the
    physical monitors so every origin stays at or above zero.
    """
    if side not in {"left", "right", "top", "bottom"}:
        side = "right"
    scale = float(scale) if scale > 0 else 1.0
    virtual = LogicalMonitor(0, 0, scale, 0, False, connector, mode, pixel_width, pixel_height)
    virtual_width, virtual_height = virtual.logical_size()
    if not physical:
        return [virtual]
    min_x = min(monitor.x for monitor in physical)
    min_y = min(monitor.y for monitor in physical)
    shifted = list(physical)
    if side == "left":
        shifted = [_shift(monitor, virtual_width, 0) for monitor in physical]
        origin = (min_x, min_y)
    elif side == "top":
        shifted = [_shift(monitor, 0, virtual_height) for monitor in physical]
        origin = (min_x, min_y)
    elif side == "bottom":
        bottom = max(monitor.y + monitor.logical_size()[1] for monitor in physical)
        origin = (min_x, bottom)
    else:
        right = max(monitor.x + monitor.logical_size()[0] for monitor in physical)
        origin = (right, min_y)
    placed = LogicalMonitor(
        origin[0], origin[1], scale, 0, False, connector, mode, pixel_width, pixel_height,
    )
    return [*shifted, placed]


def mutter_screencast_available() -> bool:
    """True when this session's Mutter screen-cast service answers."""
    try:
        proxy = _proxy(BUS, "/org/gnome/Mutter/ScreenCast", BUS)
    except Exception:
        return False
    version = proxy.get_cached_property("Version")
    return version is not None


def pipewire_jpeg_available() -> bool:
    try:
        import gi

        gi.require_version("Gst", "1.0")
        from gi.repository import Gst

        Gst.init(None)
    except Exception:
        return False
    return bool(Gst.ElementFactory.find("pipewiresrc") and Gst.ElementFactory.find("jpegenc"))


class GnomeCast:
    """One Mutter screen-cast stream kept alive for the display session."""

    def __init__(self) -> None:
        self.output = ""
        self.geometry: tuple[int, int, int, int] | None = None
        self._saved: list[LogicalMonitor] = []
        self._session_path = ""
        self._node_id: int | None = None
        self._jpeg = b""
        self._size = (0, 0)
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._pipeline = None

    def grab(self) -> tuple[bytes, int, int] | None:
        with self._lock:
            if not self._jpeg or self._size[0] <= 0:
                return None
            return self._jpeg, self._size[0], self._size[1]

    def start_virtual(self, config) -> tuple[bool, str]:
        config = config.validated()
        quality = _jpeg_quality(config.profile)
        try:
            self._saved = _physical_monitors()
            node = self._open_stream("virtual")
            self._start_jpeg_pipeline(node, config.width, config.height, quality, fix_source_size=True)
            output, geometry, mode, scales = _wait_for_virtual(config.width, config.height)
        except Exception as error:
            self.stop()
            return False, _short(error)
        self.output = output
        self.geometry = geometry
        scale = snap_scale(config.scale, scales)
        notes: list[str] = []
        if abs(scale - config.scale) > 0.02:
            notes.append(f"GNOME does not offer {config.scale:g}x on this monitor, so the scale is {scale:g}x.")
        if config.primary:
            notes.append(
                "This GNOME session cannot make the virtual monitor the primary display. "
                "The built-in display stays primary."
            )
        try:
            placed = arrange_monitors(
                self._saved,
                side=config.side,
                pixel_width=config.width,
                pixel_height=config.height,
                scale=scale,
                connector=output,
                mode=mode,
            )
            if _layout_changed(_parse_monitors(_state()), placed):
                _apply_layout(placed)
                self.geometry = _geometry_of(output) or geometry
        except Exception as error:
            notes.append(f"The monitor was added, but GNOME kept its default position ({_short(error)}).")
        message = f"Added GNOME virtual monitor {output}."
        if notes:
            message = f"{message} {' '.join(notes)}"
        return True, message

    def start_monitor(self, width: int, height: int, profile: str) -> tuple[bool, str]:
        width = max(480, min(2560, int(width)))
        height = max(360, min(1600, int(height)))
        try:
            connector = _primary_connector()
            node = self._open_stream("monitor", connector=connector)
            self._start_jpeg_pipeline(node, width, height, _jpeg_quality(profile), fix_source_size=False)
            self.output = connector
        except Exception as error:
            self.stop()
            return False, _short(error)
        deadline = time.monotonic() + 4.0
        while time.monotonic() < deadline:
            if self.grab() is not None:
                return True, f"Mirroring {connector}."
            time.sleep(0.05)
        self.stop()
        return False, f"GNOME opened {connector} but no frame arrived."

    def stop(self) -> None:
        self._stop.set()
        saved = self._saved
        session_path = self._session_path
        pipeline = self._pipeline
        self._pipeline = None
        self._session_path = ""
        self._saved = []
        self.output = ""
        self.geometry = None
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
        if session_path:
            try:
                session = _proxy(BUS, session_path, "org.gnome.Mutter.ScreenCast.Session")
                session.call_sync("Stop", None, 0, 3000, None)
            except Exception:
                pass
        if saved:
            try:
                _apply_layout(saved)
            except Exception:
                pass
        with self._lock:
            self._jpeg = b""
            self._size = (0, 0)

    def _open_stream(self, kind: str, connector: str = "") -> int:
        root = _proxy(BUS, "/org/gnome/Mutter/ScreenCast", BUS)
        from gi.repository import GLib

        session_path = root.call_sync(
            "CreateSession",
            GLib.Variant("(a{sv})", ({},)),
            0,
            5000,
            None,
        ).unpack()[0]
        self._session_path = session_path
        session = _proxy(BUS, session_path, "org.gnome.Mutter.ScreenCast.Session")
        props = {"cursor-mode": GLib.Variant("u", 1)}
        if kind == "virtual":
            stream_path = session.call_sync(
                "RecordVirtual",
                GLib.Variant("(a{sv})", (props,)),
                0,
                5000,
                None,
            ).unpack()[0]
        else:
            stream_path = session.call_sync(
                "RecordMonitor",
                GLib.Variant("(sa{sv})", (connector, props)),
                0,
                5000,
                None,
            ).unpack()[0]
        node: dict[str, int | None] = {"id": None}
        ready = threading.Event()

        def on_signal(_connection, _sender, _path, _iface, signal, params) -> None:
            if signal == "PipeWireStreamAdded":
                node["id"] = int(params.unpack()[0])
                ready.set()

        bus = _session_bus()
        bus.signal_subscribe(
            BUS,
            "org.gnome.Mutter.ScreenCast.Stream",
            "PipeWireStreamAdded",
            stream_path,
            None,
            0,
            on_signal,
        )
        session.call_sync("Start", None, 0, 5000, None)
        from gi.repository import GLib

        context = GLib.MainContext.default()
        deadline = time.monotonic() + 5.0
        while time.monotonic() < deadline and not ready.is_set():
            while context.pending():
                context.iteration(False)
            ready.wait(0.05)
        if node["id"] is None:
            raise RuntimeError("GNOME did not provide a PipeWire stream for the display.")
        self._node_id = int(node["id"])
        return int(node["id"])

    def _start_jpeg_pipeline(
        self,
        node_id: int,
        width: int,
        height: int,
        quality: int,
        *,
        fix_source_size: bool,
    ) -> None:
        import gi

        gi.require_version("Gst", "1.0")
        from gi.repository import Gst

        Gst.init(None)
        if fix_source_size:
            launch = (
                f"pipewiresrc path={int(node_id)} do-timestamp=true ! "
                f"video/x-raw,width={int(width)},height={int(height)} ! "
                f"videoconvert ! jpegenc quality={int(quality)} ! "
                "appsink name=sink max-buffers=1 drop=true sync=false"
            )
        else:
            launch = (
                f"pipewiresrc path={int(node_id)} do-timestamp=true ! "
                "videoconvert ! videoscale ! "
                f"video/x-raw,width={int(width)},height={int(height)} ! "
                f"jpegenc quality={int(quality)} ! "
                "appsink name=sink max-buffers=1 drop=true sync=false"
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

        self._thread = threading.Thread(target=pull, name="linktolinux-gnome-cast", daemon=True)
        self._thread.start()


def _shift(monitor: LogicalMonitor, dx: int, dy: int) -> LogicalMonitor:
    return LogicalMonitor(
        monitor.x + dx,
        monitor.y + dy,
        monitor.scale,
        monitor.transform,
        monitor.primary,
        monitor.connector,
        monitor.mode,
        monitor.pixel_width,
        monitor.pixel_height,
    )


def _layout_changed(current: list[LogicalMonitor], placed: list[LogicalMonitor]) -> bool:
    current_key = {(item.connector, item.x, item.y, round(item.scale, 3), item.transform) for item in current}
    placed_key = {(item.connector, item.x, item.y, round(item.scale, 3), item.transform) for item in placed}
    return current_key != placed_key


def _jpeg_quality(profile: str) -> int:
    return {"Battery Saver": 55, "Balanced": 68, "High Quality": 78, "Ultra": 84}.get(profile, 68)


def _short(error: Exception) -> str:
    text = str(error).strip().replace("\n", " ")
    if "GDBus.Error:" in text:
        text = text.split("GDBus.Error:", 1)[1].strip()
    return text[:220] or error.__class__.__name__


def _session_bus():
    from gi.repository import Gio

    return Gio.bus_get_sync(Gio.BusType.SESSION, None)


def _proxy(name: str, path: str, interface: str):
    from gi.repository import Gio

    return Gio.DBusProxy.new_sync(
        _session_bus(),
        Gio.DBusProxyFlags.NONE,
        None,
        name,
        path,
        interface,
        None,
    )


def _display_proxy():
    return _proxy(DISPLAY_BUS, "/org/gnome/Mutter/DisplayConfig", DISPLAY_BUS)


def _state():
    return _display_proxy().call_sync("GetCurrentState", None, 0, 5000, None).unpack()


def _parse_monitors(state) -> list[LogicalMonitor]:
    _serial, monitors, logical, _props = state
    modes: dict[str, tuple[str, int, int, list[float]]] = {}
    for monitor in monitors:
        spec, mode_list, _monitor_props = monitor
        connector = spec[0]
        chosen = None
        for mode in mode_list:
            mode_id, width, height = mode[0], int(mode[1]), int(mode[2])
            scales = [float(value) for value in mode[5]] if len(mode) > 5 else [1.0]
            current = isinstance(mode[6], dict) and mode[6].get("is-current") is True if len(mode) > 6 else False
            if chosen is None or current:
                chosen = (mode_id, width, height, scales)
            if current:
                break
        if chosen is not None:
            modes[connector] = chosen
    parsed: list[LogicalMonitor] = []
    for item in logical:
        x, y, scale, transform, primary, specs = item[:6]
        if not specs:
            continue
        connector = specs[0][0]
        mode = modes.get(connector)
        if mode is None:
            continue
        parsed.append(
            LogicalMonitor(
                int(x),
                int(y),
                float(scale),
                int(transform),
                bool(primary),
                connector,
                mode[0],
                mode[1],
                mode[2],
            )
        )
    return parsed


def _physical_monitors() -> list[LogicalMonitor]:
    return [monitor for monitor in _parse_monitors(_state()) if not _is_virtual_name(monitor.connector)]


def _is_virtual_name(name: str) -> bool:
    return name.startswith(VIRTUAL_PREFIXES)


def _primary_connector() -> str:
    monitors = _physical_monitors()
    for monitor in monitors:
        if monitor.primary:
            return monitor.connector
    if not monitors:
        raise RuntimeError("GNOME did not report a physical monitor to mirror.")
    return monitors[0].connector


def _wait_for_virtual(width: int, height: int) -> tuple[str, tuple[int, int, int, int], str, list[float]]:
    deadline = time.monotonic() + 5.0
    while time.monotonic() < deadline:
        state = _state()
        for monitor in state[1]:
            spec, mode_list, _props = monitor
            name = spec[0]
            if not _is_virtual_name(name):
                continue
            mode_id, mode_width, mode_height, scales = mode_list[0][0], int(mode_list[0][1]), int(mode_list[0][2]), list(mode_list[0][5])
            if mode_width != width or mode_height != height:
                continue
            for logical in state[2]:
                if logical[5] and logical[5][0][0] == name:
                    return name, (int(logical[0]), int(logical[1]), mode_width, mode_height), mode_id, [float(value) for value in scales]
        time.sleep(0.1)
    raise RuntimeError(
        "GNOME did not add a virtual monitor. The PipeWire stream connected, but no Meta-* output appeared."
    )


def _geometry_of(connector: str) -> tuple[int, int, int, int] | None:
    for monitor in _parse_monitors(_state()):
        if monitor.connector == connector:
            _width, _height = monitor.pixel_width, monitor.pixel_height
            return (monitor.x, monitor.y, monitor.pixel_width, monitor.pixel_height)
    return None


def _apply_layout(monitors: list[LogicalMonitor]) -> None:
    from gi.repository import GLib

    serial = _state()[0]
    entries = [
        (
            int(monitor.x),
            int(monitor.y),
            float(monitor.scale),
            int(monitor.transform),
            bool(monitor.primary),
            [(monitor.connector, monitor.mode, {})],
        )
        for monitor in monitors
    ]
    _display_proxy().call_sync(
        "ApplyMonitorsConfig",
        GLib.Variant("(uua(iiduba(ssa{sv}))a{sv})", (int(serial), 1, entries, {})),
        0,
        5000,
        None,
    )
