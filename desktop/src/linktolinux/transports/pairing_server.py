from __future__ import annotations

import hashlib
import hmac
import fcntl
import json
import logging
import mimetypes
import platform
import base64
import binascii
import os
import re
import secrets
import socket
import socketserver
import ssl
import struct
import subprocess
import tempfile
import threading
import time
import uuid
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from linktolinux.services.mirror_video import DesktopMirrorSenderSession, MirrorVideoSession
from linktolinux.services.sent_files import file_key, load_sent_files, remember_sent_file


_LOGGER = logging.getLogger(__name__)

PAIRING_PORT = 44888
PAIRING_TTL_SECONDS = 180
MAX_REQUEST_BYTES = 3 * 1024 * 1024
DESKTOP_CHUNK_BYTES = 256 * 1024


def _lock_current_desktop() -> bool:
    """Lock the graphical session. A command counts only when it exits 0.

    On GNOME, ``loginctl lock-session`` only sets the logind hint and leaves
    the screen unlocked. The screensaver Lock method is what shows the lock
    screen, so it is tried first. ``xdg-screensaver lock`` is not used: it
    exits 0 here without locking.
    """
    commands: list[list[str]] = [
        [
            "gdbus", "call", "--session",
            "--dest", "org.gnome.ScreenSaver",
            "--object-path", "/org/gnome/ScreenSaver",
            "--method", "org.gnome.ScreenSaver.Lock",
        ],
    ]
    session_id = os.environ.get("XDG_SESSION_ID", "").strip() or _graphical_session_id()
    if session_id:
        commands.append(["loginctl", "lock-session", session_id])
    commands.append([
        "gdbus", "call", "--session",
        "--dest", "org.freedesktop.ScreenSaver",
        "--object-path", "/org/freedesktop/ScreenSaver",
        "--method", "org.freedesktop.ScreenSaver.Lock",
    ])
    for command in commands:
        if shutil.which(command[0]) is None:
            continue
        try:
            done = subprocess.run(command, capture_output=True, text=True, timeout=5, check=False)
        except (OSError, subprocess.TimeoutExpired):
            continue
        if done.returncode == 0:
            return True
    return False


