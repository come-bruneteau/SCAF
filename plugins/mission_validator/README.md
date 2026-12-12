# Mission Validator

Mission Validator links a recorded SCAF flight session to a DCS World .miz mission and evaluates its flight route. It is independent of the VR HUD and keeps deterministic, explainable outputs.

## Status

**Positive and negative end-to-end route tests passed in real DCS on December 12, 2026.**

- Positive test: Su-25T, four route points including departure, ordered and within 1,000 m, PASS.
- Negative test: Su-25T, WP2 missed by ~2.95 km while the final point was visited out of order, FAIL.
- In both cases: mission hook association MATCHED, telemetry recorded without missing packet sequences, one integrated French flight report produced.
- **Not yet qualified exhaustively:** missing or unevaluable mission, multiple identical aircraft/groups, multiplayer path handling and all optional segment limits. This is not a tactical-objective/mission-success validator.

## Files

- mission_reader.py — safely reads .miz mission data; does not execute arbitrary .miz Lua.
- validator.py and cli.py — generic recorded-flight rules and mission inspection.
- navigation.py and navigation_cli.py — ordered waypoints, acceptance radius, optional leg limits.
- mission_binding.py — associates a DCS launch event with a completed session, persists diagnostics and refreshes the common PDF.
- core/dcs/lua/hooks/SCAF_Mission_Hook.lua — DCS user-profile launch journal.
- core/dcs/lua/Export.lua — telemetry with local_position needed by route evaluation.

## Install / run without VR

From the repository root in Windows PowerShell:

~~~powershell
.\scripts\Install-SCAF.ps1
~~~

The installer copies the DCS hook and exporter to Saved Games/DCS/Scripts, preserving different existing files until explicit approval. It does not modify the DCS application install directory. Confirm the correct DCS user profile (DCS or DCS.openbeta).

In two separate terminals:

~~~powershell
.\scripts\Start-SCAF.ps1 -Component Core
~~~

~~~powershell
.\scripts\Start-SCAF.ps1 -Component MissionValidator
~~~

Start DCS in **2D** separately. DCS writes a launch record to Saved Games/DCS/Scripts/SCAF_mission_events.tsv. After the receiver closes the session, the watcher associates the most appropriate preceding launch and writes:

~~~text
data/sessions/<SESSION_ID>/
  metadata.json
  telemetry.jsonl
  mission_binding.json
  mission_plan.json
  navigation_validation.json
  report/flight_report.pdf
~~~

The report is shared with the Flight Report plugin. It includes a navigation verdict only when the flight plan can be evaluated; session completed=true **never** means navigation succeeded.

## Manual import / binding

~~~powershell
python -m plugins.mission_validator.cli inspect "C:\path\mission.miz"
python -m plugins.mission_validator.mission_binding bind "data/sessions/SESSION_ID" --miz "C:\path\mission.miz"
~~~

For missions with multiple flyable groups, pass the **exact group name**:

~~~powershell
python -m plugins.mission_validator.mission_binding bind "data/sessions/SESSION_ID" --miz "C:\path\mission.miz" --group "Aerial-1"
~~~

Independent route validation (after importing the plan):

~~~powershell
python -m plugins.mission_validator.navigation_cli "data/sessions/SESSION_ID" --plan "data/sessions/SESSION_ID/mission_plan.json" --radius 1000
~~~

Optional segment bounds may be supplied through --segments with plugins/mission_validator/segments.example.json. Generic rules can be checked with:

~~~powershell
python -m plugins.mission_validator.cli validate "data/sessions/SESSION_ID" --rules plugins/mission_validator/rules.example.json
~~~

## Verdict semantics

- **PASS:** mandatory waypoints reached in order within the configured horizontal radius, and any explicitly configured segment constraints are met.
- **FAIL:** measurable noncompliance, such as a skipped/out-of-order waypoint or violated configured bound.
- **UNKNOWN:** route cannot be evaluated reliably, for example missing local_position on old sessions. Association failures may instead yield explicit status codes such as NO_MISSION_EVENT, MIZ_INACCESSIBLE, AMBIGUOUS_GROUP or NAVIGATION_ERROR.
- Planned route speed in .miz is not necessarily indicated airspeed. Speed and altitude deltas at a waypoint are informational without explicit thresholds.
- Minimum distances are calculated from sampled/interpolated telemetry, not certified exact aircraft tracks.

## Safeguards and limitations

- The watcher matches a preceding hook event using session timestamps, with a default 1,800-second window. A launch event is not reused for multiple sessions. Simultaneous/ambiguous launches are not guessed.
- For multiple matching aircraft groups, select one explicitly instead of assuming a player identity.
- Navigation uses DCS local terrain coordinates; latitude/longitude alone cannot replace local_position.
- The journal may contain user-specific paths: do not commit it.
- DCS mission editor or demonstration .miz guidance scripts are **not** part of the Mission Validator's validation engine.
- Tactical objectives, DCS flags, weapon/payload mission success and real-world safety assessment are outside the validated scope.

## Tests

~~~powershell
python -m unittest discover -s tests -v
~~~

Tests for this component include test_mission_validator.py, test_navigation.py, test_mission_binding.py, test_mission_binding_safety.py and test_flight_plan_report.py. Preserve positive and negative real-flight records locally as qualification evidence; do not commit personal recordings or unrelated .miz content.
