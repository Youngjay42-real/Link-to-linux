from __future__ import annotations

import time
from typing import Any, Callable

try:
    import gi

    gi.require_version("Gtk", "4.0")
    gi.require_version("Adw", "1")
    from gi.repository import Adw, Gdk, GdkPixbuf, GLib, Gtk
except (ImportError, ValueError):  # pragma: no cover - depends on system GTK packages
    Adw = None
    Gdk = None
    GdkPixbuf = None
    GLib = None
    Gtk = None

from linktolinux.services.mirror_audio import MirrorAudioPlayer


class PhoneWindow:
    """A movable, resizable phone screen with optional touch and keyboard control."""

    def __init__(
        self,
        parent: Any,
        model: Any,
        on_stop: Callable[[], None] | None = None,
    ) -> None:
        if Gtk is None or Adw is None or Gdk is None:
            raise RuntimeError("GTK4 and libadwaita are required for the phone window.")
        self.parent = parent
        self.model = model
        self.on_stop = on_stop
        self.audio = MirrorAudioPlayer()
        self._frame_width = 0
        self._frame_height = 0
        self._pointer = (0.0, 0.0)
        self._press_at = 0.0
        self._press_point = (0.0, 0.0)
        self._control_enabled = False
        self._control_allowed = False
        self._control_ready = False
        self._app_name = ""

        self.window = Gtk.Window()
        self.window.set_title("Phone screen")
        self.window.set_default_size(620, 980)
        self.window.set_size_request(360, 520)
        self.window.set_transient_for(parent.window if parent is not None else None)
        self.window.set_destroy_with_parent(True)
        self.window.connect("close-request", self._on_close_request)

        header = Gtk.HeaderBar()
        self.window.set_titlebar(header)

        self.control_switch = Gtk.Switch()
        self.control_switch.set_valign(Gtk.Align.CENTER)
        self.control_switch.set_tooltip_text(
            "Control the phone with this window. Enable desktop control in the phone's "
            "Display page and Android accessibility settings first."
        )
        self.control_switch.connect("notify::active", self._on_control_toggled)
        control_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        control_label = Gtk.Label(label="Control")
        control_label.add_css_class("dim-label")
        control_box.append(control_label)
        control_box.append(self.control_switch)
        header.pack_start(control_box)

        self.audio_button = Gtk.ToggleButton()
        self.audio_button.set_icon_name("audio-volume-high-symbolic")
        self.audio_button.set_active(True)
        self.audio_button.set_tooltip_text("Play phone audio on this desktop")
        self.audio_button.connect("toggled", self._on_audio_toggled)
        header.pack_start(self.audio_button)

        back = Gtk.Button.new_from_icon_name("go-previous-symbolic")
        back.set_tooltip_text("Back")
        back.connect("clicked", lambda _button: self._send({"kind": "input.key", "key": "back"}))
        home = Gtk.Button.new_from_icon_name("go-home-symbolic")
        home.set_tooltip_text("Home")
        home.connect("clicked", lambda _button: self._send({"kind": "input.key", "key": "home"}))
        recents = Gtk.Button.new_from_icon_name("view-grid-symbolic")
        recents.set_tooltip_text("Recent apps")
        recents.connect("clicked", lambda _button: self._send({"kind": "input.key", "key": "recents"}))
        header.pack_end(recents)
        header.pack_end(home)
        header.pack_end(back)

        stop = Gtk.Button.new_from_icon_name("media-playback-stop-symbolic")
        stop.set_tooltip_text("Stop screen sharing")
        stop.connect("clicked", self._on_stop_clicked)
        header.pack_end(stop)

        self.picture = Gtk.Picture()
        self.picture.set_can_shrink(True)
        self.picture.set_content_fit(Gtk.ContentFit.CONTAIN)
        self.picture.set_hexpand(True)
        self.picture.set_vexpand(True)
        self.picture.set_focusable(True)

        self.empty_label = Gtk.Label(
            label=(
                "Waiting for the phone screen.\n"
                "On the phone, open More → Screen and tap Share screen."
            ),
            justify=Gtk.Justification.CENTER,
            wrap=True,
        )
        self.empty_label.add_css_class("dim-label")
        self.empty_label.set_halign(Gtk.Align.CENTER)
        self.empty_label.set_valign(Gtk.Align.CENTER)
        overlay = Gtk.Overlay()
        overlay.set_child(self.picture)
        overlay.add_overlay(self.empty_label)

        self.status = Gtk.Label(label="No screen frames yet.", xalign=0, wrap=True)
        self.status.add_css_class("dim-label")
        self.status.set_margin_top(6)
        self.status.set_margin_bottom(8)
        self.status.set_margin_start(10)
        self.status.set_margin_end(10)

        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        root.append(overlay)
        root.append(self.status)
        self.window.set_child(root)

        click = Gtk.GestureClick()
        click.set_button(1)
        click.connect("pressed", self._on_pressed)
        click.connect("released", self._on_released)
        self.picture.add_controller(click)

        right = Gtk.GestureClick()
        right.set_button(3)
        right.connect("released", self._on_right_click)
        self.picture.add_controller(right)

        motion = Gtk.EventControllerMotion()
        motion.connect("motion", self._on_motion)
        self.picture.add_controller(motion)

        scroll = Gtk.EventControllerScroll.new(Gtk.EventControllerScrollFlags.BOTH_AXES)
        scroll.connect("scroll", self._on_scroll)
        self.picture.add_controller(scroll)

        key = Gtk.EventControllerKey()
        key.connect("key-pressed", self._on_key_pressed)
        self.window.add_controller(key)

    def present(self, app_name: str = "") -> None:
        if app_name:
            self._app_name = app_name
        title = "Phone screen"
        if self._app_name:
            title = f"{self._app_name} · Phone screen"
        self.window.set_title(title)
        self.window.present()
        self.picture.grab_focus()

    def set_frame(self, jpeg: bytes) -> None:
        if GdkPixbuf is None or Gdk is None:
            return
        try:
            loader = GdkPixbuf.PixbufLoader.new_with_type("jpeg")
            loader.write(jpeg)
            loader.close()
            pixbuf = loader.get_pixbuf()
            if pixbuf is None:
                return
            self._frame_width = pixbuf.get_width()
            self._frame_height = pixbuf.get_height()
            self.picture.set_paintable(Gdk.Texture.new_for_pixbuf(pixbuf))
            self.empty_label.set_visible(False)
        except Exception:
            self.set_status("The latest screen frame could not be shown.")

    def set_rgb_frame(self, data: bytes, width: int, height: int) -> None:
        """Show one decoded video frame as a texture."""
        if Gdk is None or GLib is None or width <= 0 or height <= 0:
            return
        expected = width * height * 3
        if len(data) < expected:
            return
        try:
            texture = Gdk.MemoryTexture.new(
                width,
                height,
                Gdk.MemoryFormat.R8G8B8,
                GLib.Bytes.new(data[:expected]),
                width * 3,
            )
        except Exception:
            self.set_status("The latest screen frame could not be shown.")
            return
        self._frame_width = width
        self._frame_height = height
        self.picture.set_paintable(texture)
        self.empty_label.set_visible(False)

    def feed_audio(self, payload: bytes) -> None:
        self.audio.feed(payload)

    def set_status(self, message: str) -> None:
        self.status.set_text(message)

    def update_phone_state(self, status: dict) -> None:
        self._control_ready = status.get("control_ready") is True
        self._control_allowed = status.get("control_allowed") is True
        available = self._control_ready and self._control_allowed
        if available:
            self.control_switch.set_tooltip_text(
                "Tap, swipe, scroll, and type on the phone from this window."
            )
            if self.control_switch.get_active():
                self._control_enabled = True
        else:
            self._control_enabled = False
            if not self._control_allowed:
                self.control_switch.set_tooltip_text(
                    "Turn on Allow desktop control on the phone's Display page, or use Ask phone "
                    "on this desktop's Display page."
                )
            else:
                self.control_switch.set_tooltip_text(
                    "Enable the Link to Linux accessibility service in Android settings, "
                    "then return to the phone's Display page."
                )

    def stop(self) -> None:
        self.audio.stop()

    def _on_close_request(self, _window: Any) -> bool:
        self.audio.set_muted(True)
        self.audio_button.set_active(False)
        self.window.set_visible(False)
        return True

    def _on_stop_clicked(self, _button: Any) -> None:
        if self.on_stop is not None:
            self.on_stop()
        self.set_status("Stopped screen sharing.")
        self.audio.stop()

    def _on_audio_toggled(self, button: Any) -> None:
        self.audio.set_muted(not button.get_active())
        button.set_icon_name(
            "audio-volume-high-symbolic" if button.get_active() else "audio-volume-muted-symbolic"
        )

    def _on_control_toggled(self, switch: Any, _pspec: Any) -> None:
        if not switch.get_active():
            self._control_enabled = False
            self.set_status("Control is off. The phone screen is view-only.")
            return
        if self._control_allowed and self._control_ready:
            self._control_enabled = True
            self.set_status(
                "Control is on. Click or tap the phone screen, scroll with the mouse wheel, "
                "right-click for Back, and type to enter text."
            )
            return
        self._control_enabled = False
        if not self._control_allowed:
            if self.model.pairing_server.request_desktop_control():
                self.set_status(
                    "Asked the phone to allow desktop control. Open the notification on the phone, "
                    "turn on Allow desktop control, and enable the Link to Linux accessibility service."
                )
            else:
                self.set_status("Connect the phone before turning on Control.")
        else:
            self.set_status(
                "Enable the Link to Linux accessibility service in Android settings, then return "
                "to the phone's Display page. Control turns on automatically once it is ready."
            )

    def _on_motion(self, _controller: Any, x: float, y: float) -> None:
        self._pointer = (x, y)

    def _on_pressed(self, _gesture: Any, _n_press: int, x: float, y: float) -> None:
        self._press_at = time.monotonic()
        self._press_point = (x, y)
        self._pointer = (x, y)

    def _on_released(self, _gesture: Any, _n_press: int, x: float, y: float) -> None:
        if not self._control_enabled:
            return
        start = self._press_point
        elapsed = time.monotonic() - self._press_at
        distance = ((x - start[0]) ** 2 + (y - start[1]) ** 2) ** 0.5
        point = self._normalized(x, y)
        if point is None:
            return
        if distance < 14:
            duration = int(max(1, min(900, elapsed * 1000)))
            self._send({"kind": "input.tap", "x": point[0], "y": point[1], "duration": duration})
            return
        origin = self._normalized(*start)
        if origin is None:
            return
        duration = int(max(120, min(900, elapsed * 1000)))
        self._send({
            "kind": "input.swipe",
            "x1": origin[0],
            "y1": origin[1],
            "x2": point[0],
            "y2": point[1],
            "duration": duration,
        })

    def _on_right_click(self, _gesture: Any, _n_press: int, _x: float, _y: float) -> None:
        self._send({"kind": "input.key", "key": "back"})

    def _on_scroll(self, _controller: Any, dx: float, dy: float) -> bool:
        if not self._control_enabled:
            return False
        point = self._normalized(*self._pointer)
        if point is None:
            return False
        self._send({
            "kind": "input.scroll",
            "x": point[0],
            "y": point[1],
            "dx": max(-20.0, min(20.0, float(dx))),
            "dy": max(-20.0, min(20.0, float(dy))),
        })
        return True

    def _on_key_pressed(self, _controller: Any, keyval: int, _keycode: int, state: Any) -> bool:
        if not self._control_enabled:
            return False
        if keyval == Gdk.KEY_BackSpace:
            self._send({"kind": "input.backspace"})
            return True
        if keyval in (Gdk.KEY_Return, Gdk.KEY_KP_Enter):
            self._send({"kind": "input.key", "key": "enter"})
            return True
        if keyval == Gdk.KEY_Escape:
            self._send({"kind": "input.key", "key": "back"})
            return True
        if state & (Gdk.ModifierType.CONTROL_MASK | Gdk.ModifierType.ALT_MASK | Gdk.ModifierType.SUPER_MASK):
            return False
        codepoint = Gdk.keyval_to_unicode(keyval)
        if not codepoint:
            return False
        text = chr(codepoint)
        if text.isprintable():
            self._send({"kind": "input.text", "text": text})
            return True
        return False

    def _normalized(self, x: float, y: float) -> tuple[float, float] | None:
        if self._frame_width <= 0 or self._frame_height <= 0:
            return None
        width = max(1, self.picture.get_width())
        height = max(1, self.picture.get_height())
        scale = min(width / self._frame_width, height / self._frame_height)
        draw_width = self._frame_width * scale
        draw_height = self._frame_height * scale
        offset_x = (width - draw_width) / 2
        offset_y = (height - draw_height) / 2
        nx = (x - offset_x) / draw_width
        ny = (y - offset_y) / draw_height
        if not (0.0 <= nx <= 1.0 and 0.0 <= ny <= 1.0):
            return None
        return (nx, ny)

    def _send(self, event: dict) -> None:
        if not self._control_enabled:
            self.set_status("Turn on Control to interact with the phone.")
            return
        if not self.model.pairing_server.send_mirror_input(event):
            self.set_status("The phone is not sharing an active screen connection.")
