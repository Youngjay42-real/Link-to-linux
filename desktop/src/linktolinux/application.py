from __future__ import annotations

from linktolinux.core.device import DeviceInfo, DeviceStatusReport
from linktolinux.core.protocol import validate_message
from linktolinux.security.crypto import DeviceIdentity, create_pairing_challenge, generate_device_identity, verify_pairing_code
from linktolinux.security.pairing import PairingSession, create_pairing_session, validate_pairing_session
from linktolinux.services.clipboard import ClipboardSyncService
from linktolinux.services.link_display import DisplayPreferences, LinkDisplayController
from linktolinux.services.notifications import NotificationSyncService
from linktolinux.services.remote_input import RemoteInputController
from linktolinux.services.update_checker import UpdateChecker
from linktolinux.storage.state import DesktopSettings
from linktolinux.transports.connection import ConnectionManager, TransportType
from linktolinux.transports.discovery import LocalDiscoveryService
from linktolinux.transports.pairing_server import DesktopPairingServer
from linktolinux.ui.dashboard import DesktopDashboard
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from linktolinux.ui.window import LinkToLinuxWindow


class LinkToLinuxApplication:
    def __init__(self, device_name: str = "Linux") -> None:
        self.device_name = device_name
        self.identity: DeviceIdentity = generate_device_identity(device_name)
        self.settings = DesktopSettings.load()
        self.connection_manager = ConnectionManager()
        self.notification_service = NotificationSyncService()
        self.clipboard_service = ClipboardSyncService()
        self.remote_input = RemoteInputController()
        if self.settings.notifications_enabled:
            self.notification_service.enable(self.settings.muted_notification_apps)
        else:
            self.notification_service.filter.muted_apps = set(self.settings.muted_notification_apps)
        if self.settings.clipboard_enabled:
            self.clipboard_service.enable()
        self.pending_pairing: PairingSession | None = None
        self.link_display = LinkDisplayController(self._display_preferences_from_settings())
        self.phone_status: dict = {}
        self.received_files: list[dict] = []
        self.sent_files: list[dict] = []
        self.phone_photos: list[dict] = []
        self.phone_files: list[dict] = []

        self.pairing_server = DesktopPairingServer(
            self._record_paired_device,
            desktop_name=device_name,
            on_status=self._update_phone_status,
            on_file=self._record_received_file,
            on_clipboard=self._receive_clipboard_text,
            clipboard_enabled=lambda: self.clipboard_service.enabled,
            remote_input_available=lambda: self.remote_input.available,
            remote_input_enabled=lambda: self.settings.remote_input_enabled and self.remote_input.available,
            on_remote_input=self.remote_input.perform,
            download_directory=lambda: self.settings.download_directory,
            screen_share_enabled=lambda: self.settings.screen_share_enabled,
            shared_folder=lambda: self.settings.shared_folder,
        )
        self.pairing_server.display_config = self.link_display.prefs.as_configuration()
        self.settings.paired_devices.update(self.pairing_server.trusted_devices)
        self.pairing_server.auto_load_phone_photos = self.settings.auto_load_phone_photos
        self.pairing_server.add_phone_photos_listener(self._update_phone_photos)
        self.pairing_server.add_phone_files_listener(self._update_phone_files)
        self.pairing_server.add_file_sent_listener(self._record_sent_file)
        if self.pairing_server.trusted_devices:
            self.pairing_server.start(trusted_only=True)
        self.dashboard = DesktopDashboard(self)
        self.discovery_service = LocalDiscoveryService()
        from linktolinux import __version__
        self.update_checker = UpdateChecker(self.settings, __version__)

    def _record_paired_device(self, device_id: str, _device_name: str) -> None:
        self.settings.paired_devices.add(device_id)

    def set_notifications_enabled(self, enabled: bool) -> None:
        self.settings.notifications_enabled = enabled
        self.settings.save()
        if enabled:
            self.notification_service.enable(self.settings.muted_notification_apps)
        else:
            self.notification_service.disable()

    def set_notification_app_muted(self, app_name: str, muted: bool) -> None:
        app_name = app_name.strip()[:120]
        if not app_name:
            return
        self.notification_service.filter.set_muted(app_name, muted)
        self.settings.muted_notification_apps = set(self.notification_service.filter.muted_apps)
        self.settings.save()

    def set_clipboard_enabled(self, enabled: bool) -> None:
        self.settings.clipboard_enabled = enabled
        self.settings.save()
        (self.clipboard_service.enable if enabled else self.clipboard_service.disable)()

    def set_remote_input_enabled(self, enabled: bool) -> None:
        self.settings.remote_input_enabled = bool(enabled and self.remote_input.available)
        self.settings.save()

    def set_screen_share_enabled(self, enabled: bool) -> None:
        self.settings.screen_share_enabled = bool(enabled)
        self.settings.save()
        if not enabled:
            self.pairing_server.stop_mirror()

    def set_phone_edge(self, edge: str) -> None:
        if edge not in {"left", "right", "top", "bottom"}:
            return
        self.settings.phone_edge = edge
        self.settings.save()

    def _display_preferences_from_settings(self) -> DisplayPreferences:
        settings = self.settings
        return DisplayPreferences(
            mode=settings.display_mode,
            profile=settings.display_profile,
            width=settings.display_width,
            height=settings.display_height,
            fps=settings.display_refresh_rate,
            bitrate_mbps=settings.display_bitrate_mbps,
            codec=settings.display_codec,
            audio=settings.display_audio,
            touch=settings.display_touch,
            hardware=settings.display_hardware,
            scale=settings.display_scale * 100.0,
            side=settings.display_side,
            orientation=settings.display_orientation,
            primary=settings.display_primary,
            latency=settings.display_latency,
            auto_recover=settings.display_auto_recover,
            input_mode=settings.display_input_mode,
            sensitivity=settings.display_sensitivity,
            transport=settings.display_transport,
        ).validated()

    def set_link_display(self, prefs: DisplayPreferences) -> DisplayPreferences:
        """Validate, store and publish Link Display settings."""
        value = self.link_display.set_preferences(prefs)
        settings = self.settings
        settings.display_mode = value.mode
        settings.display_profile = value.profile
        settings.display_width = value.width
        settings.display_height = value.height
        settings.display_refresh_rate = value.fps
        settings.display_bitrate_mbps = value.bitrate_mbps
        settings.display_codec = value.codec
        settings.display_audio = value.audio
        settings.display_touch = value.touch
        settings.display_hardware = value.hardware
        settings.display_scale = value.scale / 100.0
        settings.display_side = value.side
        settings.display_orientation = value.orientation
        settings.display_primary = value.primary
        settings.display_latency = value.latency
        settings.display_auto_recover = value.auto_recover
        settings.display_input_mode = value.input_mode
        settings.display_sensitivity = value.sensitivity
        settings.display_transport = value.transport
        settings.save()
        self.pairing_server.display_config = value.as_configuration()
        return value

    def set_display_configuration(
        self,
        *,
        profile: str,
        width: int,
        height: int,
        refresh_rate: int,
        scale: float,
        side: str,
        orientation: str,
        primary: bool,
    ) -> None:
        from linktolinux.services.virtual_display import DisplayConfig

        config = DisplayConfig(
            width, height, refresh_rate, scale, side, orientation, primary, profile
        ).validated()
        self.settings.display_profile = config.profile
        self.settings.display_width = config.width
        self.settings.display_height = config.height
        self.settings.display_refresh_rate = config.refresh_rate
        self.settings.display_scale = config.scale
        self.settings.display_side = config.side
        self.settings.display_orientation = config.orientation
        self.settings.display_primary = config.primary
        self.settings.save()
        self.set_link_display(
            DisplayPreferences(
                mode=self.link_display.prefs.mode,
                profile=config.profile,
                width=config.width,
                height=config.height,
                fps=config.refresh_rate,
                bitrate_mbps=self.link_display.prefs.bitrate_mbps,
                codec=self.link_display.prefs.codec,
                audio=self.link_display.prefs.audio,
                touch=self.link_display.prefs.touch,
                hardware=self.link_display.prefs.hardware,
                scale=config.scale * 100.0,
                side=config.side,
                orientation=config.orientation,
                primary=config.primary,
                latency=self.link_display.prefs.latency,
                auto_recover=self.link_display.prefs.auto_recover,
                input_mode=self.link_display.prefs.input_mode,
                sensitivity=self.link_display.prefs.sensitivity,
                transport=self.link_display.prefs.transport,
            )
        )

    def set_shared_folder(self, folder: str) -> None:
        self.settings.shared_folder = folder
        self.settings.save()

    def set_download_directory(self, directory: str) -> None:
        self.settings.download_directory = directory
        self.settings.save()

    def enable_photo_auto_load(self) -> None:
        self.settings.auto_load_phone_photos = True
        self.settings.save()
        self.pairing_server.auto_load_phone_photos = True

    def set_photo_layout(self, layout: str) -> None:
        if layout not in {"grid", "list"}:
            return
        self.settings.photo_layout = layout
        self.settings.save()

    def _update_phone_files(self, entries: list[dict]) -> None:
        self.phone_files = list(entries)

    def request_phone_files(self, media: str = "image") -> None:
        self.pairing_server.request_phone_files(media)

    def request_phone_file(self, media_id: str) -> None:
        self.pairing_server.request_phone_file(media_id)

    def _update_phone_status(self, _device_id: str, status: dict) -> None:
        self.phone_status = dict(status)

    def _record_received_file(self, received: dict) -> None:
        self.received_files.insert(0, dict(received))

    def _record_sent_file(self, sent: dict) -> None:
        self.sent_files.insert(0, dict(sent))

    def _update_phone_photos(self, photos: list[dict]) -> None:
        self.phone_photos = [dict(photo) for photo in photos]

    def _receive_clipboard_text(self, _device_id: str, text: str) -> bool:
        if self.clipboard_service.enabled:
            self.clipboard_service.sync_text(text)
            return True
        return False

    def validate_incoming_message(self, message: dict) -> bool:
        return validate_message(message)

    def set_transport(self, transport: str) -> None:
        transport_type = TransportType(transport)
        self.connection_manager.connect(transport_type, self.identity.device_id)

    def begin_pairing(self, device_id: str, code: str | None = None) -> PairingSession:
        if not device_id:
            raise ValueError("device_id is required")
        challenge = code or create_pairing_challenge(6)
        session = create_pairing_session(device_id, challenge, ttl_seconds=120)
        self.pending_pairing = session
        return session

    def pair_device(self, device_id: str, candidate_code: str) -> bool:
        if self.pending_pairing is None:
            return False
        if self.pending_pairing.device_id != device_id:
            return False
        if not validate_pairing_session(self.pending_pairing, candidate_code):
            return False
        self.settings.paired_devices.add(device_id)
        self.pending_pairing = None
        return True

    def revoke_device(self, device_id: str) -> bool:
        if device_id in self.settings.paired_devices:
            self.settings.paired_devices.remove(device_id)
            self.pairing_server.revoke_device(device_id)
            return True
        return False

    def discover_devices(self) -> list[dict]:
        return [candidate.as_dict() for candidate in self.discovery_service.discover()]

    def device_status(self, device_id: str | None = None) -> DeviceStatusReport:
        report = DeviceStatusReport(
            connected=self.connection_manager.status.connected,
            transport=self.connection_manager.status.transport.value,
            device_id=device_id or self.connection_manager.status.device_id,
            battery_level=87,
            storage_total_gb=256,
            storage_free_gb=86,
            last_sync="just now",
        )
        return report

    def status(self) -> dict:
        dashboard = self.dashboard.summary()
        return {
            "device_name": self.device_name,
            "device_id": self.identity.device_id,
            "connection": self.connection_manager.as_dict(),
            "dashboard": dashboard.as_dict(),
            "notifications_enabled": self.notification_service.filter.enabled,
            "clipboard_enabled": self.clipboard_service.enabled,
            "paired_devices": sorted(self.settings.paired_devices),
        }
