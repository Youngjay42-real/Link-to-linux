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

from linktolinux.ui.adw_compat import (
    add_narrow_breakpoint,
    make_navigation_page,
    make_page_switcher,
    make_split_view,
    make_switch_row,
    make_toolbar_view,
)
from linktolinux.ui.app_window import AppStreamWindow
from linktolinux.ui.phone_window import PhoneWindow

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
    ("display", "Link Display", "video-display-symbolic"),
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
    "display": "Extend, mirror and control across devices",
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
        self.model.pairing_server.add_mirror_rgb_listener(self._on_mirror_rgb_frame)
        self.model.pairing_server.add_mirror_audio_listener(self._on_mirror_audio)
        self.model.pairing_server.add_mirror_event_listener(self._on_mirror_event)
        self.model.pairing_server.add_desktop_mirror_stats_listener(self._on_desktop_mirror_stats)
        self.model.link_display.on_change = self._on_link_display_changed
        self._phone_window: PhoneWindow | None = None
        self._mirror_pending: bytes | None = None
        self._mirror_frames_received = False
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
        self._connectivity_rows: dict[str, Any] = {}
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
        self._recent_notification_apps = sorted(self.model.settings.muted_notification_apps)
        self._recent_notifications: list[dict] = []
        self._palette: Any = None
        self._status_refresh_source = 0
        self._photo_page_connected = self.model.pairing_server.session_connected
        self._photo_query = ""
        self._photo_collection = "recent"
        self._remote_page_connected = self.model.pairing_server.session_connected
        self._update_banner: Any = None
        self._update_banner_info: dict | None = None
        self._apps_flow: Any = None
        self._apps_search: Any = None
        self._apps_count: Any = None
        self._apps_status: Any = None
        self._apps_tiles: list[tuple[dict, Any]] = []
        self._apps_recent: list[dict] = []
        self._apps_last_request = 0.0
        self._apps_expected_at = 0.0
        self._apps_attempts = 0
        self._apps_page_connected = self.model.pairing_server.session_connected
        self._display_status: Any = None
        self._display_share_switch: Any = None
        self._display_control_row: Any = None
        self._extend_button: Any = None
        self._cross_control: Any = None
        self._cross_status: Any = None
        self._cross_switch: Any = None
        self._tray: Any = None
        self._app_windows: dict[str, Any] = {}
        self._app_frame_at: dict[str, float] = {}
        self._app_rgb_pending: dict[str, Any] = {}
        self._app_rgb_queued: dict[str, bool] = {}
        self._mirror_rgb_pending: Any = None
        self._screen_status: Any = None
        self._screen_switch: Any = None
        self.model.pairing_server.add_apps_listener(self._on_apps_updated)
        self.model.pairing_server.add_app_stream_listener(self._on_app_stream_frame)
        self.model.pairing_server.add_app_stream_state_listener(self._on_app_stream_state)
        self.model.pairing_server.add_phone_files_listener(self._on_phone_files)

    def start(self) -> int:
        return self.application.run(None)

    def _on_activate(self, application: Any) -> None:
        if self.window is not None:
            self.window.present()
            return
        try:
            self._build_window(application)
        except Exception as error:
            _LOGGER.exception("The desktop window could not open")
            self._present_startup_error(application, error)

    def _build_window(self, application: Any) -> None:
        self.window = Adw.ApplicationWindow(application=application)
        self.window.connect("close-request", self._on_close_request)
        self.window.set_title("Link to Linux")
        self.window.set_default_size(1280, 860)
        self.window.set_size_request(900, 640)

        self._install_styles()

        self.stack = Adw.ViewStack()
        self.stack.set_hexpand(True)
        self.stack.set_vexpand(True)
        self.stack.set_enable_transitions(True)
        self._add_pages()
        self.stack.connect("notify::visible-child-name", self._on_visible_page_changed)

        sidebar_toolbar = make_toolbar_view()
        sidebar_header = Adw.HeaderBar()
        sidebar_header.set_title_widget(Gtk.Label(label="Link to Linux"))
        sidebar_toolbar.add_top_bar(sidebar_header)
        self._sidebar_switcher = make_page_switcher(self.stack, _PAGE_META)
        sidebar_toolbar.set_content(self._sidebar_switcher)
        sidebar_page = make_navigation_page("Link to Linux", "sidebar")
        sidebar_page.set_child(sidebar_toolbar)
        sidebar_page.set_size_request(220, -1)

        content_toolbar = make_toolbar_view()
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
        self._content_page = make_navigation_page("Home", "content")
        self._content_page.set_child(content_toolbar)

        self._split_view = make_split_view()
        self._split_view.set_min_sidebar_width(220)
        self._split_view.set_max_sidebar_width(280)
        self._split_view.set_sidebar_width_fraction(0.28)
        self._split_view.set_sidebar(sidebar_page)
        self._split_view.set_content(self._content_page)
        self._split_view.connect("notify::collapsed", lambda *_args: self._sync_sidebar_button())
        add_narrow_breakpoint(self.window, self._split_view, self._sidebar_switcher)

        self.window.set_content(self._split_view)
        self.window.present()
        self._sync_sidebar_button()
        self._install_palette_shortcut()
        self._start_tray()
        self._status_refresh_source = GLib.timeout_add_seconds(1, self._status_tick)
        display = Gdk.Display.get_default()
        if display is not None:
            self._clipboard = display.get_clipboard()
            self._clipboard.connect("changed", self._on_local_clipboard_changed)

        self.model.update_checker.start_periodic_checks(self)

    def _present_startup_error(self, application: Any, error: Exception) -> None:
        """Show why the window failed instead of leaving a blank desktop window."""
        window = Adw.ApplicationWindow(application=application)
        window.set_title("Link to Linux")
        window.set_default_size(520, 240)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        for edge in ("top", "bottom", "start", "end"):
            getattr(box, f"set_margin_{edge}")(24)
        title = Gtk.Label(label="Link to Linux could not open")
        title.add_css_class("title-2")
        title.set_wrap(True)
        detail = Gtk.Label(label=str(error) or error.__class__.__name__)
        detail.set_wrap(True)
        detail.set_xalign(0)
        box.append(title)
        box.append(detail)
        window.set_content(box)
        window.present()
        self.window = window

    def _on_visible_page_changed(self, _stack: Any, _property: Any) -> None:
        name = self.stack.get_visible_child_name() if self.stack is not None else "home"
        title = next((item[1] for item in _PAGE_META if item[0] == name), "Home")
        if self._window_title is not None:
            self._window_title.set_title(title)
            self._window_title.set_subtitle(_PAGE_SUBTITLES.get(name or "home", ""))
        if self._content_page is not None:
            self._content_page.set_title(title)
        if name == "display":
            GLib.idle_add(self._refresh_display_page)
        if self._split_view is not None and self._split_view.get_collapsed():
            self._split_view.set_show_content(True)

    def _sync_sidebar_button(self) -> bool:
        collapsed = bool(self._split_view is not None and self._split_view.get_collapsed())
        if self._sidebar_button is not None:
            self._sidebar_button.set_visible(collapsed)
        return False

    def _install_palette_shortcut(self) -> None:
        """Ctrl+K opens the command palette, as in Smart Connect."""
        if self.window is None or Gtk is None:
            return
        controller = Gtk.ShortcutController()
        controller.set_scope(Gtk.ShortcutScope.GLOBAL)
        controller.add_shortcut(Gtk.Shortcut.new(
            Gtk.ShortcutTrigger.parse_string("<Control>k"),
            Gtk.CallbackAction.new(lambda *_args: self._open_command_palette()),
        ))
        self.window.add_controller(controller)

    def _open_command_palette(self) -> bool:
        if self.window is None or Adw is None:
            return False
        if self._palette is not None:
            self._palette.present()
            return True
        palette = Adw.Window(transient_for=self.window, modal=True, title="Commands")
        palette.set_default_size(540, 460)
        toolbar = make_toolbar_view()
        toolbar.add_top_bar(Adw.HeaderBar())
        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        for edge in ("top", "bottom", "start", "end"):
            getattr(content, f"set_margin_{edge}")(12)
        search = Gtk.SearchEntry(placeholder_text="Type a page or action")
        content.append(search)
        listbox = Gtk.ListBox()
        listbox.add_css_class("boxed-list")
        listbox.set_selection_mode(Gtk.SelectionMode.NONE)
        scroller = Gtk.ScrolledWindow()
        scroller.set_vexpand(True)
        scroller.set_child(listbox)
        content.append(scroller)
        toolbar.set_content(content)
        palette.set_content(toolbar)

        def close(_window: Any = None) -> None:
            self._palette = None
            palette.destroy()

        def choose(action: Any, _row: Any) -> None:
            close()
            action()

        commands: list[tuple[str, str, str, Any]] = []
        for name, title, icon_name in _PAGE_META:
            commands.append((
                f"Open {title}", _PAGE_SUBTITLES.get(name, ""), icon_name,
                lambda page=name: self.stack.set_visible_child_name(page),
            ))
        commands.extend([
            ("Extend to a second screen", "Add a monitor for the phone on this desktop",
             "video-display-symbolic", self._extend_to_phone),
            ("Ask the phone to share its screen", "Posts a notification on the phone",
             "phone-symbolic", self._request_phone_screen_share),
            ("Show this desktop on the phone", "Opens the phone's desktop viewer",
             "computer-symbolic", self._request_desktop_on_phone),
        ])
        for title, subtitle, icon_name, action in commands:
            row = Adw.ActionRow(title=title, subtitle=subtitle)
            row.add_prefix(Gtk.Image.new_from_icon_name(icon_name))
            row.set_activatable(True)
            row.connect("activated", lambda _row, callback=action: choose(callback, _row))
            listbox.append(row)

        def filter_rows(entry: Any) -> None:
            query = entry.get_text().strip().lower()
            for row in listbox:
                text = f"{row.get_title()} {row.get_subtitle()}".lower()
                row.set_visible(not query or query in text)

        search.connect("search-changed", filter_rows)
        palette.connect("close-request", lambda _window: (close(), False)[1])
        palette.present()
        search.grab_focus()
        self._palette = palette
        return True

    def _toggle_sidebar(self, _button: Any) -> None:
        if self._split_view is None or not self._split_view.get_collapsed():
            return
        self._split_view.set_show_content(not self._split_view.get_show_content())

    def _on_close_request(self, _window: Any) -> bool:
        if self._status_refresh_source:
            GLib.source_remove(self._status_refresh_source)
            self._status_refresh_source = 0
        if self._phone_window is not None:
            self._phone_window.stop()
        if self._cross_control is not None:
            self._cross_control.stop()
            self._cross_control = None
        if getattr(self, "_display_apply_source", 0):
            GLib.source_remove(self._display_apply_source)
            self._display_apply_source = 0
        try:
            from linktolinux.services.virtual_display import get_virtual_display_manager

            manager = get_virtual_display_manager()
            if manager.active:
                manager.stop()
        except Exception:
            pass
        self.model.link_display.end()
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
        self.model.link_display.update_phone_capabilities(_status)
        if GLib is not None:
            GLib.idle_add(self._update_home_status)
            GLib.idle_add(self._update_phone_display_state)
            connected = self.model.pairing_server.session_connected
            if connected != self._photo_page_connected:
                self._photo_page_connected = connected
                GLib.idle_add(self._refresh_photos_if_visible)
            if connected != self._remote_page_connected:
                self._remote_page_connected = connected
                GLib.idle_add(self._refresh_remote_if_visible)

    def _update_phone_display_state(self) -> bool:
        status = self.model.pairing_server.latest_status
        if self._phone_window is not None:
            self._phone_window.update_phone_state(status)
            if self._phone_window.window.get_visible():
                if status.get("screen_share_active"):
                    if not self._phone_window.picture.get_paintable():
                        self._phone_window.set_status("The phone is sharing its screen, waiting for frames…")
                else:
                    self._mirror_frames_received = False
                    self._phone_window.set_status("Screen sharing stopped on the phone.")
        self._refresh_display_page()
        if self._screen_status is not None and self._screen_switch is not None:
            self._screen_switch.set_active(self.model.settings.screen_share_enabled)
            self._screen_status.set_text(self._screen_status_text())
        return False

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
        if self._connectivity_rows:
            wifi_enabled = phone.get("wifi_enabled")
            wifi_connected = phone.get("wifi_connected")
            self._connectivity_rows["wifi"].set_subtitle(
                "Connected" if wifi_connected is True
                else "Enabled, not connected" if wifi_enabled is True or wifi_connected is False
                else "Off" if wifi_enabled is False
                else "Waiting for phone"
            )
            cellular = phone.get("cellular_state")
            operator = phone.get("network_operator")
            self._connectivity_rows["cellular"].set_subtitle(
                (f"{operator} · mobile data" if operator else "Mobile data connected")
                if cellular == "connected"
                else "Not connected" if cellular == "disconnected"
                else "Waiting for phone"
            )
            bluetooth = phone.get("bluetooth_enabled")
            self._connectivity_rows["bluetooth"].set_subtitle(
                "On" if bluetooth is True else "Off" if bluetooth is False else "Waiting for phone"
            )
            self._connectivity_rows["android"].set_subtitle(
                str(phone.get("android_version")) if phone.get("android_version") else "Waiting for phone"
            )
        if self._files_choose_button is not None:
            self._files_choose_button.set_sensitive(connected)
        if self._files_queue_status is not None and self._files_connected_shown != connected:
            self._files_queue_status.set_text(
                "Waiting for a phone connection." if not connected else "Ready · limited only by available storage"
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
        self._check_apps_request()
        self._update_tray()
        if self.stack is not None and self.stack.get_visible_child_name() == "display":
            self._refresh_display_page()
        return True

    def _on_link_display_changed(self) -> None:
        if GLib is not None:
            GLib.idle_add(self._refresh_display_page)

    def _on_desktop_mirror_stats(self, event: dict) -> None:
        self.model.link_display.mark_event(event)
        if GLib is not None:
            GLib.idle_add(self._refresh_display_page)

    def _start_tray(self) -> None:
        """Register the tray icon with the phone status in its tooltip."""
        from linktolinux.services.tray import TrayIcon

        self._tray = TrayIcon(on_show=self._show_from_tray, on_quit=self._quit_from_tray)
        self._tray.start()
        self._update_tray()

    def _show_from_tray(self) -> None:
        if self.window is not None:
            self.window.present()

    def _quit_from_tray(self) -> None:
        if self.application is not None:
            self.application.quit()

    def _update_tray(self) -> None:
        if self._tray is None:
            return
        server = self.model.pairing_server
        status = server.latest_status
        if not server.session_connected:
            self._tray.update(False, "Link to Linux", "No phone connected")
            return
        name = str(status.get("device_name") or status.get("model") or "Phone")
        battery = status.get("battery_percent")
        parts = [name]
        if isinstance(battery, int):
            parts.append(f"{battery}%" + (" charging" if status.get("charging") else ""))
        if status.get("wifi_connected") is True:
            parts.append("Wi-Fi")
        elif status.get("wifi_enabled") is False:
            parts.append("No Wi-Fi")
        self._tray.update(True, "Link to Linux", " · ".join(parts))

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
        cancel = Gtk.Button(label="Cancel")
        cancel.set_halign(Gtk.Align.START)
        cancel.connect("clicked", lambda _button: self._cancel_active_transfer())
        content.append(title)
        content.append(bar)
        content.append(detail)
        content.append(cancel)
        frame.set_visible(False)
        return {"frame": frame, "title": title, "bar": bar, "detail": detail, "cancel": cancel}

    def _cancel_active_transfer(self) -> None:
        if self.model.pairing_server.cancel_active_transfer():
            self._apply_transfer_progress(None)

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
        if GLib is not None:
            GLib.idle_add(self._handle_phone_notification, notification)

    def _handle_phone_notification(self, notification: dict) -> bool:
        app_name = str(notification.get("app_name", "Phone"))[:120]
        if app_name in self._recent_notification_apps:
            self._recent_notification_apps.remove(app_name)
        self._recent_notification_apps.insert(0, app_name)
        del self._recent_notification_apps[20:]
        if str(notification.get("id", "")):
            self._recent_notifications.insert(0, notification)
            del self._recent_notifications[8:]
        if self.model.notification_service.filter.should_sync(app_name):
            self._show_phone_notification(notification)
        if self.stack is not None and self.stack.get_visible_child_name() == "notifications":
            self._refresh_page("notifications")
        return False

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

    def _on_phone_files(self, _entries: list[dict]) -> None:
        if GLib is not None:
            GLib.idle_add(self._refresh_page, "files")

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
        toolbar = make_toolbar_view()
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
            .display-hero {
                background-color: @card_bg_color;
                color: @card_fg_color;
                border: 1px solid @borders;
                border-radius: 12px;
                padding: 16px;
            }
            .display-tile {
                background-color: alpha(@card_fg_color, 0.05);
                color: @card_fg_color;
                border: 1px solid @borders;
                border-radius: 10px;
                padding: 10px 8px;
            }
            .display-tile:hover {
                background-color: alpha(@card_fg_color, 0.11);
            }
            .display-tile-active {
                background-color: @accent_bg_color;
                border-color: @accent_bg_color;
            }
            .display-tile-active label {
                color: @accent_fg_color;
            }
            .display-preview {
                background-color: alpha(@card_fg_color, 0.05);
                border-radius: 10px;
            }
            .display-muted {
                opacity: 0.68;
                font-size: 12px;
            }
            .display-warn {
                opacity: 0.9;
                font-weight: 600;
                font-size: 12px;
            }
            .display-state {
                font-weight: 600;
            }
            .display-value {
                font-weight: 700;
                font-size: 15px;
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
            "display": self._display_page,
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
    def _scroll(page: Any, maximum_size: int = 840) -> Any:
        scroll = Gtk.ScrolledWindow()
        scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scroll.set_hexpand(True)
        scroll.set_vexpand(True)
        clamp = Adw.Clamp()
        clamp.set_maximum_size(maximum_size)
        clamp.set_tightening_threshold(min(640, maximum_size))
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

        connectivity, connectivity_content = self._card("Connection", "Radios and software reported by the phone.")
        self._connectivity_rows = {}
        for key, title in (("wifi", "Wi-Fi"), ("cellular", "Cellular"), ("bluetooth", "Bluetooth")):
            row = Adw.ActionRow(title=title, subtitle="Waiting for phone")
            connectivity_content.append(row)
            self._connectivity_rows[key] = row
        android_row = Adw.ActionRow(title="Android version", subtitle="Waiting for phone")
        connectivity_content.append(android_row)
        self._connectivity_rows["android"] = android_row
        page.append(connectivity)

        page.append(self._feature_summary())
        self._apply_transfer_progress(self.model.pairing_server.transfer_progress())
        shell.append(self._scroll(page))
        if self._update_banner_info is not None and self._update_banner is None:
            info = self._update_banner_info
            self._update_banner_info = None
            self.show_update_banner(info)
        return shell

    def _apps_page(self) -> Any:
        self._apps_flow = None
        self._apps_tiles = []
        page, _ = self._page("Apps", "Launch a phone app and show it in the desktop phone window.")
        toolbar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        search = Gtk.SearchEntry()
        search.set_placeholder_text("Search apps…")
        search.set_hexpand(True)
        search.connect("search-changed", self._on_app_search_changed)
        self._apps_search = search
        toolbar.append(search)
        count = Gtk.Label(label="— apps")
        count.add_css_class("dim-label")
        self._apps_count = count
        toolbar.append(count)
        refresh = Gtk.Button.new_from_icon_name("view-refresh-symbolic")
        refresh.set_tooltip_text("Refresh installed apps")
        refresh.connect("clicked", lambda _button: self._request_apps(force=True))
        toolbar.append(refresh)
        mirror = Gtk.Button(label="Mirror phone display")
        mirror.connect("clicked", lambda _button: self.stack.set_visible_child_name("screen"))
        toolbar.append(mirror)
        page.append(toolbar)

        self._apps_status = Gtk.Label(
            label=self.model.pairing_server.apps_message,
            xalign=0,
            wrap=True,
        )
        self._apps_status.add_css_class("dim-label")
        page.append(self._apps_status)

        recent_frame, recent_content = self._card("Recent", "Apps launched from this desktop in this session.")
        self._apps_recent_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        recent_content.append(self._apps_recent_box)
        page.append(recent_frame)
        self._render_recent_apps()

        all_frame, all_content = self._card("All apps", "The list comes from the phone only when this page asks for it.")
        flow = Gtk.FlowBox()
        flow.set_selection_mode(Gtk.SelectionMode.NONE)
        flow.set_max_children_per_line(8)
        flow.set_min_children_per_line(2)
        flow.set_column_spacing(6)
        flow.set_row_spacing(6)
        flow.set_homogeneous(True)
        self._apps_flow = flow
        all_content.append(flow)
        page.append(all_frame)
        self._render_apps(self.model.pairing_server.latest_apps)
        self._ensure_apps_loaded()
        return self._scroll(page)

    def _request_apps(self, force: bool = False, retry: bool = False) -> None:
        server = self.model.pairing_server
        if self._apps_status is not None:
            self._apps_status.set_text(server.apps_message)
        if not server.session_connected:
            if self._apps_status is not None:
                self._apps_status.set_text("Connect a phone to load its installed apps.")
            return
        now = time.monotonic()
        if not force and now - self._apps_last_request < 10:
            return
        self._apps_last_request = now
        self._apps_attempts = self._apps_attempts + 1 if retry else 1
        server.request_apps()
        # Give the phone more time than its 15-second request timeout, so a
        # retry cannot replace the request token while a page is still coming.
        self._apps_expected_at = now + 20
        if self._apps_status is not None:
            prefix = f"Retrying ({self._apps_attempts} of 3). " if retry else ""
            self._apps_status.set_text(f"{prefix}Loading installed apps from the phone…")

    def _ensure_apps_loaded(self) -> None:
        server = self.model.pairing_server
        if server.apps_pending or server.latest_apps:
            return
        if server.session_connected:
            self._request_apps()

    def _check_apps_request(self) -> None:
        if not self._apps_expected_at or self._apps_status is None:
            return
        if time.monotonic() < self._apps_expected_at:
            return
        self._apps_expected_at = 0.0
        server = self.model.pairing_server
        if server.apps_pending:
            visible = self.stack is not None and self.stack.get_visible_child_name() == "apps"
            if visible and server.session_connected and self._apps_attempts < 3:
                self._request_apps(retry=True)
            else:
                self._apps_status.set_text(
                    "The phone did not answer the app list request. Tap refresh to try again."
                )
            return
        if server.latest_apps:
            self._render_apps(server.latest_apps)
            return
        if not server.session_connected:
            self._apps_status.set_text("The phone disconnected before sending its app list.")
            return
        if not self.model.phone_status.get("apps_supported"):
            self._apps_status.set_text(
                "This phone's Link to Linux app is out of date and cannot send its app list. "
                "Install the current Android APK, reconnect, then tap refresh."
            )
        else:
            self._apps_status.set_text(
                "The phone did not answer the app list request. Tap refresh to try again."
            )

    def _on_app_search_changed(self, entry: Any) -> None:
        needle = entry.get_text().strip().lower()
        for app, button in self._apps_tiles:
            label = str(app.get("label", ""))
            package = str(app.get("package", ""))
            button.set_visible(not needle or needle in f"{label} {package}".lower())

    def _on_apps_updated(self, apps: list[dict]) -> None:
        def apply() -> bool:
            # A page can arrive while the desktop is still collecting later
            # pages. Keep a watchdog for the next page instead of assuming the
            # whole catalog is complete.
            self._apps_expected_at = (
                time.monotonic() + 20 if self.model.pairing_server.apps_pending else 0.0
            )
            self._apps_attempts = 0
            self._render_apps(apps)
            return False

        if GLib is not None:
            GLib.idle_add(apply)
        else:
            apply()

    def _render_apps(self, apps: list[dict]) -> None:
        if self._apps_flow is None:
            return
        child = self._apps_flow.get_first_child()
        while child is not None:
            self._apps_flow.remove(child)
            child = self._apps_flow.get_first_child()
        self._apps_tiles = []
        for app in apps:
            button = Gtk.Button()
            button.add_css_class("flat")
            button.set_tooltip_text(str(app.get("package", "")))
            box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
            box.set_halign(Gtk.Align.CENTER)
            box.set_margin_top(6)
            box.set_margin_bottom(6)
            box.append(self._app_icon_widget(app.get("icon")))
            label = Gtk.Label(label=str(app.get("label", "Android app")))
            label.set_xalign(0.5)
            label.set_justify(Gtk.Justification.CENTER)
            label.set_wrap(True)
            label.set_max_width_chars(14)
            if Pango is not None:
                label.set_ellipsize(Pango.EllipsizeMode.END)
            box.append(label)
            button.set_child(box)
            button.connect("clicked", lambda _button, package=app.get("package", ""): self._launch_app(str(package)))
            self._apps_flow.append(button)
            self._apps_tiles.append((app, button))
        if self._apps_count is not None:
            self._apps_count.set_text(f"{len(apps)} apps" if apps else "— apps")
        if self._apps_status is not None:
            self._apps_status.set_text(self.model.pairing_server.apps_message)
        if self._apps_search is not None:
            self._on_app_search_changed(self._apps_search)

    def _app_icon_widget(self, encoded: Any) -> Any:
        if isinstance(encoded, str) and encoded and GdkPixbuf is not None:
            try:
                raw = base64.b64decode(encoded, validate=True)
                loader = GdkPixbuf.PixbufLoader()
                loader.write(raw)
                loader.close()
                pixbuf = loader.get_pixbuf()
                if pixbuf is not None:
                    # Keep the received resolution. GTK scales the texture for
                    # the current scale factor, so a 96 px phone icon stays
                    # sharp at 48 logical pixels on HiDPI displays.
                    image = Gtk.Image.new_from_pixbuf(pixbuf)
                    image.set_pixel_size(48)
                    return image
            except Exception:
                pass
        image = Gtk.Image.new_from_icon_name("application-x-executable-symbolic")
        image.set_pixel_size(48)
        image.add_css_class("dim-label")
        return image

    def _launch_app(self, package: str) -> None:
        try:
            accepted = self.model.pairing_server.launch_app(package, stream=True)
        except ValueError as error:
            if self._apps_status is not None:
                self._apps_status.set_text(str(error))
            return
        if not accepted:
            if self._apps_status is not None:
                self._apps_status.set_text("Connect a phone before launching an app.")
            return
        app = next((item for item in self.model.pairing_server.latest_apps if item.get("package") == package), None)
        label = str(app.get("label", "The app")) if app else "The app"
        # The app opens in its own window so the phone screen can stay free.
        self._open_app_window(package, label)
        if app is not None and app not in self._apps_recent:
            self._apps_recent.insert(0, dict(app))
            self._apps_recent = self._apps_recent[:4]
            self._render_recent_apps()
        if self._apps_status is not None:
            if not self.model.settings.screen_share_enabled:
                self._apps_status.set_text(
                    f"Asked the phone to open {label}. Turn on Allow screen sharing on the Display page "
                    "so the app can stream into its new window."
                )
            else:
                self._apps_status.set_text(
                    f"Asked the phone to open {label} in its own window. Check the phone: accept "
                    "Android's capture prompt and pick this app, so the phone stays free."
                )

    def _open_app_window(self, package: str, label: str) -> None:
        existing = self._app_windows.get(package)
        if existing is not None:
            existing.present()
            return
        # Only one phone app can stream at a time, so switch to the new one
        # instead of leaving older windows on screen showing a frozen picture.
        for other_package, other in list(self._app_windows.items()):
            if other_package == package:
                continue
            other.close()
            self._app_windows.pop(other_package, None)
            self._app_rgb_pending.pop(other_package, None)
            self._app_rgb_queued.pop(other_package, None)
        try:
            window = AppStreamWindow(
                self,
                self.model,
                package,
                label,
                on_stop=lambda p=package: self.model.pairing_server.stop_app_mirror(),
            )
        except RuntimeError as error:
            _LOGGER.warning("The app window could not open: %s", error)
            return
        window.window.connect("close-request", lambda _window: window.close() or True)
        self._app_windows[package] = window
        window.present()

    def _on_app_stream_frame(self, package: str, jpeg: bytes) -> None:
        window = self._app_windows.get(package)
        if window is None:
            return
        now = time.monotonic()
        if now - self._app_frame_at.get(package, 0.0) < 0.1:
            return
        self._app_frame_at[package] = now

        def apply() -> bool:
            window.set_frame(jpeg)
            return False

        if GLib is not None:
            GLib.idle_add(apply)
        else:
            apply()

    def _on_app_stream_rgb_frame(self, package: str, frame: bytes, width: int, height: int) -> None:
        if package not in self._app_windows:
            return
        if package in self._app_rgb_pending:
            self.model.link_display.mark_dropped()
        self.model.link_display.mark_frame(len(frame), width, height)
        self._app_rgb_pending[package] = (frame, width, height)
        if self._app_rgb_queued.get(package):
            return
        self._app_rgb_queued[package] = True
        if GLib is not None:
            GLib.idle_add(self._show_app_rgb_frame, package)
        else:
            self._show_app_rgb_frame(package)

    def _show_app_rgb_frame(self, package: str) -> bool:
        self._app_rgb_queued[package] = False
        pending = self._app_rgb_pending.pop(package, None)
        window = self._app_windows.get(package)
        if pending is None or window is None:
            return False
        window.set_rgb_frame(*pending)
        return False

    def _on_app_stream_state(self, package: str, message: str, active: bool) -> None:
        window = self._app_windows.get(package)
        if window is None:
            return

        def apply() -> bool:
            window.set_status(message if active else "The phone stopped streaming this app.")
            return False

        if GLib is not None:
            GLib.idle_add(apply)
        else:
            apply()

    def _render_recent_apps(self) -> None:
        box = self._apps_recent_box
        if box is None:
            return
        child = box.get_first_child()
        while child is not None:
            box.remove(child)
            child = box.get_first_child()
        if not self._apps_recent:
            empty = Gtk.Label(label="Launch an app and it will appear here.", xalign=0)
            empty.add_css_class("dim-label")
            box.append(empty)
            return
        for app in self._apps_recent:
            button = Gtk.Button()
            button.add_css_class("flat")
            inner = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            inner.append(self._app_icon_widget(app.get("icon")))
            label = Gtk.Label(label=str(app.get("label", "Android app")), xalign=0)
            inner.append(label)
            button.set_child(inner)
            button.connect("clicked", lambda _button, package=app.get("package", ""): self._launch_app(str(package)))
            box.append(button)

    def _display_page(self) -> Any:
        from linktolinux.services.link_display import MODES, PROFILES

        self._display_updating = True
        self._display_status = None
        self._display_share_switch = None
        self._display_control_row = None
        self._extend_button = None
        self._display_stat_labels = {}
        self._display_stat_rows = {}
        self._display_overlay_switch = None
        self._display_apply_source = 0
        self._display_saved_prefs = None
        self._display_controls = {}
        self._display_mode_buttons = {}
        self._display_selected_device = ""
        self._display_state_label = None
        self._display_session_label = None
        self._display_preview = None
        self._display_mode_hint = None
        self._display_device_title = None
        self._display_device_detail = None
        self._display_apply_button = None
        self._display_revert_button = None
        self._display_pause_button = None
        self._display_connect_button = None
        self._display_disconnect_button = None

        page, _ = self._page(
            "Link Display",
            "Use your phone as a second screen, or share a screen.",
        )
        prefs = self.model.link_display.prefs
        snapshot = self.model.link_display.snapshot()
        capabilities = snapshot["capabilities"]

        # -- Device selector -------------------------------------------------
        phone_card = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=16)
        phone_card.add_css_class("display-hero")
        text_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        text_col.set_hexpand(True)
        self._display_device_title = Gtk.Label(label="No phone paired", xalign=0)
        self._display_device_title.add_css_class("title-2")
        self._display_device_detail = Gtk.Label(label="", xalign=0, wrap=True)
        self._display_device_detail.add_css_class("display-muted")
        text_col.append(self._display_device_title)
        text_col.append(self._display_device_detail)
        phone_card.append(text_col)

        trusted = self.model.pairing_server.trusted_devices
        connected = self.model.pairing_server.session_connected
        connected_id = self.model.pairing_server.connected_device_id
        connected_name = self.model.pairing_server.connected_device_name or str(
            self.model.pairing_server.latest_status.get("device_name") or ""
        )
        names: list[str] = []
        ids_by_name: dict[str, str] = {}
        for device_id in sorted(self.model.settings.paired_devices):
            name = trusted.get(device_id, {}).get("name") or device_id
            names.append(name)
            ids_by_name[name] = device_id
        if connected and connected_name and connected_name not in names:
            names.insert(0, connected_name)
            ids_by_name[connected_name] = connected_id
        selector_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        selector_label = Gtk.Label(label="Device", xalign=0)
        selector_label.add_css_class("display-muted")
        selector_col.append(selector_label)
        if names:
            selector = Gtk.DropDown.new_from_strings(names)
            if connected_name in names:
                selector.set_selected(names.index(connected_name))
                self._display_selected_device = ids_by_name.get(connected_name, "")
            else:
                self._display_selected_device = ids_by_name.get(names[0], "")
            selector.connect("notify::selected", self._on_display_device_selected, names, ids_by_name)
            selector_col.append(selector)
        else:
            no_device = Gtk.Label(label="Pair a phone in Devices", xalign=0)
            selector_col.append(no_device)
        phone_card.append(selector_col)
        page.append(phone_card)

        # -- Mode selector ---------------------------------------------------
        mode_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        mode_row.set_homogeneous(True)
        icons = {
            "extend": "video-display-symbolic",
            "mirror_linux": "computer-symbolic",
            "mirror_android": "phone-symbolic",
            "remote_desktop": "input-mouse-symbolic",
        }
        for mode, label in MODES.items():
            button = Gtk.Button()
            button.add_css_class("display-tile")
            tile = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
            tile.set_halign(Gtk.Align.CENTER)
            icon = Gtk.Image.new_from_icon_name(icons.get(mode, "video-display-symbolic"))
            icon.set_pixel_size(26)
            tile.append(icon)
            title = Gtk.Label(label=label, justify=Gtk.Justification.CENTER)
            tile.append(title)
            button.set_child(tile)
            button.connect("clicked", lambda _button, selected=mode: self._display_set_mode(selected))
            mode_row.append(button)
            self._display_mode_buttons[mode] = button
        page.append(mode_row)
        self._display_mode_hint = Gtk.Label(label="", xalign=0, wrap=True)
        self._display_mode_hint.add_css_class("display-muted")
        page.append(self._display_mode_hint)

        # Start sits under the mode, so choosing Extend does not mean scrolling
        # past the preview and settings.
        buttons = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        buttons.set_homogeneous(True)
        self._display_connect_button = Gtk.Button(label="Start extend")
        self._display_connect_button.add_css_class("suggested-action")
        self._display_connect_button.connect("clicked", lambda _button: self._display_connect())
        self._display_pause_button = Gtk.Button(label="Pause")
        self._display_pause_button.connect("clicked", lambda _button: self._display_toggle_pause())
        self._display_pause_button.set_sensitive(False)
        disconnect_button = Gtk.Button(label="Disconnect")
        disconnect_button.add_css_class("destructive-action")
        disconnect_button.connect("clicked", lambda _button: self._display_disconnect())
        self._display_disconnect_button = disconnect_button
        buttons.append(self._display_connect_button)
        buttons.append(self._display_pause_button)
        buttons.append(disconnect_button)
        page.append(buttons)
        self._display_status = Gtk.Label(label="", xalign=0, wrap=True)
        self._display_status.add_css_class("display-muted")
        page.append(self._display_status)

        # -- Display preview -------------------------------------------------
        preview_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        preview_card.add_css_class("display-hero")
        preview = Gtk.DrawingArea()
        preview.set_content_width(360)
        preview.set_content_height(210)
        preview.set_hexpand(True)
        preview.add_css_class("display-preview")
        preview.set_draw_func(self._draw_display_preview)
        self._display_preview = preview
        preview_card.append(preview)
        self._display_session_label = Gtk.Label(label="", xalign=0, wrap=True)
        self._display_session_label.add_css_class("display-muted")
        preview_card.append(self._display_session_label)
        page.append(preview_card)

        # -- Quick settings --------------------------------------------------
        quick = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        quick.add_css_class("display-hero")
        quick_title = Gtk.Label(label="Basic settings", xalign=0)
        quick_title.add_css_class("heading")
        quick.append(quick_title)
        grid = Gtk.Grid(column_spacing=16, row_spacing=10)
        grid.set_column_homogeneous(True)
        quick.append(grid)

        self._display_controls["profile"] = self._display_dropdown(
            grid, 0, 0, "Quality profile", list(PROFILES),
            prefs.profile if prefs.profile in PROFILES else "Balanced",
            self._on_display_profile,
        )
        self._display_controls["orientation"] = self._display_dropdown(
            grid, 0, 1, "Orientation", ["Landscape", "Portrait"],
            "Portrait" if prefs.orientation == "portrait" else "Landscape",
            lambda value: self._apply_display_prefs(orientation="portrait" if value == "Portrait" else "landscape"),
        )
        self._display_controls["audio"] = self._display_switch(
            grid, 1, 0, "Audio", "Play sound on the other device", prefs.audio,
            lambda active: self._apply_display_prefs(audio=active),
        )
        self._display_controls["touch"] = self._display_switch(
            grid, 1, 1, "Touch input", "Tap and drag on the screen", prefs.touch,
            lambda active: self._apply_display_prefs(touch=active),
        )
        page.append(quick)

        # Secondary settings stay closed so the page is easy to scan.
        more_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        more_box.set_margin_top(8)
        more_expander = Gtk.Expander(label="More settings")
        more_expander.set_expanded(False)

        # -- Advanced settings -----------------------------------------------
        advanced = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        advanced.add_css_class("display-hero")
        adv_title = Gtk.Label(label="Display and input", xalign=0)
        adv_title.add_css_class("heading")
        advanced.append(adv_title)
        adv_grid = Gtk.Grid(column_spacing=16, row_spacing=10)
        adv_grid.set_column_homogeneous(True)
        advanced.append(adv_grid)

        resolutions = ["854 x 480", "1280 x 720", "1920 x 1080", "2560 x 1440", "Custom"]
        current_resolution = f"{prefs.width} x {prefs.height}"
        if current_resolution not in resolutions:
            current_resolution = "Custom"
        self._display_controls["resolution"] = self._display_dropdown(
            adv_grid, 0, 0, "Resolution", resolutions, current_resolution,
            self._on_display_resolution,
        )
        self._display_controls["fps"] = self._display_dropdown(
            adv_grid, 0, 1, "Frame rate", ["15", "24", "30", "60"], str(prefs.fps),
            lambda value: self._apply_display_prefs(fps=int(value), profile="Custom"),
        )
        self._display_controls["transport"] = self._display_dropdown(
            adv_grid, 0, 2, "Connection", ["Automatic", "Wi-Fi", "USB"],
            {"auto": "Automatic", "wifi": "Wi-Fi", "usb": "USB"}.get(prefs.transport, "Automatic"),
            self._on_display_transport,
        )
        self._display_controls["codec"] = self._display_dropdown(
            adv_grid, 0, 3, "Video codec", ["H.264", "Auto"], "Auto" if prefs.codec == "auto" else "H.264",
            lambda value: self._apply_display_prefs(codec="auto" if value == "Auto" else "h264"),
        )
        bitrate_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        bitrate_label = Gtk.Label(label="Bitrate (Mbps)", xalign=0)
        bitrate_label.set_hexpand(True)
        bitrate_spin = Gtk.SpinButton.new_with_range(1, 25, 1)
        bitrate_spin.set_value(prefs.bitrate_mbps)
        bitrate_spin.connect("value-changed", lambda widget: self._apply_display_prefs(bitrate_mbps=int(widget.get_value())))
        bitrate_row.append(bitrate_label)
        bitrate_row.append(bitrate_spin)
        adv_grid.attach(bitrate_row, 0, 4, 1, 1)
        self._display_controls["bitrate"] = bitrate_spin
        self._display_controls["scale"] = self._display_dropdown(
            adv_grid, 0, 5, "Display scaling", ["100%", "125%", "150%", "175%", "200%"],
            f"{int(round(prefs.scale))}%",
            lambda value: self._apply_display_prefs(scale=float(value.rstrip("%"))),
        )

        self._display_controls["hardware"] = self._display_switch(
            adv_grid, 1, 0, "Hardware acceleration", "Use the H.264 hardware codec", prefs.hardware,
            lambda active: self._apply_display_prefs(hardware=active),
        )
        self._display_controls["latency"] = self._display_dropdown(
            adv_grid, 1, 1, "Latency preference", ["Low latency", "Balanced", "Smooth"],
            {"low": "Low latency", "balanced": "Balanced", "smooth": "Smooth"}.get(prefs.latency, "Balanced"),
            self._on_display_latency,
        )
        self._display_controls["input_mode"] = self._display_dropdown(
            adv_grid, 1, 2, "Touch mode", ["Direct touch", "Trackpad"],
            "Trackpad" if prefs.input_mode == "trackpad" else "Direct touch",
            lambda value: self._apply_display_prefs(input_mode="trackpad" if value == "Trackpad" else "direct"),
        )
        sensitivity_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        sensitivity_label = Gtk.Label(label="Pointer sensitivity", xalign=0)
        sensitivity_label.set_hexpand(True)
        sensitivity_spin = Gtk.SpinButton.new_with_range(0.2, 3.0, 0.1)
        sensitivity_spin.set_digits(1)
        sensitivity_spin.set_value(prefs.sensitivity)
        sensitivity_spin.connect("value-changed", lambda widget: self._apply_display_prefs(sensitivity=float(widget.get_value())))
        sensitivity_row.append(sensitivity_label)
        sensitivity_row.append(sensitivity_spin)
        adv_grid.attach(sensitivity_row, 1, 3, 1, 1)
        self._display_controls["sensitivity"] = sensitivity_spin
        self._display_controls["recovery"] = self._display_switch(
            adv_grid, 1, 4, "Network recovery", "Reconnect when the link drops", prefs.auto_recover,
            lambda active: self._apply_display_prefs(auto_recover=active),
        )
        self._display_controls["side"] = self._display_dropdown(
            adv_grid, 1, 5, "Position", ["Right of desktop", "Left of desktop", "Above desktop", "Below desktop"],
            {"right": "Right of desktop", "left": "Left of desktop", "top": "Above desktop", "bottom": "Below desktop"}.get(prefs.side, "Right of desktop"),
            self._on_display_side,
        )
        self._display_controls["primary"] = self._display_switch(
            adv_grid, 1, 6, "Primary display", "Make the extended screen primary", prefs.primary,
            lambda active: self._apply_display_prefs(primary=active),
        )

        encoder_text = ", ".join(capabilities.hardware_encode) if capabilities.hardware_encode else "No encoder found"
        cap_label = Gtk.Label(
            label=(
                f"This desktop: {capabilities.desktop} · Virtual screen: {capabilities.virtual_display} · "
                f"Encoders: {encoder_text}. Only H.264 is available."
            ),
            xalign=0,
            wrap=True,
        )
        cap_label.add_css_class("display-muted")
        advanced.append(cap_label)
        if capabilities.reason:
            reason_label = Gtk.Label(label=capabilities.reason, xalign=0, wrap=True)
            reason_label.add_css_class("display-warn")
            advanced.append(reason_label)
        more_box.append(advanced)

        # -- Arrangement editor ----------------------------------------------
        arrangement = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        arrangement.add_css_class("display-hero")
        arr_title = Gtk.Label(label="Display arrangement", xalign=0)
        arr_title.add_css_class("heading")
        arrangement.append(arr_title)
        arr_hint = Gtk.Label(
            label="Drag the phone to another side of the desktop, or change orientation, then apply. "
            "Changes revert by themselves after 10 seconds unless you keep them.",
            xalign=0,
            wrap=True,
        )
        arr_hint.add_css_class("display-muted")
        arrangement.append(arr_hint)
        arr_buttons = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        arr_buttons.set_homogeneous(True)
        for side, label in (("left", "Left"), ("right", "Right"), ("top", "Above"), ("bottom", "Below")):
            side_button = Gtk.Button(label=label)
            side_button.add_css_class("display-tile")
            side_button.connect("clicked", lambda _button, selected=side: self._arrange_display(side=selected))
            arr_buttons.append(side_button)
        arrangement.append(arr_buttons)
        arr_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        for orientation, label in (("landscape", "Landscape"), ("portrait", "Portrait")):
            orientation_button = Gtk.Button(label=label)
            orientation_button.add_css_class("display-tile")
            orientation_button.connect("clicked", lambda _button, selected=orientation: self._arrange_display(orientation=selected))
            arr_row.append(orientation_button)
        swap_button = Gtk.Button(label="Swap primary")
        swap_button.add_css_class("display-tile")
        swap_button.connect("clicked", lambda _button: self._arrange_display(primary=not self.model.link_display.prefs.primary))
        arr_row.append(swap_button)
        arrangement.append(arr_row)
        apply_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self._display_apply_button = Gtk.Button(label="Apply arrangement")
        self._display_apply_button.add_css_class("suggested-action")
        self._display_apply_button.connect("clicked", lambda _button: self._apply_display_arrangement())
        self._display_revert_button = Gtk.Button(label="Revert")
        self._display_revert_button.connect("clicked", lambda _button: self._revert_display_arrangement())
        self._display_revert_button.set_sensitive(False)
        apply_row.append(self._display_apply_button)
        apply_row.append(self._display_revert_button)
        arrangement.append(apply_row)
        more_box.append(arrangement)

        # -- Session controls ------------------------------------------------
        session_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        session_card.add_css_class("display-hero")
        session_title = Gtk.Label(label="Session", xalign=0)
        session_title.add_css_class("heading")
        session_card.append(session_title)
        self._display_state_label = Gtk.Label(label="Idle", xalign=0, wrap=True)
        self._display_state_label.add_css_class("display-state")
        session_card.append(self._display_state_label)

        allow_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        allow_text = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        allow_text.set_hexpand(True)
        allow_title = Gtk.Label(label="Allow phone screen sharing", xalign=0)
        allow_sub = Gtk.Label(label="Android still shows its own capture prompt for each session.", xalign=0, wrap=True)
        allow_sub.add_css_class("display-muted")
        allow_text.append(allow_title)
        allow_text.append(allow_sub)
        allow_switch = Gtk.Switch()
        allow_switch.set_active(self.model.settings.screen_share_enabled)
        allow_switch.set_valign(Gtk.Align.CENTER)
        allow_switch.connect("notify::active", self._on_display_share_toggled)
        self._display_share_switch = allow_switch
        allow_row.append(allow_text)
        allow_row.append(allow_switch)
        session_card.append(allow_row)

        control_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        control_text = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        control_text.set_hexpand(True)
        control_title = Gtk.Label(label="Desktop control of the phone", xalign=0)
        control_sub = Gtk.Label(label="Allow taps, keys and scrolling from this desktop.", xalign=0, wrap=True)
        control_sub.add_css_class("display-muted")
        control_text.append(control_title)
        control_text.append(control_sub)
        control_button = Gtk.Button(label="Ask phone")
        control_button.add_css_class("flat")
        control_button.connect("clicked", lambda _button: self._request_phone_control())
        control_row.append(control_text)
        control_row.append(control_button)
        self._display_control_row = control_row
        session_card.append(control_row)
        page.append(session_card)

        # -- Cross Control ---------------------------------------------------
        cross_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        cross_card.add_css_class("display-hero")
        cross_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        cross_text = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        cross_text.set_hexpand(True)
        cross_title = Gtk.Label(label="Cross Control", xalign=0)
        cross_sub = Gtk.Label(
            label="Push the pointer to the screen edge to control the phone. Needs an X11 session, "
            "an open phone window, and desktop control allowed on the phone.",
            xalign=0,
            wrap=True,
        )
        cross_sub.add_css_class("display-muted")
        cross_text.append(cross_title)
        cross_text.append(cross_sub)
        cross_switch = Gtk.Switch()
        cross_switch.set_valign(Gtk.Align.CENTER)
        cross_switch.connect("notify::active", self._cross_control_toggled)
        self._cross_switch = cross_switch
        cross_row.append(cross_text)
        cross_row.append(cross_switch)
        cross_card.append(cross_row)
        self._cross_status = Gtk.Label(xalign=0, wrap=True)
        self._cross_status.add_css_class("display-muted")
        cross_card.append(self._cross_status)
        more_box.append(cross_card)

        # -- Performance overlay ---------------------------------------------
        perf_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        perf_card.add_css_class("display-hero")
        perf_head = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        perf_title = Gtk.Label(label="Performance", xalign=0)
        perf_title.add_css_class("heading")
        perf_title.set_hexpand(True)
        perf_switch = Gtk.Switch()
        perf_switch.set_active(True)
        perf_switch.set_valign(Gtk.Align.CENTER)
        perf_switch.connect("notify::active", self._toggle_display_overlay)
        self._display_overlay_switch = perf_switch
        perf_head.append(perf_title)
        perf_head.append(perf_switch)
        perf_card.append(perf_head)
        perf_grid = Gtk.Grid(column_spacing=18, row_spacing=8)
        perf_grid.set_column_homogeneous(True)
        fields = (
            ("fps", "Actual FPS"),
            ("resolution", "Resolution"),
            ("codec", "Active codec"),
            ("bitrate", "Bitrate"),
            ("latency", "Round-trip / estimate"),
            ("dropped", "Dropped frames"),
            ("encoder", "Encoder"),
            ("hardware", "Hardware acceleration"),
            ("transport", "Connection method"),
            ("packet_loss", "Packet loss"),
            ("duration", "Session duration"),
            ("frames", "Frames received"),
        )
        for index, (key, title) in enumerate(fields):
            cell = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            label = Gtk.Label(label=title, xalign=0)
            label.add_css_class("display-muted")
            value = Gtk.Label(label="—", xalign=0)
            value.add_css_class("display-value")
            cell.append(label)
            cell.append(value)
            perf_grid.attach(cell, index % 2, index // 2, 1, 1)
            self._display_stat_rows[key] = cell
            self._display_stat_labels[key] = value
        perf_card.append(perf_grid)
        note = Gtk.Label(
            label="FPS, bitrate, resolution, frames and dropped frames are measured from the live stream. "
            "Round-trip time is measured from control replies. End-to-end latency is estimated from round-trip time and frame time. "
            "Packet loss is only shown when the transport reports it.",
            xalign=0,
            wrap=True,
        )
        note.add_css_class("display-muted")
        perf_card.append(note)
        more_box.append(perf_card)
        more_expander.set_child(more_box)
        page.append(more_expander)

        self._display_updating = False
        self._sync_display_widgets()
        self._refresh_display_page()
        return self._scroll(page)

    def _display_dropdown(self, grid: Any, column: int, row: int, title: str, options: list[str], selected: str, on_change: Any) -> Any:
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        label = Gtk.Label(label=title, xalign=0)
        label.add_css_class("display-muted")
        dropdown = Gtk.DropDown.new_from_strings(options)
        if selected in options:
            dropdown.set_selected(options.index(selected))
        dropdown.connect(
            "notify::selected",
            lambda widget, _pspec: self._display_dropdown_changed(widget, options, on_change),
        )
        box.append(label)
        box.append(dropdown)
        grid.attach(box, column, row, 1, 1)
        return dropdown

    def _display_dropdown_changed(self, widget: Any, options: list[str], on_change: Any) -> None:
        if getattr(self, "_display_updating", False):
            return
        index = widget.get_selected()
        if 0 <= index < len(options):
            on_change(options[index])

    def _display_switch(self, grid: Any, column: int, row: int, title: str, subtitle: str, active: bool, on_change: Any) -> Any:
        box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        text = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        text.set_hexpand(True)
        label = Gtk.Label(label=title, xalign=0)
        detail = Gtk.Label(label=subtitle, xalign=0, wrap=True)
        detail.add_css_class("display-muted")
        text.append(label)
        text.append(detail)
        switch = Gtk.Switch()
        switch.set_active(bool(active))
        switch.set_valign(Gtk.Align.CENTER)
        switch.connect("notify::active", lambda widget, _pspec: None if getattr(self, "_display_updating", False) else on_change(widget.get_active()))
        box.append(text)
        box.append(switch)
        grid.attach(box, column, row, 1, 1)
        return switch

    def _on_display_device_selected(self, widget: Any, _pspec: Any, names: list[str], ids_by_name: dict[str, str]) -> None:
        index = widget.get_selected()
        if 0 <= index < len(names):
            self._display_selected_device = ids_by_name.get(names[index], "")
            self._refresh_display_page()

    def _display_set_mode(self, mode: str) -> None:
        if self.model.link_display.session.state not in {"idle", "error"}:
            self._display_set_footer("Disconnect the current session before you change the mode.")
            return
        self._apply_display_prefs(mode=mode)

    def _on_display_profile(self, value: str) -> None:
        from dataclasses import replace

        prefs = self.model.link_display.prefs
        updated = replace(prefs, profile=value)
        from linktolinux.services.link_display import PROFILES as QUALITY

        if value in QUALITY:
            profile = QUALITY[value]
            updated = replace(updated, width=profile.width, height=profile.height, fps=profile.fps, bitrate_mbps=profile.bitrate_mbps)
        self._save_display_prefs(updated)

    def _on_display_resolution(self, value: str) -> None:
        from dataclasses import replace

        if value == "Custom":
            self._apply_display_prefs(profile="Custom")
            return
        try:
            width_text, height_text = value.split(" x ")
            width, height = int(width_text), int(height_text)
        except ValueError:
            return
        self._save_display_prefs(replace(self.model.link_display.prefs, profile="Custom", width=width, height=height))

    def _on_display_transport(self, value: str) -> None:
        transport = {"Automatic": "auto", "Wi-Fi": "wifi", "USB": "usb"}.get(value, "auto")
        self._apply_display_prefs(transport=transport)
        if transport == "usb":
            host = self.model.pairing_server._usb_display_host()
            if host:
                self._display_footer(
                    f"USB link ready at {host}. Video uses the cable in fast mode (up to 60 fps, higher bitrate)."
                )
            else:
                self._display_footer(
                    "No USB tether link found. Connect the cable and turn on USB tethering on the phone."
                )
        elif transport == "auto":
            if self.model.pairing_server._usb_display_host():
                self._display_footer("Automatic will use the USB cable for video when it is available.")
            else:
                self._display_footer("Automatic will use Wi-Fi or Ethernet.")

    def _on_display_latency(self, value: str) -> None:
        self._apply_display_prefs(latency={"Low latency": "low", "Balanced": "balanced", "Smooth": "smooth"}.get(value, "balanced"))

    def _on_display_side(self, value: str) -> None:
        self._apply_display_prefs(side={"Right of desktop": "right", "Left of desktop": "left", "Above desktop": "top", "Below desktop": "bottom"}.get(value, "right"))

    def _apply_display_prefs(self, **changes: Any) -> None:
        from dataclasses import replace

        self._save_display_prefs(replace(self.model.link_display.prefs, **changes))

    def _save_display_prefs(self, prefs: Any) -> None:
        if getattr(self, "_display_updating", False):
            return
        saved = self.model.set_link_display(prefs)
        self._sync_display_widgets()
        self._refresh_display_page()

    def _sync_display_widgets(self) -> None:
        from linktolinux.services.link_display import MODES, PROFILES

        preferences = self.model.link_display.prefs
        self._display_updating = True
        try:
            for mode, button in getattr(self, "_display_mode_buttons", {}).items():
                if mode == preferences.mode:
                    button.add_css_class("display-tile-active")
                else:
                    button.remove_css_class("display-tile-active")
            if getattr(self, "_display_preview", None) is not None:
                self._display_preview.queue_draw()
            if getattr(self, "_display_mode_hint", None) is not None:
                hints = {
                    "extend": "Adds a real second screen beside your monitor.",
                    "mirror_linux": "Shows this computer on your phone.",
                    "mirror_android": "Shows your phone in a window on this computer.",
                    "remote_desktop": "Use this computer from your phone.",
                }
                self._display_mode_hint.set_text(hints.get(preferences.mode, ""))
            controls = getattr(self, "_display_controls", {})
            if "profile" in controls:
                profile_names = list(PROFILES)
                index = profile_names.index(preferences.profile) if preferences.profile in profile_names else -1
                controls["profile"].set_selected(index if index >= 0 else 0)
            if "resolution" in controls:
                resolutions = ["854 x 480", "1280 x 720", "1920 x 1080", "2560 x 1440", "Custom"]
                current = f"{preferences.width} x {preferences.height}"
                controls["resolution"].set_selected(resolutions.index(current) if current in resolutions else len(resolutions) - 1)
            if "fps" in controls:
                fps_options = ["15", "24", "30", "60"]
                controls["fps"].set_selected(fps_options.index(str(preferences.fps)) if str(preferences.fps) in fps_options else 2)
            if "transport" in controls:
                transport_options = ["Automatic", "Wi-Fi", "USB"]
                desired = {"auto": "Automatic", "wifi": "Wi-Fi", "usb": "USB"}.get(preferences.transport, "Automatic")
                controls["transport"].set_selected(transport_options.index(desired))
            for key, value in (("audio", preferences.audio), ("touch", preferences.touch), ("hardware", preferences.hardware), ("recovery", preferences.auto_recover), ("primary", preferences.primary)):
                if key in controls:
                    controls[key].set_active(bool(value))
            if "bitrate" in controls:
                controls["bitrate"].set_value(preferences.bitrate_mbps)
            if "scale" in controls:
                scale_options = ["100%", "125%", "150%", "175%", "200%"]
                desired_scale = f"{int(round(preferences.scale))}%"
                controls["scale"].set_selected(scale_options.index(desired_scale) if desired_scale in scale_options else 0)
            if "latency" in controls:
                latency_options = ["Low latency", "Balanced", "Smooth"]
                desired_latency = {"low": "Low latency", "balanced": "Balanced", "smooth": "Smooth"}.get(preferences.latency, "Balanced")
                controls["latency"].set_selected(latency_options.index(desired_latency))
            if "input_mode" in controls:
                controls["input_mode"].set_selected(1 if preferences.input_mode == "trackpad" else 0)
            if "sensitivity" in controls:
                controls["sensitivity"].set_value(preferences.sensitivity)
            if "orientation" in controls:
                controls["orientation"].set_selected(1 if preferences.orientation == "portrait" else 0)
            if "side" in controls:
                side_options = ["Right of desktop", "Left of desktop", "Above desktop", "Below desktop"]
                desired_side = {"right": "Right of desktop", "left": "Left of desktop", "top": "Above desktop", "bottom": "Below desktop"}.get(preferences.side, "Right of desktop")
                controls["side"].set_selected(side_options.index(desired_side))
            if "codec" in controls:
                controls["codec"].set_selected(1 if preferences.codec == "auto" else 0)
        finally:
            self._display_updating = False

    def _arrange_display(self, **changes: Any) -> None:
        from dataclasses import replace

        preferences = self.model.link_display.prefs
        if self._display_saved_prefs is None:
            self._display_saved_prefs = preferences
        self._apply_display_prefs(**changes)
        if self._display_revert_button is not None:
            self._display_revert_button.set_sensitive(True)
        self._display_set_footer("Arrangement changed. Press Apply arrangement to keep it.")

    def _apply_display_arrangement(self) -> None:
        from linktolinux.services.virtual_display import DisplayConfig, get_virtual_display_manager

        preferences = self.model.link_display.prefs
        manager = get_virtual_display_manager()
        if manager.active:
            manager.stop()
        config = DisplayConfig(
            width=preferences.width,
            height=preferences.height,
            refresh_rate=preferences.fps,
            scale=preferences.scale / 100.0,
            side=preferences.side,
            orientation=preferences.orientation,
            primary=preferences.primary,
            profile=preferences.profile,
        )
        result = manager.start(preferences.side, config)
        self._display_saved_prefs = preferences
        if self._display_revert_button is not None:
            self._display_revert_button.set_sensitive(True)
        if self._display_apply_source:
            GLib.source_remove(self._display_apply_source)
            self._display_apply_source = 0
        if not result.ok:
            self.model.link_display.set_state("error", f"The arrangement could not be applied. {result.message}", result.message)
            self._display_set_footer(f"The arrangement could not be applied. {result.message}")
            return

        def timeout() -> bool:
            self._display_apply_source = 0
            self._revert_display_arrangement(automatic=True)
            return False

        self._display_apply_source = GLib.timeout_add_seconds(10, timeout)
        self._display_set_footer(f"{result.message} Press Disconnect to remove it, or wait 10 seconds to revert.")

    def _revert_display_arrangement(self, automatic: bool = False) -> None:
        from linktolinux.services.virtual_display import get_virtual_display_manager

        if self._display_apply_source:
            GLib.source_remove(self._display_apply_source)
            self._display_apply_source = 0
        saved = self._display_saved_prefs
        if saved is not None:
            self._save_display_prefs(saved)
        self._display_saved_prefs = None
        if self._display_revert_button is not None:
            self._display_revert_button.set_sensitive(False)
        manager = get_virtual_display_manager()
        if manager.active:
            manager.stop()
        self._display_set_footer("Reverted the arrangement." if not automatic else "Reverted the arrangement after 10 seconds.")

    def _display_set_footer(self, message: str) -> None:
        if getattr(self, "_display_status", None) is not None:
            self._display_status.set_text(message)
        if getattr(self, "_display_session_label", None) is not None:
            self._display_session_label.set_text(message)
        if self.model.link_display.session.state in {"idle", "error"}:
            self.model.link_display.set_state(
                "error" if self.model.link_display.session.state == "error" else "idle",
                message,
            )

    def _draw_display_preview(self, area: Any, cr: Any, width: int, height: int) -> None:
        prefs = self.model.link_display.prefs
        red, green, blue = 0.55, 0.60, 0.70
        if area is not None and hasattr(area, "get_color"):
            try:
                color = area.get_color()
                red, green, blue = color.red, color.green, color.blue
            except Exception:
                pass
        cr.set_source_rgba(red, green, blue, 0.04)
        cr.paint()
        desktop_w, desktop_h = 170, 104
        phone_w, phone_h = (60, 104) if prefs.orientation == "portrait" else (104, 64)
        margin = 26
        if prefs.mode == "mirror_android":
            dx, dy = margin, (height - desktop_h) / 2
            px, py = dx + desktop_w + 34, (height - phone_h) / 2
        else:
            dx, dy = (width - desktop_w) / 2, (height - desktop_h) / 2
            gap = 18
            if prefs.side == "left":
                px, py = dx - gap - phone_w, dy + (desktop_h - phone_h) / 2
            elif prefs.side == "top":
                px, py = dx + (desktop_w - phone_w) / 2, dy - gap - phone_h
            elif prefs.side == "bottom":
                px, py = dx + (desktop_w - phone_w) / 2, dy + desktop_h + gap
            else:
                px, py = dx + desktop_w + gap, dy + (desktop_h - phone_h) / 2
            px = max(8, min(width - phone_w - 8, px))
            py = max(8, min(height - phone_h - 8, py))

        # Desktop monitor
        cr.set_source_rgba(red, green, blue, 0.10)
        cr.rectangle(dx, dy, desktop_w, desktop_h)
        cr.fill_preserve()
        cr.set_source_rgba(red, green, blue, 0.45)
        cr.set_line_width(2)
        cr.stroke()
        cr.set_source_rgba(red, green, blue, 0.18)
        cr.rectangle(dx + 10, dy + 12, desktop_w - 20, 10)
        cr.fill()
        cr.rectangle(dx + 10, dy + 30, desktop_w * 0.52, 10)
        cr.fill()
        cr.rectangle(dx + 10, dy + 48, desktop_w * 0.70, 10)
        cr.fill()
        cr.set_source_rgba(red, green, blue, 0.85)
        cr.set_font_size(12)
        cr.move_to(dx + 10, dy + desktop_h - 12)
        cr.show_text("Linux desktop")

        # Phone / second screen
        highlighted = prefs.mode in {"extend", "mirror_android", "remote_desktop"}
        if highlighted:
            cr.set_source_rgba(0.22, 0.48, 0.88, 0.82)
        else:
            cr.set_source_rgba(red, green, blue, 0.16)
        cr.rectangle(px, py, phone_w, phone_h)
        cr.fill_preserve()
        if highlighted:
            cr.set_source_rgba(0.58, 0.76, 1.0, 0.95)
        else:
            cr.set_source_rgba(red, green, blue, 0.60)
        cr.set_line_width(2)
        cr.stroke()
        if highlighted:
            cr.set_source_rgb(0.96, 0.98, 1.0)
        else:
            cr.set_source_rgba(red, green, blue, 0.90)
        cr.set_font_size(11)
        label = {
            "extend": "Second screen",
            "mirror_linux": "Linux → phone",
            "mirror_android": "Phone window",
            "remote_desktop": "Remote desktop",
        }.get(prefs.mode, "Phone")
        cr.move_to(px + 6, py + phone_h - 8)
        cr.show_text(label)

        # Connection line
        cr.set_source_rgba(red, green, blue, 0.35)
        cr.set_line_width(1.5)
        cr.set_dash([4.0, 4.0])
        cr.move_to(dx + desktop_w / 2, dy + desktop_h / 2)
        cr.line_to(px + phone_w / 2, py + phone_h / 2)
        cr.stroke()
        cr.set_dash([])

        cr.set_source_rgba(red, green, blue, 0.85)
        cr.set_font_size(12)
        cr.move_to(14, 20)
        cr.show_text(
            f"{prefs.mode.replace('_', ' ').title()} · {prefs.width}x{prefs.height}@{prefs.fps} · {prefs.profile}"
        )

    def _toggle_display_overlay(self, widget: Any, _pspec: Any) -> None:
        visible = bool(widget.get_active())
        for row in getattr(self, "_display_stat_rows", {}).values():
            row.set_visible(visible)

    def _display_connect(self) -> None:
        mode = self.model.link_display.prefs.mode
        if mode == "extend":
            self._extend_to_phone()
        elif mode == "mirror_linux":
            self._request_desktop_on_phone()
        elif mode == "mirror_android":
            self._request_phone_screen_share()
        elif mode == "remote_desktop":
            self._display_connect_remote()

    def _display_connect_remote(self) -> None:
        if not self.model.pairing_server.session_connected:
            self.model.link_display.fail("Connect a phone first.")
            self._display_set_footer("Connect a phone first.")
            return
        preferences = self.model.link_display.begin("remote_desktop")
        if preferences.input_mode == "trackpad":
            self.model.pairing_server.request_desktop_control()
            self.model.link_display.set_state(
                "connected",
                "Open Remote on the phone to use the trackpad and keyboard. Desktop control was requested.",
            )
            self._display_set_footer(
                "Open Remote on the phone to use the trackpad. Allow desktop control on the phone when asked."
            )
        else:
            self._open_phone_and_share()
            self.model.link_display.set_state(
                "connected",
                "Open Remote on the phone to control this desktop with direct touch.",
            )
            self._refresh_display_page()

    def _display_disconnect(self) -> None:
        from linktolinux.services.virtual_display import get_virtual_display_manager

        self.model.link_display.set_state("disconnecting", "Closing the session…")
        server = self.model.pairing_server
        if self._phone_window is not None:
            self._close_phone_window()
        current_status = server.latest_status.get("screen_share_active")
        if server.screen_mirror_active() or server.app_mirror_active() or current_status is True:
            server.stop_mirror()
        if self._display_apply_source:
            GLib.source_remove(self._display_apply_source)
            self._display_apply_source = 0
        manager = get_virtual_display_manager()
        if manager.active:
            manager.stop()
        self.model.link_display.end("Session ended.")
        self._refresh_display_page()

    def _display_toggle_pause(self) -> None:
        controller = self.model.link_display
        if controller.session.state not in {"connected", "connecting"}:
            return
        if controller.session.paused:
            controller.set_paused(False)
            if controller.prefs.mode == "mirror_android":
                self._display_connect()
            else:
                controller.set_state("connected", "Resumed.")
        else:
            if controller.prefs.mode == "mirror_android":
                self.model.pairing_server.stop_mirror()
                if self._phone_window is not None:
                    self._close_phone_window()
            controller.set_paused(True)
            controller.set_state("paused", "Paused. Press Resume to continue.")
        self._refresh_display_page()

    def _on_display_share_toggled(self, widget: Any, _pspec: Any) -> None:
        self.model.set_screen_share_enabled(widget.get_active())
        if not widget.get_active():
            self.model.pairing_server.stop_mirror()
            self._close_phone_window()
            if self.model.link_display.session.state in {"connected", "connecting", "paused"}:
                self.model.link_display.end("Screen sharing turned off.")
        self._refresh_display_page()

    def _refresh_display_page(self) -> bool:
        if getattr(self, "_display_page_box", None) is None and getattr(self, "_display_status", None) is None:
            return False
        controller = self.model.link_display
        snapshot = controller.snapshot()
        prefs = snapshot["prefs"]
        session = snapshot["session"]
        stats = snapshot["stats"]
        server = self.model.pairing_server
        status = server.latest_status
        connected = server.session_connected
        if self._display_preview is not None:
            self._display_preview.queue_draw()
        if self._display_device_title is not None:
            if connected:
                name = str(server.connected_device_name or status.get("device_name") or "Android phone")
                model = str(status.get("model") or "Android device")
                self._display_device_title.set_text(name)
                connection = "Wi-Fi" if status.get("wifi_connected") is True else "local network"
                if status.get("wifi_enabled") is False and status.get("wifi_connected") is not True:
                    connection = "USB or Ethernet"
                detail = f"{model} · Connected over {connection}"
                battery = status.get("battery_percent")
                if isinstance(battery, int):
                    detail += f" · {battery}%" + (" charging" if status.get("charging") else "")
                self._display_device_detail.set_text(detail)
            elif self._display_selected_device:
                name = server.trusted_devices.get(self._display_selected_device, {}).get("name", self._display_selected_device)
                self._display_device_title.set_text(name)
                self._display_device_detail.set_text("Not connected. Open Devices to reconnect.")
            else:
                self._display_device_title.set_text("No phone paired")
                self._display_device_detail.set_text("Open Devices to pair an Android phone on this local network.")
        if self._display_state_label is not None:
            mode_label = {
                "extend": "Extend display",
                "mirror_linux": "Mirror Linux",
                "mirror_android": "Mirror Android",
                "remote_desktop": "Remote desktop",
            }.get(session["mode"], session["mode"])
            duration = session["duration_seconds"]
            clock = f"{duration // 60:02d}:{duration % 60:02d}"
            state = session["state"].replace("_", " ").title()
            line = f"{state} · {mode_label}"
            if duration:
                line += f" · {clock}"
            if session["paused"]:
                line += " · Paused"
            if session["message"]:
                line += f" — {session['message']}"
            if session["error"]:
                line += f" — {session['error']}"
            self._display_state_label.set_text(line)
        if self._display_session_label is not None:
            message = session["message"] or {
                "idle": "Select a mode and press Connect. Every session starts only after you press Connect.",
                "error": "The session could not start. Read the message, change a setting if needed, then press Reconnect.",
            }.get(session["state"], "Starting the session…")
            self._display_session_label.set_text(message)
        if self._display_status is not None and not getattr(self, "_display_footer_pinned", False):
            self._display_status.set_text(session["message"] or session["error"] or "Ready.")
        if self._display_connect_button is not None:
            start_labels = {
                "extend": "Start extend",
                "mirror_linux": "Start mirror",
                "mirror_android": "Show phone",
                "remote_desktop": "Start remote",
            }
            if session["state"] == "error":
                label = "Reconnect"
            else:
                label = start_labels.get(self.model.link_display.prefs.mode, "Start")
            self._display_connect_button.set_label(label)
            self._display_connect_button.set_sensitive(connected and session["state"] in {"idle", "error"})
        if self._display_pause_button is not None:
            self._display_pause_button.set_label("Resume" if session["paused"] else "Pause")
            self._display_pause_button.set_sensitive(session["state"] in {"connected", "connecting", "paused"})
        if self._display_disconnect_button is not None:
            self._display_disconnect_button.set_sensitive(session["state"] not in {"idle"})
        if self._display_control_row is not None:
            ready = status.get("control_ready") is True
            allowed = status.get("control_allowed") is True
            if not connected:
                subtitle = "Connect a phone to ask for desktop control."
            elif ready and allowed:
                subtitle = "Available. Turn on Control inside the phone window."
            elif allowed:
                subtitle = "Enable the Link to Linux accessibility service in Android settings."
            else:
                subtitle = "Use Ask phone, then allow desktop control in the notification it posts. It is off by default."
            child = self._display_control_row.get_first_child()
            if child is not None:
                text_col = child.get_next_sibling()
                if text_col is not None:
                    detail = text_col.get_last_child()
                    if detail is not None and hasattr(detail, "set_text"):
                        detail.set_text(subtitle)
        labels = getattr(self, "_display_stat_labels", {})
        if labels:
            frames = stats["frames"]
            fps = stats["fps"]
            labels["fps"].set_text(f"{fps:.1f}" if frames else "—")
            labels["resolution"].set_text(f"{stats['width']} x {stats['height']}" if stats["width"] else "—")
            labels["codec"].set_text(stats["codec"] or "—")
            labels["bitrate"].set_text(
                f"{stats['bitrate_mbps']:.2f} Mbps" if frames and fps else ("0.00 Mbps" if frames else "—")
            )
            rtt = stats["round_trip_ms"]
            estimated = stats["estimated_latency_ms"]
            if rtt is not None:
                labels["latency"].set_text(
                    f"{rtt:g} ms / ~{estimated:g} ms" if estimated is not None else f"{rtt:g} ms"
                )
            else:
                labels["latency"].set_text("—")
            labels["dropped"].set_text(str(stats["dropped"]) if frames else "—")
            labels["encoder"].set_text(str(stats["encoder"]) if frames else "—")
            labels["hardware"].set_text("Software JPEG" if stats["encoder"] else "—")
            usb_ready = bool(self.model.pairing_server._usb_display_host())
            if prefs.transport == "wifi":
                method = "Wi-Fi"
            elif prefs.transport == "usb":
                method = "USB (fast mode)" if usb_ready else "USB (not connected)"
            elif connected:
                if usb_ready and prefs.transport == "auto":
                    method = "USB (fast mode)"
                else:
                    method = "Wi-Fi" if status.get("wifi_connected") is True else "Local network"
            else:
                method = "—"
            labels["transport"].set_text(method)
            labels["packet_loss"].set_text("Not reported by transport")
            labels["duration"].set_text(f"{duration // 60:02d}:{duration % 60:02d}")
            labels["frames"].set_text(str(frames) if frames else "—")
        return False

    def _display_footer(self, message: str) -> None:
        if self._display_status is not None:
            self._display_status.set_text(message)
        if self._display_session_label is not None:
            self._display_session_label.set_text(message)

    def _request_phone_screen_share(self) -> None:
        server = self.model.pairing_server
        controller = self.model.link_display
        if not server.session_connected:
            controller.fail("Connect a phone first.")
            self._display_footer("Connect a phone first.")
            return
        if not self.model.settings.screen_share_enabled:
            controller.fail("Phone screen sharing is off on this desktop.")
            self._display_footer("Turn on Allow phone screen sharing first.")
            return
        controller.begin("mirror_android")
        if server.request_screen_share():
            controller.set_state(
                "connecting",
                "Asked the phone to share. Accept Android's capture prompt, then choose Single app on Android 14+.",
            )
            self._display_footer(
                "Asked the phone to share. Check the phone notification and accept Android's prompt; "
                "on Android 14+ pick Single app to keep using the phone."
            )
        else:
            controller.fail("The phone is not connected.")
        self._refresh_display_page()

    def _request_phone_control(self) -> None:
        if self._display_status is None:
            return
        if not self.model.pairing_server.session_connected:
            self.model.link_display.fail("Connect a phone first.")
            self._display_footer("Connect a phone first.")
            return
        if self.model.pairing_server.request_desktop_control():
            self.model.link_display.set_state(
                "connecting",
                "Asked the phone to allow desktop control. Open the phone notification and enable the Link to Linux accessibility service.",
            )
            self._display_footer(
                "Asked the phone to allow desktop control. Open the phone notification, turn on "
                "Allow desktop control, and enable the Link to Linux accessibility service."
            )
        else:
            self.model.link_display.fail("The phone is not connected.")
            self._display_footer("The phone is not connected.")
        self._refresh_display_page()

    def _extend_to_phone(self) -> None:
        """Add a real second monitor, then send only that monitor to the phone."""
        server = self.model.pairing_server
        controller = self.model.link_display
        if not server.session_connected:
            controller.fail("Connect a phone first.")
            self._display_footer("Connect a phone first.")
            self._refresh_display_page()
            return
        if not self.model.settings.screen_share_enabled:
            controller.fail("Screen sharing is off on this desktop.")
            self._display_footer("Turn on Allow phone screen sharing first.")
            self._refresh_display_page()
            return
        capture = self.model.link_display.capabilities.capture
        if not str(capture).startswith("ready"):
            message = self.model.link_display.capabilities.reason or f"Screen capture is not available ({capture})."
            controller.fail(message)
            self._display_footer(message)
            self._refresh_display_page()
            return
        from linktolinux.services.virtual_display import DisplayConfig, get_virtual_display_manager

        manager = get_virtual_display_manager()
        if manager.active:
            manager.stop()
            controller.end("Removed the second monitor and restored the screen layout.")
            self._display_footer("Removed the second monitor and restored the screen layout.")
            self._refresh_display_page()
            return
        prefs = controller.begin("extend")
        self._display_footer("Trying to add a second monitor…")
        self._refresh_display_page()

        def work() -> None:
            config = DisplayConfig(
                width=prefs.width,
                height=prefs.height,
                refresh_rate=prefs.fps,
                scale=prefs.scale / 100.0,
                side=prefs.side,
                orientation=prefs.orientation,
                primary=prefs.primary,
                profile=prefs.profile,
            )
            result = manager.start(prefs.side, config)
            wire = prefs.as_configuration()
            wire["mode"] = "extend"
            requested = False
            if result.ok:
                requested = server.request_desktop_share(wire)

            def apply() -> bool:
                if not result.ok:
                    controller.fail(f"This desktop cannot extend to the phone. {result.message}")
                    self._display_footer(f"This desktop cannot extend to the phone. {result.message}")
                elif requested:
                    controller.set_state(
                        "connecting",
                        f"{result.message} The phone is opening that monitor full screen.",
                    )
                    self._display_footer(
                        f"{result.message} The phone is opening that monitor full screen."
                    )
                else:
                    controller.fail("The phone is not connected.")
                    self._display_footer(result.message)
                self._refresh_display_page()
                return False

            if GLib is not None:
                GLib.idle_add(apply)
            else:
                apply()

        threading.Thread(target=work, name="linktolinux-extend", daemon=True).start()

    def _cross_control_toggled(self, row: Any, _pspec: Any) -> None:
        if self._cross_status is None:
            return
        if not row.get_active():
            if self._cross_control is not None:
                self._cross_control.stop()
                self._cross_control = None
            self._cross_status.set_text("Cross Control is off.")
            return
        from linktolinux.services.cross_control import CrossControlWatcher

        server = self.model.pairing_server
        watcher = CrossControlWatcher(
            send_input=server.send_mirror_input,
            can_send=server.screen_mirror_active,
            on_state=self._on_cross_control_state,
        )
        ok, message = watcher.start()
        self._cross_status.set_text(message)
        if ok:
            self._cross_control = watcher
        else:
            row.set_active(False)

    def _on_cross_control_state(self, _active: bool, message: str) -> None:
        if self._cross_status is not None and GLib is not None:
            GLib.idle_add(lambda: self._cross_status.set_text(message) or False)

    def _request_desktop_on_phone(self) -> None:
        server = self.model.pairing_server
        controller = self.model.link_display
        if not server.session_connected:
            controller.fail("Connect a phone first.")
            self._display_footer("Connect a phone first.")
            return
        prefs = controller.begin("mirror_linux")
        wire = prefs.as_configuration()
        wire["mode"] = "mirror_linux"
        if server.request_desktop_share(wire):
            controller.set_state(
                "connecting",
                "The phone is opening this desktop full screen.",
            )
            self._display_footer("The phone is opening this desktop full screen.")
        else:
            controller.fail("The phone is not connected.")
            self._display_footer("The phone is not connected.")
        self._refresh_display_page()

    def _open_phone_window(self, app_name: str = "") -> None:
        if self._phone_window is None:
            self._phone_window = PhoneWindow(
                self,
                self.model,
                on_stop=self._stop_phone_screen,
            )
            status = self.model.pairing_server.latest_status
            self._phone_window.update_phone_state(status)
        self._phone_window.present(app_name)
        if not self.model.settings.screen_share_enabled:
            self._phone_window.set_status(
                "Screen sharing is turned off on this desktop. Turn on Allow screen sharing in Display or Screen."
            )
        elif not self.model.pairing_server.session_connected:
            self._phone_window.set_status("Connect the phone first.")
        else:
            self._phone_window.set_status(
                "Waiting for the phone screen. On the phone, open More → Display and tap Share screen."
            )

    def _open_phone_and_share(self) -> None:
        self._open_phone_window()
        if self._phone_window is None:
            return
        if not self.model.settings.screen_share_enabled:
            return
        if self.model.pairing_server.latest_status.get("screen_share_active") is True:
            return
        if self.model.pairing_server.request_screen_share():
            self._phone_window.set_status(
                "Asked the phone to share. Open the notification on the phone, accept Android's "
                "capture prompt, and choose Single app on Android 14+ to keep using the phone."
            )

    def _close_phone_window(self) -> None:
        if self._phone_window is not None:
            self._phone_window.window.set_visible(False)
            self._phone_window.stop()

    def _stop_phone_screen(self) -> None:
        self.model.pairing_server.stop_mirror()

    def _toggle_phone_ring(self, _button: Any) -> None:
        server = self.model.pairing_server
        server.set_phone_ringing(not server.phone_ring_requested)
        self._update_home_status()

    def _request_media_control(self, action: str) -> None:
        self.model.pairing_server.request_media_control(action)

    def _feature_summary(self) -> Any:
        group = Adw.PreferencesGroup(title="Features")
        for title, subtitle, target, icon_name in (
            ("Display", "Extend, mirror and control screens", "display", "video-display-symbolic"),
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
        page, _ = self._page("Devices", "Pair over Wi-Fi, Ethernet, or USB tethering with a short-lived code.")
        form, content = self._card(
            "Pair a phone",
            "Connect both devices to the same local link, then start pairing. For a cable, enable USB tethering on the phone.",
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
        address_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        address_box.set_visible(False)
        content.append(address_box)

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
            "address_box": address_box,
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
            address_box.set_visible(False)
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

        def present_addresses(preferred_host: str = "") -> None:
            child = address_box.get_first_child()
            while child is not None:
                address_box.remove(child)
                child = address_box.get_first_child()
            advertisements = self.model.pairing_server.advertisements
            if not advertisements:
                return
            selected = next((item for item in advertisements if item.host == preferred_host), advertisements[0])
            present_advertisement(selected)
            if len(advertisements) > 1:
                for item in advertisements:
                    names = {"usb": "USB / wired", "ethernet": "Ethernet", "wifi": "Wi-Fi"}
                    button = Gtk.Button(label=names.get(item.transport, "Local network"))
                    button.set_tooltip_text(f"{item.interface or 'network'} · {item.host}")
                    if item.host == selected.host:
                        button.add_css_class("suggested-action")
                    button.connect("clicked", lambda _button, advertisement=item: present_addresses(advertisement.host))
                    address_box.append(button)
                address_box.set_visible(True)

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
            present_addresses(advertisement.host)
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
            present_addresses(current.host)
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
            "Choose files here. The phone accepts and saves them. Available storage is the limit.",
        )
        choose_files = Gtk.Button(label="Choose files")
        choose_files.add_css_class("suggested-action")
        choose_files.set_halign(Gtk.Align.START)
        choose_files.set_sensitive(connected)
        queue_status = Gtk.Label(
            label=(
                "Waiting for a phone connection."
                if not connected
                else "Ready · limited only by available storage"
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
                    fresh: list[str] = []
                    repeats: list[tuple[str, str]] = []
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
                        reason = self.model.pairing_server.desktop_file_repeat_reason(path)
                        if reason:
                            repeats.append((path, reason))
                        else:
                            fresh.append(path)
                    self._queue_desktop_paths(fresh, queue_status)
                    if repeats:
                        self._confirm_repeat_desktop_files(repeats, queue_status)
                    elif fresh:
                        self._refresh_page("files")
                native.destroy()

            dialog.connect("response", chosen)
            dialog.show()

        choose_files.connect("clicked", open_file_picker)
        page.append(outgoing)

        phone_files, phone_content = self._card(
            "Phone files",
            "Browse phone photos, music, videos and documents, then save one to this desktop. "
            "Saved files go to the desktop download folder.",
        )
        media_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        for media_label, media_kind in (
            ("Pictures", "image"), ("Music", "audio"), ("Videos", "video"), ("Documents", "documents")
        ):
            media_button = Gtk.Button(label=media_label)
            media_button.set_sensitive(connected)
            media_button.connect(
                "clicked", lambda _button, kind=media_kind: self.model.request_phone_files(kind)
            )
            media_row.append(media_button)
        phone_content.append(media_row)
        phone_status = Gtk.Label(label=self.model.pairing_server.phone_files_message, xalign=0, wrap=True)
        phone_status.add_css_class("dim-label")
        phone_content.append(phone_status)
        for entry in self.model.phone_files[:200]:
            entry_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
            entry_label = Gtk.Label(
                label=(
                    f"{entry.get('folder', '')}{entry.get('name', 'File')} · "
                    f"{_format_file_size(entry.get('size', 0))}"
                ),
                xalign=0,
            )
            entry_label.set_hexpand(True)
            entry_label.set_wrap(True)
            pull = Gtk.Button(label="Send to desktop")
            pull.connect(
                "clicked",
                lambda _button, media_id=str(entry.get("id", "")): self.model.request_phone_file(media_id),
            )
            entry_row.append(entry_label)
            entry_row.append(pull)
            phone_content.append(entry_row)
        page.append(phone_files)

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

    def _queue_desktop_paths(self, paths: list[str], queue_status: Any) -> None:
        for path in paths:
            try:
                self.model.pairing_server.queue_desktop_file(path)
            except (OSError, ValueError) as error:
                queue_status.set_text(str(error))

    def _confirm_repeat_desktop_files(self, repeats: list[tuple[str, str]], queue_status: Any) -> None:
        names = []
        for path, reason in repeats:
            label = path.rsplit("/", 1)[-1]
            names.append(f"{label} ({'already selected' if reason == 'queued' else 'already sent'})")
        dialog = Gtk.AlertDialog()
        dialog.set_message("Send these files again?")
        dialog.set_detail("\n".join(names))
        dialog.set_buttons(["Don't send", "Send again"])
        dialog.set_cancel_button(0)
        dialog.set_default_button(0)

        def decided(source: Any, result: Any) -> None:
            try:
                choice = source.choose_finish(result)
            except Exception:
                choice = 0
            if choice == 1:
                self._queue_desktop_paths([path for path, _reason in repeats], queue_status)
            self._refresh_page("files")

        dialog.choose(self.window, None, decided)

    def _photos_page(self) -> Any:
        page, _ = self._page("Photos", "Find and browse phone photos over the encrypted connection.")

        search_card, search_content = self._card(
            "Find phone photos",
            "Search filenames or jump to a familiar Android folder. Results stay on your local network.",
        )
        search_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        search = Gtk.SearchEntry(placeholder_text="Search photo names")
        search.set_hexpand(True)
        search.set_text(self._photo_query)
        search_button = Gtk.Button(label="Search")
        search_button.add_css_class("suggested-action")
        search_row.append(search)
        search_row.append(search_button)
        search_content.append(search_row)

        collection_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        collection_row.set_halign(Gtk.Align.START)
        for collection, label in (
            ("recent", "Recent"),
            ("camera", "Camera"),
            ("screenshots", "Screenshots"),
            ("downloads", "Downloads"),
        ):
            button = Gtk.Button(label=label)
            if collection == self._photo_collection:
                button.add_css_class("suggested-action")
            button.connect(
                "clicked",
                lambda _button, selected=collection: self._request_photo_search(
                    search.get_text(), selected
                ),
            )
            collection_row.append(button)
        search_content.append(collection_row)
        search.connect(
            "activate",
            lambda entry: self._request_photo_search(entry.get_text(), self._photo_collection),
        )
        search_button.connect(
            "clicked",
            lambda _button: self._request_photo_search(search.get_text(), self._photo_collection),
        )
        page.append(search_card)

        layout = self.model.settings.photo_layout if self.model.settings.photo_layout in {"grid", "list"} else "grid"
        toolbar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        load = Gtk.Button(label="Refresh")
        load.set_icon_name("view-refresh-symbolic")
        load.set_sensitive(self.model.pairing_server.session_connected)

        def request_photos(_button: Any) -> None:
            self._request_photo_search(self._photo_query, self._photo_collection)

        load.connect("clicked", request_photos)
        toolbar.append(load)
        spacer = Gtk.Box()
        spacer.set_hexpand(True)
        toolbar.append(spacer)
        switcher = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        switcher.add_css_class("linked")
        grid_button = Gtk.ToggleButton()
        grid_button.set_icon_name("view-grid-symbolic")
        grid_button.set_tooltip_text("Grid")
        list_button = Gtk.ToggleButton()
        list_button.set_icon_name("view-list-symbolic")
        list_button.set_tooltip_text("List")
        list_button.set_group(grid_button)
        if layout == "grid":
            grid_button.set_active(True)
        else:
            list_button.set_active(True)
        grid_button.connect("toggled", lambda button: self._set_photo_layout("grid") if button.get_active() else None)
        list_button.connect("toggled", lambda button: self._set_photo_layout("list") if button.get_active() else None)
        switcher.append(grid_button)
        switcher.append(list_button)
        toolbar.append(switcher)
        page.append(toolbar)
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
        if self.model.phone_photos:
            page.append(self._phone_photo_collection(self.model.phone_photos, layout))
        photos = [item for item in self.model.received_files if item.get("category") == "photo"]
        if photos:
            section = Gtk.Label(label="Saved on this desktop", xalign=0)
            section.add_css_class("heading")
            page.append(section)
            page.append(self._saved_photo_collection(photos, layout))
        return self._scroll(page, maximum_size=1080)

    def _set_photo_layout(self, layout: str) -> None:
        if layout == self.model.settings.photo_layout:
            return
        self.model.set_photo_layout(layout)
        self._refresh_page("photos")

    def _request_phone_photo(self, mode: str, filename: str, media_id: str) -> None:
        self.model.pairing_server.request_phone_photo(media_id, mode)
        self.model.pairing_server.phone_photos_message = f"Loading {filename}…"
        self._refresh_page("photos")

    def _fit_pixbuf(self, pixbuf: Any, width: int, height: int) -> Any:
        source_width = max(1, pixbuf.get_width())
        source_height = max(1, pixbuf.get_height())
        scale = min(width / source_width, height / source_height, 1.0)
        if scale >= 1:
            return pixbuf
        return pixbuf.scale_simple(
            max(1, int(source_width * scale)),
            max(1, int(source_height * scale)),
            GdkPixbuf.InterpType.BILINEAR,
        )

    def _thumbnail_picture(self, thumbnail: str, width: int, height: int) -> Any:
        try:
            loader = GdkPixbuf.PixbufLoader.new()
            loader.write(base64.b64decode(thumbnail, validate=True))
            loader.close()
            picture = Gtk.Picture.new_for_pixbuf(self._fit_pixbuf(loader.get_pixbuf(), width, height))
        except Exception:
            picture = Gtk.Label(label="Thumbnail unavailable")
            picture.set_size_request(width, height)
            return picture
        picture.set_can_shrink(True)
        picture.set_halign(Gtk.Align.FILL)
        picture.set_size_request(width, height)
        picture.set_content_fit(Gtk.ContentFit.CONTAIN)
        return picture

    def _phone_photo_actions(self, photo: dict) -> Any:
        actions = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        view = Gtk.Button(label="View")
        view.add_css_class("suggested-action")
        save = Gtk.Button(label="Save")
        view.connect(
            "clicked",
            lambda _button, name=photo["name"], media_id=photo["id"]: self._request_phone_photo("view", name, media_id),
        )
        save.connect(
            "clicked",
            lambda _button, name=photo["name"], media_id=photo["id"]: self._request_phone_photo("save", name, media_id),
        )
        actions.append(view)
        actions.append(save)
        return actions

    def _phone_photo_collection(self, photos: list[dict], layout: str) -> Any:
        if layout == "list":
            column = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
            for photo in photos:
                row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
                row.append(self._thumbnail_picture(photo.get("thumbnail", ""), 96, 72))
                name = Gtk.Label(label=photo["name"], xalign=0)
                name.set_hexpand(True)
                name.set_ellipsize(Pango.EllipsizeMode.END)
                row.append(name)
                row.append(self._phone_photo_actions(photo))
                frame = Gtk.Frame()
                frame.add_css_class("card")
                frame.set_child(row)
                row.set_margin_top(8)
                row.set_margin_bottom(8)
                row.set_margin_start(8)
                row.set_margin_end(8)
                column.append(frame)
            return column
        flow = Gtk.FlowBox()
        flow.set_selection_mode(Gtk.SelectionMode.NONE)
        flow.set_max_children_per_line(5)
        flow.set_min_children_per_line(3)
        flow.set_column_spacing(8)
        flow.set_row_spacing(8)
        flow.set_homogeneous(True)
        flow.set_hexpand(True)
        for photo in photos:
            cell = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
            cell.set_margin_top(8)
            cell.set_margin_bottom(8)
            cell.set_margin_start(8)
            cell.set_margin_end(8)
            picture = self._thumbnail_picture(photo.get("thumbnail", ""), 160, 150)
            picture.set_hexpand(True)
            click = Gtk.GestureClick.new()
            click.connect(
                "released",
                lambda *_args, name=photo["name"], media_id=photo["id"]: self._request_phone_photo("view", name, media_id),
            )
            picture.add_controller(click)
            cell.append(picture)
            name = Gtk.Label(label=photo["name"], xalign=0)
            name.set_ellipsize(Pango.EllipsizeMode.END)
            name.set_max_width_chars(18)
            cell.append(name)
            cell.append(self._phone_photo_actions(photo))
            frame = Gtk.Frame()
            frame.add_css_class("card")
            frame.set_child(cell)
            flow.append(frame)
        return flow

    def _saved_photo_collection(self, photos: list[dict], layout: str) -> Any:
        if layout == "list":
            column = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
            for item in photos:
                row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
                try:
                    picture = Gtk.Picture.new_for_filename(item["path"])
                    picture.set_can_shrink(True)
                    picture.set_size_request(96, 72)
                    picture.set_content_fit(Gtk.ContentFit.CONTAIN)
                    row.append(picture)
                except Exception:
                    pass
                text = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
                text.set_hexpand(True)
                name = Gtk.Label(label=item["filename"], xalign=0)
                name.set_ellipsize(Pango.EllipsizeMode.END)
                text.append(name)
                source = Gtk.Label(label=f"From {item.get('device_name', 'Android phone')}", xalign=0)
                source.add_css_class("dim-label")
                text.append(source)
                row.append(text)
                frame = Gtk.Frame()
                frame.add_css_class("card")
                row.set_margin_top(8)
                row.set_margin_bottom(8)
                row.set_margin_start(8)
                row.set_margin_end(8)
                frame.set_child(row)
                column.append(frame)
            return column
        flow = Gtk.FlowBox()
        flow.set_selection_mode(Gtk.SelectionMode.NONE)
        flow.set_max_children_per_line(5)
        flow.set_min_children_per_line(3)
        flow.set_column_spacing(8)
        flow.set_row_spacing(8)
        flow.set_homogeneous(True)
        flow.set_hexpand(True)
        for item in photos:
            cell = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
            cell.set_margin_top(8)
            cell.set_margin_bottom(8)
            cell.set_margin_start(8)
            cell.set_margin_end(8)
            try:
                pixbuf = GdkPixbuf.Pixbuf.new_from_file(item["path"])
                picture = Gtk.Picture.new_for_pixbuf(self._fit_pixbuf(pixbuf, 160, 150))
                picture.set_can_shrink(True)
                picture.set_hexpand(True)
                picture.set_halign(Gtk.Align.FILL)
                picture.set_size_request(160, 150)
                picture.set_content_fit(Gtk.ContentFit.CONTAIN)
                cell.append(picture)
            except Exception:
                cell.append(Gtk.Label(label="Photo unavailable"))
            name = Gtk.Label(label=item["filename"], xalign=0)
            name.set_ellipsize(Pango.EllipsizeMode.END)
            name.set_max_width_chars(18)
            cell.append(name)
            frame = Gtk.Frame()
            frame.add_css_class("card")
            frame.set_child(cell)
            flow.append(frame)
        return flow

    def _request_photo_search(self, query: str, collection: str) -> None:
        if not self.model.pairing_server.session_connected:
            self.model.pairing_server.phone_photos_message = "Connect the phone before searching its photos."
            self._refresh_page("photos")
            return
        try:
            self._photo_query = query.strip()
            self._photo_collection = collection
            self.model.enable_photo_auto_load()
            self.model.pairing_server.request_phone_photos(self._photo_query, self._photo_collection)
        except ValueError as error:
            self.model.pairing_server.phone_photos_message = str(error)
        self._refresh_page("photos")

    def _notifications_page(self) -> Any:
        page = Adw.PreferencesPage(title="Notifications")
        group = Adw.PreferencesGroup(
            title="Notification sync",
            description="Opt-in forwarding of app name, title, and text while this desktop app is open.",
        )
        enabled = make_switch_row(
            "Enable notification synchronization",
            "Also enable sharing and notification access on Android.",
        )
        enabled.set_active(self.model.notification_service.filter.enabled)
        enabled.connect("notify::active", lambda row, _pspec: self.model.set_notifications_enabled(row.get_active()))
        group.add(enabled)
        page.add(group)

        recent = Adw.PreferencesGroup(
            title="Recent notifications",
            description="Reply or dismiss from here. Reply works when the phone app offers a reply action, such as Messages.",
        )
        if not self._recent_notifications:
            recent.add(Adw.ActionRow(
                title="No notifications yet",
                subtitle="Forwarded notifications appear here while the phone is connected.",
            ))
        for item in self._recent_notifications[:8]:
            notification_id = str(item.get("id", ""))
            row = Adw.ActionRow(
                title=f"{item.get('app_name', 'Phone')}: {item.get('title', 'Notification')}",
                subtitle=str(item.get("body", ""))[:240],
            )
            entry = Gtk.Entry(placeholder_text="Reply text")
            entry.set_width_chars(16)
            send = Gtk.Button(label="Reply")
            send.add_css_class("flat")
            send.connect(
                "clicked",
                lambda _button, key=notification_id, field=entry: self._reply_to_notification(key, field),
            )
            dismiss = Gtk.Button(label="Dismiss")
            dismiss.add_css_class("flat")
            dismiss.connect(
                "clicked",
                lambda _button, key=notification_id: self._dismiss_notification(key),
            )
            box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
            box.append(entry)
            box.append(send)
            for action_index, action_title in enumerate(item.get("actions") or []):
                if not isinstance(action_title, str) or not action_title:
                    continue
                action_button = Gtk.Button(label=action_title[:40])
                action_button.add_css_class("flat")
                action_button.connect(
                    "clicked",
                    lambda _button, key=notification_id, index=action_index: (
                        self.model.pairing_server.run_notification_action(key, index)
                    ),
                )
                box.append(action_button)
            box.append(dismiss)
            row.add_suffix(box)
            recent.add(row)
        page.add(recent)

        apps = Adw.PreferencesGroup(
            title="Apps",
            description="Turn off noisy phone apps without disabling all notification forwarding.",
        )
        app_names = list(dict.fromkeys(
            self._recent_notification_apps + sorted(self.model.settings.muted_notification_apps)
        ))
        if not app_names:
            empty = Adw.ActionRow(
                title="No phone apps seen yet",
                subtitle="Apps appear here after their first forwarded notification.",
            )
            empty.add_prefix(Gtk.Image.new_from_icon_name("preferences-system-notifications-symbolic"))
            apps.add(empty)
        for app_name in app_names:
            row = make_switch_row(
                app_name,
                "Notifications shown" if app_name not in self.model.settings.muted_notification_apps else "Muted on this desktop",
            )
            row.set_active(app_name not in self.model.settings.muted_notification_apps)
            row.connect(
                "notify::active",
                lambda app_row, _pspec, name=app_name: self._set_notification_app_enabled(
                    name, app_row.get_active()
                ),
            )
            apps.add(row)
        page.add(apps)
        return page

    def _set_notification_app_enabled(self, app_name: str, enabled: bool) -> None:
        self.model.set_notification_app_muted(app_name, not enabled)

    def _reply_to_notification(self, notification_id: str, entry: Any) -> None:
        text = entry.get_text().strip()
        if not notification_id or not text:
            return
        if self.model.pairing_server.reply_to_notification(notification_id, text):
            entry.set_text("")
        else:
            entry.set_text("Could not send")

    def _dismiss_notification(self, notification_id: str) -> None:
        if not notification_id:
            return
        self.model.pairing_server.dismiss_notification(notification_id)
        self._recent_notifications = [
            item for item in self._recent_notifications if str(item.get("id", "")) != notification_id
        ]
        self._refresh_page("notifications")

    def _clipboard_page(self) -> Any:
        page = Adw.PreferencesPage(title="Clipboard")
        group = Adw.PreferencesGroup(
            title="Text clipboard",
            description="Share plain text only when enabled on both devices. Limit is 64 KB.",
        )
        enabled = make_switch_row(
            "Enable clipboard sharing",
            "Desktop copies sync while the phone is connected.",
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
        page, _heading = self._page(
            "Screen",
            "Show the paired phone in a movable desktop window with audio and optional control.",
        )
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        label = Gtk.Label(label="Allow the paired phone to share its screen", xalign=0)
        label.set_hexpand(True)
        label.set_wrap(True)
        switch = Gtk.Switch()
        switch.set_active(self.model.settings.screen_share_enabled)
        switch.set_valign(Gtk.Align.CENTER)

        def toggled(widget: Any, _pspec: Any) -> None:
            self.model.set_screen_share_enabled(widget.get_active())
            if not widget.get_active():
                self._close_phone_window()
            if self._screen_status is not None:
                self._screen_status.set_text(
                    "Screen sharing is off." if not widget.get_active() else "Screen sharing is allowed. Ask the phone to share."
                )

        switch.connect("notify::active", toggled)
        self._screen_switch = switch
        row.append(label)
        row.append(switch)
        page.append(row)

        open_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        open_label = Gtk.Label(
            label="The phone window is a separate, resizable window. Click or tap it to touch the phone, scroll with the mouse wheel, and type to enter text.",
            xalign=0,
        )
        open_label.set_hexpand(True)
        open_label.set_wrap(True)
        open_button = Gtk.Button(label="Open phone window")
        open_button.connect("clicked", lambda _button: self._open_phone_and_share())
        open_row.append(open_label)
        open_row.append(open_button)
        page.append(open_row)

        status = Gtk.Label(label=self._screen_status_text(), xalign=0)
        status.add_css_class("dim-label")
        status.set_wrap(True)
        self._screen_status = status
        page.append(status)

        request = Gtk.Button(label="Ask the phone to share its screen")
        request.connect("clicked", lambda _button: self._request_phone_screen_share())
        page.append(request)
        return page

    def _screen_status_text(self) -> str:
        if not self.model.settings.screen_share_enabled:
            return "Screen sharing is off. Turn it on, then start sharing from the phone."
        if not self.model.pairing_server.session_connected:
            return "Screen sharing is allowed. Connect the phone, then start sharing from its Screen page."
        if self.model.pairing_server.latest_status.get("screen_share_active"):
            return "The phone is sharing its screen."
        return "Screen sharing is allowed. Start sharing from the phone's Screen page, or use Ask on the Display page."

    def _on_mirror_frame(self, jpeg: bytes) -> None:
        with self._mirror_lock:
            queued = self._mirror_pending is not None
            if queued:
                self.model.link_display.mark_dropped()
            self.model.link_display.mark_frame(len(jpeg))
            self._mirror_pending = jpeg
        if not queued:
            GLib.idle_add(self._show_mirror_frame)

    def _show_mirror_frame(self) -> bool:
        with self._mirror_lock:
            jpeg = self._mirror_pending
            self._mirror_pending = None
        if jpeg is None:
            return False
        if self._phone_window is None or not self._phone_window.window.get_visible():
            # The phone started sharing on its own: surface the window.
            self._open_phone_window()
        self._phone_window.set_frame(jpeg)
        # Do not rewrite the status for every frame: it would immediately erase
        # touch and control messages coming back from the phone.
        if not self._mirror_frames_received:
            self._mirror_frames_received = True
            self._phone_window.set_status("Receiving the phone screen.")
        if self._screen_status is not None:
            self._screen_status.set_text("The phone is sharing its screen.")
        return False

    def _on_mirror_rgb_frame(self, frame: bytes, width: int, height: int) -> None:
        with self._mirror_lock:
            queued = self._mirror_rgb_pending is not None
            if queued:
                self.model.link_display.mark_dropped()
            self.model.link_display.mark_frame(len(frame), width, height)
            self._mirror_rgb_pending = (frame, width, height)
        if not queued:
            GLib.idle_add(self._show_mirror_rgb_frame)

    def _show_mirror_rgb_frame(self) -> bool:
        with self._mirror_lock:
            pending = self._mirror_rgb_pending
            self._mirror_rgb_pending = None
        if pending is None:
            return False
        if self._phone_window is None or not self._phone_window.window.get_visible():
            self._open_phone_window()
        if self._phone_window is not None:
            self._phone_window.set_rgb_frame(*pending)
            if not self._mirror_frames_received:
                self._mirror_frames_received = True
                self._phone_window.set_status("Receiving the phone screen.")
        if self._screen_status is not None:
            self._screen_status.set_text("The phone is sharing its screen.")
        return False

    def _on_mirror_audio(self, payload: bytes) -> None:
        window = self._phone_window
        if window is not None:
            GLib.idle_add(self._feed_audio, window, payload)

    def _feed_audio(self, window: PhoneWindow, payload: bytes) -> bool:
        window.feed_audio(payload)
        return False

    def _on_mirror_event(self, event: dict) -> None:
        self.model.link_display.mark_event(event)
        message = event.get("message")
        if not isinstance(message, str) or not message.strip():
            return
        GLib.idle_add(self._show_mirror_event, message[:240])

    def _show_mirror_event(self, message: str) -> bool:
        if self._phone_window is not None:
            self._phone_window.set_status(message)
        return False

    def _remote_input_page(self) -> Any:
        page = Adw.PreferencesPage(title="Remote input")
        available = self.model.remote_input.available
        group = Adw.PreferencesGroup(
            title="Phone control",
            description=self.model.remote_input.description,
        )
        enabled = make_switch_row(
            "Allow remote input from the paired phone",
            "Starts disabled. Turn on before using Remote on Android.",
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

        sharing = Adw.PreferencesGroup(
            title="Share with the phone",
            description="The phone can browse this folder from its Files page and pull a file it picks over the encrypted connection.",
        )
        shared = Adw.ActionRow(
            title="Shared folder",
            subtitle=self.model.settings.shared_folder or "No folder shared",
        )
        choose_shared = Gtk.Button(label="Choose")
        choose_shared.set_valign(Gtk.Align.CENTER)
        choose_shared.connect("clicked", lambda _button: self._choose_shared_folder(shared))
        shared.add_suffix(choose_shared)
        if self.model.settings.shared_folder:
            clear_shared = Gtk.Button(label="Stop sharing")
            clear_shared.add_css_class("flat")
            clear_shared.set_valign(Gtk.Align.CENTER)
            clear_shared.connect(
                "clicked",
                lambda _button: (
                    self.model.set_shared_folder(""),
                    shared.set_subtitle("No folder shared"),
                ),
            )
            shared.add_suffix(clear_shared)
        sharing.add(shared)
        page.add(sharing)

        privacy = Adw.PreferencesGroup(title="Privacy")
        privacy.add(Adw.ActionRow(title="Trusted devices", subtitle="Explicit local pairing required"))
        privacy.add(Adw.ActionRow(title="Network", subtitle="Sessions stay on the local network"))
        privacy.add(Adw.ActionRow(title="Credentials", subtitle="Platform keyring integration not configured"))
        page.add(privacy)
        return page

    def _choose_shared_folder(self, location_row: Any) -> None:
        dialog = Gtk.FileChooserNative.new(
            "Choose a folder to share with the phone",
            self.window,
            Gtk.FileChooserAction.SELECT_FOLDER,
            "Share",
            "Cancel",
        )

        def on_response(chooser: Any, response: int) -> None:
            if response == Gtk.ResponseType.ACCEPT:
                selected = chooser.get_file()
                if selected is not None and selected.get_path():
                    self.model.set_shared_folder(selected.get_path())
                    location_row.set_subtitle(selected.get_path())
                    self._refresh_page("settings")
            chooser.destroy()

        dialog.connect("response", on_response)
        dialog.show()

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
            "notifications": self._notifications_page,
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
