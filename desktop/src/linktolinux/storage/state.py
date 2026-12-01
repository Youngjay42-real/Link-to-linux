from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
import json
import os


@dataclass
class DesktopSettings:
    download_directory: str = field(default_factory=lambda: str(Path.home() / "Downloads"))
    notifications_enabled: bool = False
    clipboard_enabled: bool = False
    paired_devices: set[str] = field(default_factory=set)
    auto_load_phone_photos: bool = False
    remote_input_enabled: bool = False
    screen_share_enabled: bool = False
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
                clipboard_enabled=data.get("clipboard_enabled") is True,
                auto_load_phone_photos=data.get("auto_load_phone_photos") is True,
                remote_input_enabled=data.get("remote_input_enabled") is True,
                screen_share_enabled=data.get("screen_share_enabled") is True,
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
            "clipboard_enabled": self.clipboard_enabled,
            "auto_load_phone_photos": self.auto_load_phone_photos,
            "remote_input_enabled": self.remote_input_enabled,
            "screen_share_enabled": self.screen_share_enabled,
            "last_notified_update_version": self.last_notified_update_version,
        }, indent=2), encoding="utf-8")
        temporary.replace(path)
