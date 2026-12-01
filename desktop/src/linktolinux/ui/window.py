from __future__ import annotations

import base64
import io
import json
import logging
import threading
import time
import webbrowser
from urllib.parse import urlencode
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from linktolinux.application import LinkToLinuxApplication

try:
    import gi

    gi.require_version("Gtk", "4.0")
    gi.require_version("Adw", "1")
    from gi.repository import Adw, Gio, GLib, Gtk, Gdk, GdkPixbuf, Pango
except (ImportError, ValueError):  # pragma: no cover - depends on system GTK packages
    Adw = None
    Gio = None
    GLib = None
    Gtk = None
    Gdk = None
    GdkPixbuf = None
    Pango = None

_LOGGER = logging.getLogger(__name__)

_PAGE_META: tuple[tuple[str, str, str], ...] = (
    ("home", "Home", "go-home-symbolic"),
    ("devices", "Devices", "phone-symbolic"),
    ("files", "Files", "folder-symbolic"),
    ("photos", "Photos", "image-x-generic-symbolic"),
    ("notifications", "Notifications", "preferences-system-notifications-symbolic"),
    ("clipboard", "Clipboard", "edit-copy-symbolic"),
    ("remote", "Remote input", "input-mouse-symbolic"),
    ("screen", "Screen", "video-display-symbolic"),
    ("settings", "Settings", "emblem-system-symbolic"),
    ("about", "About", "help-about-symbolic"),
)

_PAGE_SUBTITLES = {
    "home": "Connection status and quick actions",
    "devices": "Pair or manage trusted phones",
    "files": "Send and receive files",
    "photos": "Browse phone photos",
    "notifications": "Opt-in notification forwarding",
    "clipboard": "Opt-in text clipboard sharing",
    "remote": "Phone touchpad and keyboard",
    "screen": "Phone screen on this desktop",
    "settings": "Downloads and preferences",
    "about": "Version and project links",
}


def _format_file_size(size: int) -> str:
    amount = float(max(0, size))
    units = ("B", "KB", "MB", "GB", "TB")
    unit = units[0]
    for unit in units:
        if amount < 1000 or unit == units[-1]:
            break
        amount /= 1000
    return f"{amount:.0f} {unit}" if unit == "B" else f"{amount:.1f} {unit}"


