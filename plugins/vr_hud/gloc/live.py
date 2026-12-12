"""Optional live Core WebSocket consumer for the experimental desktop G-load preview.

This module has no effect on the existing OpenXR HUD. It never writes to DCS.
Messages are normalized using SCAF's existing validated AircraftState parser.
"""
from __future__ import annotations

import asyncio
import json
import math
from dataclasses import dataclass
from queue import Empty, Full, Queue
import threading
import time

from core.models.aircraft_state import AircraftState, TelemetryValidationError


@dataclass(frozen=True)
class LiveSample:
    time_s: float
    normal_g: float | None
    sequence: int
    aircraft_type: str
    received_monotonic: float


def parse_live_packet(raw: str | bytes, *, received_monotonic: float | None = None) -> LiveSample:
    """Reject malformed messages rather than inventing G-load readings."""
    packet = json.loads(raw, parse_constant=lambda value: (_ for _ in ()).throw(ValueError(value)))
    if not isinstance(packet, dict):
        raise ValueError("Expected a telemetry packet")
    state = AircraftState.from_packet(packet)
    t = time.monotonic() if received_monotonic is None else float(received_monotonic)
    if not math.isfinite(t):
        raise ValueError("Invalid receive time")
    return LiveSample(state.model_time_s, state.normal_g, state.sequence, state.aircraft_type, t)


class LiveFeed:
    """Background listener; Tkinter/main thread polls a bounded, latest-sample queue.

    No UI calls are performed by the worker thread. Connection loss and stale
    data are surfaced explicitly; effects should clear while disconnected.
    """
    def __init__(self, uri: str = "ws://127.0.0.1:50501", retry_s: float = 1.0):
        if not (uri.startswith("ws://127.0.0.1:") or uri.startswith("ws://localhost:")):
            raise ValueError("Live preview supports local SCAF Core only")
        if not 0.1 <= retry_s <= 30:
            raise ValueError("retry_s must be within 0.1..30")
        self.uri = uri
        self.retry_s = retry_s
        self.queue: Queue[LiveSample] = Queue(maxsize=256)
        self.connected = threading.Event()
        self.stop_event = threading.Event()
        self.thread: threading.Thread | None = None
        self.invalid_packets = 0
        self.error = ""

    def enqueue(self, sample: LiveSample) -> None:
        try:
            self.queue.put_nowait(sample)
        except Full:
            try:
                self.queue.get_nowait()
            except Empty:
                pass
            self.queue.put_nowait(sample)

    def drain(self) -> list[LiveSample]:
        samples = []
        while True:
            try:
                samples.append(self.queue.get_nowait())
            except Empty:
                break
        return samples

    def start(self) -> None:
        if self.thread is not None:
            raise RuntimeError("Already started")
        self.thread = threading.Thread(target=self._run, name="scaf-gloc-live", daemon=True)
        self.thread.start()

    def close(self) -> None:
        self.stop_event.set()
        if self.thread is not None:
            self.thread.join(timeout=2.0)

    def _run(self) -> None:
        asyncio.run(self._listen())

    async def _listen(self) -> None:
        try:
            try:
                from websockets.asyncio.client import connect
            except ImportError:
                from websockets.client import connect
        except ImportError as exc:
            self.error = "websockets package not installed"
            return
        while not self.stop_event.is_set():
            try:
                async with connect(self.uri, open_timeout=2, max_size=65536) as websocket:
                    self.connected.set()
                    self.error = ""
                    while not self.stop_event.is_set():
                        try:
                            raw = await asyncio.wait_for(websocket.recv(), timeout=0.25)
                        except asyncio.TimeoutError:
                            continue
                        try:
                            sample = parse_live_packet(raw)
                        except (ValueError, TypeError, TelemetryValidationError, UnicodeError):
                            self.invalid_packets += 1
                            continue
                        self.enqueue(sample)
            except Exception as exc:
                self.error = type(exc).__name__
            finally:
                self.connected.clear()
            if not self.stop_event.is_set():
                await asyncio.sleep(self.retry_s)


class LiveController:
    """Main-thread telemetry state; handles interruptions and session restarts."""
    def __init__(self, engine, stale_s: float = 1.5):
        if not 0.1 <= stale_s <= 30:
            raise ValueError("Invalid stale timeout")
        self.engine = engine
        self.stale_s = stale_s
        self.last: LiveSample | None = None
        self.last_frame = None
        self.last_identity: str | None = None
        self.last_sequence: int | None = None

    def accept(self, samples: list[LiveSample]):
        for sample in samples:
            if self.last_identity != sample.aircraft_type or (self.last_sequence is not None and sample.sequence <= self.last_sequence):
                self.engine.reset()
            self.last_identity = sample.aircraft_type
            self.last_sequence = sample.sequence
            self.last = sample
            self.last_frame = self.engine.update(sample.time_s, sample.normal_g)
        return self.last_frame

    def view(self, now: float, connected: bool):
        """Return (g, intensity, status). No stale G value remains rendered."""
        if not connected or self.last is None or now - self.last.received_monotonic > self.stale_s or now < self.last.received_monotonic:
            self.engine.reset()
            self.last_frame = None
            self.last = None
            self.last_sequence = None
            return None, 0.0, "DISCONNECTED" if not connected else "WAITING FOR DATA"
        return self.last.normal_g, self.last_frame.intensity, "LIVE" if self.last_frame.valid else "MISSING G"
