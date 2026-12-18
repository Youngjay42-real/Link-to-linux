"""Cross Control: drives the phone when the desktop pointer reaches a screen edge.

Smart Connect lets the mouse cross the edge of a monitor into the phone. Link
to Linux does the same with tools it already needs:

* `xdotool` reads and holds the X11 pointer.
* `xinput` reports the mouse buttons, because X11 has no other simple way to
  read them from a background app.
* The phone side reuses the desktop-control input channel (`input.swipe`,
  `input.tap`, `input.scroll`), so the phone must allow desktop control and run
  the Link to Linux accessibility service.

Android does not let an ordinary app draw a mouse pointer or inject hover
events. Cross Control therefore moves the phone like a finger: a pointer move
becomes a short drag, a left click taps, and the wheel scrolls. The pointer is
held at the edge while control is grabbed, and a right click gives it back.
"""

from __future__ import annotations

import re
import shutil
import subprocess
import threading
import time
from typing import Callable

EDGE_MARGIN = 3
POLL_SECONDS = 0.08
MOVE_EVENT_MS = 120
SENSITIVITY = 1.15
POINTER_NAME = "Virtual core pointer"


def edge_at(x: int, y: int, width: int, height: int, margin: int = EDGE_MARGIN) -> str:
    """Name the screen edge the pointer touches, or "" when it is inside."""
    if width <= 0 or height <= 0:
        return ""
    if x >= width - margin:
        return "right"
    if x <= margin:
        return "left"
    if y >= height - margin:
        return "bottom"
    if y <= margin:
        return "top"
    return ""


def move_point(vx: float, vy: float, dx: float, dy: float) -> tuple[float, float]:
    """New normalized phone point after a desktop delta in pixels."""
    nx = min(1.0, max(0.0, vx + dx / 500.0 * SENSITIVITY))
    ny = min(1.0, max(0.0, vy + dy / 900.0 * SENSITIVITY))
    return nx, ny


def pressed_buttons(text: str) -> set[int]:
    """Pressed button numbers from `xinput --query-state` output."""
    return {int(number) for number in re.findall(r"button\[(\d+)\]\s*=\s*down", text)}


def _run(args: list[str]) -> str | None:
    if shutil.which(args[0]) is None:
        return None
    try:
        done = subprocess.run(args, capture_output=True, text=True, timeout=2, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return None
    if done.returncode != 0:
        return None
    return done.stdout


def pointer_position() -> tuple[int, int] | None:
    """Read the X11 pointer position with xdotool."""
    text = _run(["xdotool", "getmouselocation", "--shell"])
    if text is None:
        return None
    values: dict[str, int] = {}
    for line in text.splitlines():
        key, _, value = line.partition("=")
        if key in {"X", "Y"} and value.strip().isdigit():
            values[key] = int(value.strip())
    if "X" not in values or "Y" not in values:
        return None
    return values["X"], values["Y"]


def screen_size() -> tuple[int, int] | None:
    text = _run(["xdotool", "getdisplaygeometry"])
    if text is None:
        return None
    parts = text.split()
    if len(parts) != 2 or not all(part.isdigit() for part in parts):
        return None
    return int(parts[0]), int(parts[1])


class CrossControlWatcher:
    """Polls the pointer and sends phone input while control is grabbed."""

    def __init__(
        self,
        send_input: Callable[[dict], bool],
        can_send: Callable[[], bool] | None = None,
        on_state: Callable[[bool, str], None] | None = None,
    ) -> None:
        self.send_input = send_input
        self.can_send = can_send
        self.on_state = on_state
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._vx = 0.5
        self._vy = 0.5
        self._grabbed = False

    @property
    def running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    @property
    def grabbed(self) -> bool:
        return self._grabbed

    def start(self) -> tuple[bool, str]:
        if not shutil.which("xdotool"):
            return False, "Cross Control needs xdotool. Install it and try again."
        if pointer_position() is None:
            return False, "Cross Control needs an X11 pointer. This session does not provide one."
        if screen_size() is None:
            return False, "Cross Control could not read the screen size."
        if self.running:
            return True, "Cross Control is already on."
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, name="linktolinux-cross-control", daemon=True)
        self._thread.start()
        return True, "Cross Control is on. Move the pointer to the screen edge."

    def stop(self) -> None:
        self._stop.set()
        self._grabbed = False
        thread = self._thread
        self._thread = None
        if thread is not None and thread.is_alive() and thread is not threading.current_thread():
            thread.join(timeout=1.0)

    def click(self, button: int) -> bool:
        """Forward one mouse button press to the phone."""
        if not self._grabbed:
            return False
        if button == 1:
            return self.send_input({
                "kind": "input.tap",
                "x": round(self._vx, 4),
                "y": round(self._vy, 4),
                "duration": 60,
            })
        if button == 3:
            self._grabbed = False
            self._state(True, "Cross Control released. Move to the edge again to re-enter.")
            return True
        return False

    def scroll(self, dx: float, dy: float) -> bool:
        if not self._grabbed:
            return False
        return self.send_input({
            "kind": "input.scroll",
            "x": round(self._vx, 4),
            "y": round(self._vy, 4),
            "dx": max(-20.0, min(20.0, dx)),
            "dy": max(-20.0, min(20.0, dy)),
        })

    def _loop(self) -> None:
        size = screen_size()
        position = pointer_position()
        if size is None or position is None:
            self._state(False, "Cross Control could not read the pointer.")
            return
        width, height = size
        last_edge = ""
        hold = 0
        buttons: set[int] = set()
        while not self._stop.is_set():
            current = pointer_position()
            if current is None:
                break
            x, y = current
            edge = edge_at(x, y, width, height)
            if not self._grabbed:
                hold = hold + 1 if edge and edge == last_edge else 0
                if hold >= 2 and (self.can_send is None or self.can_send()):
                    self._grabbed = True
                    self._vx, self._vy = (0.02, 0.5) if edge == "left" else (0.98, 0.5)
                    self._state(
                        True,
                        "Cross Control is active. Move to steer, left click to tap, right click to return.",
                    )
                self._park_pointer(width, height, edge)
                position = current
                last_edge = edge
                time.sleep(POLL_SECONDS)
                continue

            dx = x - position[0]
            dy = y - position[1]
            if dx or dy:
                nx, ny = move_point(self._vx, self._vy, dx, dy)
                self.send_input({
                    "kind": "input.swipe",
                    "x1": round(self._vx, 4),
                    "y1": round(self._vy, 4),
                    "x2": round(nx, 4),
                    "y2": round(ny, 4),
                    "duration": MOVE_EVENT_MS,
                })
                self._vx, self._vy = nx, ny
                self._park_pointer(width, height, edge)
            position = pointer_position() or position

            now = self._buttons_now()
            for button in now - buttons:
                self.click(button)
            buttons = now
            time.sleep(POLL_SECONDS)

    @staticmethod
    def _buttons_now() -> set[int]:
        text = _run(["xinput", "--query-state", POINTER_NAME])
        if text is None:
            return set()
        return pressed_buttons(text)

    @staticmethod
    def _park_pointer(width: int, height: int, edge: str) -> None:
        if edge == "right":
            _run(["xdotool", "mousemove", str(max(1, width - 2)), "1"])
        elif edge == "left":
            _run(["xdotool", "mousemove", "1", "1"])

    def _state(self, active: bool, message: str) -> None:
        if self.on_state is not None:
            try:
                self.on_state(active, message)
            except Exception:
                pass
