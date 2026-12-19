"""Adds a real second monitor on Linux for the extend-to-phone mode.

A normal desktop app cannot add a monitor by itself on every system. The
routes that work without root are:

* GNOME Wayland: Mutter ``RecordVirtual``, which adds a ``Meta-*`` output
  once a PipeWire client fixes its size. The same stream is what the phone
  sees. This is a separate monitor, not a mirror of the built-in display.
* Hyprland: `hyprctl output create headless` plus a monitor rule.
* sway: `swaymsg create_output` plus `swaymsg output`.
* X11 with Xorg "VirtualHeads", or an output that accepts a new mode.
* A wlroots compositor that already exposes a headless output (wlr-randr).

KDE Plasma on Wayland and other desktops that expose the ScreenCast portal
can add a virtual monitor through that portal. The portal may ask once for
permission.

The monitor is placed to the right of the primary output, or to the left when
asked. `stop()` turns it off again and restores the previous layout.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from dataclasses import dataclass

WIDTH = 1280
HEIGHT = 800
HEADLESS_NAME = "LINK-1"
OUTPUT_PATTERN = re.compile(r"^(VIRTUAL\d*|HEADLESS-?[\w-]*)\s+(connected|disconnected)\b", re.MULTILINE)
GEOMETRY_PATTERN = re.compile(r"^(\S+)\s+connected.*?\b(\d+)x(\d+)\+(-?\d+)\+(-?\d+)", re.MULTILINE)
XRANDR_OUTPUT_PATTERN = re.compile(r"^(\S+)\s+connected\b", re.MULTILINE)
SWAY_CREATED_PATTERN = re.compile(r"HEADLESS-\d+")


@dataclass
class ExtendResult:
    ok: bool
    message: str
    geometry: tuple[int, int, int, int] | None = None


@dataclass(frozen=True)
class DisplayConfig:
    """User-selected virtual monitor configuration."""

    width: int = WIDTH
    height: int = HEIGHT
    refresh_rate: int = 60
    scale: float = 1.0
    side: str = "right"
    orientation: str = "landscape"
    primary: bool = False
    profile: str = "Balanced"

    def validated(self) -> "DisplayConfig":
        width = max(480, min(2560, int(self.width)))
        height = max(360, min(1600, int(self.height)))
        refresh = max(15, min(60, int(self.refresh_rate)))
        scale = min(2.0, max(0.75, float(self.scale)))
        side = self.side if self.side in {"left", "right", "top", "bottom"} else "right"
        orientation = self.orientation if self.orientation in {"landscape", "portrait"} else "landscape"
        if orientation == "portrait" and width > height:
            width, height = height, width
        elif orientation == "landscape" and height > width:
            width, height = height, width
        return DisplayConfig(width, height, refresh, scale, side, orientation, bool(self.primary), self.profile[:40])

    @property
    def transform(self) -> str:
        return "90" if self.orientation == "portrait" else "normal"


DISPLAY_PROFILES: dict[str, DisplayConfig] = {
    "Battery Saver": DisplayConfig(854, 480, 24, profile="Battery Saver"),
    "Balanced": DisplayConfig(1280, 720, 30, profile="Balanced"),
    "High Quality": DisplayConfig(1920, 1080, 60, profile="High Quality"),
    "Ultra": DisplayConfig(2560, 1440, 60, profile="Ultra"),
}


class VirtualDisplayManager:
    """Keeps the state of the virtual monitor this app created."""

    def __init__(self) -> None:
        self.output = ""
        self._geometry: tuple[int, int, int, int] | None = None
        self._backend = ""
        self._created = False
        self._gnome = None
        self.config = DisplayConfig()

    def region(self) -> tuple[int, int, int, int] | None:
        """Return (left, top, width, height) of the second monitor, if any."""
        return self._geometry

    @property
    def backend(self) -> str:
        return self._backend

    def grab_jpeg(self) -> tuple[bytes, int, int] | None:
        """Latest JPEG from a GNOME or portal virtual monitor, or None."""
        gnome = self._gnome
        if gnome is None:
            return None
        return gnome.grab()

    @property
    def active(self) -> bool:
        return self._geometry is not None

    def describe(self) -> str:
        if self._geometry is not None:
            left, top, width, height = self._geometry
            return f"The second monitor {self.output} is at {width}x{height}+{left}+{top}."
        return f"This desktop cannot add a monitor. {self._unsupported_reason()}"

    def start(self, side: str = "right", config: DisplayConfig | None = None) -> ExtendResult:
        if self._geometry is not None:
            return ExtendResult(True, "The second monitor is already on.", self._geometry)
        self.config = (config or DisplayConfig(side=side)).validated()
        desktop = detect_desktop()
        if desktop == "gnome":
            return self._start_gnome(self.config)
        if desktop == "hyprland":
            return self._start_hyprland(self.config)
        if desktop == "sway":
            return self._start_sway(self.config)
        if desktop == "x11":
            return self._start_x11(self.config)
        if desktop == "kde":
            return self._start_portal(self.config)
        if desktop == "wayland":
            started = self._start_wayland(self.config)
            if started.ok:
                return started
            return self._start_portal(self.config)
        if desktop == "niri":
            return self._start_portal(self.config)
        return ExtendResult(False, self._unsupported_reason())

    def stop(self) -> None:
        output = self.output
        backend = self._backend
        created = self._created
        gnome = self._gnome
        self.output = ""
        self._geometry = None
        self._backend = ""
        self._created = False
        self._gnome = None
        if gnome is not None:
            try:
                gnome.stop()
            except Exception:
                pass
        if not output or backend in {"gnome", "portal"}:
            return
        if backend == "hyprland":
            _remove_hyprland(output, created)
        elif backend == "sway":
            _run(["swaymsg", "output", output, "unplug" if created else "disable"])
        elif backend == "x11":
            _run(["xrandr", "--output", output, "--off"])
        elif backend == "wayland":
            _run(["wlr-randr", "--output", output, "--off"])

    def _unsupported_reason(self) -> str:
        desktop = detect_desktop()
        if desktop == "gnome":
            return (
                "This GNOME session did not add a virtual monitor. Mutter's screen-cast "
                "service has to be running in the same user session."
            )
        if desktop == "kde":
            return (
                "KDE Plasma did not add a virtual monitor. The desktop portal has to "
                "allow screen sharing, and Plasma has to offer a virtual ScreenCast source."
            )
        if desktop == "niri":
            return (
                "niri needs a spare output for this. Enable a vkms Virtual-* output "
                "in the niri config, then try again."
            )
        if desktop == "wayland":
            import os

            current = os.environ.get("XDG_CURRENT_DESKTOP", "this Wayland desktop")
            return (
                f"{current} has no headless output this app can turn on. "
                "Extend works on GNOME Wayland, Hyprland, sway, and on X11 "
                "(XFCE, Cinnamon, MATE, Budgie, LXQt, and Xorg sessions of GNOME or KDE) "
                "when the X server has a virtual output."
            )
        if shutil.which("xrandr") is None:
            return "xrandr is not installed, so this desktop cannot add a virtual monitor."
        return "No free virtual output was found on this X11 display."

    # -- GNOME ----------------------------------------------------------------

    def _start_portal(self, config: DisplayConfig) -> ExtendResult:
        from linktolinux.services.portal_display import PortalCast, portal_virtual_available

        if not portal_virtual_available():
            return ExtendResult(False, self._unsupported_reason())
        cast = PortalCast()
        ok, message = cast.start_virtual(config)
        if not ok or cast.geometry is None:
            cast.stop()
            return ExtendResult(False, message or self._unsupported_reason())
        self._gnome = cast
        self.output = cast.output or "Virtual"
        self._backend = "portal"
        self._created = True
        self._geometry = cast.geometry
        return ExtendResult(True, message, cast.geometry)

    def _start_gnome(self, config: DisplayConfig) -> ExtendResult:
        from linktolinux.services.gnome_display import GnomeCast, mutter_screencast_available, pipewire_jpeg_available

        if not mutter_screencast_available():
            return ExtendResult(False, self._unsupported_reason())
        if not pipewire_jpeg_available():
            return ExtendResult(
                False,
                "GNOME can add a monitor, but PipeWire JPEG capture is missing. "
                "Install gstreamer1.0-pipewire and the GStreamer good plugins.",
            )
        cast = GnomeCast()
        ok, message = cast.start_virtual(config)
        if not ok or cast.geometry is None:
            cast.stop()
            return ExtendResult(False, message or self._unsupported_reason())
        self._gnome = cast
        self.output = cast.output
        self._backend = "gnome"
        self._created = True
        self._geometry = cast.geometry
        return ExtendResult(True, message, cast.geometry)

    # -- Hyprland ---------------------------------------------------------

    def _start_hyprland(self, config: DisplayConfig) -> ExtendResult:
        if shutil.which("hyprctl") is None:
            return ExtendResult(False, "hyprctl is not installed, so Hyprland cannot be asked for a monitor.")
        listing = _run(["hyprctl", "-j", "monitors", "all"])
        if listing is None:
            return ExtendResult(False, "Hyprland did not answer hyprctl.")
        monitors = _json_list(listing)
        if monitors is None:
            return ExtendResult(False, "Hyprland returned a monitor list this app cannot read.")
        name = HEADLESS_NAME
        created = not any(_monitor_name(m) == name for m in monitors)
        if created and _run(["hyprctl", "output", "create", "headless", name]) is None:
            return ExtendResult(False, "Hyprland did not create a headless output.")
        primary = _pick_primary(monitors)
        left, top = _position(primary, config.side, config.width, config.height)
        rule = f"{name},{config.width}x{config.height}@{config.refresh_rate},{left}x{top},{config.scale}"
        if _run(["hyprctl", "keyword", "monitor", rule]) is None:
            _remove_hyprland(name, created)
            return ExtendResult(False, f"Hyprland refused the monitor rule for {name}.")
        if config.orientation == "portrait":
            _run(["hyprctl", "keyword", "monitor", f"{name},transform,1"])
        if config.primary:
            _run(["hyprctl", "dispatch", "focusmonitor", name])
        geometry = _hyprland_geometry(_run(["hyprctl", "-j", "monitors", "all"]) or "", name)
        if geometry is None:
            _remove_hyprland(name, created)
            return ExtendResult(False, f"Hyprland did not enable {name}.")
        self.output = name
        self._backend = "hyprland"
        self._created = created
        self._geometry = geometry
        return ExtendResult(True, f"Added the second monitor {name} at {geometry[0]}+{geometry[1]}.", geometry)

    # -- sway -------------------------------------------------------------

    def _start_sway(self, config: DisplayConfig) -> ExtendResult:
        if shutil.which("swaymsg") is None:
            return ExtendResult(False, "swaymsg is not installed, so sway cannot be asked for a monitor.")
        before = _run(["swaymsg", "-t", "get_outputs", "-r"])
        if before is None:
            return ExtendResult(False, "sway did not answer swaymsg.")
        known = {o.get("name") for o in (_json_list(before) or [])}
        if _run(["swaymsg", "create_output"]) is None:
            return ExtendResult(False, "sway did not create a headless output.")
        name = ""
        for _ in range(20):
            listing = _run(["swaymsg", "-t", "get_outputs", "-r"])
            for output in _json_list(listing or "") or []:
                candidate = output.get("name")
                if isinstance(candidate, str) and candidate not in known and SWAY_CREATED_PATTERN.fullmatch(candidate):
                    name = candidate
                    break
            if name:
                break
            _sleep(0.1)
        if not name:
            return ExtendResult(False, "sway created no new headless output.")
        primary = _pick_primary(_json_list(before) or [])
        left, top = _position(primary, config.side, config.width, config.height)
        configure = [
            "swaymsg", "output", name, "enable", "mode", "--custom",
            f"{config.width}x{config.height}@{config.refresh_rate}Hz",
            "position", str(left), str(top), "scale", str(config.scale),
            "transform", config.transform,
        ]
        if _run(configure) is None:
            _run(["swaymsg", "output", name, "unplug"])
            return ExtendResult(False, f"sway refused the settings for {name}.")
        geometry = _sway_geometry(_run(["swaymsg", "-t", "get_outputs", "-r"]) or "", name)
        if geometry is None:
            _run(["swaymsg", "output", name, "unplug"])
            return ExtendResult(False, f"sway did not enable {name}.")
        self.output = name
        self._backend = "sway"
        self._created = True
        self._geometry = geometry
        return ExtendResult(True, f"Added the second monitor {name} at {geometry[0]}+{geometry[1]}.", geometry)

    # -- X11 --------------------------------------------------------------

    def _start_x11(self, config: DisplayConfig) -> ExtendResult:
        if shutil.which("xrandr") is None:
            return ExtendResult(False, "xrandr is not installed on this desktop.")
        query = _run(["xrandr", "--query"])
        if query is None:
            return ExtendResult(False, "The X11 display did not answer xrandr.")
        candidates = list(dict.fromkeys(match.group(1) for match in OUTPUT_PATTERN.finditer(query)))
        if not candidates:
            return ExtendResult(
                False,
                "This X11 display has no virtual output. Add Option \"VirtualHeads\" "
                "\"1\" to the Xorg device section and log in again, then try once more.",
            )
        modeline = _modeline(query, config.width, config.height, config.refresh_rate)
        if modeline is None:
            return ExtendResult(False, "This desktop could not create a mode for the second monitor.")
        name, line = modeline
        primary = _primary_output(query)
        for output in candidates:
            if output == primary:
                continue
            _run(["xrandr", "--newmode", name, *line])
            _run(["xrandr", "--addmode", output, name])
            args = ["xrandr", "--output", output, "--mode", name, "--pos", "0x0"]
            if primary:
                relation = {"left": "--left-of", "right": "--right-of", "top": "--above", "bottom": "--below"}[config.side]
                args += [relation, primary]
            args += ["--rotate", "left" if config.orientation == "portrait" else "normal"]
            if config.primary:
                args += ["--primary"]
            if _run(args) is None:
                continue
            geometry = _geometry_of(_run(["xrandr", "--query"]) or "", output)
            if geometry is None:
                continue
            self.output = output
            self._backend = "x11"
            self._created = True
            self._geometry = geometry
            return ExtendResult(
                True,
                f"Added the second monitor {output} at {geometry[0]}+{geometry[1]}.",
                geometry,
            )
        return ExtendResult(
            False,
            "The X11 driver refused to enable a virtual output. Load the evdi or vkms "
            "kernel module, or set up a virtual head, then try again.",
        )

    # -- other Wayland ----------------------------------------------------

    def _start_wayland(self, config: DisplayConfig) -> ExtendResult:
        if shutil.which("wlr-randr") is None:
            return ExtendResult(False, self._unsupported_reason())
        listing = _run(["wlr-randr"])
        if listing is None:
            return ExtendResult(False, "wlr-randr did not answer.")
        candidates = re.findall(r"^(\S*(?:HEADLESS|VIRTUAL)[-\w]*)", listing, re.MULTILINE)
        for output in dict.fromkeys(candidates):
            result = _run([
                "wlr-randr", "--output", output, "--on",
                "--mode", f"{config.width}x{config.height}@{config.refresh_rate}",
                "--scale", str(config.scale), "--transform", config.transform,
            ])
            if result is None:
                continue
            self.output = output
            self._backend = "wayland"
            self._created = True
            self._geometry = _geometry_of(listing, output) or (0, 0, config.width, config.height)
            return ExtendResult(
                True,
                f"Turned on the headless output {output} at {config.width}x{config.height}.",
                self._geometry,
            )
        return ExtendResult(False, self._unsupported_reason())


_MANAGER: VirtualDisplayManager | None = None


def get_virtual_display_manager() -> VirtualDisplayManager:
    global _MANAGER
    if _MANAGER is None:
        _MANAGER = VirtualDisplayManager()
    return _MANAGER


def detect_desktop() -> str:
    """Name the session used to add a monitor.

    X11 sessions share one path, including GNOME, KDE, XFCE, Cinnamon, MATE,
    Budgie and LXQt on Xorg. Wayland sessions are named separately because each
    compositor has its own way to add an output.
    """
    import os

    override = os.environ.get("LINKTOLINUX_DESKTOP", "").strip().lower()
    if override:
        return override
    if os.environ.get("NIRI_SOCKET"):
        return "niri"
    if os.environ.get("HYPRLAND_INSTANCE_SIGNATURE"):
        return "hyprland"
    if os.environ.get("SWAYSOCK"):
        return "sway"
    session = os.environ.get("XDG_SESSION_TYPE", "").lower()
    wayland = session == "wayland" or (
        bool(os.environ.get("WAYLAND_DISPLAY")) and session != "x11"
    )
    # XFCE, Cinnamon, MATE, Budgie, LXQt, and GNOME or KDE on Xorg all use xrandr.
    if not wayland:
        return "x11"
    name = os.environ.get("XDG_CURRENT_DESKTOP", "").lower()
    if "gnome" in name or name.strip() in {"ubuntu", "ubuntu:gnome"}:
        return "gnome"
    if "kde" in name or "plasma" in name:
        return "kde"
    return "wayland"


def _run(args: list[str]) -> str | None:
    if shutil.which(args[0]) is None:
        return None
    try:
        done = subprocess.run(args, capture_output=True, text=True, timeout=10, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return None
    if done.returncode != 0:
        return None
    return done.stdout


def _sleep(seconds: float) -> None:
    import time

    time.sleep(seconds)


def _json_list(text: str) -> list[dict] | None:
    try:
        value = json.loads(text)
    except (TypeError, ValueError):
        return None
    if not isinstance(value, list):
        return None
    return [item for item in value if isinstance(item, dict)]


def _monitor_name(monitor: dict) -> str:
    name = monitor.get("name")
    return name if isinstance(name, str) else ""


def _pick_primary(monitors: list[dict]) -> tuple[int, int, int, int] | None:
    """Geometry of the focused real monitor, else the first real one."""
    usable: list[tuple[dict, tuple[int, int, int, int]]] = []
    for monitor in monitors:
        geometry = _monitor_geometry(monitor)
        if geometry is None:
            continue
        usable.append((monitor, geometry))
    if not usable:
        return None
    for monitor, geometry in usable:
        if monitor.get("focused") is True and not _is_virtual(_monitor_name(monitor)):
            return geometry
    for monitor, geometry in usable:
        if not _is_virtual(_monitor_name(monitor)):
            return geometry
    return usable[0][1]


def _is_virtual(name: str) -> bool:
    return name.startswith(("HEADLESS", "VIRTUAL", "LINK-", "Meta-"))


def _monitor_geometry(monitor: dict) -> tuple[int, int, int, int] | None:
    width = monitor.get("width")
    height = monitor.get("height")
    left = monitor.get("x", monitor.get("rect", {}).get("x") if isinstance(monitor.get("rect"), dict) else None)
    top = monitor.get("y", monitor.get("rect", {}).get("y") if isinstance(monitor.get("rect"), dict) else None)
    if isinstance(monitor.get("rect"), dict):
        width = monitor["rect"].get("width", width)
        height = monitor["rect"].get("height", height)
    if not all(isinstance(value, int) for value in (width, height, left, top)):
        return None
    if width <= 0 or height <= 0:
        return None
    if monitor.get("active") is False or monitor.get("disabled") is True:
        return None
    return (int(left), int(top), int(width), int(height))


def _hyprland_geometry(text: str, name: str) -> tuple[int, int, int, int] | None:
    for monitor in _json_list(text) or []:
        if _monitor_name(monitor) == name:
            return _monitor_geometry(monitor)
    return None


def _sway_geometry(text: str, name: str) -> tuple[int, int, int, int] | None:
    for output in _json_list(text) or []:
        if output.get("name") == name:
            return _monitor_geometry(output)
    return None


def _position(
    primary: tuple[int, int, int, int] | None,
    side: str,
    virtual_width: int = WIDTH,
    virtual_height: int = HEIGHT,
) -> tuple[int, int]:
    """Top-left corner for the new monitor beside the primary output."""
    if primary is None:
        return (0, 0)
    left, top, primary_width, primary_height = primary
    if side == "left":
        return (left - virtual_width, top)
    if side == "top":
        return (left, top - virtual_height)
    if side == "bottom":
        return (left, top + primary_height)
    return (left + primary_width, top)


def _remove_hyprland(name: str, created: bool) -> None:
    if created:
        _run(["hyprctl", "output", "remove", name])
    else:
        _run(["hyprctl", "keyword", "monitor", f"{name},disable"])


def _modeline(query: str, width: int = WIDTH, height: int = HEIGHT, refresh: int = 60) -> tuple[str, list[str]] | None:
    mode_name = f"{width}x{height}_{refresh}.00"
    cvt = shutil.which("cvt")
    if cvt is not None:
        text = _run([cvt, str(width), str(height), str(refresh)]) or ""
        match = re.search(r'Modeline "([^"]+)"\s+(.+)', text)
        if match:
            return match.group(1), match.group(2).split()
    if width == WIDTH and height == HEIGHT and refresh == 60 and mode_name not in query:
        # A widely accepted reduced blanking modeline for 1280x800 at 60 Hz.
        return mode_name, [
            "71.00", "1280", "1328", "1360", "1440", "800", "803", "809", "824",
            "-hsync", "+vsync",
        ]
    return None


def _primary_output(query: str) -> str:
    match = re.search(r"^(\S+)\s+connected\s+primary\b", query, re.MULTILINE)
    if match:
        return match.group(1)
    match = XRANDR_OUTPUT_PATTERN.search(query)
    return match.group(1) if match else ""


def _geometry_of(query: str, output: str) -> tuple[int, int, int, int] | None:
    for match in GEOMETRY_PATTERN.finditer(query):
        if match.group(1) == output:
            width, height, left, top = (int(value) for value in match.groups()[1:])
            return (left, top, width, height)
    return None
