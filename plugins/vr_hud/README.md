# SCAF VR HUD

SCAF has **two separate HUD implementations**:

1. **Native OpenXR head-locked HUD** — experimental Windows API layer and Python bridge, demonstrated with Meta Quest 3. This is the native VR direction; it does not rely on OpenKneeboard.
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

## Measurements and limitations

Displayed fields include indicated airspeed, altitude, fuel mass, normal G and (on native OpenXR path) pitch/bank and Mach where available. Missing or stale measurements should never be fabricated.

A native **head-locked** overlay is implemented; world-locked 3D navigation markers and the proposed G-LOC visual effect are not implemented or qualified. Native layer installation depends on local Windows/OpenXR policies and the correct runtime.

## Tests

~~~powershell
python -m unittest discover -s plugins/vr_hud/openxr/tests -v
python -m unittest discover -s tests -v
~~~

This software is experimental and for simulation only.
