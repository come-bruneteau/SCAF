"""Headless G-LOC scenario runner; no DCS, VR or GUI required.

Usage: python -m plugins.vr_hud.gloc.demo --csv gloc_demo.csv
"""
from __future__ import annotations

import argparse
import csv
from pathlib import Path

from .engine import GlocEngine


def scenario():
    """(duration_s, simulated normal_g) pairs, purely illustrative."""
    return ((3.0, 1.0), (6.0, 5.5), (7.0, 7.5), (8.0, 1.0))


def run(step_s: float = 0.1):
    if not 0 < step_s <= 1:
        raise ValueError("step_s must be in (0, 1]")
    engine = GlocEngine()
    t = 0.0
    rows = []
    engine.update(t, 1.0)
    for seconds, g in scenario():
        n = round(seconds / step_s)
        for _ in range(n):
            t = round(t + step_s, 9)
            frame = engine.update(t, g)
            rows.append((round(frame.time_s, 3), round(g, 3), round(frame.exposure, 6), round(frame.intensity, 6)))
    return rows


def main():
    parser = argparse.ArgumentParser(description="SCAF experimental G-LOC model: headless synthetic scenario")
    parser.add_argument("--csv", type=Path, help="Optional output CSV path")
    parser.add_argument("--step", type=float, default=0.1, help="Simulation step in seconds (0, 1]")
    args = parser.parse_args()
    rows = run(args.step)
    if args.csv:
        args.csv.parent.mkdir(parents=True, exist_ok=True)
        with args.csv.open("w", newline="", encoding="utf-8") as stream:
            writer = csv.writer(stream)
            writer.writerow(("time_s", "normal_g", "exposure", "intensity"))
            writer.writerows(rows)
        print(f"CSV written: {args.csv}")
    print("Experimental artistic values — not a physiological prediction.")
    print("Phase endpoint samples:")
    for idx in (29, 89, 159, len(rows) - 1):
        if idx < len(rows):
            t, g, exposure, intensity = rows[idx]
            print(f"  t={t:5.1f}s  G={g:4.1f}  exposure={exposure:.3f}  intensity={intensity:.3f}")


if __name__ == "__main__":
    main()
