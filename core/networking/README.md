# SCAF Core Networking

The Core receives versioned DCS telemetry and session lifecycle messages over local UDP, records flight sessions, and publishes live data for optional clients.

## Components

- `receiver.py` — UDP server (default `127.0.0.1:50500`), validation, dispatcher, WebSocket server, automatic reports.
- `session_manager.py` — session metadata, `telemetry.jsonl`, lifecycle and idle-session handling.
- `live_server.py` — live WebSocket endpoint (default `ws://127.0.0.1:50501`).
- `dispatcher.py` — internal distribution of validated aircraft states.

The DCS exporter lives at `core/dcs/lua/Export.lua`. Mission Validator's launch hook lives in `core/dcs/lua/hooks/`. The native HUD receives high-rate attitude on UDP 50503; the OpenXR bridge outputs UDP 50502.

## Run

From the repository root:

```powershell
python -m pip install -r core/networking/requirements.txt
python -m core.networking.receiver
```

Or:

```powershell
.\scripts\Start-SCAF.ps1 -Component Core
```

Options include `--sessions-dir`, `--host`, `--port`, `--live-port`, `--no-live`, `--no-auto-report`, and `--idle-timeout` (seconds; default 180).

Each session normally contains `metadata.json` and `telemetry.jsonl`. Once the flight ends, the Core generates the initial flight report. Mission Validator may subsequently match a `.miz` and refresh the same report with route results.

## Tests

```powershell
python -m unittest discover -s tests -v
```

The endpoints bind to loopback by default. This is experimental simulation tooling, not a remote-access service.
