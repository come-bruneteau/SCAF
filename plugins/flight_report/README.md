# Flight Report

Flight Report analyzes SCAF recorded telemetry and produces a **single canonical, French-language PDF** per session. It also provides JSON/CSV data and figures. It can run offline, without DCS or VR.

## Status

Implemented and exercised in real DCS on December 12, 2026 for both a successful route and a missed-waypoint route. The companion Mission Validator adds navigation diagnostics to the **same PDF**, not a second PDF.

## Setup and usage

From the repository root:

~~~powershell
python -m pip install -r plugins/flight_report/requirements.txt
python -m plugins.flight_report.python.src.generate_report "data/sessions/SESSION_ID"
~~~

The receiver can generate the initial report automatically when a session closes; the Mission Validator watcher refreshes it when plan validation becomes available.

Optional output directory:

~~~powershell
python -m plugins.flight_report.python.src.generate_report "data/sessions/SESSION_ID" --output-dir "data/reports/demo"
~~~

## Inputs and outputs

Required: telemetry.jsonl with recorded scaf.telemetry v1 aircraft.state packets. Optional: metadata.json (including completed), mission_binding.json, mission_plan.json and navigation_validation.json.

Default output under SESSION_ID/report/:

- flight_report.pdf — flight statistics, quality checks, optional navigation results, graphs.
- summary.json — machine-readable statistics and diagnostics.
- telemetry.csv — flattened telemetry samples.
- speed.png, altitude.png, fuel.png, g_force.png, track.png — when the corresponding measurements exist.

## Interpretation

- DCS airspeed is **indicated airspeed**; values are converted from m/s to km/h for the PDF.
- Normal G is taken from acceleration_g.y, subject to in-cockpit verification.
- Distance traveled is a sampled geographic approximation. The track is a geographic plot, not a basemap or 3D trajectory.
- Navigation comparisons report minimum horizontal distance, allowed radius, altitude delta, and IAS versus route speed. A route-speed target is **not automatically an IAS limit**; altitude/G limits require an explicit configured rule.
- The flight-plan verdict is only relevant for a matched, evaluable mission. A closed session is not evidence that the route was completed.
- Bad/missing packets are reported, not silently invented; incomplete sessions are clearly marked.

## Tests and privacy

~~~powershell
python -m unittest discover -s tests -v
~~~

Keep data/sessions/, flight reports, and any private DCS mission paths out of source control. The tool is for simulated research and experimentation, not operational flight safety judgments.
