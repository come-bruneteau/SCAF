# SCAF — DCS World Telemetry and Plugins

**Open-source academic project | ENSC, Bordeaux INP | 2026–2027**

SCAF extends Digital Combat Simulator (DCS World) with recorded and live flight telemetry, an explainable mission-route validator, PDF flight reports, and an experimental VR HUD. This repository is experimental software, **not an aviation safety or flight certification tool**.

## Current status (December 2026)

| Component | State | Evidence / boundary |
| --- | --- | --- |
| Lua telemetry exporter and Python Core | Implemented | UDP receiver, WebSocket streaming, session recording |
| Flight Report | Implemented | Automatic French-language PDF and offline analysis |
| Mission Validator | **Real-DCS positive and negative E2E tests passed** | Mission association, waypoint/order/radius verdicts, integrated PDF; no-plan behavior not yet fully qualified |
| Native OpenXR VR HUD | Experimental Windows build | Native head-locked HUD tested with Quest 3; release/build details in OpenXR installation guide |
| Desktop HUD / OpenKneeboard | Alternative prototype | Not required for the native OpenXR implementation |
| **G-LOC visual-effect prototype** | **Experimental — desktop only** | Independent simulation-time engine, synthetic demo, offline 
| Mission Automation | Planned | No functional implementation in this repository |
| Reinforcement learning / multi-agent AI | Exploratory | Directory scaffolding only |

The mission-validator E2E runs on December 12, 2026, covered a conforming Su-25T flight (PASS) and a flight that missed a waypoint (FAIL), both with automatically matched mission files and generated PDF reports. **The separate Lua guidance trigger in the demonstration .miz produced a script error; it is not a validated plugin feature.**

## System overview

~~~text
DCS World
  | Lua Export.lua (Saved Games/DCS/Scripts/)
  | UDP 127.0.0.1:50500 — telemetry/session events (~5 Hz)
  + UDP 127.0.0.1:50503 — high-rate attitude (~60 Hz) for native VR bridge
  v
SCAF Core — core/networking/receiver.py
  | session metadata + telemetry.jsonl -> data/sessions/<SESSION_ID>/
  | WebSocket ws://127.0.0.1:50501 -> native OpenXR bridge -> UDP 50502 -> OpenXR HUD
  + automatic Flight Report -> report/flight_report.pdf

DCS mission hook (Saved Games/DCS/Scripts/Hooks/)
  -> Scripts/SCAF_mission_events.tsv
  -> Mission Validator watcher
  -> mission_binding.json + mission_plan.json + navigation_validation.json
  -> refreshes the same report/flight_report.pdf
~~~

Mission Validator and Flight Report are separate Python components; **they produce one canonical PDF per flight session**, rather than competing reports. A completed session does not itself mean a flight plan passed.

## Repository layout

- core/ — DCS Lua exporter/hook, networking, data models, protocol schemas, aircraft profiles.
- plugins/flight_report/ — statistics, graphs, CSV/JSON outputs, integrated PDF.
- plugins/mission_validator/ — mission import, rules, route validation, automatic association.
- plugins/vr_hud/ — desktop HUD and native OpenXR bridge, layer sources and build tools.
- plugins/mission_automation/ — planned work.
- ai/ — exploratory reinforcement learning and multi-agent placeholders.
- scripts/ — Windows installation and launcher.
- tests/ and .github/workflows/ — automated testing and CI.
- data/sessions/ — locally generated flight data (do not commit).

## Quick start: Windows, without VR

Requirements: Windows, Python 3 (Python 3.13.1 used for the December 2026 real-DCS test), DCS World, and the dependencies declared in the component requirements files. A headset is **not** required for telemetry, validation, or reports.

From a PowerShell terminal in the repository root:

~~~powershell
git clone https://github.com/come-bruneteau/SCAF.git
cd SCAF
.\scripts\Install-SCAF.ps1
~~~

If PowerShell blocks unsigned scripts, review the script and, if permitted by your local policy, authorize it **only in the current terminal**:

~~~powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.\scripts\Install-SCAF.ps1
~~~

The installer creates .venv, installs dependencies and copies Export.lua and the mission hook to the **DCS Saved Games profile**. It does not silently overwrite a different existing Export.lua. Compare or merge existing DCS customizations first; use -ReplaceExport only after reviewing a backup. A DCS installation in a nonstandard folder (for example Steam on drive E:) may not be auto-detected. Supply -DcsExe and -DcsProfile when needed; neither is necessary when starting DCS separately in 2D.

**For a 2D test**, open two PowerShell windows:

~~~powershell
# Window 1
.\scripts\Start-SCAF.ps1 -Component Core
~~~

~~~powershell
# Window 2
.\scripts\Start-SCAF.ps1 -Component MissionValidator
~~~

