# Native SCAF OpenXR HUD — Windows installation and deployment

This module implements an experimental transparent **head-locked** DCS World HUD through an OpenXR API layer. The native HUD has been tested with Meta Quest 3 on the developer workstation. Building from a fresh clone and deployment on a managed ENSC machine still require separate qualification.

**Important:** Implicit OpenXR API layers can affect other OpenXR applications running under the same Windows account. Close DCS before installing, removing, or replacing the layer. Do not register multiple copies.

## Requirements

Development: Windows 10/11 x64, Git, Python 3.10+, Visual Studio 2022 with Desktop Development with C++, Windows SDK/NuGet, and a working DCS/OpenXR runtime.

Target computer: DCS World, compatible VR headset and OpenXR runtime, Python with SCAF dependencies for live bridge, and permission to load user-scoped OpenXR layers and an unsigned DLL.

## A. Build on a development workstation

From the repository root:

```powershell
python plugins/vr_hud/openxr/tools/prepare_build.py
```

The script obtains the MIT-licensed `mbucchia/OpenXR-Layer-Template` at pinned commit `2827205005310dfb799226f5d197afe253a5d4ab`, integrates SCAF source and copies `src/scaf_hud.h`. Preserve local modifications before resetting vendor sources.

To intentionally regenerate the ignored vendor checkout:

```powershell
python plugins/vr_hud/openxr/tools/prepare_build.py --reset-vendor
```

Open `plugins/vr_hud/openxr/vendor/OpenXR-Layer-Template/XR_APILAYER_NOVENDOR_template.sln` in Visual Studio, select **Release | x64**, then rebuild. The output should include `openxr-api-layer.json` and `XR_APILAYER_NOVENDOR_template.dll` in `bin/x64/Release/`. Confirm the DLL name matches the manifest's `api_layer.library_path`. Do not launch the DLL as a standalone application.

## B. Run the bridge

Install Python requirements first:

```powershell
python -m pip install -r core/networking/requirements.txt
python -m pip install -r plugins/vr_hud/requirements.txt
```

Synthetic bridge data (no Core or DCS telemetry):

```powershell
python -m plugins.vr_hud.openxr.bridge --demo
```

Real telemetry requires two processes:

```powershell
.\scripts\Start-SCAF.ps1 -Component Core
```

```powershell
.\scripts\Start-SCAF.ps1 -Component Bridge
```

Data flows from the DCS exporter through UDP 50500 (general telemetry) and UDP 50503 (fast attitude), through the Core WebSocket 50501 and bridge, and to the native layer via UDP 50502.

## C. Package a release

Only after a build has been verified in-headset:

```powershell
python plugins/vr_hud/openxr/tools/make_release.py
```

Generated files under `plugins/vr_hud/openxr/dist/releases/` include `SCAF-OpenXR-Windows-x64.zip` and its `.sha256` checksum. Distribute these as release artifacts rather than committing generated binaries or vendor files. Preserve the existing stable VR release/tag.

## D. Install on a target Windows PC

1. Confirm local policies allow an unsigned user-scoped OpenXR layer.
2. Download the qualified release and verify the SHA-256 checksum using `Get-FileHash`.
3. Extract into a **permanent** directory; do not move it after registration.
4. Close DCS; run `Install-User.cmd` to register the manifest under `HKCU\Software\Khronos\OpenXR\1\ApiLayers\Implicit`.
5. Start Core and bridge, then launch DCS with a compatible VR/OpenXR runtime.
6. Verify telemetry, transparency, attitude updates and comfort in-headset.
7. Run `Uninstall-User.cmd` **before** moving or deleting the extracted directory.

Registering in HKCU does not bypass AppLocker, WDAC, or institutional security policies. Do not remove unrelated OpenXR layers.

## Troubleshooting

- Duplicate/static HUD: check user and legacy machine registrations; remove only known SCAF entries.
- HUD visible but not updating: check Core WebSocket 50501, bridge, UDP 50502 and the actual DLL loaded.
- Missing telemetry: check Saved Games/DCS/Scripts/Export.lua and live session data.
- No high-rate attitude: verify UDP 50503 and that the updated Lua exporter is installed.
- Works on one PC but not another: verify architecture, OpenXR runtime, DLL registration path, and local security policy.
- First-party launcher `Start-SCAF.ps1` defaults to `All` (VR); use `-Component Core` and `-Component Bridge` when testing individual services.

## Tests and licenses

```powershell
python -m unittest discover -s plugins/vr_hud/openxr/tests -v
python -m unittest discover -s tests -v
```

Respect third-party MIT template licenses and copyright notices. This HUD is experimental simulation software; world-locked symbols and G-LOC visual effects are not part of the qualified native release.
