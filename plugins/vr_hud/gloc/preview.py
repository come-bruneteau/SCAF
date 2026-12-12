"""Optional Tkinter preview; no external dependencies, DCS or headset.

Usage: python -m plugins.vr_hud.gloc.preview
Close the window to stop. Press Space to pause/resume; R to reset.
"""
from __future__ import annotations

import argparse
import math
import time
import tkinter as tk

from .engine import GlocEngine
from .profiles import PROFILES, preview_geometry
from .live import LiveController, LiveFeed

W, H = 960, 540


class Preview:
    def __init__(self, live: bool = False, profile: str = "cinematic") -> None:
        self.root = tk.Tk()
        self.root.title("SCAF • G-load Visual Effect — experimental desktop preview")
        self.root.geometry(f"{W}x{H}")
        self.root.minsize(720, 440)
        self.canvas = tk.Canvas(self.root, highlightthickness=0, bg="#0b1720")
        self.canvas.pack(fill="both", expand=True)
        self.profile = profile
        self.engine = GlocEngine(PROFILES[profile])
        self.feed = LiveFeed() if live else None
        self.controller = LiveController(self.engine) if live else None
        self.status = "DEMO"
        if self.feed is not None:
            self.feed.start()
        self.root.protocol("WM_DELETE_WINDOW", self.close)
        self.sim_t = 0.0
        self.paused = False
        self.last = time.monotonic()
        self.root.bind("<space>", lambda _e: self.toggle())
        for key, name in (("1", "standard"), ("2", "enhanced"), ("3", "cinematic")):
            self.root.bind(key, lambda _e, selected=name: self.set_profile(selected))
        self.root.bind("r", lambda _e: self.reset())
        self.root.bind("R", lambda _e: self.reset())
        self.root.after(16, self.tick)

    def toggle(self):
        self.paused = not self.paused

    def reset(self):
        self.engine.reset()
        self.sim_t = 0.0
        if self.controller is not None:
            self.controller.last = None
            self.controller.last_frame = None
            self.controller.last_sequence = None

    def set_profile(self, name: str):
        """Change display preset while preserving the incoming live connection."""
        self.profile = name
        self.engine = GlocEngine(PROFILES[name])
        if self.controller is not None:
            self.controller.engine = self.engine
            self.controller.last = None
            self.controller.last_frame = None
            self.controller.last_sequence = None

    def signal(self, t: float) -> float:
        phase = t % 24.0
        if phase < 4: return 1.0
        if phase < 10: return 5.5
        if phase < 15: return 7.5
        return 1.0

    def draw(self, g: float | None, intensity: float):
        c = self.canvas
        c.delete("all")
        w, h = max(1, c.winfo_width()), max(1, c.winfo_height())
        cx, cy = w / 2, h / 2
        scale = min(w / W, h / H)
        # Static stylized horizon / cockpit geometry (does not pretend to be DCS footage).
        c.create_rectangle(0, 0, w, cy, fill="#17374b", outline="")
        c.create_rectangle(0, cy, w, h, fill="#263a32", outline="")
        c.create_line(0, cy, w, cy, fill="#6b948e", width=2)
        c.create_polygon(0, h, 0, h*.81, w*.16, h*.7, w*.3, h*.88, w*.7, h*.88,
                         w*.84, h*.7, w, h*.81, w, h, fill="#101922", outline="")
        c.create_arc(cx-260*scale, cy-155*scale, cx+260*scale, cy+290*scale,
                     start=0, extent=180, style=tk.ARC, outline="#5c8887", width=3)
        c.create_line(cx-60*scale, cy, cx-14*scale, cy, fill="#30d9aa", width=2)
        c.create_line(cx+14*scale, cy, cx+60*scale, cy, fill="#30d9aa", width=2)
        c.create_line(cx, cy-12*scale, cx, cy+12*scale, fill="#30d9aa", width=2)
        # Tk Canvas polygons approximate translucent black peripheral shading.
        # Black is stippled (not opaque), preserving the static cockpit view.
        # The vignette remains a *desktop visualization*, not the VR renderer.
        if intensity > .005:
            opening_x, opening_y = preview_geometry(intensity, w, h)
            outer = 1.65
            rings = 15
            sectors = 36
            for ring in range(rings):
                inner_f = 1.0 + ring * (outer - 1.0) / rings
                outer_f = 1.0 + (ring + 1) * (outer - 1.0) / rings
                weight = intensity * ((ring + 1) / rings) ** 0.8
                stipple = "gray25" if weight < .3 else ("gray50" if weight < .65 else "gray75")
                for sector in range(sectors):
                    a = 2 * math.pi * sector / sectors
                    b = 2 * math.pi * (sector + 1) / sectors
                    polygon = [
                        cx + opening_x * inner_f * math.cos(a), cy + opening_y * inner_f * math.sin(a),
                        cx + opening_x * outer_f * math.cos(a), cy + opening_y * outer_f * math.sin(a),
                        cx + opening_x * outer_f * math.cos(b), cy + opening_y * outer_f * math.sin(b),
                        cx + opening_x * inner_f * math.cos(b), cy + opening_y * inner_f * math.sin(b),
                    ]
                    c.create_polygon(*polygon, fill="#000000", stipple=stipple, outline="")
        # Text remains unobscured as a clear demo diagnostic layer.
        c.create_rectangle(12, 12, 405, 115, fill="#071218", outline="#497a78")
        c.create_text(24, 26, anchor="nw", fill="#6de0c2", font=("Consolas", 13, "bold"),
                      text="SCAF | G-LOAD VISUAL DEMO")
        c.create_text(24, 57, anchor="nw", fill="#ffffff", font=("Consolas", 11),
                      text=f"Mode {self.status} | Sim time {self.sim_t:5.1f}s | Normal G {g:.1f}" if g is not None else f"Mode {self.status} | Normal G --")
        c.create_text(24, 84, anchor="nw", fill="#ffffff", font=("Consolas", 11),
                      text=f"Effect intensity {intensity*100:5.1f}% | Profile {self.profile.upper()}")
        c.create_text(w-12, h-13, anchor="se", fill="#d3d9d4", font=("Consolas", 10),
                      text="ARTISTIC ONLY | 1 standard  2 enhanced  3 cinematic | SPACE pause | R reset")

    def tick(self):
        now = time.monotonic()
        elapsed = max(0.0, min(0.15, now - self.last))
        self.last = now
        if self.feed is None:
            self.status = "DEMO"
            if not self.paused:
                self.sim_t += elapsed
            g = self.signal(self.sim_t)
            frame = self.engine.update(self.sim_t, g)
            intensity = frame.intensity
        else:
            # Poll the live worker without blocking Tkinter's event loop.
            samples = self.feed.drain()
            if not self.paused:
                self.controller.accept(samples)
            g, intensity, self.status = self.controller.view(now, self.feed.connected.is_set())
            if g is not None and self.controller.last is not None:
                self.sim_t = self.controller.last.time_s
        self.draw(g, intensity)
        self.root.after(33, self.tick)

    def close(self):
        if self.feed is not None:
            self.feed.close()
        self.root.destroy()

    def run(self):
        self.root.mainloop()


def main():
    parser = argparse.ArgumentParser(description="SCAF experimental G-LOC visual preview")
    parser.add_argument("--live", action="store_true", help="Use SCAF Core WebSocket instead of the synthetic G-load scenario")
    parser.add_argument("--profile", choices=tuple(PROFILES), default="cinematic",
                        help="Artistic visual intensity: standard (original), enhanced, cinematic (default)")
    args = parser.parse_args()
    Preview(live=args.live, profile=args.profile).run()


if __name__ == "__main__":
    main()