Then launch DCS normally and fly a mission in an aircraft you own or one included free with DCS (for example Su-25T). The mission hook records launches; after the session closes, the watcher attempts to bind it to its .miz and assess the route.

The default launcher without -Component starts **All**, which requires a separately installed and enabled native OpenXR layer and launches DCS in VR. Do not use it for the 2D-only workflow.

### Python-only commands

~~~powershell
python -m core.networking.receiver
python -m plugins.mission_validator.mission_binding watch --events "$env:USERPROFILE\Saved Games\DCS\Scripts\SCAF_mission_events.tsv" --sessions-dir data/sessions --interval 1
python -m unittest discover -s tests -v
~~~

## Session output and reports

~~~text
data/sessions/<SESSION_ID>/
  metadata.json
  telemetry.jsonl
  mission_binding.json         # only when association is recorded
  mission_plan.json            # when a mission can be read/matched
  navigation_validation.json  # when navigation can be evaluated
  report/
    flight_report.pdf          # canonical report
    summary.json
    telemetry.csv
    ... PNG figures
~~~

The report is in French. It distinguishes waypoint arrival order and distance from **informational** differences in planned route speed versus indicated airspeed (IAS) and altitude. No pass/fail limit is inferred from a target speed, altitude, or G value unless a limit was explicitly configured. If no flight plan is evaluable, no flight-plan success verdict should be shown; this edge case remains in the qualification backlog.

Manual regeneration:

~~~powershell
python -m plugins.flight_report.python.src.generate_report "data/sessions/SESSION_ID"
~~~

See [Flight Report](plugins/flight_report/README.md) and [Mission Validator](plugins/mission_validator/README.md).

## Native VR HUD

The Windows OpenXR layer provides a transparent head-locked in-headset HUD. The Python bridge reads general telemetry over WebSocket 50501 and high-rate attitude over UDP 50503, sending the HUD protocol over UDP 50502. It is separate from the desktop/OpenKneeboard prototype.

~~~powershell
.\scripts\Start-SCAF.ps1 -Component Bridge
# Optional synthetic bridge demo:
python -m plugins.vr_hud.openxr.bridge --demo
~~~

**Do not install or activate an OpenXR API layer casually:** it can affect other OpenXR applications for the current Windows user. Consult [VR HUD](plugins/vr_hud/README.md) and [native OpenXR installation](plugins/vr_hud/openxr/INSTALLATION.md), and close DCS before installing or uninstalling it.

## Experimental G-LOC visual-effect model

An **independent, opt-in and desktop-testable** G-LOC-inspired visual model is available at [plugins/vr_hud/gloc/](plugins/vr_hud/gloc/). It maps sustained positive normal G to a normalized visual intensity with gradual accumulation and recovery. The onset/full-drive values are **illustrative**, not physiological or operational safety thresholds. The engine is **not yet connected to SHD3 or the native OpenXR renderer**; the previously validated VR HUD remains unchanged.

~~~powershell
# Run a synthetic G scenario (no VR or DCS)
python -m plugins.vr_hud.gloc.demo --csv data/gloc-demo.csv

# Optional desktop preview (requires Tkinter)
python -m plugins.vr_hud.gloc.preview

# Evaluate an existing SCAF flight recording
python -m plugins.vr_hud.gloc.replay "data/sessions/SESSION_ID" --csv data/gloc-flight.csv

# Dedicated tests
python -m unittest discover -s tests -p "test_gloc.py" -v
~~~

See the [VR HUD README](plugins/vr_hud/README.md#experimental-g-loc-visual-effect-desktop-prototype) for model assumptions, reset behavior and explicit limitations. Future native rendering will be opt-in and require a separately qualified OpenXR integration and headset test.

### Experimental live G-LOC preview (desktop-only)

An optional G-load vignette model can now run with synthetic input or live local SCAF Core telemetry. It is not integrated into the stable OpenXR HUD and is not a physiological prediction.

```powershell
python -m plugins.vr_hud.gloc.preview
python -m plugins.vr_hud.gloc.preview --live
```

In `--live` mode, start the SCAF Core and a DCS mission first. The effect disappears when telemetry becomes stale or unavailable. See [VR HUD documentation](plugins/vr_hud/README.md).

## Development

~~~powershell
python -m unittest discover -s tests -v
python -m unittest discover -s plugins/vr_hud/openxr/tests -v
~~~

Run tests and inspect changes before committing. Keep local telemetry, .miz files, DCS launch journals, generated PDFs, credentials and build artifacts out of Git. The stable VR release/tag must not be retroactively rewritten by documentation work.

## Project and license

SCAF is a first-year ENSC engineering project at Bordeaux INP, France. Contributions should preserve modularity, support reproducible tests, and document validated versus experimental behavior. See the [MIT License](LICENSE).

This independent project is not affiliated with or endorsed by Eagle Dynamics, Meta, or other third parties. DCS and third-party trademarks belong to their owners. Simulation and research use only.
