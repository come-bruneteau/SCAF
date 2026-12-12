"""Opt-in local-only SGC1 intensity sender for a *future* OpenXR overlay.

Run separately from SCAF Core: python -m plugins.vr_hud.gloc.native_stream
No graphics, DLL edits or VR installation is performed by this command.
"""
from __future__ import annotations

import argparse
import asyncio
import logging
import socket
import time

from .engine import GlocEngine
from .live import LiveController, LiveFeed
from .native_wire import encode_intensity
from .profiles import PROFILES

LOG = logging.getLogger("scaf.gloc.native")


def _loop(destination: tuple[str, int], profile: str, tick_hz: int) -> None:
    if destination[0] != "127.0.0.1":
        raise ValueError("Native G-LOC stream must stay on IPv4 loopback")
    engine = GlocEngine(PROFILES[profile])
    feed = LiveFeed()
    controller = LiveController(engine, stale_s=0.5)
    seq = 0
    interval = 1.0 / tick_hz
    feed.start()
    LOG.info("G-LOC profile=%s, destination=%s:%s, opt-in native feed", profile, *destination)
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sender:
            while True:
                before = time.monotonic()
                controller.accept(feed.drain())
                g, intensity, status = controller.view(before, feed.connected.is_set())
                seq = (seq + 1) & 0xFFFFFFFF
                sender.sendto(encode_intensity(seq, intensity, active=(status == "LIVE")), destination)
                elapsed = time.monotonic() - before
                time.sleep(max(0.0, interval - elapsed))
    except KeyboardInterrupt:
        LOG.info("G-LOC native feed stopped")
    finally:
        feed.close()
        # Attempt to clear the overlay on a clean exit (expiry also enforces clear).
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sender:
            for i in range(3):
                sender.sendto(encode_intensity((seq + i + 1) & 0xFFFFFFFF, 0.0, active=False), destination)


def main() -> None:
    p = argparse.ArgumentParser(description="Experimental G-LOC stream to an optional native OpenXR overlay")
    p.add_argument("--profile", choices=sorted(PROFILES), default="cinematic")
    p.add_argument("--port", type=int, default=50504)
    p.add_argument("--hz", type=int, default=30)
    args = p.parse_args()
    if not 1024 <= args.port <= 65535 or not 1 <= args.hz <= 120:
        p.error("Port must be 1024..65535 and --hz must be 1..120")
    logging.basicConfig(level=logging.INFO, format="[%(name)s] %(message)s")
    _loop(("127.0.0.1", args.port), args.profile, args.hz)


if __name__ == "__main__":
    main()
