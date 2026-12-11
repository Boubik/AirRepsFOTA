# AirRepsFOTA

**Experimental native BLE diagnostics and read-only firmware backup for Airoha TWS earbuds.**

Current development preview: **0.67.4** · [Changelog](CHANGELOG.md)

> Not a firmware updater yet. No erase, flash programming, FOTA start/commit, reboot or recovery commands are implemented. Use only on your own devices. A verified backup does not establish a working restore path.

## Supported research target

TigerBuilder S505 / cc ultra, AB1562AE_ENC+, installed firmware 31.6.505.23. Native BLE and TWS relay have been verified on one Apple silicon Mac and one pair of earbuds. The .153 and .190 packages have been inspected offline; upgrade compatibility is not established.

## Quick start

Python 3.10+; live BLE needs Bleak. Guarded backup supports macOS/Linux only; live hardware testing has been on macOS.

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m airreps devices
python -m airreps probe
python -m airreps identity
python -m airreps backup
```

Keep the earbuds charged, paired as an audio device and close to the computer. For the tested S505 pair, both buds in the open, unplugged case worked best in a small comparison. Open the case during scanning if needed. Keep other phones disconnected.

## What works

| Feature | Status |
| --- | --- |
| Native BLE identity and version diagnostics | Hardware verified |
| Agent/Partner flash-page reads and identity sector backup | Hardware verified |
| Resumable target-section backup | Hardware verified for the .153 target sections; not full flash |
| Reconnect after read interruption | Observed on hardware |
| Firmware package inspection and offline preflight | Offline tested |
| Battery role-0 and available-destination queries | Direct BLE verified; relayed battery pending hardware verification |
| Multi-page read benchmark | Hardware verified on identity sector, 256 B–4 KiB |
| Fast backup | Hardware verified; .153 target coverage completed on tested pair |
| Large benchmark (8–32 KiB) | 8 KiB timed out twice; larger sizes untested |
| Audio keepalive | Opt-in macOS experiment |
| Unified FOTA information report | Direct BLE collection verified; new Partner battery query pending |
| Candidate package catalog checks | Both .153 and .190 pairs match pinned community hashes |
| Stateful virtual update, commit and journal | Offline tested, no device writes |
| Virtual recovery | Abstract independent restore assumed |
| Live TWS FOTA and recovery | Not implemented / not qualified |

## First hardware regression after the offline milestone

Use `bash scripts/first-regression.sh` for the staged log-retaining runner (see usage in the checklist). Follow the [0.67.0 read-only qualification checklist](docs/HARDWARE_REGRESSION.md#0670-first-regression-after-the-offline-milestone). Reuse existing verified references and the original archive; no update or repeat full backup is required. Run `python -m airreps ex1562-lab --self-test` without hardware first.

## Documentation

- [Usage and troubleshooting](docs/USAGE.md) — backup, resume, readiness and audit.
- [Protocol and hardware evidence](docs/PROTOCOL.md) — verified observations and limitations.
- [Roadmap](docs/ROADMAP.md) — remaining research and safety gates.
- [TWS FOTA research](docs/FOTA_RESEARCH.md) — evidence, unknowns and update acceptance gates.
- [Changelog](CHANGELOG.md) — canonical development and version history.
- [Historical development notes (through 0.16)](docs/DEVELOPMENT_HISTORY.md) — earlier detailed notes; superseded by current usage.

## Repository layout

- `airreps/`: implementation package (diagnostics, backup, parsing, transport, telemetry and benchmarks).
- `tests/`: all regression tests and simulated hardware responses.
- `docs/`: usage, protocol and roadmap.
- `tools/`: maintenance utilities.
- Root Python scripts are small compatibility entry points; existing commands still work. The preferred unified interface is `python -m airreps --help`.

## Tests

```sh
python -m unittest -v
FOTA_FIXTURES=/path/to/private/firmware python -m unittest -v
```

Private firmware fixtures are optional; tests requiring them skip when absent. CI uses simulated responses, not real Bluetooth devices. Do not commit raw backups, firmware, Bluetooth identifiers or debug logs.

Independent research project, not affiliated with Apple, Airoha or TigerBuilder. Code licensing remains pending review of third-party provenance.
