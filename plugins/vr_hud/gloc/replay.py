"""Analyze an existing SCAF session with the experimental G-LOC visual model.

Usage: python -m plugins.vr_hud.gloc.replay data/sessions/SESSION_ID --csv data/gloc.csv
Does not modify the source session or flight report.
"""
from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path

from .engine import GlocEngine


def evaluate_session(session: Path) -> tuple[list[dict], int]:
    path = Path(session) / "telemetry.jsonl"
    if not path.is_file():
        raise FileNotFoundError(path)
    engine = GlocEngine()
    rows: list[dict] = []
    bad = 0
    with path.open(encoding="utf-8") as source:
        for line in source:
            if not line.strip():
                continue
            try:
                outer = json.loads(line)
                packet = outer.get("packet", outer)
                if not isinstance(packet, dict):
                    raise ValueError("bad packet")
                t = packet["timestamp"]
                accel = packet.get("data", {}).get("acceleration_g")
                g = accel.get("y") if isinstance(accel, dict) else None
                frame = engine.update(t, g)
            except (ValueError, KeyError, TypeError, AttributeError):
                bad += 1
                engine.reset()
                continue
            rows.append({"time_s": frame.time_s, "normal_g": frame.normal_g,
                         "exposure": round(frame.exposure, 6),
                         "intensity": round(frame.intensity, 6),
                         "valid": frame.valid, "reason": frame.reason})
    return rows, bad


def main() -> None:
    parser = argparse.ArgumentParser(description="Offline SCAF G-LOC visual model replay (experimental)")
    parser.add_argument("session", type=Path)
    parser.add_argument("--csv", type=Path)
    args = parser.parse_args()
    try:
        rows, bad = evaluate_session(args.session)
    except OSError as exc:
        parser.error(str(exc))
    if args.csv:
        args.csv.parent.mkdir(parents=True, exist_ok=True)
        with args.csv.open("w", encoding="utf-8", newline="") as out:
            writer = csv.DictWriter(out, fieldnames=("time_s", "normal_g", "exposure", "intensity", "valid", "reason"))
            writer.writeheader()
            writer.writerows(rows)
    peak = max((x["intensity"] for x in rows), default=0)
    print(f"SCAF G-LOC experimental model: samples={len(rows)}, invalid={bad}, peak intensity={peak:.3f}")
    print("This is not a physiological or aviation safety assessment.")


if __name__ == "__main__":
    main()
