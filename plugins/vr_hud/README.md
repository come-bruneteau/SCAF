# SCAF VR HUD

SCAF has **two separate HUD implementations**:

1. **Native OpenXR head-locked HUD** — Windows API layer and Python bridge, validated with Meta Quest 3, including deployment at ENSC. This is the native VR direction; it does not rely on OpenKneeboard.
2. **Desktop / OpenKneeboard prototype** — Python desktop UI for recorded replay and live telemetry, useful for desktop inspection and window capture. This does not provide native world-locked symbols.

## Native OpenXR path

~~~text
DCS Export.lua
  UDP 50500 (general telemetry) -> SCAF Core -> WebSocket 50501
  UDP 50503 (fast attitude) --------------------+
                                                 v
                                    Python OpenXR bridge
                                             UDP 50502
                                                 v
                                    Native OpenXR API layer
                                                 v
                                         Head-locked HUD
~~~

Run the Core and bridge in separate shells:

~~~powershell
.\scripts\Start-SCAF.ps1 -Component Core
.\scripts\Start-SCAF.ps1 -Component Bridge
~~~

For a synthetic bridge demonstration (no Core or DCS data):

~~~powershell
python -m plugins.vr_hud.openxr.bridge --demo
~~~

The bridge combines approximately 5 Hz general telemetry and ~60 Hz attitude packets when available; these are transport targets, not guaranteed displayed headset frame rates.

The native layer is a separately built and installed Windows component. Read [OpenXR installation and deployment](openxr/INSTALLATION.md) **before** running the default All launcher or editing registry entries. Shut down DCS before installing/uninstalling the layer. The stable previously qualified VR release/tag is intentionally not changed by documentation updates.

## Desktop / OpenKneeboard prototype

Install its Python requirements:

~~~powershell
python -m pip install -r plugins/vr_hud/requirements.txt
~~~

Check a recorded session:

~~~powershell
python -m plugins.vr_hud.python.src.main "data/sessions/SESSION_ID" --check
~~~

Replay in a desktop window:

~~~powershell
python -m plugins.vr_hud.python.src.main "data/sessions/SESSION_ID"
~~~

Live mode (requires SCAF Core):

~~~powershell
python -m plugins.vr_hud.python.src.main --live
~~~

Desktop options include --speed, --no-loop and --overlay. OpenKneeboard Window Capture is optional for the desktop UI, not a prerequisite for native OpenXR.

## Experimental G-LOC visual effect (desktop prototype)

**Status: independent model and desktop preview implemented; native OpenXR integration and in-headset testing are pending.** The existing OpenXR layer, SHD3 wire protocol and stable VR release are unchanged.

The G-load visual-effects prototype explores a **configurable peripheral-vision vignette** driven by recorded or synthetic normal acceleration. It is an artistic simulation **not a physiological model of G-induced loss of consciousness**, an aircraft safety assessment, or a predictor of pilot impairment. The default illustrative parameters (onset 3 G; full drive 7 G; separate accumulation/recovery time constants) are **not human tolerance thresholds**.

The code lives in [`gloc/`](gloc/):

- `engine.py`: deterministic exposure and recovery model with simulation-time input and normalized intensity in `[0, 1]`.
- `demo.py`: headless 24-second synthetic scenario with optional CSV output.
- `preview.py`: optional Tkinter desktop visualization with no VR runtime, DCS or additional Python packages required (a Python installation with Tkinter is needed).
- `replay.py`: offline evaluation of an existing `telemetry.jsonl`, without modifying the session or flight report.

From the repository root:

~~~powershell
# Headless synthetic simulation
python -m plugins.vr_hud.gloc.demo --csv data/gloc-demo.csv

# Desktop visual preview — Space pauses, R resets
python -m plugins.vr_hud.gloc.preview

# Apply the model to an existing flight session (no DCS required)
python -m plugins.vr_hud.gloc.replay "data/sessions/SESSION_ID" --csv data/gloc-flight.csv

# Dedicated tests
python -m unittest discover -s tests -p "test_gloc.py" -v
~~~

**Model behavior:** sustained positive normal G increases an internal exposure variable; reducing G produces gradual recovery. A missing/nonfinite G sample, a long telemetry gap or a restarted simulation clears the effect rather than retaining stale blackout. Negative G is not represented as a redout effect. An unknown G component does not imply a known pilot state. The model is inactive unless explicitly run in demo/replay/preview.

**Native integration plan:** add an opt-in visual effect interface to the VR renderer; determine how the overlay can be composited without obstructing the existing HUD; test refresh behavior and user comfort on the Quest 3. **Do not insert extra fields into SHD3 or modify the stable DLL without a separately versioned protocol and compatibility tests.**

No clinical realism or headset comfort claims can be drawn from the desktop preview.

## Measurements and limitations

Displayed fields include indicated airspeed, altitude, fuel, normal G and (on native OpenXR path) pitch/bank and Mach where available. Missing or stale measurements should never be fabricated.

A native **head-locked** overlay is implemented and validated in the tested headset environment. World-locked 3D navigation markers remain unimplemented; the G-LOC visual effect currently exists only as a **separate, desktop-testable prototype**, not as a native OpenXR effect. Native layer installation depends on local Windows/OpenXR policies and the correct runtime.

## G-LOC v0.2 — Live desktop preview (experimental)

The optional desktop preview can now consume real-time G-load samples from SCAF Core via the loopback WebSocket endpoint `ws://127.0.0.1:50501`. It does not modify the OpenXR layer or its `SHD3` wire protocol.

```powershell
.\scripts\Start-SCAF.ps1 -Component Core
# In another terminal:
python -m plugins.vr_hud.gloc.preview --live
```

Start a DCS mission to provide real telemetry. The preview shows the incoming G-load and experimental vignette. When no telemetry is available, the preview displays `DISCONNECTED` or `WAITING FOR DATA` and renders no G-load effect. `SPACE` pauses visualization and `R` resets; closing the window stops the background WebSocket listener.

Run `python -m unittest discover -s tests -p "test_gloc*.py" -v` to test the v0.1 and v0.2 G-LOC modules without DCS or a headset. No VR display/comfort qualification is claimed for this feature.

## Tests

~~~powershell
python -m unittest discover -s tests -p "test_gloc.py" -v
python -m unittest discover -s plugins/vr_hud/openxr/tests -v
python -m unittest discover -s tests -v
~~~

This software is experimental and for simulation only.
