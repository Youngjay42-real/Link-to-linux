"""Plays PCM audio forwarded from the paired phone.

The phone captures app playback audio through MediaProjection and sends
48 kHz, stereo, signed 16-bit little-endian PCM. The desktop writes it to a
local PulseAudio/PipeWire player. No audio is recorded or stored.
"""

from __future__ import annotations

import queue
import shutil
import subprocess
import threading


class MirrorAudioPlayer:
    """Small bounded queue feeding paplay or aplay without blocking the UI."""

    def __init__(self) -> None:
        self._queue: queue.Queue[bytes] = queue.Queue(maxsize=32)
        self._process: subprocess.Popen[bytes] | None = None
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self._lock = threading.Lock()
        self._muted = False
        self._started = False
        self.error = ""

    @property
    def available(self) -> bool:
        return shutil.which("paplay") is not None or shutil.which("aplay") is not None

    @property
    def muted(self) -> bool:
        return self._muted

    def set_muted(self, muted: bool) -> None:
        self._muted = bool(muted)
        if self._muted:
            self._drain()

    def feed(self, payload: bytes) -> None:
        if self._muted or not payload:
            return
        self._ensure_started()
        if self._process is None:
            return
        try:
            self._queue.put_nowait(payload)
        except queue.Full:
            # Drop the oldest chunk rather than growing latency without bound.
            try:
                self._queue.get_nowait()
            except queue.Empty:
                pass
            try:
                self._queue.put_nowait(payload)
            except queue.Full:
                pass

    def _ensure_started(self) -> None:
        with self._lock:
            if self._started:
                return
            self._started = True
        command = self._command()
        if command is None:
            self.error = "No audio player is available (install PulseAudio's paplay or ALSA's aplay)."
            return
        try:
            self._process = subprocess.Popen(
                command,
                stdin=subprocess.PIPE,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        except OSError as error:
            self.error = f"Could not start the audio player: {error}"
            self._process = None
            return
        self._thread = threading.Thread(target=self._run, name="linktolinux-audio", daemon=True)
        self._thread.start()

    @staticmethod
    def _command() -> list[str] | None:
        if shutil.which("paplay"):
            return [
                "paplay",
                "--raw",
                "--format=s16le",
                "--rate=48000",
                "--channels=2",
                "--latency-msec=80",
            ]
        if shutil.which("aplay"):
            return ["aplay", "-q", "-t", "raw", "-f", "S16_LE", "-r", "48000", "-c", "2"]
        return None

    def _run(self) -> None:
        process = self._process
        if process is None or process.stdin is None:
            return
        try:
            while not self._stop.is_set():
                try:
                    payload = self._queue.get(timeout=0.5)
                except queue.Empty:
                    continue
                if process.poll() is not None:
                    break
                process.stdin.write(payload)
                process.stdin.flush()
        except (BrokenPipeError, OSError, ValueError):
            pass
        finally:
            try:
                process.stdin.close()
            except OSError:
                pass
            try:
                process.terminate()
                process.wait(timeout=1)
            except (OSError, subprocess.TimeoutExpired):
                pass

    def _drain(self) -> None:
        while True:
            try:
                self._queue.get_nowait()
            except queue.Empty:
                return

    def stop(self) -> None:
        self._stop.set()
        self._drain()
        process = self._process
        if process is not None:
            try:
                if process.stdin is not None:
                    process.stdin.close()
            except OSError:
                pass
        thread = self._thread
        if thread is not None and thread is not threading.current_thread():
            thread.join(timeout=1)
        self._process = None
        self._thread = None
        self._started = False
