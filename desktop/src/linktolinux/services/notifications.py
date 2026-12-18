from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class NotificationFilter:
    muted_apps: set[str] = field(default_factory=set)
    enabled: bool = False

    def set_muted(self, app_name: str, muted: bool) -> None:
        if not app_name:
            return
        if muted:
            self.muted_apps.add(app_name)
        else:
            self.muted_apps.discard(app_name)

    def should_sync(self, app_name: str) -> bool:
        return self.enabled and app_name not in self.muted_apps


class NotificationSyncService:
    def __init__(self) -> None:
        self.filter = NotificationFilter()

    def enable(self, muted_apps: list[str] | set[str] | None = None) -> None:
        self.filter.enabled = True
        self.filter.muted_apps = set(muted_apps or [])

    def disable(self) -> None:
        self.filter.enabled = False
