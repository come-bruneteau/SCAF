"""SCAF session lifecycle. Keeps PDF generation off the real-time UDP receive loop.

Compatible with legacy telemetry-only Export.lua, and the optional
scaf.session / session.start + session.end events emitted by CORE-004.
"""
from __future__ import annotations

from concurrent.futures import Future, ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
import logging
import time
from typing import Callable

from core.models.aircraft_state import AircraftState
from core.models.session import FlightSession

LOG = logging.getLogger("scaf.session")


def generate_flight_report(session_dir: Path) -> Path:
    """Use the existing plugin; only import plotting/PDF dependencies in the worker."""
    from plugins.flight_report.python.src.generate_report import generate
    pdf, _summary = generate(session_dir)
    return pdf


def parse_session_event(packet: object) -> str | None:
    """Validate the tiny control protocol; return 'start'/'end' or None.

    Never accept arbitrary objects as control messages. Only localhost traffic
    should be used by the receiver, as with the existing telemetry protocol.
    """
    if not isinstance(packet, dict) or packet.get("protocol") != "scaf.session":
        return None
    if type(packet.get("version")) is not int or packet["version"] != 1:
        return None
    if set(packet) != {"protocol", "version", "type"}:
        return None
    kind = packet.get("type")
    return kind.split(".", 1)[1] if kind in ("session.start", "session.end") else None


class SessionManager:
    def __init__(self, base_dir: Path, *, auto_report: bool = True,
                 idle_timeout_s: float = 180.0,
                 reporter: Callable[[Path], Path] = generate_flight_report,
                 clock: Callable[[], float] = time.monotonic):
        self.base_dir = Path(base_dir)
        self.current: FlightSession | None = None
        self.auto_report = auto_report
        self.idle_timeout_s = idle_timeout_s
        self.reporter = reporter
        self.clock = clock
        self.last_packet_at: float | None = None
        self._pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="scaf-report") if auto_report else None
        self._pending: list[Future] = []
        self._shutting_down = False

    def _finished_report(self, future: Future) -> None:
        try:
            path = future.result()
            LOG.info("[SCAF] PDF generated: %s", path)
            print(f"[SCAF] PDF generated: {path}", flush=True)
        except Exception:
            LOG.exception("[SCAF] Automatic PDF generation failed")
            print("[SCAF] Report failed; generate manually from the session folder.", flush=True)

    def _close(self, reason: str) -> Path | None:
        session = self.current
        self.current = None
        self.last_packet_at = None
        if session is None:
            return None
        session.close()  # close/flush JSONL and finalize metadata BEFORE report starts
        print(f"[SCAF] Session closed ({reason}): {session.directory}", flush=True)
        if self._pool is not None:
            future = self._pool.submit(self.reporter, session.directory)
            future.add_done_callback(self._finished_report)
            self._pending.append(future)
        return session.directory

    def event(self, kind: str) -> None:
        if kind == "start":
            # A new mission may start with the same aircraft and simulation time.
            self._close("new mission")
        elif kind == "end":
            self._close("DCS LuaExportStop")

    def telemetry(self, packet: dict, state: AircraftState,
                  received_at_utc: str | None = None) -> bool:
        old = self.current
        if old is not None and (
            state.aircraft_type != old.aircraft_type
            or (old.last_model_time_s is not None and state.model_time_s < old.last_model_time_s)
            or (old.last_sequence is not None and state.sequence < old.last_sequence)
        ):
            self._close("aircraft/time/sequence reset")
        if self.current is None:
            self.current = FlightSession.start(self.base_dir, state.aircraft_type)
            print(f"[SCAF] Session started: {self.current.session_id}", flush=True)
        stamp = received_at_utc or datetime.now(timezone.utc).isoformat()
        accepted = self.current.append(packet, state, stamp)
        if accepted:
            self.last_packet_at = self.clock()
        return accepted

    def idle_check(self) -> None:
        # Fail-safe for DCS crash or missing LuaExportStop. A paused mission can
        # trigger this; set --idle-timeout 0 to disable the idle fallback.
        if (self.current is not None and self.idle_timeout_s > 0
                and self.last_packet_at is not None
                and self.clock() - self.last_packet_at >= self.idle_timeout_s):
            self._close("telemetry timeout")

    def close(self) -> None:
        if self._shutting_down:
            return
        self._shutting_down = True
        self._close("receiver stopped")
        if self._pool is not None:
            self._pool.shutdown(wait=True)