def _graphical_session_id() -> str:
    try:
        done = subprocess.run(
            ["loginctl", "show-user", str(os.getuid()), "-p", "Display"],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return ""
    if done.returncode != 0:
        return ""
    for line in done.stdout.splitlines():
        if line.startswith("Display="):
            value = line.split("=", 1)[1].strip()
            if value.isdigit():
                return value
    return ""


def _pcfs_resolve(root: str, relative: object) -> Path | None:
    """Resolve a phone-supplied path inside the shared folder, or None."""
    if not isinstance(relative, str) or len(relative) > 240 or "\\" in relative:
        return None
    try:
        base = Path(root).expanduser().resolve(strict=True)
    except (OSError, RuntimeError):
        return None
    if not base.is_dir():
        return None
    parts = [part for part in relative.split("/") if part not in ("", ".")]
    if any(part == ".." for part in parts):
        return None
    try:
        target = base.joinpath(*parts).resolve(strict=True)
    except (OSError, RuntimeError):
        return None
    if target != base and base not in target.parents:
        return None
    return target


def _pcfs_category_roots() -> dict[str, tuple[str, Path]]:
    """Standard desktop media and document folders that a paired phone may browse."""
    specs = (
        ("documents", "DOCUMENTS", "Documents"),
        ("music", "MUSIC", "Music"),
        ("pictures", "PICTURES", "Pictures"),
        ("videos", "VIDEOS", "Videos"),
        ("downloads", "DOWNLOAD", "Downloads"),
    )
    home = Path.home().resolve()
    roots: dict[str, tuple[str, Path]] = {}
    for key, xdg_key, fallback in specs:
        candidate = home / fallback
        try:
            done = subprocess.run(
                ["xdg-user-dir", xdg_key], capture_output=True, text=True, timeout=1.0
            )
            if done.returncode == 0 and done.stdout.strip():
                candidate = Path(done.stdout.strip())
        except (OSError, subprocess.SubprocessError):
            pass
        try:
            resolved = candidate.expanduser().resolve(strict=True)
        except (OSError, RuntimeError):
            continue
        # Never expose the whole home folder through a category.
        if resolved.is_dir() and resolved != home and home in resolved.parents:
            roots[key] = (fallback, resolved)
    return roots


def _pcfs_virtual_resolve(relative: object) -> tuple[str, str, Path] | None:
    """Resolve a category path such as @documents/report.pdf to a standard folder."""
    if not isinstance(relative, str) or len(relative) > 240 or "\\" in relative:
        return None
    parts = [part for part in relative.split("/") if part not in ("", ".")]
    if not parts or not parts[0].startswith("@") or any(part == ".." for part in parts):
        return None
    key = parts[0][1:]
    root_info = _pcfs_category_roots().get(key)
    if root_info is None:
        return None
    label, base = root_info
    try:
        target = base.joinpath(*parts[1:]).resolve(strict=True)
    except (OSError, RuntimeError):
        return None
    if target != base and base not in target.parents:
        return None
    return key, label, target


def _pcfs_relative(root: str, path: Path) -> str:
    try:
        base = Path(root).expanduser().resolve(strict=True)
    except (OSError, RuntimeError):
        return ""
    try:
        return "" if path == base else str(path.relative_to(base))
    except ValueError:
        return ""


def _valid_notification_id(value: object) -> bool:
    # Android keys look like "<package>:<id>:<tag>" and a tag may hold any printable text.
    return isinstance(value, str) and bool(re.fullmatch(r"[^\x00-\x1f\x7f]{1,200}", value))


def _desktop_status(desktop_name: str) -> dict:
    usage = shutil.disk_usage(Path.home())
    hostname = socket.gethostname()
    battery_percent = None
    charging = False
    batteries = Path("/sys/class/power_supply")
    if batteries.exists():
        for item in batteries.glob("BAT*"):
            try:
                battery_percent = int((item / "capacity").read_text().strip())
                charging = (item / "status").read_text().strip().lower() in {"charging", "full"}
                break
            except (OSError, ValueError):
                continue
    return {
        "device_name": desktop_name,
        "model": f"{platform.system()} {platform.release()}",
        "battery_percent": battery_percent,
        "charging": charging,
        "storage_total_bytes": usage.total,
        "storage_free_bytes": usage.free,
        "hostname": hostname[:80],
        "os_version": f"{platform.system()} {platform.release()}"[:120],
        "last_seen": time.time(),
    }


@dataclass(frozen=True)
class PairingAdvertisement:
    host: str
    port: int
    code: str
    fingerprint: str
    expires_at: float
    interface: str = ""
    transport: str = "local"


@dataclass(frozen=True)
class LocalAddress:
    host: str
    interface: str
    transport: str

    @property
    def label(self) -> str:
        names = {"usb": "USB / wired", "ethernet": "Ethernet", "wifi": "Wi-Fi"}
        return f"{names.get(self.transport, 'Local network')} · {self.host}"


def _config_directory() -> Path:
    base = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
    return base / "linktolinux" / "tls"


def _ensure_certificate() -> tuple[Path, Path, str]:
    directory = _config_directory()
    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    directory.chmod(0o700)
    certificate = directory / "pairing-cert.pem"
    private_key = directory / "pairing-key.pem"
    if not certificate.exists() or not private_key.exists():
        result = subprocess.run(
            [
                "openssl", "req", "-x509", "-newkey", "rsa:2048", "-sha256",
                "-nodes", "-days", "3650", "-keyout", str(private_key),
                "-out", str(certificate), "-subj", "/CN=Link to Linux Desktop",
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        if result.returncode != 0:
            raise RuntimeError(f"Could not create the local pairing certificate: {result.stderr.strip()}")
        private_key.chmod(0o600)
        certificate.chmod(0o644)
    private_key.chmod(0o600)
    der = ssl.PEM_cert_to_DER_cert(certificate.read_text(encoding="ascii"))
    fingerprint = hashlib.sha256(der).hexdigest()
    return certificate, private_key, fingerprint


def _default_lan_address() -> str:
    try:
        probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    except OSError:
        return "127.0.0.1"
    try:
        probe.connect(("192.0.2.1", 9))
        address = probe.getsockname()[0]
        if not address.startswith("127."):
            return address
    except OSError:
        pass
    finally:
        probe.close()
    return "127.0.0.1"


def _interface_transport(name: str) -> str:
    lowered = name.lower()
    if lowered.startswith(("usb", "rndis", "enx")) or (lowered.startswith("enp") and "u" in lowered):
        return "usb"
    if lowered.startswith(("wl", "wlan")):
        return "wifi"
    if lowered.startswith(("en", "eth")):
        return "ethernet"
    return "local"


def _usable_interface(name: str) -> bool:
    lowered = name.lower()
    return not lowered.startswith((
        "lo", "docker", "br-", "virbr", "veth", "vmnet", "tun", "tap", "tailscale", "wg", "zt",
    ))


def _interface_ipv4(name: str) -> str | None:
    """Return an active interface's IPv4 address using Linux network ioctls."""
    request_name = name.encode("utf-8")[:15]
    try:
        probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    except OSError:
        return None
    try:
        request = struct.pack("256s", request_name)
        flags = fcntl.ioctl(probe.fileno(), 0x8913, request)
        if not struct.unpack("H", flags[16:18])[0] & 0x1:  # IFF_UP
            return None
        response = fcntl.ioctl(probe.fileno(), 0x8915, request)
        return socket.inet_ntoa(response[20:24])
    except (OSError, SystemError):
        return None
    finally:
        probe.close()


def local_addresses() -> list[LocalAddress]:
    """List host addresses a phone can use, including USB tether interfaces."""
    default = _default_lan_address()
    found: list[LocalAddress] = []
    seen: set[str] = set()
    try:
        interfaces = socket.if_nameindex()
    except OSError:
        interfaces = []
    for _index, name in interfaces:
        if not _usable_interface(name):
            continue
        address = _interface_ipv4(name)
        if not address or address.startswith("127.") or address in seen:
            continue
        found.append(LocalAddress(address, name, _interface_transport(name)))
        seen.add(address)
    if default != "127.0.0.1" and default not in seen:
        found.append(LocalAddress(default, "", "local"))
    found.sort(key=lambda item: (item.host != default, item.transport not in {"usb", "ethernet"}, item.interface))
    return found or [LocalAddress("127.0.0.1", "lo", "local")]


class _PairingTCPServer(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True

    def __init__(self, address: tuple[str, int], handler: type[socketserver.BaseRequestHandler], tls: ssl.SSLContext):
        self.tls = tls
        super().__init__(address, handler)

    def get_request(self) -> tuple[ssl.SSLSocket, tuple[str, int]]:
        connection, address = super().get_request()
        connection.settimeout(60)
        try:
            secure = self.tls.wrap_socket(connection, server_side=True)
        except Exception:
            connection.close()
            raise
        return secure, address


class DesktopPairingServer:
    """Short-lived TLS pairing listener for the Android app."""

    def __init__(
        self,
        on_paired: Callable[[str, str], None],
        desktop_name: str = "Linux Desktop",
        on_status: Callable[[str, dict], None] | None = None,
        on_file: Callable[[dict], None] | None = None,
        on_clipboard: Callable[[str, str], bool | None] | None = None,
        clipboard_enabled: Callable[[], bool] | None = None,
        remote_input_available: Callable[[], bool] | None = None,
        remote_input_enabled: Callable[[], bool] | None = None,
        on_remote_input: Callable[..., None] | None = None,
        download_directory: Callable[[], str] | None = None,
        screen_share_enabled: Callable[[], bool] | None = None,
        shared_folder: Callable[[], str] | None = None,
    ) -> None:
        self.on_paired = on_paired
        self.desktop_name = desktop_name
        self.on_status = on_status
        self.on_file = on_file
        self.on_clipboard = on_clipboard
        self.clipboard_enabled = clipboard_enabled or (lambda: False)
        self.remote_input_available = remote_input_available or (lambda: False)
        self.remote_input_enabled = remote_input_enabled or (lambda: False)
        self.on_remote_input = on_remote_input
        self.download_directory = download_directory or (lambda: str(Path.home() / "Downloads"))
        self.screen_share_enabled = screen_share_enabled or (lambda: False)
        self.shared_folder = shared_folder or (lambda: "")
        self.mirror_listeners: list[Callable[[bytes], None]] = []
        # Decoded H.264 pictures: (rgb bytes, width, height).
        self.mirror_rgb_listeners: list[Callable[[bytes, int, int], None]] = []
        self.mirror_audio_listeners: list[Callable[[bytes], None]] = []
        self.mirror_event_listeners: list[Callable[[dict], None]] = []
        self.desktop_mirror_stats_listeners: list[Callable[[dict], None]] = []
        # Link Display settings, kept in the status reply so the phone applies
        # the same quality profile to its own encoder.
        self.display_config: dict = {}
        self._mirror: MirrorVideoSession | None = None
        self._mirror_lock = threading.Lock()
        self._desktop_mirror: DesktopMirrorSenderSession | None = None
        self._desktop_mirror_lock = threading.Lock()
        self._app_mirror: MirrorVideoSession | None = None
        self._app_mirror_lock = threading.Lock()
        self._app_mirror_package = ""
        self.app_stream_listeners: list[Callable[[str, bytes], None]] = []
        self.app_stream_rgb_listeners: list[Callable[[str, bytes, int, int], None]] = []
        self.app_stream_state_listeners: list[Callable[[str, str, bool], None]] = []
        self.pending_screen_request: dict | None = None
        self.pending_control_request: dict | None = None
        self.pending_desktop_share_request: dict | None = None
        self.app_listeners: list[Callable[[list[dict]], None]] = []
        self.latest_apps: list[dict] = []
        self.apps_message = "Open Apps on the desktop to load the phone app list."
        self._apps_lock = threading.Lock()
        self._apps_request: dict | None = None
        self._apps_total = 0
        self.pending_app_launch: dict | None = None
        self.pairing_listeners: list[Callable[[str, str], None]] = []
        self.status_listeners: list[Callable[[str, dict], None]] = []
        self.file_listeners: list[Callable[[dict], None]] = []
        self.clipboard_listeners: list[Callable[[str, str], None]] = []
        self._clipboard_lock = threading.Lock()
        self._phone_clipboard_enabled = False
        self._pending_clipboard_text: str | None = None
        self._lock = threading.Lock()
        self._server: _PairingTCPServer | None = None
        self._thread: threading.Thread | None = None
        self._tls_context: ssl.SSLContext | None = None
        self._active_socket: ssl.SSLSocket | None = None
        self._code = ""
        self._expires_at = 0.0
        self._failed_attempts = 0
        self._fingerprint = ""
        self._expiry_timer: threading.Timer | None = None
        self._paired_once = False
        self.session_connected = False
        self.connected_device_id = ""
        self.connected_device_name = ""
        self.phone_ring_requested = False
        self.phone_ring_active = False
        self.pending_media_command: dict[str, str] | None = None
        self.pending_notification_command: dict[str, str] | None = None
        self._phonefs_lock = threading.Lock()
        self._phonefs_request: dict | None = None
        self._phonefs_download_id = ""
        self._phonefs_download_media = "image"
        self.latest_phone_files: list[dict] = []
        self.phone_files_message = "Choose Pictures, Video or Audio to list phone files."
        self.phone_files_listeners: list[Callable[[list[dict]], None]] = []
        self.latest_status: dict = {}
        self.received_files: list[dict] = []
        self.pending_desktop_files: dict[str, dict] = {}
        self._desktop_files_lock = threading.Lock()
        self._sent_file_keys = load_sent_files()
        self.file_sent_listeners: list[Callable[[dict], None]] = []
        self.transfer_progress_listeners: list[Callable[[dict | None], None]] = []
        self._transfer_lock = threading.Lock()
        self._transfer_io_lock = threading.Lock()
        self._active_transfer: dict | None = None
        self._transfer_cancel_requested = False
        self._transfer_progress: dict | None = None
        self._transfer_progress_notified = 0.0
        self.notification_listeners: list[Callable[[dict], None]] = []
        self.phone_photos_listeners: list[Callable[[list[dict]], None]] = []
        self.photo_preview_listeners: list[Callable[[dict], None]] = []
        self.latest_phone_photos: list[dict] = []
        self.phone_photos_message = ""
        self._photo_lock = threading.Lock()
        self._photos_requested = False
        self._photo_query = ""
        self._photo_collection = "recent"
        self.auto_load_phone_photos = False
        self._pending_phone_photo_id = ""
        self._pending_phone_photo_mode = "save"
        self.trusted_devices_path = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "linktolinux" / "trusted-devices.json"
        self.trusted_devices: dict[str, dict[str, str]] = {}
        self._keep_listener = False
        self._load_trusted_devices()

    def _load_trusted_devices(self) -> None:
        try:
            data = json.loads(self.trusted_devices_path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                self.trusted_devices = {device_id: value for device_id, value in data.items()
                    if isinstance(device_id, str) and isinstance(value, dict)
                    and isinstance(value.get("token"), str) and isinstance(value.get("name"), str)}
        except (OSError, json.JSONDecodeError):
            self.trusted_devices = {}

    def _save_trusted_devices(self) -> None:
        self.trusted_devices_path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        temporary = self.trusted_devices_path.with_suffix(".tmp")
        temporary.write_text(json.dumps(self.trusted_devices, indent=2), encoding="utf-8")
        temporary.chmod(0o600)
        os.replace(temporary, self.trusted_devices_path)

    def revoke_device(self, device_id: str) -> None:
        self.trusted_devices.pop(device_id, None)
        self._save_trusted_devices()

    def remember_device(self, device_id: str, name: str, token: str) -> None:
        self.trusted_devices[device_id] = {"name": name, "token": token}
        self._save_trusted_devices()

    @property
    def active(self) -> bool:
        return self._server is not None and time.time() < self._expires_at

    @property
    def advertisement(self) -> PairingAdvertisement | None:
        if not self.active:
            return None
        address = local_addresses()[0]
        return PairingAdvertisement(
            host=address.host, port=PAIRING_PORT, code=self._code,
            fingerprint=self._fingerprint, expires_at=self._expires_at,
            interface=address.interface, transport=address.transport,
        )

    @property
    def advertisements(self) -> list[PairingAdvertisement]:
        if not self.active:
            return []
        return [
            PairingAdvertisement(
                host=address.host, port=PAIRING_PORT, code=self._code,
                fingerprint=self._fingerprint, expires_at=self._expires_at,
                interface=address.interface, transport=address.transport,
            )
            for address in local_addresses()
        ]

    def start(self, trusted_only: bool = False) -> PairingAdvertisement | None:
        if self._server is not None:
            self.stop()
        certificate, private_key, self._fingerprint = _ensure_certificate()
        tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        tls.minimum_version = ssl.TLSVersion.TLSv1_2
        tls.load_cert_chain(str(certificate), str(private_key))
        self._tls_context = tls
        owner = self

        class PairingHandler(socketserver.StreamRequestHandler):
            def handle(self) -> None:
                transfer: dict = {}
                try:
                    raw = self.rfile.readline(MAX_REQUEST_BYTES + 1)
                    if not raw or len(raw) > MAX_REQUEST_BYTES or not raw.endswith(b"\n"):
                        self._reply({"kind": "pairing.reject", "message": "Invalid request."})
                        return
                    request = json.loads(raw.decode("utf-8"))
                    if isinstance(request, dict) and request.get("kind") == "mirror.hello":
                        token = request.get("token")
                        session = owner.take_mirror(token)
                        if session is not None:
                            session.read_until_stopped(self.rfile, self.connection)
                            return
                        desktop_session = owner.take_desktop_mirror(token)
                        if desktop_session is not None:
                            desktop_session.run(self.connection)
                            return
                        self._reply({"kind": "mirror.reject", "message": "Screen sharing was not requested."})
                        return
                    if (
                        not isinstance(request, dict)
                        or request.get("kind") != "pairing.request"
                        or request.get("protocol_version") != "1.0.0"
                    ):
                        self._reply({"kind": "pairing.reject", "message": "Unsupported pairing request."})
                        return
                    device_id = request.get("device_id")
                    device_name = request.get("device_name")
                    candidate = request.get("pairing_code")
                    reconnect_token = request.get("reconnect_token")
                    if (
                        not isinstance(device_id, str) or not re.fullmatch(r"[A-Za-z0-9._:-]{8,128}", device_id)
                        or not isinstance(device_name, str) or not device_name.strip() or len(device_name) > 80
                        or (not isinstance(candidate, str) or (candidate and (len(candidate) != 6 or not candidate.isdigit())))
                    ):
                        self._reply({"kind": "pairing.reject", "message": "Invalid device details or code."})
                        return
                    with owner._lock:
                        trusted = owner.trusted_devices.get(device_id)
                        reconnecting = (
                            isinstance(reconnect_token, str) and trusted is not None
                            and hmac.compare_digest(reconnect_token, trusted["token"])
                        )
                        if owner.session_connected:
                            reason = "This pairing session already has a connected phone."
                            accepted = False
                        elif reconnecting:
                            reason = ""
                            accepted = True
                            owner._paired_once = True
                            owner.session_connected = True
                            owner.connected_device_id = device_id
                            owner.connected_device_name = device_name.strip()
                            owner._active_socket = self.request
                            reconnect_token = trusted["token"]
                        elif owner._paired_once:
                            reason = "This pairing session already has a connected phone."
                            accepted = False
                        elif not candidate or not owner._code:
                            reason = "Pair this device with a new QR code first."
                            accepted = False
                        elif time.time() > owner._expires_at or owner._server is None:
                            reason = "This pairing code has expired. Create a new code on the desktop."
                            accepted = False
                        elif owner._failed_attempts >= 8:
                            reason = "Too many attempts. Create a new pairing code on the desktop."
                            accepted = False
                        elif not hmac.compare_digest(candidate, owner._code):
                            owner._failed_attempts += 1
                            reason = "The pairing code is incorrect."
                            accepted = False
                        else:
                            owner._expires_at = time.time() - 1
                            owner._paired_once = True
                            owner.session_connected = True
                            owner.connected_device_id = device_id
                            owner.connected_device_name = device_name.strip()
                            owner._active_socket = self.request
                            if reconnecting:
                                reconnect_token = trusted["token"]
                            else:
                                reconnect_token = secrets.token_urlsafe(32)
                                owner.remember_device(device_id, device_name.strip(), reconnect_token)
                            reason = ""
                            accepted = True
                    if not accepted:
                        self._reply({"kind": "pairing.reject", "message": reason})
                        return
                    timer, owner._expiry_timer = owner._expiry_timer, None
                    if timer is not None:
                        timer.cancel()
                    owner.on_paired(device_id, device_name.strip())
                    if owner.auto_load_phone_photos:
                        owner.request_phone_photos()
                    for listener in tuple(owner.pairing_listeners):
                        try:
                            listener(device_id, device_name.strip())
                        except Exception:
                            pass
                    initial_status = request.get("device_status")
                    owner._phone_clipboard_enabled = request.get("clipboard_enabled") is True
                    if isinstance(initial_status, dict):
                        owner._publish_status(device_id, device_name.strip(), initial_status)
                    desktop_status = _desktop_status(owner.desktop_name)
                    desktop_status["remote_input_available"] = owner.remote_input_available()
                    desktop_status["remote_input_enabled"] = owner.remote_input_enabled()
                    desktop_status["screen_share_enabled"] = owner.screen_share_enabled()
                    self._reply({
                        "kind": "pairing.accept",
                        "protocol_version": "1.0.0",
                        "desktop_name": owner.desktop_name,
                        "desktop_id": owner._fingerprint[:24],
                        "desktop_status": desktop_status,
                        "reconnect_token": reconnect_token,
                    })
                    while True:
                        raw = self.rfile.readline(MAX_REQUEST_BYTES + 1)
                        if not raw:
                            break
                        if len(raw) > MAX_REQUEST_BYTES or not raw.endswith(b"\n"):
                            self._reply({"kind": "error", "message": "Control message exceeds the size limit."})
                            break
                        try:
                            message = json.loads(raw.decode("utf-8"))
                        except (UnicodeDecodeError, json.JSONDecodeError):
                            self._reply({"kind": "error", "message": "Invalid control message."})
                            continue
                        if not isinstance(message, dict):
                            self._reply({"kind": "error", "message": "Control message must be a JSON object."})
                            continue
                        try:
                            kind = message.get("kind")
                            if isinstance(kind, str) and kind.startswith("file"):
                                with owner._transfer_io_lock:
                                    response = owner._process_session_message(
                                        device_id, device_name.strip(), message, transfer
                                    )
                            else:
                                response = owner._process_session_message(
                                    device_id, device_name.strip(), message, transfer
                                )
                            request_id = message.get("request_id")
                            if isinstance(request_id, str):
                                response["request_id"] = request_id
                            self._reply(response)
                        except (ValueError, OSError, RuntimeError) as error:
                            response = {"kind": "error", "message": str(error)[:240]}
                            request_id = message.get("request_id")
                            if isinstance(request_id, str):
                                response["request_id"] = request_id
                            self._reply(response)
                except (UnicodeDecodeError, json.JSONDecodeError, OSError, ssl.SSLError):
                    return
                finally:
                    owner._discard_transfer(transfer)
                    paired_device_id = locals().get("device_id")
                    if paired_device_id and owner.session_connected and owner.connected_device_id == paired_device_id:
                        threading.Thread(
                            target=owner._finish_live_session,
                            args=(device_id,),
                            name="linktolinux-session-stop",
                            daemon=True,
                        ).start()

            def _reply(self, response: dict) -> None:
                self.wfile.write(json.dumps(response, separators=(",", ":")).encode("utf-8") + b"\n")
                self.wfile.flush()

        self._keep_listener = trusted_only
        self._code = "" if trusted_only else f"{secrets.randbelow(1_000_000):06d}"
        self._expires_at = 0.0 if trusted_only else time.time() + PAIRING_TTL_SECONDS
        self._failed_attempts = 0
        self._paired_once = False
        self._server = _PairingTCPServer(("0.0.0.0", PAIRING_PORT), PairingHandler, tls)
        self._thread = threading.Thread(target=self._server.serve_forever, name="linktolinux-pairing", daemon=True)
        self._thread.start()
        if not trusted_only:
            self._expiry_timer = threading.Timer(PAIRING_TTL_SECONDS, self._stop_expired)
            self._expiry_timer.daemon = True
            self._expiry_timer.start()
        if trusted_only:
            return None
        return self.advertisement  # type: ignore[return-value]

    def add_pairing_listener(self, listener: Callable[[str, str], None]) -> None:
        self.pairing_listeners.append(listener)

    def add_status_listener(self, listener: Callable[[str, dict], None]) -> None:
        self.status_listeners.append(listener)

    def add_file_listener(self, listener: Callable[[dict], None]) -> None:
        self.file_listeners.append(listener)

    def add_clipboard_listener(self, listener: Callable[[str, str], None]) -> None:
        self.clipboard_listeners.append(listener)

    def add_file_sent_listener(self, listener: Callable[[dict], None]) -> None:
        self.file_sent_listeners.append(listener)

    def add_transfer_progress_listener(self, listener: Callable[[dict | None], None]) -> None:
        self.transfer_progress_listeners.append(listener)

    def transfer_progress(self) -> dict | None:
        with self._transfer_lock:
            return None if self._transfer_progress is None else dict(self._transfer_progress)

    def _snapshot_transfer(self, transfer: dict) -> dict | None:
        if not transfer.get("id"):
            return None
        outgoing = transfer.get("direction") == "outgoing"
        offer = transfer.get("offer") if isinstance(transfer.get("offer"), dict) else {}
        filename = offer.get("filename") if outgoing else transfer.get("filename")
        done = transfer.get("bytes_read", 0) if outgoing else transfer.get("bytes_written", 0)
        total = transfer.get("size_expected", -1)
        return {
            "direction": "outgoing" if outgoing else "incoming",
            "filename": filename if isinstance(filename, str) and filename else "File",
            "transferred": done if isinstance(done, int) else 0,
            "total": total if isinstance(total, int) else -1,
            "transfer_id": transfer.get("id", ""),
        }

    def _set_transfer_progress(self, progress: dict | None, force: bool = False) -> None:
        now = time.monotonic()
        with self._transfer_lock:
            self._transfer_progress = None if progress is None else dict(progress)
            complete = (
                progress is not None
                and isinstance(progress.get("total"), int)
                and progress["total"] > 0
                and progress.get("transferred", 0) >= progress["total"]
            )
            if not force and not complete and progress is not None and now - self._transfer_progress_notified < 0.1:
                return
            self._transfer_progress_notified = now
            snapshot = None if self._transfer_progress is None else dict(self._transfer_progress)
        for listener in tuple(self.transfer_progress_listeners):
            try:
                listener(snapshot)
            except Exception:
                pass

    def _clear_transfer(self, transfer: dict) -> None:
        had_transfer = bool(transfer.get("id"))
        transfer.clear()
        if self._active_transfer is transfer:
            self._active_transfer = None
        if had_transfer:
            self._set_transfer_progress(None, force=True)

    def _raise_if_transfer_cancelled(self, transfer: dict) -> None:
        if not self._transfer_cancel_requested:
            return
        self._transfer_cancel_requested = False
        if transfer.get("direction") == "outgoing":
            transfer_id = transfer.get("id")
            if isinstance(transfer_id, str):
                with self._desktop_files_lock:
                    self.pending_desktop_files.pop(transfer_id, None)
        self._discard_transfer(transfer)
        raise ValueError("The transfer was cancelled.")

    def add_notification_listener(self, listener: Callable[[dict], None]) -> None:
        self.notification_listeners.append(listener)

    def add_phone_photos_listener(self, listener: Callable[[list[dict]], None]) -> None:
        self.phone_photos_listeners.append(listener)

    def add_photo_preview_listener(self, listener: Callable[[dict], None]) -> None:
        self.photo_preview_listeners.append(listener)

    def add_apps_listener(self, listener: Callable[[list[dict]], None]) -> None:
        self.app_listeners.append(listener)

    @property
    def apps_pending(self) -> bool:
        with self._apps_lock:
            return self._apps_request is not None

    def request_apps(self) -> None:
        with self._apps_lock:
            self._apps_total = 0
            self._apps_request = {
                "id": uuid.uuid4().hex,
                "offset": 0,
                "limit": 36,
            }
            self.apps_message = "Waiting for the Android phone…"
        _LOGGER.info("Requested the installed-app catalog from the phone.")

    def launch_app(self, package: str, stream: bool = False) -> bool:
        if not isinstance(package, str) or not re.fullmatch(r"[A-Za-z0-9._]{1,150}", package):
            raise ValueError("Invalid Android package name.")
        with self._lock:
            if not self.session_connected:
                return False
            with self._apps_lock:
                known = {app.get("package") for app in self.latest_apps}
            if known and package not in known:
                raise ValueError("Refresh the app list before launching this app.")
            self.pending_app_launch = {
                "id": uuid.uuid4().hex,
                "package": package,
                "stream": bool(stream),
            }
            return True

    def _publish_apps(self, apps: list[dict]) -> None:
        snapshot = [dict(app) for app in apps]
        self.latest_apps = snapshot
        for listener in tuple(self.app_listeners):
            try:
                listener([dict(app) for app in snapshot])
            except Exception:
                pass

    def request_screen_share(self) -> bool:
        """Ask the phone to open its screen-sharing consent flow."""
        with self._lock:
            if not self.session_connected:
                return False
            self.pending_screen_request = {"id": uuid.uuid4().hex}
            return True

    def request_desktop_control(self) -> bool:
        """Ask the phone to review and enable desktop control."""
        with self._lock:
            if not self.session_connected:
                return False
            self.pending_control_request = {"id": uuid.uuid4().hex}
            return True

    def request_desktop_share(self, config: dict | None = None) -> bool:
        """Ask the phone to open its desktop viewer."""
        with self._lock:
            if not self.session_connected:
                return False
            request = {"id": uuid.uuid4().hex}
            if isinstance(config, dict):
                request["config"] = config
            self.pending_desktop_share_request = request
            return True

    def add_desktop_mirror_stats_listener(self, listener: Callable[[dict], None]) -> None:
        self.desktop_mirror_stats_listeners.append(listener)

    def _usb_display_host(self) -> str:
        """Return the desktop's USB tether address when a cable link is up."""
        try:
            for address in local_addresses():
                if address.transport == "usb" and not address.host.startswith("127."):
                    return address.host
        except Exception:
            return ""
        return ""

    def _publish_desktop_mirror_stats(self, event: dict) -> None:
        for listener in tuple(self.desktop_mirror_stats_listeners):
            try:
                listener(dict(event))
            except Exception:
                pass

    def request_phone_photos(self, query: str = "", collection: str = "recent") -> None:
        query = query.strip()
        if len(query) > 80 or any(ord(char) < 32 for char in query):
            raise ValueError("Photo search is limited to 80 characters.")
        if collection not in {"recent", "camera", "screenshots", "downloads"}:
            raise ValueError("Unsupported phone photo collection.")
        with self._photo_lock:
            self._photos_requested = True
            self._photo_query = query
            self._photo_collection = collection
            label = collection.capitalize()
            self.phone_photos_message = (
                f"Searching {label} for “{query}”…" if query else f"Loading {label} from the Android phone…"
            )

    def request_phone_files(self, media: str = "image") -> None:
        """Ask the phone for a media or document list."""
        if media not in {"image", "video", "audio", "documents"}:
            raise ValueError("Unsupported phone file type.")
        with self._phonefs_lock:
            self._phonefs_request = {"id": uuid.uuid4().hex, "media": media}
            self.phone_files_message = f"Loading {media} files from the phone…"

    def _pcfs_list_virtual(self, relative: str) -> dict:
        """List a standard PC category when no shared folder is configured."""
        roots = _pcfs_category_roots()
        parts = [part for part in relative.split("/") if part not in ("", ".")]
        if not parts:
            entries = [
                {"name": label, "dir": True, "size": 0, "path": f"@{key}"}
                for key, (label, _path) in roots.items()
            ]
            return {
                "kind": "pcfs.entries", "path": "", "parent": "", "entries": entries,
                "folder_name": "PC files",
                "message": f"{len(entries)} PC folders are ready to browse." if entries
                else "No Documents, Music, Pictures, Videos or Downloads folders were found on this desktop.",
            }
        resolved = _pcfs_virtual_resolve(relative)
        if resolved is None:
            raise ValueError("That folder is not available on the desktop.")
        _key, label, folder = resolved
        if not folder.is_dir():
            raise ValueError("That folder is not a folder.")
        entries: list[dict] = []
        try:
            children = sorted(
                folder.iterdir(), key=lambda item: (not item.is_dir(), item.name.lower())
            )
            for child in children:
                if child.name.startswith("."):
                    continue
                try:
                    is_dir = child.is_dir()
                except OSError:
                    continue
                size = 0
                if not is_dir:
                    try:
                        size = child.stat().st_size
                    except OSError:
                        size = 0
                current = "/".join(parts)
                entry = {"name": child.name[:120], "dir": is_dir, "size": size}
                if is_dir:
                    entry["path"] = f"{current}/{child.name}"[:240]
                entries.append(entry)
                if len(entries) >= 200:
                    break
        except OSError as error:
            raise ValueError("The PC folder could not be read.") from error
        current = "/".join(parts)
        parent = current.rsplit("/", 1)[0] if "/" in current else ""
        return {
            "kind": "pcfs.entries", "path": current, "parent": parent,
            "entries": entries, "folder_name": label,
        }

    def request_phone_file(self, media_id: str) -> None:
        """Ask the phone to send one listed media file to this desktop."""
        if not re.fullmatch(r"[0-9]{1,20}", media_id):
            raise ValueError("Invalid phone file identifier.")
        with self._phonefs_lock:
            entry = next((item for item in self.latest_phone_files if item.get("id") == media_id), None)
            if entry is None:
                raise ValueError("Reload the phone file list before requesting this file.")
            self._phonefs_download_id = media_id
            self._phonefs_download_media = str(entry.get("media", "image"))
            self.phone_files_message = f"Waiting for the phone to send {entry.get('name', 'the file')}…"

    def add_phone_files_listener(self, listener: Callable[[list[dict]], None]) -> None:
        self.phone_files_listeners.append(listener)

    def _publish_phone_files(self, entries: list[dict]) -> None:
        for listener in tuple(self.phone_files_listeners):
            try:
                listener(entries)
            except Exception:
                pass

    def request_phone_photo(self, media_id: str, mode: str = "save") -> None:
        if not re.fullmatch(r"[0-9]{1,20}", media_id):
            raise ValueError("Invalid phone photo identifier.")
        if mode not in {"save", "view"}:
            raise ValueError("Invalid phone photo action.")
        with self._photo_lock:
            if not any(photo.get("id") == media_id for photo in self.latest_phone_photos):
                raise ValueError("Refresh the phone photo list before requesting this image.")
            self._pending_phone_photo_id = media_id
            self._pending_phone_photo_mode = mode

    def desktop_file_repeat_reason(self, file_path: str) -> str:
        path = Path(file_path).expanduser().resolve(strict=True)
        if not path.is_file():
            return ""
        size = path.stat().st_size
        with self._desktop_files_lock:
            queued = any(offer.get("path") == str(path) for offer in self.pending_desktop_files.values())
        if queued:
            return "queued"
        if file_key(path.name[:240], size) in self._sent_file_keys:
            return "sent"
        return ""

    def queue_desktop_file(self, file_path: str) -> str:
        path = Path(file_path).expanduser().resolve(strict=True)
        if not path.is_file():
            raise ValueError("Choose a regular file.")
        size = path.stat().st_size
        mime_type = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        transfer_id = str(uuid.uuid4())
        with self._desktop_files_lock:
            self.pending_desktop_files[transfer_id] = {
                "transfer_id": transfer_id,
                "filename": path.name[:240],
                "size_bytes": size,
                "mime_type": mime_type[:120],
                "category": "photo" if mime_type.startswith("image/") else "file",
                "path": str(path),
                "queued_at": time.time(),
            }
        return transfer_id

    def cancel_desktop_file(self, transfer_id: str) -> bool:
        with self._desktop_files_lock:
            return self.pending_desktop_files.pop(transfer_id, None) is not None

    def cancel_active_transfer(self) -> bool:
        """Stop the file transfer that is running now, including a mistaken send."""
        with self._transfer_io_lock:
            transfer = self._active_transfer
            if not transfer or not transfer.get("id"):
                return False
            self._transfer_cancel_requested = True
            if transfer.get("direction") == "outgoing":
                transfer_id = transfer.get("id")
                if isinstance(transfer_id, str):
                    with self._desktop_files_lock:
                        self.pending_desktop_files.pop(transfer_id, None)
            self._discard_transfer(transfer)
            self._active_transfer = None
            self._transfer_cancel_requested = False
            return True

    def queue_clipboard_text(self, text: str | None) -> None:
        if text is not None and len(text.encode("utf-8")) > 64 * 1024:
            return
        with self._clipboard_lock:
            self._pending_clipboard_text = text

    def set_phone_ringing(self, enabled: bool) -> bool:
        with self._lock:
            if enabled and not self.session_connected:
                return False
            self.phone_ring_requested = enabled
            if not enabled:
                self.phone_ring_active = False
            return True

    def request_media_control(self, action: str) -> bool:
        if action not in {"play_pause", "next", "previous"}:
            return False
        with self._lock:
            if not self.session_connected:
                return False
            self.pending_media_command = {"id": uuid.uuid4().hex, "action": action}
            return True

    def reply_to_notification(self, notification_id: str, text: str) -> bool:
        """Send text back to a phone notification's reply action."""
        if not _valid_notification_id(notification_id):
            return False
        text = text.strip()
        if not text or len(text) > 512:
            return False
        with self._lock:
            if not self.session_connected:
                return False
            self.pending_notification_command = {
                "id": uuid.uuid4().hex,
                "action": "reply",
                "key": notification_id,
                "text": text,
            }
            return True

    def dismiss_notification(self, notification_id: str) -> bool:
        """Ask the phone to clear one notification."""
        if not _valid_notification_id(notification_id):
            return False
        with self._lock:
            if not self.session_connected:
                return False
            self.pending_notification_command = {
                "id": uuid.uuid4().hex,
                "action": "dismiss",
                "key": notification_id,
            }
            return True

    def run_notification_action(self, notification_id: str, index: int) -> bool:
        """Press one of a phone notification's own buttons."""
        if not _valid_notification_id(notification_id):
            return False
        if type(index) is not int or not 0 <= index <= 2:
            return False
        with self._lock:
            if not self.session_connected:
                return False
            self.pending_notification_command = {
                "id": uuid.uuid4().hex,
                "action": "app_action",
                "key": notification_id,
                "index": str(index),
            }
            return True

    def _publish_status(self, device_id: str, device_name: str, status: dict) -> None:
        battery = status.get("battery_percent")
        charging = status.get("charging")
        total = status.get("storage_total_bytes")
        free = status.get("storage_free_bytes")
        model = status.get("model")
        if (
            type(battery) is not int or not 0 <= battery <= 100
            or not isinstance(charging, bool)
            or type(total) is not int or type(free) is not int
            or total < 0 or free < 0 or free > total
            or not isinstance(model, str) or not model.strip() or len(model) > 100
        ):
            return
        report = {
            "connected": self.session_connected,
            "device_id": device_id,
            "device_name": device_name,
            "model": model.strip(),
            "battery_percent": battery,
            "charging": charging,
            "storage_total_bytes": total,
            "storage_free_bytes": free,
            "clipboard_enabled": status.get("clipboard_enabled") is True,
            "media_access_granted": status.get("media", {}).get("access_granted") is True if isinstance(status.get("media"), dict) else False,
            "media_available": status.get("media", {}).get("available") is True if isinstance(status.get("media"), dict) else False,
            "media_title": str(status.get("media", {}).get("title", ""))[:256] if isinstance(status.get("media"), dict) else "",
            "media_artist": str(status.get("media", {}).get("artist", ""))[:256] if isinstance(status.get("media"), dict) else "",
            "media_playing": status.get("media", {}).get("playing") is True if isinstance(status.get("media"), dict) else False,
            "media_can_play_pause": status.get("media", {}).get("can_play_pause") is True if isinstance(status.get("media"), dict) else False,
            "media_can_previous": status.get("media", {}).get("can_previous") is True if isinstance(status.get("media"), dict) else False,
            "media_can_next": status.get("media", {}).get("can_next") is True if isinstance(status.get("media"), dict) else False,
            "last_seen": time.time(),
        }
        for key in (
            "wifi_enabled",
            "wifi_connected",
            "bluetooth_enabled",
            "apps_supported",
            "control_ready",
            "control_allowed",
            "screen_share_active",
        ):
            if isinstance(status.get(key), bool):
                report[key] = status[key]
        for key in ("cellular_state", "android_version", "network_operator"):
            value = status.get(key)
            if isinstance(value, str):
                report[key] = value[:80]
        self.latest_status = report
        if self.on_status is not None:
            self.on_status(device_id, report)
        for listener in tuple(self.status_listeners):
            try:
                listener(device_id, report)
            except Exception:
                pass

    def _process_session_message(self, device_id: str, device_name: str, message: dict, transfer: dict) -> dict:
        kind = message.get("kind")
        if kind == "device.status":
            self._phone_clipboard_enabled = message.get("clipboard_enabled") is True
            with self._lock:
                self.phone_ring_active = self.phone_ring_requested and message.get("phone_ringing") is True
                ring_phone = self.phone_ring_requested
                phone_ring_active = self.phone_ring_active
                command_ack = message.get("media_command_ack")
                if self.pending_media_command and command_ack == self.pending_media_command["id"]:
                    self.pending_media_command = None
                media_command = dict(self.pending_media_command) if self.pending_media_command else None
                app_ack = message.get("app_launch_ack")
                if self.pending_app_launch and app_ack == self.pending_app_launch["id"]:
                    self.pending_app_launch = None
                app_launch = dict(self.pending_app_launch) if self.pending_app_launch else None
                screen_ack = message.get("screen_request_ack")
                if self.pending_screen_request and screen_ack == self.pending_screen_request["id"]:
                    self.pending_screen_request = None
                screen_request = dict(self.pending_screen_request) if self.pending_screen_request else None
                control_ack = message.get("control_request_ack")
                if self.pending_control_request and control_ack == self.pending_control_request["id"]:
                    self.pending_control_request = None
                control_request = dict(self.pending_control_request) if self.pending_control_request else None
                desktop_share_ack = message.get("desktop_share_ack")
                if self.pending_desktop_share_request and desktop_share_ack == self.pending_desktop_share_request["id"]:
                    self.pending_desktop_share_request = None
                desktop_share_request = (
                    dict(self.pending_desktop_share_request) if self.pending_desktop_share_request else None
                )
                notification_ack = message.get("notification_command_ack")
                if (
                    self.pending_notification_command
                    and notification_ack == self.pending_notification_command["id"]
                ):
                    self.pending_notification_command = None
                notification_command = (
                    dict(self.pending_notification_command) if self.pending_notification_command else None
                )
            self._publish_status(device_id, device_name, message)
            response = {"kind": "status.accept"}
            response["clipboard_enabled"] = self.clipboard_enabled()
            desktop_status = _desktop_status(self.desktop_name)
            desktop_status["remote_input_available"] = self.remote_input_available()
            desktop_status["remote_input_enabled"] = self.remote_input_enabled()
            desktop_status["screen_share_enabled"] = self.screen_share_enabled()
            response["desktop_status"] = desktop_status
            if self.display_config:
                response["display_config"] = dict(self.display_config)
            transport_pref = self.display_config.get("transport", "auto") if isinstance(self.display_config, dict) else "auto"
            if transport_pref in {"auto", "usb"}:
                usb_host = self._usb_display_host()
                if usb_host:
                    response["usb_host"] = usb_host
            response["ring_phone"] = ring_phone
            response["phone_ring_active"] = phone_ring_active
            response["media_command"] = media_command
            response["app_launch"] = app_launch
            response["screen_request"] = screen_request
            response["control_request"] = control_request
            response["desktop_share_request"] = desktop_share_request
            response["notification_command"] = notification_command
            with self._phonefs_lock:
                if self._phonefs_request is not None:
                    response["phonefs_request"] = dict(self._phonefs_request)
                if self._phonefs_download_id:
                    response["phonefs_download_id"] = self._phonefs_download_id
                    response["phonefs_download_media"] = self._phonefs_download_media
            with self._apps_lock:
                if self._apps_request is not None:
                    response["apps_request"] = dict(self._apps_request)
            with self._photo_lock:
                response["photos_requested"] = self._photos_requested
                if self._photos_requested:
                    response["photos_query"] = self._photo_query
                    response["photos_collection"] = self._photo_collection
                if self._pending_phone_photo_id:
                    response["photo_download_id"] = self._pending_phone_photo_id
                    response["photo_download_mode"] = self._pending_phone_photo_mode
            with self._desktop_files_lock:
                if self.pending_desktop_files:
                    offer = next(iter(self.pending_desktop_files.values()))
                    response["file_offer"] = {
                        key: offer[key] for key in ("transfer_id", "filename", "size_bytes", "mime_type", "category")
                    }
            with self._clipboard_lock:
                if self._phone_clipboard_enabled and response["clipboard_enabled"] and self._pending_clipboard_text is not None:
                    response["clipboard_text"] = self._pending_clipboard_text
                    self._pending_clipboard_text = None
            return response
        if kind == "apps.page":
            page_token = message.get("page_token")
            offset = message.get("offset")
            total = message.get("total")
            entries = message.get("apps")
            if (
                not isinstance(page_token, str) or len(page_token) > 80
                or type(offset) is not int or not 0 <= offset <= 400
                or type(total) is not int or not 0 < total <= 400
                or not isinstance(entries, list) or len(entries) > 40
            ):
                raise ValueError("Invalid Android app list page.")
            safe_entries: list[dict] = []
            icon_bytes = 0
            for entry in entries:
                if not isinstance(entry, dict):
                    raise ValueError("Invalid Android app entry.")
                package = entry.get("package")
                label = entry.get("label")
                icon = entry.get("icon", "")
                if (
                    not isinstance(package, str) or not re.fullmatch(r"[A-Za-z0-9._]{1,150}", package)
                    or not isinstance(label, str) or not label.strip() or len(label) > 120
                    or not isinstance(icon, str)
                ):
                    raise ValueError("Invalid Android app details.")
                decoded_icon = ""
                # Icons are a preview, so drop an oversized or malformed one
                # instead of losing the whole app list.
                if icon and len(icon) <= 96_000:
                    try:
                        content = base64.b64decode(icon, validate=True)
                    except (ValueError, binascii.Error):
                        content = b""
                    if (
                        0 < len(content) <= 64 * 1024
                        and icon_bytes + len(content) <= 2 * 1024 * 1024
                        and (
                            content.startswith(b"\xff\xd8\xff")
                            or content.startswith(b"\x89PNG\r\n\x1a\n")
                        )
                    ):
                        icon_bytes += len(content)
                        decoded_icon = icon
                safe_entries.append({
                    "package": package,
                    "label": label.strip(),
                    "icon": decoded_icon,
                    "system": entry.get("system") is True,
                })
            with self._apps_lock:
                request = self._apps_request
                if (
                    request is None
                    or page_token != request["id"]
                    or offset != request["offset"]
                ):
                    raise ValueError("This app list request has expired.")
                merged = {app["package"]: app for app in self.latest_apps}
                for entry in safe_entries:
                    merged[entry["package"]] = entry
                apps = sorted(merged.values(), key=lambda app: app["label"].lower())
                self._apps_total = total
                next_offset = offset + len(safe_entries)
                if safe_entries and next_offset < total and next_offset < 144:
                    self._apps_request = {
                        "id": uuid.uuid4().hex,
                        "offset": next_offset,
                        "limit": request["limit"],
                    }
                    self.apps_message = f"Loading apps… {len(apps)} of {total}"
                else:
                    self._apps_request = None
                    self.apps_message = f"Loaded {len(apps)} apps from the phone."
            self._publish_apps(apps)
            _LOGGER.info("Accepted app catalog page: %s of %s apps.", len(apps), total)
            return {"kind": "apps.page.accept", "received": len(safe_entries), "total": total}
        if kind == "apps.unavailable":
            reason = message.get("message", "Allow app access in Link to Linux on Android.")
            if not isinstance(reason, str) or not reason.strip() or len(reason) > 240:
                reason = "The phone could not provide its app list."
            with self._apps_lock:
                self._apps_request = None
                self.apps_message = reason
            self._publish_apps([])
            _LOGGER.info("Phone reported no app catalog: %s", reason)
            return {"kind": "apps.unavailable.accept", "message": reason}
        if kind == "notification.sync":
            title = message.get("title")
            body = message.get("body", "")
            app_name = message.get("app_name", "Android app")
            if (
                not isinstance(title, str) or not title.strip() or len(title) > 256
                or not isinstance(body, str) or len(body) > 2048
                or not isinstance(app_name, str) or not app_name.strip() or len(app_name) > 120
            ):
                raise ValueError("Invalid notification content.")
            notification_id = message.get("id", "")
            if notification_id and not _valid_notification_id(notification_id):
                raise ValueError("Invalid notification identifier.")
            raw_actions = message.get("actions", [])
            if not isinstance(raw_actions, list) or len(raw_actions) > 3:
                raise ValueError("Invalid notification actions.")
            actions = []
            for action in raw_actions:
                if not isinstance(action, str) or not action.strip() or len(action) > 40:
                    raise ValueError("Invalid notification action.")
                actions.append(action.strip())
            notification = {"device_name": device_name, "app_name": app_name.strip(),
                "title": title.strip(), "body": body, "id": notification_id,
                "actions": actions, "received_at": time.time()}
            for listener in tuple(self.notification_listeners):
                try:
                    listener(notification)
                except Exception:
                    pass
            return {"kind": "notification.accept"}
        if kind == "phonefs.page":
            entries = message.get("entries")
            media = message.get("media", "image")
            if not isinstance(entries, list) or len(entries) > 200:
                raise ValueError("Invalid phone file page.")
            if media not in {"image", "video", "audio", "documents"}:
                raise ValueError("Invalid phone file type.")
            safe: list[dict] = []
            for entry in entries:
                if not isinstance(entry, dict):
                    raise ValueError("Invalid phone file entry.")
                media_id = entry.get("id")
                name = entry.get("name")
                size = entry.get("size", 0)
                mime = entry.get("mime", "")
                folder = entry.get("folder", "")
                if (
                    not isinstance(media_id, str) or not re.fullmatch(r"[0-9]{1,20}", media_id)
                    or not isinstance(name, str) or not name.strip() or len(name) > 120
                    or type(size) is not int or size < 0
                    or not isinstance(mime, str) or len(mime) > 80
                    or not isinstance(folder, str) or len(folder) > 120
                ):
                    raise ValueError("Invalid phone file entry.")
                safe.append({
                    "id": media_id, "name": name.strip(), "size": size,
                    "mime": mime, "folder": folder.strip(), "media": media,
                })
            with self._phonefs_lock:
                self._phonefs_request = None
                self.latest_phone_files = safe
                self.phone_files_message = (
                    f"{len(safe)} {media} files on the phone." if safe
                    else f"No {media} files found on the phone. The phone can also send a file with Files → Choose files."
                )
            self._publish_phone_files(safe)
            return {"kind": "phonefs.accept", "received": len(safe)}
        if kind == "phonefs.unavailable":
            reason = message.get("message", "Allow media access in Link to Linux on Android.")
            if not isinstance(reason, str) or not reason.strip() or len(reason) > 240:
                reason = "The phone could not list its files."
            with self._phonefs_lock:
                self._phonefs_request = None
                self.latest_phone_files = []
                self.phone_files_message = reason
            self._publish_phone_files([])
            return {"kind": "phonefs.unavailable.accept"}
        if kind == "photos.page":
            photos = message.get("photos")
            query = message.get("query", "")
            collection = message.get("collection", "recent")
            if not isinstance(photos, list) or len(photos) > 12:
                raise ValueError("Invalid phone photo page.")
            if (
                not isinstance(query, str) or len(query) > 80
                or not isinstance(collection, str)
                or collection not in {"recent", "camera", "screenshots", "downloads"}
            ):
                raise ValueError("Invalid phone photo search response.")
            safe_photos = []
            thumbnail_bytes = 0
            for photo in photos:
                if not isinstance(photo, dict):
                    raise ValueError("Invalid phone photo entry.")
                media_id, name, thumbnail = photo.get("id"), photo.get("name"), photo.get("thumbnail")
                if (
                    not isinstance(media_id, str) or not re.fullmatch(r"[0-9]{1,20}", media_id)
                    or not isinstance(name, str) or not name.strip() or len(name) > 240
                    or not isinstance(thumbnail, str) or len(thumbnail) > 18000
                ):
                    raise ValueError("Invalid phone photo details.")
                try:
                    decoded = base64.b64decode(thumbnail, validate=True)
                except (ValueError, binascii.Error) as error:
                    raise ValueError("Invalid phone photo thumbnail.") from error
                thumbnail_bytes += len(decoded)
                if len(decoded) > 12 * 1024 or thumbnail_bytes > 72 * 1024:
                    raise ValueError("Phone photo thumbnails exceed the preview limit.")
                safe_photos.append({"id": media_id, "name": name.strip(), "thumbnail": thumbnail,
                    "date_added": int(photo.get("date_added", 0))})
            self.latest_phone_photos = safe_photos
            label = collection.capitalize()
            self.phone_photos_message = (
                f"Found {len(safe_photos)} photo{'s' if len(safe_photos) != 1 else ''} in {label} matching “{query}”."
                if query
                else f"Loaded {len(safe_photos)} photo{'s' if len(safe_photos) != 1 else ''} from {label}."
            )
            with self._photo_lock:
                self._photos_requested = False
            for listener in tuple(self.phone_photos_listeners):
                try:
                    listener(safe_photos)
                except Exception:
                    pass
            return {"kind": "photos.page.accept", "count": len(safe_photos)}
        if kind == "photos.unavailable":
            reason = message.get("message", "Allow photo access in Link to Linux on Android.")
            if not isinstance(reason, str) or len(reason) > 240:
                reason = "Allow photo access in Link to Linux on Android."
            self.phone_photos_message = reason
            with self._photo_lock:
                self._photos_requested = False
            for listener in tuple(self.phone_photos_listeners):
                try:
                    listener([])
                except Exception:
                    pass
            return {"kind": "photos.unavailable.accept", "message": reason}
        if kind == "photos.download.accept":
            media_id = message.get("id")
            mode = message.get("mode", "save")
            with self._photo_lock:
                if (not self._pending_phone_photo_id or media_id != self._pending_phone_photo_id
                        or mode != self._pending_phone_photo_mode):
                    raise ValueError("This phone photo request has expired.")
                self._pending_phone_photo_id = ""
            return {"kind": "photos.download.accepted", "id": media_id, "mode": mode}
        if kind == "clipboard.state":
            enabled = message.get("enabled")
            if not isinstance(enabled, bool):
                raise ValueError("Invalid clipboard preference.")
            self._phone_clipboard_enabled = enabled
            return {"kind": "clipboard.state.accept"}
        if kind == "clipboard.update":
            text = message.get("text")
            self._phone_clipboard_enabled = message.get("clipboard_enabled") is True
            if not self._phone_clipboard_enabled:
                raise ValueError("Enable clipboard sharing on the phone first.")
            if not isinstance(text, str) or len(text.encode("utf-8")) > 64 * 1024:
                raise ValueError("Clipboard text is limited to 64 KB.")
            if not self.clipboard_enabled():
                raise ValueError("Enable clipboard sharing on the desktop first.")
            if self.on_clipboard is not None and self.on_clipboard(device_id, text) is False:
                raise ValueError("Clipboard text could not be applied on the desktop.")
            for listener in tuple(self.clipboard_listeners):
                try:
                    listener(device_id, text)
                except Exception:
                    pass
            return {"kind": "clipboard.accept"}
        if kind == "remote.input":
            if not self.remote_input_enabled() or self.on_remote_input is None:
                raise ValueError("Remote input is disabled or unavailable on the desktop.")
            action = message.get("action")
            if action == "move":
                dx, dy = message.get("dx"), message.get("dy")
                if type(dx) is not int or type(dy) is not int or abs(dx) > 2000 or abs(dy) > 2000:
                    raise ValueError("Invalid pointer movement.")
                self.on_remote_input("move", dx=dx, dy=dy)
            elif action == "click":
                button = message.get("button", 1)
                if type(button) is not int or button not in {1, 2, 3}:
                    raise ValueError("Invalid mouse button.")
                self.on_remote_input("click", button=button)
            elif action == "scroll":
                dx, dy = message.get("dx", 0), message.get("dy", 0)
                if (
                    type(dx) is not int or type(dy) is not int
                    or abs(dx) > 20 or abs(dy) > 20
                ):
                    raise ValueError("Invalid scroll distance.")
                self.on_remote_input("scroll", dx=dx, dy=dy)
            elif action == "type":
                text = message.get("text")
                if not isinstance(text, str) or not text or len(text) > 1024:
                    raise ValueError("Invalid text input.")
                self.on_remote_input("type", text=text)
            elif action == "key":
                key = message.get("key")
                if not isinstance(key, str) or key not in {"Enter", "Backspace", "Tab", "Escape", "Left", "Right", "Up", "Down"}:
                    raise ValueError("Unsupported keyboard key.")
                repeat = message.get("repeat", 1)
                if type(repeat) is not int or not 1 <= repeat <= 1024:
                    raise ValueError("Invalid key repeat.")
                self.on_remote_input("key", key=key, repeat=repeat)
            else:
                raise ValueError("Unsupported remote input action.")
            return {"kind": "remote.input.accept"}
        if kind == "device.lock":
            if not self.session_connected:
                raise ValueError("No phone is connected.")
            if not _lock_current_desktop():
                raise ValueError("This desktop session could not be locked.")
            return {"kind": "device.lock.accept"}
        if kind == "file.begin":
            if transfer:
                raise ValueError("A file transfer is already in progress.")
            transfer_id = message.get("transfer_id")
            filename = message.get("filename")
            size = message.get("size_bytes")
            category = message.get("category")
            mime_type = message.get("mime_type", "application/octet-stream")
            if not isinstance(transfer_id, str) or not re.fullmatch(r"[0-9a-f-]{36}", transfer_id):
                raise ValueError("Invalid transfer ID.")
            if (
                not isinstance(filename, str) or not filename.strip() or len(filename) > 240
                or filename in {".", ".."} or "/" in filename or "\\" in filename
                or any(ord(char) < 32 for char in filename)
            ):
                raise ValueError("Invalid file name.")
            if type(size) is not int or size < -1:
                raise ValueError("Invalid file size.")
            if category not in {"file", "photo", "preview"}:
                raise ValueError("Unsupported transfer category.")
            if category == "preview" and size > 32 * 1024 * 1024:
                raise ValueError("This image is too large to preview (32 MB limit). Save it to the desktop instead.")
            if not isinstance(mime_type, str) or len(mime_type) > 120:
                raise ValueError("Invalid content type.")
            directory = (Path.home() / ".cache" / "linktolinux" / "photo-previews") if category == "preview" else Path(self.download_directory()).expanduser()
            directory.mkdir(parents=True, exist_ok=True)
            if size >= 0 and shutil.disk_usage(directory).free < size + 64 * 1024 * 1024:
                raise ValueError("The desktop does not have enough free space for this file.")
            temporary = tempfile.NamedTemporaryFile(
                prefix=".linktolinux-", suffix=".part", dir=directory, delete=False
            )
            transfer.update({
                "id": transfer_id, "filename": filename.strip(), "size_expected": size,
                "category": category, "mime_type": mime_type, "stream": temporary,
                "temporary": Path(temporary.name), "bytes_written": 0, "next_chunk": 0,
                "digest": hashlib.sha256(), "disk_checked_at": 0,
            })
            self._active_transfer = transfer
            self._transfer_cancel_requested = False
            self._set_transfer_progress(self._snapshot_transfer(transfer), force=True)
            return {"kind": "file.ready", "transfer_id": transfer_id}
        if kind == "file.get.begin":
            if transfer:
                raise ValueError("Another file transfer is in progress.")
            transfer_id = message.get("transfer_id")
            with self._desktop_files_lock:
                offered = self.pending_desktop_files.get(transfer_id)
            if offered is None:
                raise ValueError("This desktop file is no longer available.")
            stream = open(offered["path"], "rb")
            current_size = os.fstat(stream.fileno()).st_size
            if current_size != offered["size_bytes"]:
                stream.close()
                raise ValueError("The desktop file changed after it was queued.")
            transfer.update({
                "direction": "outgoing", "id": transfer_id, "stream": stream,
                "size_expected": current_size, "bytes_read": 0, "next_chunk": 0,
                "digest": hashlib.sha256(), "offer": offered,
            })
            self._active_transfer = transfer
            self._transfer_cancel_requested = False
            self._set_transfer_progress(self._snapshot_transfer(transfer), force=True)
            return {
                "kind": "file.get.ready", "transfer_id": transfer_id,
                "filename": offered["filename"], "size_bytes": current_size,
                "mime_type": offered["mime_type"], "category": offered["category"],
            }
        if kind == "file.get.chunk":
            self._raise_if_transfer_cancelled(transfer)
            if not transfer or transfer.get("direction") != "outgoing" or message.get("transfer_id") != transfer.get("id"):
                raise ValueError("No matching desktop file transfer is active.")
            index = message.get("index")
            if type(index) is not int or index != transfer["next_chunk"]:
                raise ValueError("Invalid desktop file chunk sequence.")
            chunk = transfer["stream"].read(DESKTOP_CHUNK_BYTES)
            if not chunk:
                raise ValueError("The desktop file ended unexpectedly.")
            transfer["digest"].update(chunk)
            transfer["bytes_read"] += len(chunk)
            transfer["next_chunk"] += 1
            self._set_transfer_progress(self._snapshot_transfer(transfer))
            return {
                "kind": "file.get.data", "transfer_id": transfer["id"], "index": index,
                "data": base64.b64encode(chunk).decode("ascii"),
            }
        if kind == "file.get.finish":
            if not transfer or transfer.get("direction") != "outgoing" or message.get("transfer_id") != transfer.get("id"):
                raise ValueError("No matching desktop file transfer is active.")
            verified_sha256 = transfer["digest"].hexdigest()
            if transfer["bytes_read"] != transfer["size_expected"] or message.get("sha256") != verified_sha256:
                raise ValueError("The phone did not verify the full desktop file.")
            transfer["stream"].close()
            offer = transfer["offer"]
            with self._desktop_files_lock:
                self.pending_desktop_files.pop(transfer["id"], None)
            sent = {key: offer[key] for key in ("transfer_id", "filename", "size_bytes", "category")}
            sent["device_name"] = device_name
            sent["sha256"] = verified_sha256
            sent["sent_at"] = time.time()
            self._sent_file_keys = remember_sent_file(str(sent["filename"]), int(sent["size_bytes"]))
            self._clear_transfer(transfer)
            for listener in tuple(self.file_sent_listeners):
                try:
                    listener(sent)
                except Exception:
                    pass
            return {
                "kind": "file.get.saved", "filename": sent["filename"],
                "sha256": verified_sha256,
            }
        if kind == "file.get.cancel":
            if transfer.get("direction") == "outgoing":
                self._discard_transfer(transfer)
            return {"kind": "file.get.cancelled"}
        if kind == "file.chunk":
            self._raise_if_transfer_cancelled(transfer)
            if not transfer or message.get("transfer_id") != transfer.get("id"):
                raise ValueError("No matching transfer is active.")
            index = message.get("index")
            encoded = message.get("data")
            if type(index) is not int or index != transfer["next_chunk"] or not isinstance(encoded, str):
                raise ValueError("Invalid file chunk sequence.")
            try:
                chunk = base64.b64decode(encoded, validate=True)
            except (ValueError, binascii.Error) as error:
                raise ValueError("Invalid file chunk encoding.") from error
            new_size = transfer["bytes_written"] + len(chunk)
            if not chunk or len(chunk) > DESKTOP_CHUNK_BYTES:
                raise ValueError("Invalid file chunk size.")
            expected = transfer["size_expected"]
            if expected >= 0 and new_size > expected:
                raise ValueError("Received more data than the declared file size.")
            if new_size - transfer.get("disk_checked_at", 0) >= 16 * 1024 * 1024:
                if shutil.disk_usage(Path(transfer["temporary"]).parent).free < len(chunk) + 64 * 1024 * 1024:
                    raise ValueError("The desktop does not have enough free space to continue this transfer.")
                transfer["disk_checked_at"] = new_size
            transfer["stream"].write(chunk)
            transfer["digest"].update(chunk)
            transfer["bytes_written"] = new_size
            transfer["next_chunk"] += 1
            self._set_transfer_progress(self._snapshot_transfer(transfer))
            return {"kind": "file.ack", "index": index}
        if kind == "file.finish":
            if not transfer or message.get("transfer_id") != transfer.get("id"):
                raise ValueError("No matching transfer is active.")
            expected = transfer["size_expected"]
            actual = transfer["bytes_written"]
            if expected >= 0 and actual != expected:
                raise ValueError("The received file size does not match.")
            verified_sha256 = transfer["digest"].hexdigest()
            if message.get("sha256") != verified_sha256:
                raise ValueError("The received file failed its integrity check.")
            transfer["stream"].flush()
            os.fsync(transfer["stream"].fileno())
            transfer["stream"].close()
            directory = Path(transfer["temporary"]).parent
            is_preview = transfer["category"] == "preview"
            if is_preview:
                cached_previews = sorted(directory.glob("preview-*"), key=lambda item: item.stat().st_mtime)
                for old_preview in cached_previews[:-9]:
                    old_preview.unlink(missing_ok=True)
                destination = directory / f"preview-{uuid.uuid4().hex}-{transfer['filename']}"
                os.replace(transfer["temporary"], destination)
                received = {
                    "filename": transfer["filename"], "path": str(destination),
                    "size_bytes": actual, "sha256": verified_sha256,
                }
                self._clear_transfer(transfer)
                for listener in tuple(self.photo_preview_listeners):
                    try:
                        listener(received)
                    except Exception:
                        pass
                return {
                    "kind": "file.preview.saved", "filename": received["filename"],
                    "sha256": verified_sha256,
                }
            destination = directory / transfer["filename"]
            stem, suffix = destination.stem, destination.suffix
            sequence = 1
            while destination.exists():
                destination = directory / f"{stem} ({sequence}){suffix}"
                sequence += 1
            os.replace(transfer["temporary"], destination)
            received = {
                "device_id": device_id, "device_name": device_name,
                "filename": destination.name, "path": str(destination),
                "size_bytes": actual, "category": transfer["category"],
                "mime_type": transfer["mime_type"], "received_at": time.time(),
                "sha256": verified_sha256,
            }
            self.received_files.append(received)
            self._clear_transfer(transfer)
            if self.on_file is not None:
                self.on_file(received)
            for listener in tuple(self.file_listeners):
                try:
                    listener(received)
                except Exception:
                    pass
            return {
                "kind": "file.saved", "filename": destination.name,
                "sha256": verified_sha256,
            }
        if kind == "file.cancel":
            self._discard_transfer(transfer)
            return {"kind": "file.cancelled"}
        if kind == "pcfs.list":
            return self._pcfs_list(message)
        if kind == "pcfs.get":
            return self._pcfs_get(message)
        if kind == "mirror.start":
            return self._begin_mirror(message)
        if kind == "mirror.stop":
            self.stop_mirror()
            return {"kind": "mirror.stopped"}

        raise ValueError("Unsupported live-session message.")

    def _pcfs_list(self, message: dict) -> dict:
        """List one folder of the shared desktop folder for the phone."""
        root = self.shared_folder()
        relative = message.get("path", "")
        if not isinstance(relative, str) or len(relative) > 240:
            raise ValueError("Invalid shared folder path.")
        if not root:
            return self._pcfs_list_virtual(relative)
        folder = _pcfs_resolve(root, relative)
        if folder is None or not folder.is_dir():
            raise ValueError("That folder is not in the shared folder.")
        entries: list[dict] = []
        try:
            children = sorted(
                folder.iterdir(), key=lambda item: (not item.is_dir(), item.name.lower())
            )
            for child in children:
                if child.name.startswith("."):
                    continue
                try:
                    is_dir = child.is_dir()
                except OSError:
                    continue
                size = 0
                if not is_dir:
                    try:
                        size = child.stat().st_size
                    except OSError:
                        size = 0
                entries.append({"name": child.name[:120], "dir": is_dir, "size": size})
                if len(entries) >= 200:
                    break
        except OSError as error:
            raise ValueError("The shared folder could not be read.") from error
        current = _pcfs_relative(root, folder)
        parent = current.rsplit("/", 1)[0] if "/" in current else ""
        return {
            "kind": "pcfs.entries",
            "path": current,
            "parent": parent,
            "entries": entries,
            "folder_name": Path(root).expanduser().name[:80],
        }

    def _pcfs_get(self, message: dict) -> dict:
        """Queue one shared file so the phone can pull it with the normal transfer."""
        root = self.shared_folder()
        relative = message.get("path", "")
        if not root:
            resolved = _pcfs_virtual_resolve(relative)
            if resolved is None or not resolved[2].is_file():
                raise ValueError("That file is not in a shared PC folder.")
            transfer_id = self.queue_desktop_file(str(resolved[2]))
            return {"kind": "pcfs.offered", "transfer_id": transfer_id, "name": resolved[2].name[:240]}
        target = _pcfs_resolve(root, relative)
        if target is None or not target.is_file():
            raise ValueError("That file is not in the shared folder.")
        transfer_id = self.queue_desktop_file(str(target))
        return {"kind": "pcfs.offered", "transfer_id": transfer_id, "name": target.name[:240]}

    def add_mirror_listener(self, listener: Callable[[bytes], None]) -> None:
        self.mirror_listeners.append(listener)

    def add_mirror_audio_listener(self, listener: Callable[[bytes], None]) -> None:
        self.mirror_audio_listeners.append(listener)

    def send_mirror_input(self, event: dict) -> bool:
        """Send one validated input event over the active phone screen session."""
        if not isinstance(event, dict) or not event:
            return False
        with self._mirror_lock:
            session = self._mirror
        if session is None:
            return False
        return session.send_control(event)

    def disconnect_active(self) -> bool:
        """Drop the current phone session while keeping the trusted listener open."""
        with self._lock:
            if not self.session_connected:
                return False
            active = self._active_socket
        if active is None:
            return False
        try:
            active.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        try:
            active.close()
        except OSError:
            pass
        return True

    def stop_mirror(self) -> None:
        with self._mirror_lock:
            session, self._mirror = self._mirror, None
        if session is not None:
            session.stop()
        with self._app_mirror_lock:
            app_session, self._app_mirror = self._app_mirror, None
            package, self._app_mirror_package = self._app_mirror_package, ""
        if app_session is not None:
            app_session.stop()
            self._publish_app_stream_state(package, "", False)
        with self._desktop_mirror_lock:
            dsession, self._desktop_mirror = self._desktop_mirror, None
        if dsession is not None:
            dsession.stop()

    def stop_app_mirror(self) -> bool:
        """Stop only the streamed phone app, keeping other screen sessions."""
        with self._app_mirror_lock:
            session, self._app_mirror = self._app_mirror, None
            package, self._app_mirror_package = self._app_mirror_package, ""
        if session is None:
            return False
        session.stop()
        self._publish_app_stream_state(package, "", False)
        return True

    def screen_mirror_active(self) -> bool:
        with self._mirror_lock:
            return self._mirror is not None

    def app_mirror_active(self, package: str = "") -> bool:
        with self._app_mirror_lock:
            if self._app_mirror is None:
                return False
            return not package or self._app_mirror_package == package

    def _begin_mirror(self, message: dict) -> dict:
        if not self.screen_share_enabled():
            return {"kind": "mirror.reject", "message": "Screen sharing is turned off on this desktop."}
        if self._server is None or self._tls_context is None:
            return {"kind": "mirror.reject", "message": "Screen sharing is not ready."}
        direction = message.get("direction", "phone_to_desktop")
        app_package = message.get("app_package")
        if app_package is not None and (
            not isinstance(app_package, str) or not re.fullmatch(r"[A-Za-z0-9._]{1,150}", app_package)
        ):
            return {"kind": "mirror.reject", "message": "Unsupported app for streaming."}
        try:
            width = int(message.get("width", 0))
            height = int(message.get("height", 0))
        except (TypeError, ValueError):
            return {"kind": "mirror.reject", "message": "Unsupported screen size."}
        if width < 160 or height < 160 or width > 1920 or height > 1920:
            return {"kind": "mirror.reject", "message": "Unsupported screen size."}
        codec = message.get("codec", "jpeg")
        if codec not in ("jpeg", "h264"):
            return {"kind": "mirror.reject", "message": "Unsupported video codec."}
        self.stop_mirror()
        token = secrets.token_urlsafe(18)
        mode = "screen"
        if direction == "desktop_to_phone":
            region = None
            frame_source = None
            manager = None
            try:
                from linktolinux.services.virtual_display import get_virtual_display_manager

                manager = get_virtual_display_manager()
                region = manager.region()
            except Exception:
                region = None
            on_stop = None
            if region is not None and manager is not None and manager.backend in {"gnome", "portal"}:
                frame_source = manager.grab_jpeg
            if region is not None:
                def on_stop() -> None:
                    # The phone viewer closed: remove the extra monitor and restore the layout.
                    try:
                        from linktolinux.services.virtual_display import get_virtual_display_manager

                        get_virtual_display_manager().stop()
                    except Exception:
                        pass
            config = self.display_config if isinstance(self.display_config, dict) else {}
            profile = config.get("profile") if isinstance(config.get("profile"), str) else "Balanced"
            target_width = config.get("width") if isinstance(config.get("width"), int) else 1280
            target_height = config.get("height") if isinstance(config.get("height"), int) else 720
            target_fps = config.get("fps") if isinstance(config.get("fps"), int) else 30
            session = DesktopMirrorSenderSession(
                token,
                region=region,
                on_stop=on_stop,
                profile=profile,
                target_width=target_width,
                target_height=target_height,
                target_fps=target_fps,
                fast_usb=config.get("transport") == "usb",
                on_stats=self._publish_desktop_mirror_stats,
                frame_source=frame_source,
            )
            with self._desktop_mirror_lock:
                self._desktop_mirror = session
            if region is not None:
                mode = "extend"
        elif isinstance(app_package, str) and app_package:
            session = MirrorVideoSession(
                token,
                self._publish_app_stream_frame,
                on_event=self._publish_mirror_event,
                codec=codec,
                width=width,
                height=height,
                on_video=self._publish_app_stream_rgb,
            )
            with self._app_mirror_lock:
                self._app_mirror = session
                self._app_mirror_package = app_package
            self._publish_app_stream_state(app_package, "Waiting for the app stream…", True)
            mode = "app"
        else:
            session = MirrorVideoSession(
                token,
                self._publish_mirror_frame,
                on_audio=self._publish_mirror_audio,
                on_event=self._publish_mirror_event,
                codec=codec,
                width=width,
                height=height,
                on_video=self._publish_mirror_rgb,
            )
            with self._mirror_lock:
                self._mirror = session
        return {
            "kind": "mirror.accept",
            "port": PAIRING_PORT,
            "token": token,
            "codec": codec,
            "width": width,
            "height": height,
            "mode": mode,
        }

    def take_desktop_mirror(self, token: object) -> DesktopMirrorSenderSession | None:
        with self._desktop_mirror_lock:
            session = self._desktop_mirror
            if session is None or session.attached or not session.matches(token):
                return None
            session.attached = True
            return session

    def take_mirror(self, token: object) -> MirrorVideoSession | None:
        with self._mirror_lock:
            session = self._mirror
        if session is not None and not session.attached and session.matches(token):
            session.attached = True
            return session
        with self._app_mirror_lock:
            app_session = self._app_mirror
        if app_session is not None and not app_session.attached and app_session.matches(token):
            app_session.attached = True
            return app_session
        return None

    def _publish_mirror_frame(self, frame: bytes) -> None:
        for listener in tuple(self.mirror_listeners):
            try:
                listener(frame)
            except Exception:
                pass

    def _publish_mirror_rgb(self, frame: bytes, width: int, height: int) -> None:
        for listener in tuple(self.mirror_rgb_listeners):
            try:
                listener(frame, width, height)
            except Exception:
                pass

    def _publish_app_stream_rgb(self, frame: bytes, width: int, height: int) -> None:
        with self._app_mirror_lock:
            package = self._app_mirror_package
        for listener in tuple(self.app_stream_rgb_listeners):
            try:
                listener(package, frame, width, height)
            except Exception:
                pass

    def add_mirror_rgb_listener(self, listener: Callable[[bytes, int, int], None]) -> None:
        self.mirror_rgb_listeners.append(listener)

    def add_app_stream_listener(self, listener: Callable[[str, bytes], None]) -> None:
        self.app_stream_listeners.append(listener)

    def add_app_stream_rgb_listener(self, listener: Callable[[str, bytes, int, int], None]) -> None:
        self.app_stream_rgb_listeners.append(listener)

    def add_app_stream_state_listener(self, listener: Callable[[str, str, bool], None]) -> None:
        self.app_stream_state_listeners.append(listener)

    def _publish_app_stream_frame(self, frame: bytes) -> None:
        with self._app_mirror_lock:
            package = self._app_mirror_package
        for listener in tuple(self.app_stream_listeners):
            try:
                listener(package, frame)
            except Exception:
                pass

    def _publish_app_stream_state(self, package: str, message: str, active: bool) -> None:
        for listener in tuple(self.app_stream_state_listeners):
            try:
                listener(package, message, active)
            except Exception:
                pass

    def send_app_mirror_input(self, package: str, event: dict) -> bool:
        """Send one validated input event to the app that is streaming."""
        if not isinstance(event, dict) or not event:
            return False
        with self._app_mirror_lock:
            session = self._app_mirror
            current = self._app_mirror_package
        if session is None or (package and package != current):
            return False
        return session.send_control(event)

    def _publish_mirror_audio(self, payload: bytes) -> None:
        for listener in tuple(self.mirror_audio_listeners):
            try:
                listener(payload)
            except Exception:
                pass

    def _publish_mirror_event(self, event: dict) -> None:
        for listener in tuple(self.mirror_event_listeners):
            try:
                listener(dict(event))
            except Exception:
                pass

    def add_mirror_event_listener(self, listener: Callable[[dict], None]) -> None:
        self.mirror_event_listeners.append(listener)

    def _discard_transfer(self, transfer: dict) -> None:
        if not transfer:
            return
        stream = transfer.get("stream")
        if stream is not None and not stream.closed:
            stream.close()
        temporary = transfer.get("temporary")
        if temporary is not None:
            temporary.unlink(missing_ok=True)
        self._clear_transfer(transfer)

    def _finish_live_session(self, device_id: str) -> None:
        if self.connected_device_id != device_id:
            return
        self.session_connected = False
        self._active_socket = None
        self.phone_ring_requested = False
        self.phone_ring_active = False
        self.pending_media_command = None
        self.pending_app_launch = None
        self.pending_screen_request = None
        self.pending_control_request = None
        self.pending_desktop_share_request = None
        self.pending_notification_command = None
        with self._phonefs_lock:
            self._phonefs_request = None
            self._phonefs_download_id = ""
        with self._apps_lock:
            self._apps_request = None
        self.stop_mirror()
        status = dict(self.latest_status)
        status.update({"connected": False, "device_id": device_id, "last_seen": time.time()})
        self.latest_status = status
        if self.on_status is not None:
            self.on_status(device_id, status)
        for listener in tuple(self.status_listeners):
            try:
                listener(device_id, status)
            except Exception:
                pass
        self._paired_once = False
        self._expires_at = 0.0

    def _stop_expired(self) -> None:
        if not self._paired_once and self._expires_at and time.time() >= self._expires_at:
            if self._keep_listener:
                self._code = ""
                self._expires_at = 0.0
                self._expiry_timer = None
            else:
                self.stop()

    def stop(self) -> None:
        self.stop_mirror()
        self._keep_listener = False
        server, self._server = self._server, None
        active_socket, self._active_socket = self._active_socket, None
        self._expires_at = 0.0
        self._code = ""
        self._paired_once = False
        self._phone_clipboard_enabled = False
        self._pending_clipboard_text = None
        self.session_connected = False
        self.connected_device_id = ""
        self.connected_device_name = ""
        self.phone_ring_requested = False
        self.phone_ring_active = False
        self.pending_media_command = None
        self.pending_app_launch = None
        self.pending_screen_request = None
        self.pending_control_request = None
        self.pending_desktop_share_request = None
        with self._apps_lock:
            self._apps_request = None
        timer, self._expiry_timer = self._expiry_timer, None
        if timer is not None and timer is not threading.current_thread():
            timer.cancel()
        if server is not None:
            server.shutdown()
            server.server_close()
        self._tls_context = None
        if active_socket is not None:
            try:
                active_socket.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            active_socket.close()
        self._thread = None
