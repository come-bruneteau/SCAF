# Mission Automation (planned)

This directory is reserved for collaborative development of aircraft and mission automation in DCS World. **There is currently no implemented or qualified automation plugin here.**

## Intended scope

Potential features include scripted waypoint navigation, aircraft and drone coordination, formations, and repeatable simulation exercises. This proposed functionality is separate from the already implemented Mission Validator, which evaluates flight records but does not control aircraft.

## Repository layout

- `config/`: configuration placeholder.
- `lua/src/`: Lua implementation placeholder.
- `python/src/`: Python implementation placeholder.
- `python/tests/`: test placeholder.

## Proposed development process

Define the DCS scripting APIs, data ownership, expected input/output formats, operational boundaries and acceptance tests before implementation. Integration should reuse SCAF Core telemetry when appropriate while keeping aircraft-control functionality isolated from the recorder and validator.

No stable installation instructions, API contract, performance claims or validated results exist yet.
