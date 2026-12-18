"""A desktop window that shows one streamed Android app.

The phone streams the app over the paired screen connection. This window shows
the frames and, when the phone allows desktop control, sends taps, scrolls and
keys back through the same connection.
"""

from __future__ import annotations

import time
from typing import Any, Callable

try:
    import gi

    gi.require_version("Gtk", "4.0")
    gi.require_version("Adw", "1")
    from gi.repository import Gdk, GdkPixbuf, GLib, Gtk
except (ImportError, ValueError):  # pragma: no cover - depends on system GTK packages
    Gdk = None
    GdkPixbuf = None
    GLib = None
    Gtk = None


class AppStreamWindow:
    """One movable window per streamed phone app."""

    def __init__(
        self,
        parent: Any,
        model: Any,
        package: str,
        label: str,
        on_stop: Callable[[], None] | None = None,
    ) -> None:
        if Gtk is None or Gdk is None:
            raise RuntimeError("GTK4 is required for app windows.")
        self.model = model
        self.package = package
        self.label = label or "Android app"
        self.on_stop = on_stop
        self._frame_width = 0
        self._frame_height = 0
        self._pointer = (0.0, 0.0)
        self._press_at = 0.0
        self._press_point = (0.0, 0.0)
        self._control_enabled = True

        self.window = Gtk.Window()
        self.window.set_title(f"{self.label} · phone app")
        self.window.set_default_size(560, 920)
        self.window.set_size_request(320, 460)
        self.window.set_transient_for(parent.window if parent is not None else None)

        header = Gtk.HeaderBar()
        self.window.set_titlebar(header)
        title = Gtk.Label(label=self.label)
        title.add_css_class("title")
        header.set_title_widget(title)

        back = Gtk.Button.new_from_icon_name("go-previous-symbolic")
        back.set_tooltip_text("Back")
        back.connect("clicked", lambda _button: self._send({"kind": "input.key", "key": "back"}))
        home = Gtk.Button.new_from_icon_name("go-home-symbolic")
        home.set_tooltip_text("Home")
        home.connect("clicked", lambda _button: self._send({"kind": "input.key", "key": "home"}))
        header.pack_start(back)
        header.pack_start(home)

        stop = Gtk.Button.new_from_icon_name("media-playback-stop-symbolic")
        stop.set_tooltip_text("Stop streaming this app")
        stop.connect("clicked", lambda _button: self._stop_clicked())
        header.pack_end(stop)

        self.picture = Gtk.Picture()
        self.picture.set_can_shrink(True)
        self.picture.set_content_fit(Gtk.ContentFit.CONTAIN)
        self.picture.set_hexpand(True)
        self.picture.set_vexpand(True)
        self.picture.set_focusable(True)

        self.empty_label = Gtk.Label(
            label=(
                f"Waiting for {self.label}.\n"
                "On the phone, accept Android's capture prompt and pick this app."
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

        self.status = Gtk.Label(label="Waiting for the phone…", xalign=0, wrap=True)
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

        scroll = Gtk.EventControllerScroll.new(Gtk.EventControllerScrollFlags.BOTH_AXES)
        scroll.connect("scroll", self._on_scroll)
        self.picture.add_controller(scroll)

        motion = Gtk.EventControllerMotion()
        motion.connect("motion", self._on_motion)
        self.picture.add_controller(motion)

        key = Gtk.EventControllerKey()
        key.connect("key-pressed", self._on_key_pressed)
        self.window.add_controller(key)

    def present(self) -> None:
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
            self.set_status("The latest app frame could not be shown.")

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
            self.set_status("The latest app frame could not be shown.")
            return
        self._frame_width = width
        self._frame_height = height
        self.picture.set_paintable(texture)
        self.empty_label.set_visible(False)

    def set_status(self, message: str) -> None:
        self.status.set_text(message)

    def close(self) -> None:
        self.window.set_visible(False)

    def _stop_clicked(self) -> None:
        if self.on_stop is not None:
            self.on_stop()
        self.set_status("Stopped streaming this app.")

    def _on_motion(self, _controller: Any, x: float, y: float) -> None:
        self._pointer = (x, y)

    def _on_pressed(self, _gesture: Any, _n_press: int, x: float, y: float) -> None:
        self._press_at = time.monotonic()
        self._press_point = (x, y)
        self._pointer = (x, y)

    def _on_released(self, _gesture: Any, _n_press: int, x: float, y: float) -> None:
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
        self._send({
            "kind": "input.swipe",
            "x1": origin[0],
            "y1": origin[1],
            "x2": point[0],
            "y2": point[1],
            "duration": int(max(120, min(900, elapsed * 1000))),
        })

    def _on_scroll(self, _controller: Any, dx: float, dy: float) -> bool:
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
        if Gdk is None:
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
        nx = (x - offset_x) / max(1.0, draw_width)
        ny = (y - offset_y) / max(1.0, draw_height)
        if not (0.0 <= nx <= 1.0 and 0.0 <= ny <= 1.0):
            return None
        return (nx, ny)

    def _send(self, event: dict) -> None:
        if not self.model.pairing_server.send_app_mirror_input(self.package, event):
            self.set_status("The phone is not streaming this app. Ask it to share again.")
