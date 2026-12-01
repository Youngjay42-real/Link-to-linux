"""Reads phone screen frames from the paired TLS port.

The phone opens a second connection to TCP 44888, the same port as the
control session, so no extra firewall port is required. The first line is
`mirror.hello`. The rest of the connection is length-prefixed JPEG frames.
"""

from __future__ import annotations

import hmac
import threading
from typing import Callable

from linktolinux.core.mirror_protocol import feed_frames


class MirrorVideoSession:
    def __init__(self, token: str, on_frame: Callable[[bytes], None]) -> None:
        self.token = token
        self.attached = False
        self._on_frame = on_frame
        self._stop = threading.Event()
        self._connection = None

    def matches(self, token: object) -> bool:
        return isinstance(token, str) and hmac.compare_digest(token, self.token)

    def read_until_stopped(self, stream, connection) -> None:
        self._connection = connection
        pending = b""
        while not self._stop.is_set():
            try:
                chunk = stream.read(65536)
            except (OSError, ValueError):
                break
            if not chunk:
                break
            frames, pending = feed_frames(pending, chunk)
            for frame in frames:
                if self._stop.is_set():
                    break
                self._on_frame(frame)

    def stop(self) -> None:
        self._stop.set()
        connection = self._connection
        if connection is not None:
            try:
                connection.close()
            except OSError:
                pass