class LinkToLinuxWindow:
    """GTK4/libadwaita application window for the desktop client."""

    def __init__(self, model: "LinkToLinuxApplication") -> None:
        if Adw is None or Gtk is None or Gio is None:
            raise RuntimeError(
                "GTK4, libadwaita, and PyGObject are required to open the desktop window. "
                "Install python3-gi, gir1.2-gtk-4.0, and gir1.2-adw-1."
            )
        self.model = model
        self.model.pairing_server.add_pairing_listener(self._on_pairing_completed)
        self.model.pairing_server.add_status_listener(self._on_phone_status)
        self.model.pairing_server.add_file_listener(self._on_file_received)
        self.model.pairing_server.add_file_sent_listener(self._on_desktop_file_sent)
        self.model.pairing_server.add_mirror_listener(self._on_mirror_frame)
        self._mirror_picture: Any = None
        self._mirror_status: Any = None
        self._mirror_pending: bytes | None = None
        self._mirror_lock = threading.Lock()
        self.model.pairing_server.add_transfer_progress_listener(self._on_transfer_progress)
        self.model.pairing_server.add_clipboard_listener(self._on_phone_clipboard)
        self.model.pairing_server.add_notification_listener(self._on_phone_notification)
        self.model.pairing_server.add_phone_photos_listener(self._on_phone_photos)
        self.model.pairing_server.add_photo_preview_listener(self._on_photo_preview)
        self.application = Adw.Application(
            application_id="io.github.linktolinux.LinkToLinux",
            flags=Gio.ApplicationFlags.DEFAULT_FLAGS,
        )
        self.application.connect("activate", self._on_activate)
        self.window: Any = None
        self.stack: Any = None
        self._split_view: Any = None
        self._content_page: Any = None
        self._window_title: Any = None
        self._sidebar_switcher: Any = None
        self._home_shell: Any = None
        self._pairing_ui: dict[str, Any] | None = None
        self._refresh_trusted_devices: Any = None
        self._home_connection_label: Any = None
        self._home_connection_message: Any = None
        self._home_status_chip: Any = None
        self._home_ring_button: Any = None
        self._home_ring_status: Any = None
        self._home_media_label: Any = None
        self._home_media_note: Any = None
        self._home_media_buttons: list[Any] = []
        self._home_media_button_actions: dict[str, Any] = {}
        self._home_status_label: Any = None
        self._home_status_widgets: dict[str, Any] = {}
        self._home_media_controls: Any = None
        self._home_progress: dict[str, Any] | None = None
        self._files_progress: dict[str, Any] | None = None
        self._files_choose_button: Any = None
        self._files_queue_status: Any = None
        self._files_connected_shown: bool | None = None
        self._sidebar_button: Any = None
        self._clipboard: Any = None
        self._last_remote_clipboard = ""
        self._clipboard_status_row: Any = None
        self._status_refresh_source = 0
        self._photo_page_connected = self.model.pairing_server.session_connected
        self._remote_page_connected = self.model.pairing_server.session_connected
        self._update_banner: Any = None
        self._update_banner_info: dict | None = None

    def start(self) -> int:
        return self.application.run(None)

    def _on_activate(self, application: Any) -> None:
        if self.window is not None:
            self.window.present()
            return

        self.window = Adw.ApplicationWindow(application=application)
        self.window.connect("close-request", self._on_close_request)
        self.window.set_title("Link to Linux")
        self.window.set_default_size(1100, 760)
        self.window.set_size_request(720, 520)

        self._install_styles()

        self.stack = Adw.ViewStack()
        self.stack.set_hexpand(True)
        self.stack.set_vexpand(True)
        self.stack.set_enable_transitions(True)
        self._add_pages()
        self.stack.connect("notify::visible-child-name", self._on_visible_page_changed)

        sidebar_toolbar = Adw.ToolbarView()
        sidebar_header = Adw.HeaderBar()
        sidebar_header.set_title_widget(Gtk.Label(label="Link to Linux"))
        sidebar_toolbar.add_top_bar(sidebar_header)
        self._sidebar_switcher = Adw.ViewSwitcherSidebar()
        self._sidebar_switcher.set_stack(self.stack)
        sidebar_toolbar.set_content(self._sidebar_switcher)
        sidebar_page = Adw.NavigationPage(title="Link to Linux", tag="sidebar")
        sidebar_page.set_child(sidebar_toolbar)
        sidebar_page.set_size_request(220, -1)

        content_toolbar = Adw.ToolbarView()
        content_header = Adw.HeaderBar()
        self._window_title = Adw.WindowTitle(title="Home", subtitle=_PAGE_SUBTITLES["home"])
        content_header.set_title_widget(self._window_title)
        self._sidebar_button = Gtk.Button.new_from_icon_name("sidebar-show-symbolic")
        self._sidebar_button.add_css_class("flat")
        self._sidebar_button.set_tooltip_text("Show navigation")
        self._sidebar_button.connect("clicked", self._toggle_sidebar)
        content_header.pack_start(self._sidebar_button)
        content_toolbar.add_top_bar(content_header)
        content_toolbar.set_content(self.stack)
        self._content_page = Adw.NavigationPage(title="Home", tag="content")
        self._content_page.set_child(content_toolbar)

        self._split_view = Adw.NavigationSplitView()
        self._split_view.set_min_sidebar_width(220)
        self._split_view.set_max_sidebar_width(280)
        self._split_view.set_sidebar_width_fraction(0.28)
        self._split_view.set_sidebar(sidebar_page)
        self._split_view.set_content(self._content_page)
        self._split_view.connect("notify::collapsed", lambda *_args: self._sync_sidebar_button())

        breakpoint = Adw.Breakpoint.new(Adw.BreakpointCondition.parse("max-width: 520sp"))
        breakpoint.add_setter(self._split_view, "collapsed", True)
        breakpoint.add_setter(self._sidebar_switcher, "mode", Adw.SidebarMode.PAGE)
        self.window.add_breakpoint(breakpoint)

        self.window.set_content(self._split_view)
        self.window.present()
        self._sync_sidebar_button()
        self._status_refresh_source = GLib.timeout_add_seconds(1, self._status_tick)
        display = Gdk.Display.get_default()
        if display is not None:
            self._clipboard = display.get_clipboard()
            self._clipboard.connect("changed", self._on_local_clipboard_changed)

        self.model.update_checker.start_periodic_checks(self)

    def _on_visible_page_changed(self, _stack: Any, _property: Any) -> None:
        name = self.stack.get_visible_child_name() if self.stack is not None else "home"
        title = next((item[1] for item in _PAGE_META if item[0] == name), "Home")
        if self._window_title is not None:
            self._window_title.set_title(title)
            self._window_title.set_subtitle(_PAGE_SUBTITLES.get(name or "home", ""))
        if self._content_page is not None:
            self._content_page.set_title(title)
        if self._split_view is not None and self._split_view.get_collapsed():
            self._split_view.set_show_content(True)

    def _sync_sidebar_button(self) -> bool:
        collapsed = bool(self._split_view is not None and self._split_view.get_collapsed())
        if self._sidebar_button is not None:
            self._sidebar_button.set_visible(collapsed)
        return False

    def _toggle_sidebar(self, _button: Any) -> None:
        if self._split_view is None or not self._split_view.get_collapsed():
            return
        self._split_view.set_show_content(not self._split_view.get_show_content())

    def _on_close_request(self, _window: Any) -> bool:
        if self._status_refresh_source:
            GLib.source_remove(self._status_refresh_source)
            self._status_refresh_source = 0
        self.model.update_checker.stop_periodic_checks()
        self.model.pairing_server.stop()
        return False

    def show_update_banner(self, info: dict) -> None:
        """Show an update banner on the home page."""
        version = info.get("version")
        if (
            self._update_banner is not None
            or not isinstance(version, str)
            or version == self.model.settings.last_notified_update_version
        ):
            return

        self._update_banner_info = info
        banner = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        banner.add_css_class("card")
        banner.set_margin_top(12)
        banner.set_margin_bottom(4)
        banner.set_margin_start(20)
        banner.set_margin_end(20)
        inner = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        inner.set_margin_top(14)
        inner.set_margin_bottom(14)
        inner.set_margin_start(16)
        inner.set_margin_end(16)
        title = Gtk.Label(label=f"Update available · {info['version']}", xalign=0)
        title.add_css_class("heading")
        inner.append(title)
        notes = (info.get("notes") or "").strip()
        published_at = info.get("published_at", "")
        summary = notes[:160] + ("…" if len(notes) > 160 else "")
        if published_at:
            summary = f"Published {published_at}. {summary}".strip()
        if summary:
            body = Gtk.Label(label=summary, xalign=0, wrap=True)
            body.add_css_class("dim-label")
            inner.append(body)
        actions = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        later = Gtk.Button(label="Later")
        later.add_css_class("flat")
        later.connect("clicked", self._dismiss_update_banner)
        download = Gtk.Button(label="Download update")
        download.add_css_class("suggested-action")
        download.connect("clicked", self._open_update_url)
        actions.append(later)
        actions.append(download)
        inner.append(actions)
        banner.append(inner)

        if self._home_shell is not None:
            first = self._home_shell.get_first_child()
            if first is not None:
                self._home_shell.insert_child_before(banner, first)
            else:
                self._home_shell.append(banner)
            self._update_banner = banner
            self.model.update_checker.mark_notified(version)

    def _dismiss_update_banner(self, _button: Any) -> None:
        if self._update_banner is not None and self._home_shell is not None:
            self._home_shell.remove(self._update_banner)
            self._update_banner = None
        self._update_banner_info = None

    def _open_update_url(self, _button: Any) -> None:
        if self._update_banner_info:
            url = self._update_banner_info.get("url") or self._update_banner_info.get("release_url")
            try:
                if url and not webbrowser.open(url):
                    _LOGGER.warning("No browser accepted the update URL.")
            except webbrowser.Error as error:
                _LOGGER.warning("Could not open the update URL: %s", type(error).__name__)
        self._dismiss_update_banner(None)

    def _on_pairing_completed(self, _device_id: str, device_name: str) -> None:
        if GLib is not None:
            GLib.idle_add(self._refresh_paired_pages, device_name)

    def _on_phone_status(self, _device_id: str, _status: dict) -> None:
        if GLib is not None:
            GLib.idle_add(self._update_home_status)
            connected = self.model.pairing_server.session_connected
            if connected != self._photo_page_connected:
                self._photo_page_connected = connected
                GLib.idle_add(self._refresh_photos_if_visible)
            if connected != self._remote_page_connected:
                self._remote_page_connected = connected
                GLib.idle_add(self._refresh_remote_if_visible)

    def _refresh_remote_if_visible(self) -> bool:
        if self.stack is not None and self.stack.get_visible_child_name() == "remote":
            self._refresh_page("remote")
        return False

    def _refresh_photos_if_visible(self) -> bool:
        if self.stack is not None and self.stack.get_visible_child_name() == "photos":
            self._refresh_page("photos")
        return False

    def _update_home_status(self) -> bool:
        phone = self.model.phone_status
        connected = self.model.pairing_server.session_connected
        name = phone.get("device_name", self.model.pairing_server.connected_device_name)
        if self._home_status_chip is not None:
            self._home_status_chip.set_text(
                "Connected" if connected else "Offline" if phone.get("device_id") else "Not paired"
            )
        if self._home_connection_label is not None:
            self._home_connection_label.set_text(
                name if (connected or phone.get("device_id")) else "No phone paired"
            )
        if self._home_connection_message is not None:
            self._home_connection_message.set_text(
                "Secure link active."
                if connected
                else "Open Devices to reconnect."
                if phone.get("device_id")
                else "Pair an Android phone on your local network."
            )
        ring_requested = self.model.pairing_server.phone_ring_requested
        ring_active = self.model.pairing_server.phone_ring_active
        if self._home_ring_button is not None:
            self._home_ring_button.set_label("Stop ringing" if ring_requested else "Ring phone")
            self._home_ring_button.set_sensitive(connected)
        if self._home_ring_status is not None:
            self._home_ring_status.set_text(
                "Phone is ringing"
                if ring_active
                else "Waiting for the phone…"
                if ring_requested
                else "Uses the ringtone set on Android."
            )
        has_media = phone.get("media_available") is True
        if self._home_media_label is not None:
            title, artist = phone.get("media_title", ""), phone.get("media_artist", "")
            self._home_media_label.set_text(
                f"{title} · {artist}"
                if title and artist
                else title
                or artist
                or (
                    "Media session active"
                    if has_media
                    else "Notification access needed"
                    if connected and phone.get("media_access_granted") is not True
                    else "No active media session"
                )
            )
        if self._home_media_note is not None:
            self._home_media_note.set_text(
                "Enable Link to Linux under Android notification access."
                if connected and phone.get("media_access_granted") is not True
                else "Controls the active Android media session."
                if connected
                else "Connect your phone to control media."
            )
        for action, button in self._home_media_button_actions.items():
            capability = "media_can_play_pause" if action == "play_pause" else f"media_can_{action}"
            button.set_sensitive(connected and has_media and phone.get(capability) is True)
            if action == "play_pause":
                playing = phone.get("media_playing") is True
                button.set_icon_name("media-playback-pause-symbolic" if playing else "media-playback-start-symbolic")
                button.set_tooltip_text("Pause" if playing else "Play")
        if self._home_media_controls is not None:
            self._home_media_controls.set_visible(connected and has_media)
        battery = phone.get("battery_percent")
        total, free = phone.get("storage_total_bytes"), phone.get("storage_free_bytes")
        if "battery_value" in self._home_status_widgets:
            self._home_status_widgets["battery_value"].set_text(f"{battery}%" if isinstance(battery, int) else "—")
            self._home_status_widgets["battery_note"].set_text(
                "Charging" if phone.get("charging") else "On battery" if isinstance(battery, int) else "Waiting for phone"
            )
            self._home_status_widgets["battery_bar"].set_visible(isinstance(battery, int))
            if isinstance(battery, int):
                self._home_status_widgets["battery_bar"].set_fraction(battery / 100)
            if isinstance(total, int) and total > 0 and isinstance(free, int):
                self._home_status_widgets["storage_value"].set_text(f"{_format_file_size(free)} free")
                self._home_status_widgets["storage_note"].set_text(f"of {_format_file_size(total)}")
                self._home_status_widgets["storage_bar"].set_visible(True)
                self._home_status_widgets["storage_bar"].set_fraction(max(0, min(1, (total - free) / total)))
            else:
                self._home_status_widgets["storage_value"].set_text("—")
                self._home_status_widgets["storage_note"].set_text("Waiting for phone")
                self._home_status_widgets["storage_bar"].set_visible(False)
            self._home_status_widgets["model"].set_text(phone.get("model", "Waiting for phone"))
            stamp = phone.get("last_seen")
            age = max(0, int(time.time() - stamp)) if isinstance(stamp, (float, int)) else None
            self._home_status_widgets["last_seen"].set_text(
                "Just now"
                if connected and (age is None or age < 30)
                else f"{age}s ago"
                if age is not None
                else "Not connected"
            )
        if self._files_choose_button is not None:
            self._files_choose_button.set_sensitive(connected)
        if self._files_queue_status is not None and self._files_connected_shown != connected:
            self._files_queue_status.set_text(
                "Waiting for a phone connection." if not connected else "Ready · maximum 2 GB per file"
            )
            self._files_connected_shown = connected
        if self._clipboard_status_row is not None:
            both_enabled = self.model.clipboard_service.enabled and phone.get("clipboard_enabled") is True
            self._clipboard_status_row.set_subtitle(
                "Sharing enabled on both devices"
                if connected and both_enabled
                else "Enable here and on Android"
                if connected
                else "Waiting for phone connection"
            )
        return False

    def _status_tick(self) -> bool:
        self._update_home_status()
        return True

    def _on_file_received(self, received: dict) -> None:
        if GLib is not None:
            GLib.idle_add(
                self._notify_transfer,
                f"Received {received.get('filename', 'file')}",
                "The Android phone finished sending this file to the desktop.",
            )
            GLib.idle_add(self._refresh_page, "files")
            if received.get("category") == "photo":
                GLib.idle_add(self._refresh_page, "photos")

    def _on_desktop_file_sent(self, sent: dict) -> None:
        if GLib is not None:
            GLib.idle_add(
                self._notify_transfer,
                f"Phone received {sent.get('filename', 'file')}",
                "The Android phone verified the completed transfer.",
            )
            GLib.idle_add(self._refresh_page, "files")

    def _progress_card(self) -> dict[str, Any]:
        frame, content = self._card("", "")
        title = Gtk.Label(xalign=0)
        title.add_css_class("heading")
        title.set_wrap(True)
        bar = Gtk.ProgressBar()
        detail = Gtk.Label(xalign=0)
        detail.add_css_class("dim-label")
        detail.set_wrap(True)
        content.append(title)
        content.append(bar)
        content.append(detail)
        frame.set_visible(False)
        return {"frame": frame, "title": title, "bar": bar, "detail": detail}

    def _on_transfer_progress(self, snapshot: dict | None) -> None:
        if GLib is not None:
            GLib.idle_add(self._apply_transfer_progress, snapshot)

    def _apply_transfer_progress(self, snapshot: dict | None) -> bool:
        for widgets in (self._home_progress, self._files_progress):
            if not widgets:
                continue
            try:
                frame = widgets["frame"]
                if not snapshot:
                    frame.set_visible(False)
                    continue
                total = snapshot.get("total", -1)
                done = snapshot.get("transferred", 0)
                direction = "Sending" if snapshot.get("direction") == "outgoing" else "Receiving"
                widgets["title"].set_text(f"{direction} {snapshot.get('filename', 'file')}")
                if isinstance(total, int) and total > 0 and isinstance(done, int):
                    widgets["bar"].set_fraction(max(0.0, min(1.0, done / total)))
                    widgets["detail"].set_text(f"{_format_file_size(done)} of {_format_file_size(total)}")
                else:
                    widgets["bar"].pulse()
                    widgets["detail"].set_text(_format_file_size(done if isinstance(done, int) else 0))
                frame.set_visible(True)
            except Exception:
                continue
        return False

    def _notify_transfer(self, title: str, body: str) -> None:
        notification = Gio.Notification.new(title)
        notification.set_body(body)
        notification.set_icon(Gio.ThemedIcon.new("folder-download-symbolic"))
        self.application.send_notification(None, notification)
        return False

    def _on_phone_clipboard(self, _device_id: str, text: str) -> None:
        if GLib is not None:
            GLib.idle_add(self._apply_remote_clipboard, text)

    def _on_phone_notification(self, notification: dict) -> None:
        if self.model.notification_service.filter.enabled and GLib is not None:
            GLib.idle_add(self._show_phone_notification, notification)

    def _show_phone_notification(self, notification: dict) -> bool:
        app = notification.get("app_name", "Phone")
        title = notification.get("title", "Notification")
        body = notification.get("body", "")
        item = Gio.Notification.new(f"{app}: {title}")
        if body:
            item.set_body(body)
        item.set_icon(Gio.ThemedIcon.new("preferences-system-notifications-symbolic"))
        self.application.send_notification(None, item)
        return False

    def _on_phone_photos(self, _photos: list[dict]) -> None:
        if GLib is not None:
            GLib.idle_add(self._refresh_page, "photos")

    def _on_photo_preview(self, preview: dict) -> None:
        if GLib is not None:
            GLib.idle_add(self._show_photo_preview, preview)

    def _show_photo_preview(self, preview: dict) -> bool:
        self.model.pairing_server.phone_photos_message = ""
        picture = Gtk.Picture.new_for_filename(preview["path"])
        picture.set_can_shrink(True)
        picture.set_content_fit(Gtk.ContentFit.CONTAIN)
        viewer = Adw.Window(transient_for=self.window, title=preview.get("filename", "Phone photo"))
        viewer.set_default_size(900, 700)
        toolbar = Adw.ToolbarView()
        header = Adw.HeaderBar()
        close_button = Gtk.Button.new_from_icon_name("window-close-symbolic")
        close_button.set_tooltip_text("Close image viewer")
        close_button.connect("clicked", lambda _button: viewer.close())
        header.pack_end(close_button)
        toolbar.add_top_bar(header)
        toolbar.set_content(picture)
        viewer.set_content(toolbar)
        keys = Gtk.EventControllerKey.new()
        keys.connect(
            "key-pressed",
            lambda _controller, keyval, _keycode, _state: viewer.close() or True if keyval == Gdk.KEY_Escape else False,
        )
        viewer.add_controller(keys)
        viewer.present()
        return False

    def _apply_remote_clipboard(self, text: str) -> bool:
        if self.model.clipboard_service.enabled and self._clipboard is not None:
            self._last_remote_clipboard = text
            self._clipboard.set(text)
            if self._clipboard_status_row is not None:
                self._clipboard_status_row.set_subtitle("Received text from Android")
        return False

    def _on_local_clipboard_changed(self, clipboard: Any) -> None:
        if not self.model.clipboard_service.enabled or not self.model.pairing_server.session_connected:
            return
        clipboard.read_text_async(None, self._local_clipboard_ready)

    def _local_clipboard_ready(self, clipboard: Any, result: Any) -> None:
        try:
            text = clipboard.read_text_finish(result)
        except Exception:
            return
        if text is None or text == self._last_remote_clipboard:
            self._last_remote_clipboard = ""
            return
        if len(text.encode("utf-8")) <= 64 * 1024:
            self.model.pairing_server.queue_clipboard_text(text)
            self._update_home_status()

    def _refresh_paired_pages(self, device_name: str) -> bool:
        current_page = self.stack.get_visible_child_name() if self.stack is not None else None
        self._refresh_page("home")
        if current_page == "devices" and self._pairing_ui is not None:
            ui = self._pairing_ui
            source_id = ui.get("countdown_source", 0)
            if source_id:
                GLib.source_remove(source_id)
                ui["countdown_source"] = 0
            ui["endpoint_label"].set_visible(False)
            ui["code_label"].set_visible(False)
            ui["fingerprint_label"].set_visible(False)
            ui["qr_image"].clear()
            ui["qr_image"].set_visible(False)
            ui["result_label"].set_text(f"Paired · {device_name} is trusted.")
            ui["start_button"].set_sensitive(True)
            ui["stop_button"].set_sensitive(False)
            if self._refresh_trusted_devices is not None:
                self._refresh_trusted_devices()
        else:
            self._refresh_page("devices")
        return False

    def _install_styles(self) -> None:
        provider = Gtk.CssProvider()
        provider.load_from_data(
            b"""
            .metric-tile { padding: 4px; }
            .empty-state { padding: 20px; }
            .status-chip {
                background-color: alpha(@accent_color, 0.14);
                color: @accent_color;
                border-radius: 999px;
                padding: 2px 10px;
                font-weight: 600;
            }
            """
        )
        Gtk.StyleContext.add_provider_for_display(
            self.window.get_display(), provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
        )

    def _add_pages(self) -> None:
        builders = {
            "home": self._home_page,
            "devices": self._devices_page,
            "files": self._files_page,
            "photos": self._photos_page,
            "notifications": self._notifications_page,
            "clipboard": self._clipboard_page,
            "remote": self._remote_input_page,
            "screen": self._screen_page,
            "settings": self._settings_page,
            "about": self._about_page,
        }
        for name, title, icon_name in _PAGE_META:
            self.stack.add_titled_with_icon(builders[name](), name, title, icon_name)

    @staticmethod
    def _page(title: str, subtitle: str = "") -> tuple[Any, Any]:
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16)
        page.set_margin_top(24)
        page.set_margin_bottom(24)
        page.set_margin_start(24)
        page.set_margin_end(24)

        heading = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        title_label = Gtk.Label(label=title)
        title_label.add_css_class("title-1")
        title_label.set_xalign(0)
        heading.append(title_label)
        if subtitle:
            subtitle_label = Gtk.Label(label=subtitle)
            subtitle_label.add_css_class("dim-label")
            subtitle_label.set_xalign(0)
            subtitle_label.set_wrap(True)
            heading.append(subtitle_label)
        page.append(heading)
        return page, heading

    @staticmethod
    def _card(title: str, description: str = "") -> tuple[Any, Any]:
        frame = Gtk.Frame()
        frame.add_css_class("card")
        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        content.set_margin_top(16)
        content.set_margin_bottom(16)
        content.set_margin_start(16)
        content.set_margin_end(16)
        if title:
            label = Gtk.Label(label=title)
            label.add_css_class("heading")
            label.set_xalign(0)
            content.append(label)
        if description:
            label = Gtk.Label(label=description)
            label.set_xalign(0)
            label.set_wrap(True)
            label.add_css_class("dim-label")
            content.append(label)
        frame.set_child(content)
        return frame, content

    @staticmethod
    def _scroll(page: Any) -> Any:
        scroll = Gtk.ScrolledWindow()
        scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scroll.set_hexpand(True)
        scroll.set_vexpand(True)
        clamp = Adw.Clamp()
        clamp.set_maximum_size(840)
        clamp.set_tightening_threshold(640)
        clamp.set_child(page)
        scroll.set_child(clamp)
        return scroll

    @staticmethod
    def _empty_state(icon_name: str, title: str, detail: str) -> Any:
        frame, content = LinkToLinuxWindow._card("", "")
        content.add_css_class("empty-state")
        icon = Gtk.Image.new_from_icon_name(icon_name)
        icon.set_pixel_size(32)
        icon.add_css_class("dim-label")
        heading = Gtk.Label(label=title)
        heading.add_css_class("title-3")
        heading.set_xalign(0)
        detail_label = Gtk.Label(label=detail)
        detail_label.set_xalign(0)
        detail_label.set_wrap(True)
        detail_label.add_css_class("dim-label")
        content.append(icon)
        content.append(heading)
        content.append(detail_label)
        return frame

    def _home_page(self) -> Any:
        self._home_progress = None
        shell = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        self._home_shell = shell
        page, _ = self._page("Home", "Phone status and quick actions.")
        phone = self.model.phone_status
        connected = self.model.pairing_server.session_connected
        self._home_progress = self._progress_card()
        page.append(self._home_progress["frame"])

        frame, content = self._card("", "")
        header = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=16)
        text_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        text_col.set_hexpand(True)
        chip = Gtk.Label(label="Connected" if connected else "Offline" if phone.get("device_id") else "Not paired")
        chip.add_css_class("status-chip")
        chip.set_halign(Gtk.Align.START)
        text_col.append(chip)
        self._home_status_chip = chip
        status = Gtk.Label(
            label=(
                f"{phone.get('device_name', self.model.pairing_server.connected_device_name)}"
                if connected or phone.get("device_id")
                else "No phone paired"
            )
        )
        status.add_css_class("title-2")
        status.set_xalign(0)
        status.set_wrap(True)
        text_col.append(status)
        self._home_connection_label = status
        message = Gtk.Label(
            label=(
                "Secure link active."
                if connected
                else "Open Devices to reconnect."
                if phone.get("device_id")
                else "Pair an Android phone on your local network."
            )
        )
        message.set_xalign(0)
        message.set_wrap(True)
        message.add_css_class("dim-label")
        text_col.append(message)
        self._home_connection_message = message
        header.append(text_col)

        actions = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        actions.set_valign(Gtk.Align.CENTER)
        action = Gtk.Button(label="Manage devices" if connected or phone.get("device_id") else "Pair a device")
        if not connected:
            action.add_css_class("suggested-action")
        action.connect("clicked", lambda _button: self.stack.set_visible_child_name("devices"))
        actions.append(action)
        ring_button = Gtk.Button(label="Ring phone")
        ring_button.set_sensitive(connected)
        ring_button.connect("clicked", self._toggle_phone_ring)
        actions.append(ring_button)
        header.append(actions)
        content.append(header)
        self._home_ring_button = ring_button
        ring_status = Gtk.Label(label="Uses the ringtone set on Android.", xalign=0)
        ring_status.add_css_class("dim-label")
        ring_status.set_wrap(True)
        content.append(ring_status)
        self._home_ring_status = ring_status
        page.append(frame)

        media_frame, media_content = self._card("Media", "Control audio playing on your phone.")
        media_title = Gtk.Label(label="No active media session", xalign=0, wrap=True)
        media_title.add_css_class("title-4")
        media_content.append(media_title)
        media_controls = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        media_controls.set_visible(False)
        self._home_media_controls = media_controls
        self._home_media_buttons = []
        self._home_media_button_actions = {}
        for action_name, icon_name, tooltip in (
            ("previous", "media-skip-backward-symbolic", "Previous"),
            ("play_pause", "media-playback-start-symbolic", "Play"),
            ("next", "media-skip-forward-symbolic", "Next"),
        ):
            button = Gtk.Button.new_from_icon_name(icon_name)
            button.set_tooltip_text(tooltip)
            button.set_sensitive(False)
            button.connect("clicked", lambda _button, value=action_name: self._request_media_control(value))
            media_controls.append(button)
            self._home_media_buttons.append(button)
            self._home_media_button_actions[action_name] = button
        media_content.append(media_controls)
        media_note = Gtk.Label(label="Requires Android notification access.", xalign=0, wrap=True)
        media_note.add_css_class("dim-label")
        media_content.append(media_note)
        self._home_media_label = media_title
        self._home_media_note = media_note
        page.append(media_frame)

        metrics, metric_content = self._card("Phone status")
        grid = Gtk.Grid(column_spacing=12, row_spacing=12)
        grid.set_column_homogeneous(True)
        self._home_status_widgets = {}
        for column, (key, title) in enumerate((("battery", "Battery"), ("storage", "Storage"))):
            tile, tile_content = self._card("", "")
            tile_content.add_css_class("metric-tile")
            tile_content.set_spacing(4)
            tile_content.set_margin_top(10)
            tile_content.set_margin_bottom(10)
            eyebrow = Gtk.Label(label=title, xalign=0)
            eyebrow.add_css_class("caption")
            eyebrow.add_css_class("dim-label")
            value = Gtk.Label(label="—", xalign=0)
            value.add_css_class("title-2")
            note = Gtk.Label(label="Waiting", xalign=0)
            note.add_css_class("dim-label")
            bar = Gtk.ProgressBar()
            bar.set_fraction(0)
            bar.set_visible(False)
            tile_content.append(eyebrow)
            tile_content.append(value)
            tile_content.append(note)
            tile_content.append(bar)
            grid.attach(tile, column, 0, 1, 1)
            self._home_status_widgets[f"{key}_value"] = value
            self._home_status_widgets[f"{key}_note"] = note
            self._home_status_widgets[f"{key}_bar"] = bar
        details = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        model_label = Gtk.Label(label=phone.get("model", "Waiting for phone"), xalign=0)
        model_label.set_hexpand(True)
        last_seen_label = Gtk.Label(label="Just now" if connected else "Not connected", xalign=1)
        last_seen_label.add_css_class("dim-label")
        details.append(model_label)
        details.append(last_seen_label)
        grid.attach(details, 0, 1, 2, 1)
        self._home_status_widgets["model"] = model_label
        self._home_status_widgets["last_seen"] = last_seen_label
        metric_content.append(grid)
        self._home_status_label = None
        self._update_home_status()
        page.append(metrics)

        page.append(self._feature_summary())
        self._apply_transfer_progress(self.model.pairing_server.transfer_progress())
        shell.append(self._scroll(page))
        if self._update_banner_info is not None and self._update_banner is None:
            info = self._update_banner_info
            self._update_banner_info = None
            self.show_update_banner(info)
        return shell

    def _toggle_phone_ring(self, _button: Any) -> None:
        server = self.model.pairing_server
        server.set_phone_ringing(not server.phone_ring_requested)
        self._update_home_status()

    def _request_media_control(self, action: str) -> None:
        self.model.pairing_server.request_media_control(action)

    def _feature_summary(self) -> Any:
        group = Adw.PreferencesGroup(title="Features")
        for title, subtitle, target, icon_name in (
            ("Files", "Transfer files with explicit access", "files", "folder-symbolic"),
            ("Photos", "Browse authorized phone photos", "photos", "image-x-generic-symbolic"),
            ("Notifications", "Forward selected notifications", "notifications", "preferences-system-notifications-symbolic"),
            ("Clipboard", "Share plain text when enabled", "clipboard", "edit-copy-symbolic"),
            ("Remote input", "Use the phone as a touchpad", "remote", "input-mouse-symbolic"),
        ):
            row = Adw.ActionRow(title=title, subtitle=subtitle)
            row.set_activatable(True)
            row.connect("activated", lambda _row, page=target: self.stack.set_visible_child_name(page))
            row.add_prefix(Gtk.Image.new_from_icon_name(icon_name))
            row.add_suffix(Gtk.Image.new_from_icon_name("go-next-symbolic"))
            group.add(row)
        return group

    def _devices_page(self) -> Any:
        previous = self._pairing_ui or {}
        old_source = previous.get("countdown_source", 0)
        if old_source:
            GLib.source_remove(old_source)
        page, _ = self._page("Devices", "Pair over your local network with a short-lived code.")
        form, content = self._card(
            "Pair a phone",
            "Start pairing to show a QR code, address, and 6-digit code. It expires after three minutes.",
        )
        qr_image = Gtk.Image()
        qr_image.set_visible(False)
        qr_image.set_pixel_size(220)
        qr_image.set_halign(Gtk.Align.CENTER)
        code_label = Gtk.Label(xalign=0)
        code_label.add_css_class("title-1")
        code_label.add_css_class("monospace")
        code_label.set_selectable(True)
        code_label.set_visible(False)
        endpoint_label = Gtk.Label(xalign=0)
        endpoint_label.set_selectable(True)
        endpoint_label.set_visible(False)
        fingerprint_label = Gtk.Label(xalign=0, wrap=True)
        fingerprint_label.add_css_class("monospace")
        fingerprint_label.add_css_class("caption")
        fingerprint_label.add_css_class("dim-label")
        fingerprint_label.set_selectable(True)
        fingerprint_label.set_visible(False)
        content.append(qr_image)
        content.append(code_label)
        content.append(endpoint_label)
        content.append(fingerprint_label)

        actions = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        start_button = Gtk.Button(label="Start pairing")
        start_button.add_css_class("suggested-action")
        stop_button = Gtk.Button(label="Stop")
        stop_button.set_sensitive(False)
        actions.append(start_button)
        actions.append(stop_button)
        content.append(actions)
        result_label = Gtk.Label(label="Pairing is off until you start a session.", xalign=0, wrap=True)
        result_label.add_css_class("dim-label")
        content.append(result_label)
        countdown_source = 0
        qr_error = ""
        self._pairing_ui = {
            "endpoint_label": endpoint_label,
            "code_label": code_label,
            "fingerprint_label": fingerprint_label,
            "qr_image": qr_image,
            "result_label": result_label,
            "start_button": start_button,
            "stop_button": stop_button,
            "countdown_source": 0,
        }

        def show_idle(message: str) -> None:
            endpoint_label.set_visible(False)
            code_label.set_visible(False)
            fingerprint_label.set_visible(False)
            qr_image.clear()
            qr_image.set_visible(False)
            result_label.set_text(message)
            start_button.set_sensitive(True)
            stop_button.set_sensitive(False)

        def present_advertisement(advertisement: Any) -> None:
            nonlocal qr_error
            endpoint_label.set_text(f"{advertisement.host}:{advertisement.port}")
            endpoint_label.set_visible(True)
            code_label.set_text(advertisement.code)
            code_label.set_visible(True)
            fingerprint = ":".join(
                advertisement.fingerprint[index : index + 2].upper()
                for index in range(0, len(advertisement.fingerprint), 2)
            )
            fingerprint_label.set_text(fingerprint)
            fingerprint_label.set_visible(True)
            pairing_qr = {
                "kind": "linktolinux.pair",
                "version": 1,
                "host": advertisement.host,
                "port": advertisement.port,
                "code": advertisement.code,
                "fingerprint": advertisement.fingerprint,
            }
            pairing_uri = "linktolinux://pair?" + urlencode(
                {key: value for key, value in pairing_qr.items() if key != "kind"}
            )
            try:
                import segno

                qr_bytes = io.BytesIO()
                segno.make(pairing_uri).save(qr_bytes, kind="png", scale=7, border=3)
                loader = GdkPixbuf.PixbufLoader.new_with_type("png")
                loader.write(qr_bytes.getvalue())
                loader.close()
                qr_image.set_from_pixbuf(loader.get_pixbuf())
                qr_image.set_visible(True)
                qr_error = ""
            except Exception as error:
                qr_image.set_visible(False)
                qr_error = f"QR unavailable ({error})."
            start_button.set_sensitive(False)
            stop_button.set_sensitive(True)

        def update_countdown() -> bool:
            advertisement = self.model.pairing_server.advertisement
            if advertisement is None:
                show_idle("Pairing ended. Start a new session and scan its QR code.")
                self._pairing_ui["countdown_source"] = 0
                return False
            remaining = max(0, int(advertisement.expires_at - time.time() + 0.999))
            instruction = (
                f"{qr_error} Enter the address, code, and fingerprint manually."
                if qr_error
                else "Scan with the Android app, or enter the code manually."
            )
            result_label.set_text(
                f"Expires in {remaining // 60}:{remaining % 60:02d}. {instruction}"
            )
            return True

        def begin_countdown() -> None:
            nonlocal countdown_source
            if countdown_source:
                GLib.source_remove(countdown_source)
            update_countdown()
            countdown_source = GLib.timeout_add_seconds(1, update_countdown)
            self._pairing_ui["countdown_source"] = countdown_source

        def start_pairing(_button: Any) -> None:
            try:
                advertisement = self.model.pairing_server.start()
            except (OSError, RuntimeError) as error:
                result_label.set_text(f"Could not start pairing: {error}")
                return
            if advertisement is None:
                result_label.set_text("Could not start pairing.")
                return
            present_advertisement(advertisement)
            begin_countdown()

        def stop_pairing(_button: Any) -> None:
            nonlocal countdown_source
            self.model.pairing_server.stop()
            if countdown_source:
                GLib.source_remove(countdown_source)
                countdown_source = 0
                self._pairing_ui["countdown_source"] = 0
            show_idle("Pairing stopped.")

        start_button.connect("clicked", start_pairing)
        stop_button.connect("clicked", stop_pairing)
        current = self.model.pairing_server.advertisement
        if current is not None:
            present_advertisement(current)
            begin_countdown()
        page.append(form)
        trusted_slot = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)

        def refresh_trusted_devices() -> None:
            child = trusted_slot.get_first_child()
            while child is not None:
                trusted_slot.remove(child)
                child = trusted_slot.get_first_child()
            trusted_slot.append(self._paired_devices_card())

        self._refresh_trusted_devices = refresh_trusted_devices
        refresh_trusted_devices()
        page.append(trusted_slot)
        return self._scroll(page)

    def _paired_devices_card(self) -> Any:
        frame, content = self._card("Trusted devices", "Revoke a device to remove local trust.")
        devices = sorted(self.model.settings.paired_devices)
        if not devices:
            empty = Gtk.Label(label="No trusted devices yet.", xalign=0)
            empty.add_css_class("dim-label")
            content.append(empty)
            return frame
        for device_id in devices:
            device_name = self.model.pairing_server.trusted_devices.get(device_id, {}).get("name", device_id)
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
            row.set_margin_top(4)
            icon = Gtk.Image.new_from_icon_name("phone-symbolic")
            icon.set_valign(Gtk.Align.CENTER)
            details = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            details.set_hexpand(True)
            label = Gtk.Label(label=device_name, xalign=0)
            label.add_css_class("heading")
            if Pango is not None:
                label.set_ellipsize(Pango.EllipsizeMode.END)
            saved = Gtk.Label(label="Saved on this desktop", xalign=0)
            saved.add_css_class("dim-label")
            details.append(label)
            details.append(saved)
            revoke = Gtk.Button(label="Revoke")
            revoke.add_css_class("destructive-action")
            revoke.set_valign(Gtk.Align.CENTER)

            def revoke_device(_button: Any, trusted_id: str = device_id) -> None:
                self.model.revoke_device(trusted_id)
                self._refresh_page("devices")
                self._refresh_page("home")

            revoke.connect("clicked", revoke_device)
            row.append(icon)
            row.append(details)
            row.append(revoke)
            content.append(row)
        return frame

    def _files_page(self) -> Any:
        self._files_progress = None
        self._files_choose_button = None
        self._files_queue_status = None
        connected = self.model.pairing_server.session_connected
        phone_name = self.model.pairing_server.connected_device_name or "Android phone"
        page, _ = self._page("Files", "Transfers use the system file picker and stay on your local network.")
        self._files_progress = self._progress_card()
        page.append(self._files_progress["frame"])
        self._apply_transfer_progress(self.model.pairing_server.transfer_progress())

        outgoing, outgoing_content = self._card(
            "Send to phone",
            "Choose files here. The phone accepts and saves them. Maximum 2 GB per file.",
        )
        choose_files = Gtk.Button(label="Choose files")
        choose_files.add_css_class("suggested-action")
        choose_files.set_halign(Gtk.Align.START)
        choose_files.set_sensitive(connected)
        queue_status = Gtk.Label(
            label=(
                "Waiting for a phone connection."
                if not connected
                else "Ready · maximum 2 GB per file"
            ),
            xalign=0,
        )
        queue_status.add_css_class("dim-label")
        self._files_choose_button = choose_files
        self._files_queue_status = queue_status
        self._files_connected_shown = connected
        outgoing_content.append(choose_files)
        outgoing_content.append(queue_status)
        with self.model.pairing_server._desktop_files_lock:
            queued = list(self.model.pairing_server.pending_desktop_files.values())
        for offer in queued:
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
            label = Gtk.Label(
                label=f"{offer['filename']} · {_format_file_size(offer['size_bytes'])}",
                xalign=0,
            )
            label.set_hexpand(True)
            label.set_wrap(True)
            cancel = Gtk.Button(label="Remove")

            def cancel_offer(_button: Any, transfer_id: str = offer["transfer_id"]) -> None:
                self.model.pairing_server.cancel_desktop_file(transfer_id)
                self._refresh_page("files")

            cancel.connect("clicked", cancel_offer)
            row.append(label)
            row.append(cancel)
            outgoing_content.append(row)

        def open_file_picker(_button: Any) -> None:
            dialog = Gtk.FileChooserNative.new(
                "Choose files to send", self.window, Gtk.FileChooserAction.OPEN, "Send", "Cancel"
            )
            dialog.set_select_multiple(True)

            def chosen(native: Any, response: int) -> None:
                if response == Gtk.ResponseType.ACCEPT:
                    files = native.get_files()
                    for index in range(files.get_n_items()):
                        selected = files.get_item(index)
                        path = None
                        if selected is not None:
                            path = selected.get_path()
                            if not path and selected.get_uri():
                                try:
                                    path = GLib.filename_from_uri(selected.get_uri())[0]
                                except Exception:
                                    path = None
                        if not path:
                            queue_status.set_text("Choose files stored on this computer.")
                            continue
                        try:
                            self.model.pairing_server.queue_desktop_file(path)
                        except (OSError, ValueError) as error:
                            queue_status.set_text(str(error))
                    self._refresh_page("files")
                native.destroy()

            dialog.connect("response", chosen)
            dialog.show()

        choose_files.connect("clicked", open_file_picker)
        page.append(outgoing)

        activity = [
            ("received", item) for item in self.model.received_files
        ] + [
            ("sent", item) for item in self.model.sent_files
        ]
        activity.sort(
            key=lambda entry: entry[1].get("received_at", entry[1].get("sent_at", 0)),
            reverse=True,
        )
        if activity:
            section = Gtk.Label(label="Recent transfers", xalign=0)
            section.add_css_class("heading")
            page.append(section)
        else:
            page.append(
                self._empty_state(
                    "folder-symbolic",
                    "No files yet",
                    "Send files from the Android app. They are saved to your download folder.",
                )
            )
        for direction, item in activity[:20]:
            digest = item.get("sha256", "")
            short_digest = f"{digest[:12]}…" if digest else ""
            detail = (
                f"{'Received from' if direction == 'received' else 'Sent to'} "
                f"{item.get('device_name', phone_name)} · {_format_file_size(item.get('size_bytes', 0))}"
            )
            if short_digest:
                detail = f"{detail} · SHA-256 {short_digest}"
            frame, content = self._card(item["filename"], detail)
            if direction == "received" and item.get("path"):
                open_button = Gtk.Button(label="Open")
                open_button.set_halign(Gtk.Align.START)
                open_button.connect(
                    "clicked",
                    lambda _button, path=item["path"]: Gio.AppInfo.launch_default_for_uri(
                        Gio.File.new_for_path(path).get_uri(), None
                    ),
                )
                content.append(open_button)
            page.append(frame)
        return self._scroll(page)

    def _photos_page(self) -> Any:
        page, _ = self._page("Photos", "Browse recent phone photos over the encrypted connection.")
        load = Gtk.Button(label="Refresh from phone")
        load.set_icon_name("view-refresh-symbolic")
        load.add_css_class("suggested-action")
        load.set_halign(Gtk.Align.START)
        load.set_sensitive(self.model.pairing_server.session_connected)

        def request_photos(_button: Any) -> None:
            self.model.enable_photo_auto_load()
            self.model.pairing_server.request_phone_photos()
            self._refresh_page("photos")

        load.connect("clicked", request_photos)
        page.append(load)
        status_text = self.model.pairing_server.phone_photos_message
        if not self.model.pairing_server.session_connected and self.model.phone_photos:
            status_text = f"Showing {len(self.model.phone_photos)} previously loaded photos."
        elif self.model.pairing_server.session_connected and self.model.settings.auto_load_phone_photos and not status_text:
            status_text = "Recent photos load when the phone connects."
        if status_text:
            status = Gtk.Label(label=status_text, xalign=0, wrap=True)
            status.add_css_class("dim-label")
            page.append(status)
        if not self.model.pairing_server.session_connected:
            page.append(
                self._empty_state(
                    "phone-symbolic",
                    "Phone disconnected",
                    "Reconnect to refresh or open originals.",
                )
            )
        elif not self.model.phone_photos:
            page.append(
                self._empty_state(
                    "image-x-generic-symbolic",
                    "No photos loaded",
                    "Refresh and approve photo access on Android if asked.",
                )
            )
        for photo in self.model.phone_photos:
            frame, content = self._card(photo["name"])
            try:
                loader = GdkPixbuf.PixbufLoader.new()
                loader.write(base64.b64decode(photo["thumbnail"], validate=True))
                loader.close()
                picture = Gtk.Picture.new_for_pixbuf(loader.get_pixbuf())
                picture.set_can_shrink(True)
                picture.set_size_request(240, 180)
                picture.set_content_fit(Gtk.ContentFit.CONTAIN)
                content.append(picture)
            except Exception:
                content.append(Gtk.Label(label="Thumbnail unavailable", xalign=0))
            actions = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            view = Gtk.Button(label="View")
            view.add_css_class("suggested-action")
            save = Gtk.Button(label="Save")

            def request_photo(mode: str, filename: str, media_id: str = photo["id"]) -> None:
                self.model.pairing_server.request_phone_photo(media_id, mode)
                self.model.pairing_server.phone_photos_message = f"Loading {filename}…"
                self._refresh_page("photos")

            view.connect(
                "clicked",
                lambda _button, name=photo["name"], media_id=photo["id"]: request_photo("view", name, media_id),
            )
            save.connect(
                "clicked",
                lambda _button, name=photo["name"], media_id=photo["id"]: request_photo("save", name, media_id),
            )
            actions.append(view)
            actions.append(save)
            content.append(actions)
            page.append(frame)
        photos = [item for item in self.model.received_files if item.get("category") == "photo"]
        if photos:
            section = Gtk.Label(label="Saved on this desktop", xalign=0)
            section.add_css_class("heading")
            page.append(section)
        for item in photos:
            frame, content = self._card(item["filename"], f"From {item.get('device_name', 'Android phone')}")
            try:
                picture = Gtk.Picture.new_for_filename(item["path"])
                picture.set_can_shrink(True)
                picture.set_size_request(240, 160)
                picture.set_content_fit(Gtk.ContentFit.CONTAIN)
                content.append(picture)
            except Exception:
                pass
            page.append(frame)
        return self._scroll(page)

    def _notifications_page(self) -> Any:
        page = Adw.PreferencesPage(title="Notifications")
        group = Adw.PreferencesGroup(
            title="Notification sync",
            description="Opt-in forwarding of app name, title, and text while this desktop app is open.",
        )
        enabled = Adw.SwitchRow(
            title="Enable notification synchronization",
            subtitle="Also enable sharing and notification access on Android.",
        )
        enabled.set_active(self.model.notification_service.filter.enabled)
        enabled.connect("notify::active", lambda row, _pspec: self.model.set_notifications_enabled(row.get_active()))
        group.add(enabled)
        page.add(group)
        return page

    def _clipboard_page(self) -> Any:
        page = Adw.PreferencesPage(title="Clipboard")
        group = Adw.PreferencesGroup(
            title="Text clipboard",
            description="Share plain text only when enabled on both devices. Limit is 64 KB.",
        )
        enabled = Adw.SwitchRow(
            title="Enable clipboard sharing",
            subtitle="Desktop copies sync while the phone is connected.",
        )
        enabled.set_active(self.model.clipboard_service.enabled)
        enabled.connect("notify::active", self._clipboard_switch_changed)
        group.add(enabled)
        status = Adw.ActionRow(title="Status", subtitle="Waiting for an active phone connection")
        self._clipboard_status_row = status
        group.add(status)
        page.add(group)
        self._update_home_status()
        return page

    def _clipboard_switch_changed(self, row: Any, _pspec: Any) -> None:
        self._clipboard_toggled_active(row.get_active())

    def _clipboard_toggled_active(self, active: bool) -> None:
        self.model.set_clipboard_enabled(active)
        if active:
            self._read_desktop_clipboard_for_phone()
        else:
            self.model.pairing_server.queue_clipboard_text(None)
            if self._clipboard_status_row is not None:
                self._clipboard_status_row.set_subtitle("Clipboard sharing is off")
        self._update_home_status()

    def _screen_page(self) -> Any:
        page, _heading = self._page("Screen", "Show the paired phone on this desktop. Sharing stays off until you allow it.")
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        label = Gtk.Label(label="Allow the paired phone to share its screen", xalign=0)
        label.set_hexpand(True)
        label.set_wrap(True)
        switch = Gtk.Switch()
        switch.set_active(self.model.settings.screen_share_enabled)
        switch.set_valign(Gtk.Align.CENTER)
        def toggled(widget: Any, _pspec: Any) -> None:
            self.model.set_screen_share_enabled(widget.get_active())
            if not widget.get_active() and self._mirror_status is not None:
                self._mirror_status.set_text("Screen sharing is off.")

        switch.connect("notify::active", toggled)
        row.append(label)
        row.append(switch)
        page.append(row)
        status = Gtk.Label(label="Waiting for the phone.", xalign=0)
        status.add_css_class("dim-label")
        status.set_wrap(True)
        self._mirror_status = status
        page.append(status)
        picture = Gtk.Picture()
        picture.set_can_shrink(True)
        picture.set_content_fit(Gtk.ContentFit.CONTAIN)
        picture.set_size_request(-1, 420)
        self._mirror_picture = picture
        frame = Gtk.Frame()
        frame.set_child(picture)
        page.append(frame)
        return page

    def _on_mirror_frame(self, jpeg: bytes) -> None:
        with self._mirror_lock:
            queued = self._mirror_pending is not None
            self._mirror_pending = jpeg
        if not queued:
            GLib.idle_add(self._show_mirror_frame)

    def _show_mirror_frame(self) -> bool:
        with self._mirror_lock:
            jpeg = self._mirror_pending
            self._mirror_pending = None
        picture = self._mirror_picture
        if jpeg is None or picture is None or GdkPixbuf is None or Gdk is None:
            return False
        try:
            loader = GdkPixbuf.PixbufLoader.new_with_type("jpeg")
            loader.write(jpeg)
            loader.close()
            pixbuf = loader.get_pixbuf()
            if pixbuf is not None:
                picture.set_paintable(Gdk.Texture.new_for_pixbuf(pixbuf))
            if self._mirror_status is not None:
                self._mirror_status.set_text("Receiving the phone screen.")
        except Exception:
            if self._mirror_status is not None:
                self._mirror_status.set_text("The latest screen frame could not be shown.")
        return False

    def _remote_input_page(self) -> Any:
        page = Adw.PreferencesPage(title="Remote input")
        available = self.model.remote_input.available
        group = Adw.PreferencesGroup(
            title="Phone control",
            description=self.model.remote_input.description,
        )
        enabled = Adw.SwitchRow(
            title="Allow remote input from the paired phone",
            subtitle="Starts disabled. Turn on before using Remote on Android.",
        )
        enabled.set_active(self.model.settings.remote_input_enabled and available)
        enabled.set_sensitive(available)
        enabled.connect(
            "notify::active",
            lambda row, _pspec: self.model.set_remote_input_enabled(row.get_active()),
        )
        group.add(enabled)
        recheck = Adw.ActionRow(title="Recheck input backend", subtitle="Refresh availability after installing xdotool or ydotool.")
        recheck.set_activatable(True)
        recheck.connect("activated", lambda _row: self._refresh_page("remote"))
        icon = Gtk.Image.new_from_icon_name("view-refresh-symbolic")
        recheck.add_suffix(icon)
        group.add(recheck)
        page.add(group)
        return page

    def _read_desktop_clipboard_for_phone(self) -> None:
        if self._clipboard is not None:
            self._clipboard.read_text_async(None, self._local_clipboard_ready)

    def _settings_page(self) -> Any:
        page = Adw.PreferencesPage(title="Settings")
        downloads = Adw.PreferencesGroup(title="Downloads", description="Where received files and photos are saved.")
        location = Adw.ActionRow(title="Download folder", subtitle=self.model.settings.download_directory)
        choose = Gtk.Button(label="Choose")
        choose.set_valign(Gtk.Align.CENTER)
        choose.connect("clicked", lambda _button: self._choose_download_folder(location))
        location.add_suffix(choose)
        downloads.add(location)
        page.add(downloads)

        privacy = Adw.PreferencesGroup(title="Privacy")
        privacy.add(Adw.ActionRow(title="Trusted devices", subtitle="Explicit local pairing required"))
        privacy.add(Adw.ActionRow(title="Network", subtitle="Sessions stay on the local network"))
        privacy.add(Adw.ActionRow(title="Credentials", subtitle="Platform keyring integration not configured"))
        page.add(privacy)
        return page

    def _choose_download_folder(self, location_row: Any) -> None:
        dialog = Gtk.FileChooserNative.new(
            "Choose download folder",
            self.window,
            Gtk.FileChooserAction.SELECT_FOLDER,
            "Select",
            "Cancel",
        )

        def on_response(chooser: Any, response: int) -> None:
            if response == Gtk.ResponseType.ACCEPT:
                selected = chooser.get_file()
                if selected is not None and selected.get_path():
                    self.model.set_download_directory(selected.get_path())
                    location_row.set_subtitle(selected.get_path())
            chooser.destroy()

        dialog.connect("response", on_response)
        dialog.show()

    def _about_page(self) -> Any:
        from linktolinux import __version__

        page = Adw.PreferencesPage(title="About")
        app = Adw.PreferencesGroup(title="Link to Linux", description=f"Version {__version__}")
        app.add(
            Adw.ActionRow(
                title="Private phone companion",
                subtitle="Pair over your local network. Features stay opt-in.",
            )
        )
        app.add(Adw.ActionRow(title="Built with", subtitle="Python, GTK 4, and libadwaita"))
        page.add(app)

        creator = Adw.PreferencesGroup(title="Young Jay", description="Independent project from YoungTechsperts.")
        github = Adw.ActionRow(title="GitHub profile")
        github.set_activatable(True)
        github.connect(
            "activated",
            lambda _row: webbrowser.open("https://github.com/Youngjay42-real"),
        )
        github.add_suffix(Gtk.Image.new_from_icon_name("adw-external-link-symbolic"))
        creator.add(github)
        youngai = Adw.ActionRow(title="youngai.site")
        youngai.set_activatable(True)
        youngai.connect("activated", lambda _row: webbrowser.open("https://youngai.site"))
        youngai.add_suffix(Gtk.Image.new_from_icon_name("adw-external-link-symbolic"))
        creator.add(youngai)
        page.add(creator)
        return page

    def _refresh_page(self, name: str) -> None:
        if self.stack is None:
            return
        builders = {
            "home": self._home_page,
            "devices": self._devices_page,
            "files": self._files_page,
            "photos": self._photos_page,
            "remote": self._remote_input_page,
        }
        current = self.stack.get_visible_child_name()
        if name not in builders:
            return
        kept = {
            page_name: child
            for page_name, _title, _icon in _PAGE_META
            if page_name != name and (child := self.stack.get_child_by_name(page_name)) is not None
        }
        for page_name, _title, _icon in _PAGE_META:
            child = self.stack.get_child_by_name(page_name)
            if child is not None:
                self.stack.remove(child)
        for page_name, title, icon_name in _PAGE_META:
            page = builders[name]() if page_name == name else kept.get(page_name)
            if page is None:
                continue
            self.stack.add_titled_with_icon(page, page_name, title, icon_name)
        if current:
            self.stack.set_visible_child_name(current)
