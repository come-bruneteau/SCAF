"""SCAF VR-006 bridge: 5 Hz validated Core stream + high-rate DCS attitude UDP.

Input: Core WebSocket 127.0.0.1:50501; DCS Lua SA2 at UDP 50503.
Output: SHD3 36-byte datagrams to OpenXR DLL UDP 50502.
No network operations are performed on the DCS OpenXR render thread.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import logging
import math
import socket
import struct
import time
from dataclasses import dataclass

from core.models.aircraft_state import AircraftState, TelemetryValidationError

LOG = logging.getLogger("scaf.vr_hud.openxr")
MISSING = -(2**31)
MAGIC = b"SHD1"
MAGIC_V2 = b"SHD2"
MAGIC_V3 = b"SHD3"
FORMAT = "<4sIiiii"  # legacy: sequence, speed km/h, altitude m, fuel kg, G*100
FORMAT_V2 = "<4sIiiiiii"  # legacy: + pitch/bank centidegrees
FORMAT_V3 = "<4sIiiiiiii"  # sequence, IAS kt, alt m, fuel kg, G*100, pitch/bank centideg, Mach*1000
SIZE = struct.calcsize(FORMAT)
SIZE_V2 = struct.calcsize(FORMAT_V2)
SIZE_V3 = struct.calcsize(FORMAT_V3)
KNOTS_PER_MPS = 1.9438444924406


def as_int(value: float | None, scale: float = 1.0) -> int:
    if value is None or isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        return MISSING
    rounded = round(value * scale)
    return max(MISSING + 1, min(2**31 - 1, rounded))


def fuel_mass(state: AircraftState) -> float | None:
    fuel = state.fuel_internal_kg
    if fuel is not None and state.fuel_external_kg is not None:
        fuel += state.fuel_external_kg
    return fuel


def encode_state(state: AircraftState, packet: dict | None = None) -> bytes:
    """Legacy encoding preserved for existing SHD1/SHD2 tests/tools."""
    fields = (state.sequence & 0xFFFFFFFF, as_int(state.indicated_airspeed_kmh),
              as_int(state.altitude_asl_m), as_int(fuel_mass(state)), as_int(state.normal_g, 100))
    attitude = (packet or {}).get("data", {}).get("attitude")
    if isinstance(attitude, dict):
        return struct.pack(FORMAT_V2, MAGIC_V2, *fields,
                           as_int(attitude.get("pitch_rad"), 18000 / math.pi),
                           as_int(attitude.get("bank_rad"), 18000 / math.pi))
    return struct.pack(FORMAT, MAGIC, *fields)


@dataclass(frozen=True)
class Attitude:
    pitch_rad: float
    bank_rad: float
    mach: float | None
    sim_time: float


def parse_attitude(message: bytes) -> Attitude | None:
    """SA2,<simulation seconds>,<pitch rad>,<bank rad>,<Mach or null>. Strict, bounded UDP."""
    if len(message) > 160:
        return None
    try:
        parts = message.decode("ascii").strip().split(",")
        if len(parts) != 5 or parts[0] != "SA2":
            return None
        t, pitch, bank = (float(x) for x in parts[1:4])
        mach = None if parts[4] == "null" else float(parts[4])
        if not (math.isfinite(t) and t >= 0 and math.isfinite(pitch) and math.isfinite(bank)):
            return None
        if abs(pitch) > math.pi + 0.05 or abs(bank) > 2 * math.pi + 0.05:
            return None
        if mach is not None and (not math.isfinite(mach) or not 0 <= mach <= 5):
            return None
        return Attitude(pitch, bank, mach, t)
    except (UnicodeDecodeError, ValueError, OverflowError):
        return None


def encode_v3(state: AircraftState | None, attitude: Attitude | None, sequence: int) -> bytes:
    speed = as_int(state.indicated_airspeed_mps, KNOTS_PER_MPS) if state else MISSING
    alt = as_int(state.altitude_asl_m) if state else MISSING
    fuel = as_int(fuel_mass(state)) if state else MISSING
    g = as_int(state.normal_g, 100) if state else MISSING
    pitch = as_int(attitude.pitch_rad, 18000 / math.pi) if attitude else MISSING
    bank = as_int(attitude.bank_rad, 18000 / math.pi) if attitude else MISSING
    mach = as_int(attitude.mach, 1000) if attitude else MISSING
    return struct.pack(FORMAT_V3, MAGIC_V3, sequence & 0xFFFFFFFF,
                       speed, alt, fuel, g, pitch, bank, mach)


class Bridge:
    def __init__(self, destination: tuple[str, int]):
        self.destination = destination
        self.sender = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.state: AircraftState | None = None
        self.state_at = 0.0
        self.attitude: Attitude | None = None
        self.attitude_at = 0.0
        self.sequence = 0
        self.attitude_count = 0
        self.last_log = time.monotonic()
        self.last_sim_time: float | None = None

    def close(self) -> None:
        self.sender.close()

    def emit(self) -> None:
        now = time.monotonic()
        current_state = self.state if now - self.state_at < 2.0 else None
        current_attitude = self.attitude if now - self.attitude_at < 0.35 else None
        # When high-rate export is not installed yet, use 5 Hz attitude if available.
        if current_attitude is None and current_state is not None:
            pass  # WS callback sends its own 5 Hz fallback; do not extend stale high-rate data.
        self.sequence += 1
        self.sender.sendto(encode_v3(current_state, current_attitude, self.sequence), self.destination)

    def accept_attitude(self, datagram: bytes) -> None:
        value = parse_attitude(datagram)
        if value is None:
            return
        if self.last_sim_time is not None and value.sim_time + 0.001 < self.last_sim_time:
            # Mission restart: reject old cached general telemetry.
            self.state = None
            self.state_at = 0.0
        self.last_sim_time = value.sim_time
        self.attitude = value
        self.attitude_at = time.monotonic()
        self.attitude_count += 1
        self.emit()
        if self.attitude_at - self.last_log >= 5.0:
            LOG.info("Flux d'assiette reçu : %.1f Hz (sur 5 secondes)", self.attitude_count / (self.attitude_at - self.last_log))
            self.attitude_count = 0
            self.last_log = self.attitude_at

    def accept_state(self, packet: dict) -> None:
        state = AircraftState.from_packet(packet)
        self.state = state
        self.state_at = time.monotonic()
        data = packet.get("data", {})
        angle = data.get("attitude")
        if isinstance(angle, dict) and (time.monotonic() - self.attitude_at >= 0.35):
            if isinstance(angle.get("pitch_rad"), (int, float)) and isinstance(angle.get("bank_rad"), (int, float)):
                self.attitude = Attitude(angle["pitch_rad"], angle["bank_rad"], None, state.model_time_s)
                self.attitude_at = time.monotonic()
        self.emit()


class AttitudeUDP(asyncio.DatagramProtocol):
    def __init__(self, bridge: Bridge):
        self.bridge = bridge

    def datagram_received(self, data: bytes, addr) -> None:
        # Only trust the local exporter; no remotely supplied attitudes.
        if addr[0] == "127.0.0.1":
            self.bridge.accept_attitude(data)


async def forward_live(uri: str, destination: tuple[str, int], retry_seconds: float, attitude_port: int = 50503) -> None:
    try:
        from websockets.asyncio.client import connect
    except ImportError:
        from websockets.client import connect

    loop = asyncio.get_running_loop()
    bridge = Bridge(destination)
    transport, _ = await loop.create_datagram_endpoint(lambda: AttitudeUDP(bridge), local_addr=("127.0.0.1", attitude_port))
    LOG.info("Assiette haute fréquence : UDP 127.0.0.1:%s -> DLL UDP %s", attitude_port, destination[1])
    try:
        while True:
            try:
                LOG.info("Connexion au noyau SCAF : %s", uri)
                async with connect(uri, open_timeout=3, max_size=65536) as websocket:
                    LOG.info("Connecté : données générales 5 Hz")
                    async for raw in websocket:
                        try:
                            packet = json.loads(raw)
                            bridge.accept_state(packet)
                        except (ValueError, TypeError, TelemetryValidationError) as exc:
                            LOG.warning("Paquet ignoré : %s", exc)
            except Exception as exc:
                LOG.warning("WebSocket indisponible (%s). Nouvelle tentative dans %.1f s", exc, retry_seconds)
            await asyncio.sleep(retry_seconds)
    finally:
        transport.close()
        bridge.close()


async def demo(destination: tuple[str, int]) -> None:
    """Synthetic 60 Hz HUD demo without DCS; does not claim measured headset FPS."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sender:
        sequence = 0
        started = time.monotonic()
        while True:
            elapsed = time.monotonic() - started
            sequence += 1
            raw = struct.pack(FORMAT_V3, MAGIC_V3, sequence, round(260 + 25 * math.sin(elapsed / 3)),
                              round(2400 + 80 * math.sin(elapsed / 7)), round(3750 - elapsed * .1),
                              round(100 + 50 * math.sin(elapsed / 2)),
                              round(1000 * math.sin(elapsed / 5)), round(2800 * math.sin(elapsed / 4)),
                              round(790 + 60 * math.sin(elapsed / 5)))
            sender.sendto(raw, destination)
            await asyncio.sleep(1 / 60)


def main() -> None:
    parser = argparse.ArgumentParser(description="SCAF OpenXR VR-006 bridge (5 Hz + attitude 60 Hz)")
    parser.add_argument("--ws", default="ws://127.0.0.1:50501")
    parser.add_argument("--port", type=int, default=50502)
    parser.add_argument("--attitude-port", type=int, default=50503)
    parser.add_argument("--retry", type=float, default=1.0)
    parser.add_argument("--demo", action="store_true")
    args = parser.parse_args()
    if not (1 <= args.port <= 65535 and 1 <= args.attitude_port <= 65535) or args.retry <= 0:
        parser.error("Ports et délai de reconnexion invalides")
    logging.basicConfig(level=logging.INFO, format="[SCAF VR-006] %(message)s")
    try:
        asyncio.run(demo(("127.0.0.1", args.port)) if args.demo else
                    forward_live(args.ws, ("127.0.0.1", args.port), args.retry, args.attitude_port))
    except KeyboardInterrupt:
        print("\n[SCAF] Bridge arrêté")


if __name__ == "__main__":
    main()
