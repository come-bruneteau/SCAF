"""SCAF UDP receiver: record flight sessions, publish Live telemetry, auto-generate reports."""

import argparse
import json
from pathlib import Path
import socket

from core.models.aircraft_state import AircraftState, TelemetryValidationError
from core.networking.dispatcher import Dispatcher
from core.networking.live_server import LiveTelemetryServer
from core.networking.session_manager import SessionManager, parse_session_event

HOST = "127.0.0.1"
PORT = 50500


def format_value(value: float | None, digits: int = 2) -> str:
    return "N/A" if value is None else f"{value:.{digits}f}"


def log_state(state: AircraftState) -> None:
    print(
        f"#{state.sequence} {state.aircraft_type} | "
        f"IAS: {format_value(state.indicated_airspeed_kmh)} km/h | "
        f"Altitude: {format_value(state.altitude_asl_m)} m | "
        f"Fuel: {format_value(state.fuel_internal_kg)} kg | "
        f"Normal G (Y): {format_value(state.normal_g)}"
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="SCAF DCS UDP receiver and automatic PDF reports")
    parser.add_argument("--sessions-dir", type=Path, default=Path("data/sessions"))
    parser.add_argument("--host", default=HOST)
    parser.add_argument("--port", type=int, default=PORT)
    parser.add_argument("--live-port", type=int, default=50501)
    parser.add_argument("--no-live", action="store_true", help="Disable WebSocket streaming")
    parser.add_argument("--no-auto-report", action="store_true", help="Disable automatic report generation")
    parser.add_argument("--idle-timeout", type=float, default=180.0,
                        help="Auto-close after N seconds without telemetry (0 disables; default 180)")
    args = parser.parse_args()
    if args.idle_timeout < 0:
        parser.error("--idle-timeout must be >= 0")

    dispatcher = Dispatcher()
    dispatcher.subscribe("aircraft.state", log_state)
    sessions = SessionManager(args.sessions_dir, auto_report=not args.no_auto_report,
                              idle_timeout_s=args.idle_timeout)
    live = None if args.no_live else LiveTelemetryServer(port=args.live_port)
    try:
        if live:
            live.start()
            print(f"[SCAF] Live WebSocket: ws://127.0.0.1:{args.live_port}")
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as server:
            server.bind((args.host, args.port))
            server.settimeout(0.5)
            print(f"[SCAF] Listening on {args.host}:{args.port}")
            print(f"[SCAF] Automatic reports: {'ON' if not args.no_auto_report else 'OFF'}")
            try:
                while True:
                    try:
                        raw, _source = server.recvfrom(65535)
                    except socket.timeout:
                        sessions.idle_check()
                        continue
                    try:
                        packet = json.loads(raw.decode("utf-8"), parse_constant=lambda c: (_ for _ in ()).throw(ValueError(c)))
                    except (UnicodeDecodeError, ValueError) as exc:
                        print(f"[SCAF] Discarded invalid packet: {exc}")
                        continue
                    event = parse_session_event(packet)
                    if event:
                        sessions.event(event)
                        continue
                    try:
                        state = AircraftState.from_packet(packet)
                    except (ValueError, TypeError, TelemetryValidationError) as exc:
                        print(f"[SCAF] Discarded invalid packet: {exc}")
                        continue
                    if not sessions.telemetry(packet, state):
                        continue
                    dispatcher.publish("aircraft.state", state)
                    if live:
                        live.publish(packet)
            except KeyboardInterrupt:
                print("\n[SCAF] Receiver stopping, waiting for pending PDFs...")
    finally:
        sessions.close()
        if live:
            live.stop()


if __name__ == "__main__":
    main()
