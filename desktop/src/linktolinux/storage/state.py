from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
import json
import os


@dataclass
class DesktopSettings:
    download_directory: str = field(default_factory=lambda: str(Path.home() / "Downloads"))
    notifications_enabled: bool = False
    muted_notification_apps: set[str] = field(default_factory=set)
    clipboard_enabled: bool = False
    paired_devices: set[str] = field(default_factory=set)
    auto_load_phone_photos: bool = False
    photo_layout: str = "grid"
    remote_input_enabled: bool = False
    screen_share_enabled: bool = False
    phone_edge: str = "right"
    display_profile: str = "Balanced"
    display_width: int = 1280
    display_height: int = 720
    display_refresh_rate: int = 30
    display_scale: float = 1.0
    display_side: str = "right"
    display_orientation: str = "landscape"
    display_primary: bool = False
    display_mode: str = "extend"
    display_codec: str = "h264"
    display_audio: bool = True
    display_touch: bool = True
    display_hardware: bool = True
    display_bitrate_mbps: int = 4
    display_latency: str = "balanced"
    display_auto_recover: bool = True
    display_input_mode: str = "direct"
    display_sensitivity: float = 1.0
    display_transport: str = "auto"
    shared_folder: str = ""
    last_notified_update_version: str = ""

    @staticmethod
    def path() -> Path:
        return Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "linktolinux" / "settings.json"

    @classmethod
    def load(cls) -> "DesktopSettings":
        try:
            data = json.loads(cls.path().read_text(encoding="utf-8"))
            if not isinstance(data, dict):
                return cls()
            return cls(
                download_directory=str(data.get("download_directory", Path.home() / "Downloads")),
                notifications_enabled=data.get("notifications_enabled") is True,
                muted_notification_apps={
                    app[:120] for app in data.get("muted_notification_apps", [])
                    if isinstance(app, str) and app.strip()
                } if isinstance(data.get("muted_notification_apps", []), list) else set(),
                clipboard_enabled=data.get("clipboard_enabled") is True,
                auto_load_phone_photos=data.get("auto_load_phone_photos") is True,
                photo_layout=data.get("photo_layout") if data.get("photo_layout") in {"grid", "list"} else "grid",
                remote_input_enabled=data.get("remote_input_enabled") is True,
                screen_share_enabled=data.get("screen_share_enabled") is True,
                phone_edge=data.get("phone_edge") if data.get("phone_edge") in {"left", "right", "top", "bottom"} else "right",
                display_profile=data.get("display_profile") if data.get("display_profile") in {"Battery Saver", "Balanced", "High Quality", "Ultra", "Custom"} else "Balanced",
                display_width=max(480, min(2560, int(data.get("display_width", 1280)))),
                display_height=max(360, min(1600, int(data.get("display_height", 720)))),
                display_refresh_rate=max(15, min(60, int(data.get("display_refresh_rate", 30)))),
                display_scale=max(0.75, min(2.0, float(data.get("display_scale", 1.0)))),
                display_side=data.get("display_side") if data.get("display_side") in {"left", "right", "top", "bottom"} else "right",
                display_orientation=data.get("display_orientation") if data.get("display_orientation") in {"landscape", "portrait"} else "landscape",
                display_primary=data.get("display_primary") is True,
                display_mode=data.get("display_mode") if data.get("display_mode") in {"extend", "mirror_linux", "mirror_android", "remote_desktop"} else "extend",
                display_codec=data.get("display_codec") if data.get("display_codec") in {"auto", "h264"} else "h264",
                display_audio=data.get("display_audio") is not False,
                display_touch=data.get("display_touch") is not False,
                display_hardware=data.get("display_hardware") is not False,
                display_bitrate_mbps=max(1, min(25, int(data.get("display_bitrate_mbps", 4)))),
                display_latency=data.get("display_latency") if data.get("display_latency") in {"low", "balanced", "smooth"} else "balanced",
                display_auto_recover=data.get("display_auto_recover") is not False,
                display_input_mode=data.get("display_input_mode") if data.get("display_input_mode") in {"direct", "trackpad"} else "direct",
                display_sensitivity=max(0.2, min(3.0, float(data.get("display_sensitivity", 1.0)))),
                display_transport=data.get("display_transport") if data.get("display_transport") in {"auto", "wifi", "usb"} else "auto",
                shared_folder=str(data.get("shared_folder", "")) if isinstance(data.get("shared_folder", ""), str) else "",
                last_notified_update_version=(
                    data.get("last_notified_update_version", "")
                    if isinstance(data.get("last_notified_update_version", ""), str)
                    else ""
                ),
            )
        except (OSError, ValueError, TypeError):
            return cls()

    def save(self) -> None:
        path = self.path()
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_suffix(".tmp")
        temporary.write_text(json.dumps({
            "download_directory": self.download_directory,
            "notifications_enabled": self.notifications_enabled,
            "muted_notification_apps": sorted(self.muted_notification_apps),
            "clipboard_enabled": self.clipboard_enabled,
            "auto_load_phone_photos": self.auto_load_phone_photos,
            "photo_layout": self.photo_layout if self.photo_layout in {"grid", "list"} else "grid",
            "remote_input_enabled": self.remote_input_enabled,
            "screen_share_enabled": self.screen_share_enabled,
            "phone_edge": self.phone_edge,
            "display_profile": self.display_profile,
            "display_width": self.display_width,
            "display_height": self.display_height,
            "display_refresh_rate": self.display_refresh_rate,
            "display_scale": self.display_scale,
            "display_side": self.display_side,
            "display_orientation": self.display_orientation,
            "display_primary": self.display_primary,
            "display_mode": self.display_mode,
            "display_codec": self.display_codec,
            "display_audio": self.display_audio,
            "display_touch": self.display_touch,
            "display_hardware": self.display_hardware,
            "display_bitrate_mbps": self.display_bitrate_mbps,
            "display_latency": self.display_latency,
            "display_auto_recover": self.display_auto_recover,
            "display_input_mode": self.display_input_mode,
            "display_sensitivity": self.display_sensitivity,
            "display_transport": self.display_transport,
            "shared_folder": self.shared_folder,
            "last_notified_update_version": self.last_notified_update_version,
        }, indent=2), encoding="utf-8")
        temporary.replace(path)
