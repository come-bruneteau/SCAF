# SCAF Core Networking

The Core receives versioned DCS telemetry and session lifecycle messages over local UDP, records flight sessions and publishes live data for optional clients.

## Components

- `receiver.py`: UDP server (default `127.0.0.1:50500`), validation, dispatcher, WebSocket server and automatic reports.
- `session_manager.py`: session metadata and `telemetry.jsonl` management, including idle-session handling.
- `live_server.py`: live WebSocket endpoint (default `ws://127.0.0.1:50501`).
- `dispatcher.py`: internal distribution of validated aircraft states.

The DCS exporter is at `core/dcs/lua/Export.lua`. The Mission Validator launch hook is at `core/dcs/lua/hooks/`. Native VR also uses UDP 50503 (attitude from DCS) and UDP 50502 (bridge to OpenXR).

## Run

From the repository root:

```powershell
python -m pip install -r core/networking/requirements.txt
python -m core.networking.receiver
```

Or use the Windows launcher:

```powershell
.\scripts\Start-SCAF.ps1 -Component Core
```

Supported receiver arguments include `--sessions-dir`, `--host`, `--port`, `--live-port`, `--no-live`, `--no-auto-report` and `--idle-timeout` (seconds; default 180).

The session initially contains `metadata.json` and `telemetry.jsonl`. Once a session ends, the Core generates the initial flight report. Mission Validator may subsequently associate a .miz file and refresh **the same** PDF with navigation results.

## Tests

```powershell
python -m unittest discover -s tests -v
```

Default networking uses loopback. This is experimental simulation tooling, not a public network service.
