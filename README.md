# AirRepsFOTA

Experimental Python research tool for native BLE diagnostics and offline firmware inspection of Airoha-based TWS earbuds, starting with TigerBuilder S505 / cc ultra (AB1562AE_ENC+). No Android emulator required.

**Development preview — read-only diagnostics, not a firmware updater yet.** No erase, flash write, FOTA start, commit, reboot or recovery commands are implemented. BLE writes send only fixed diagnostic requests. Use only on your own devices. Flashing the wrong firmware may permanently brick both earbuds.

## Hardware evidence

On macOS (Apple silicon), a tester successfully ran all nine diagnostic queries against S505 earbuds running `31.6.505.23`. The directly connected earbud reported right; the relayed partner reported left. Both reported the expected hardware, identical installed version, FOTA state bytes `ffff`, and these candidate partition records:

| Kind | Address | Length |
| --- | --- | --- |
| 0 | `0x244000` | `0x1bb000` |
| 1 | `0x1a6000` | `0x09c000` |

The roles and addresses are device-reported, not independently verified. Partition semantics, state semantics, recovery and upgrade compatibility remain unknown. A successful query is not permission to flash. BLE discovery can intermittently fail.

## Install

Python 3.10+ recommended. Offline inspection uses only the standard library. BLE needs Bleak.

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

On Windows activate with `.venv\Scripts\activate`. Live hardware testing has only been performed on macOS; other platforms are unverified.

## Diagnose

Keep both earbuds charged, awake, and connected as audio devices to your computer. Disconnect other phones and close other BLE apps. Do not forget the earbuds if the paired audio connection works. Find your own device identifier using:

```sh
python -m bleak
```

On macOS, grant Bluetooth access to the terminal if prompted. Use the CoreBluetooth UUID of your own earbuds (not a MAC address). On other systems Bleak typically uses a Bluetooth address.

```sh
python airreps_fota.py probe --address YOUR_DEVICE_ID --tws --attempts 5 --scan-timeout 10
```

The default probe sends only the SDK build query. `--tws` also queries identity, version, candidate FOTA records and state on both Agent and Partner. `0x5B` relay acknowledgements are not the partner's actual `0x5D` response. `--debug` can log nearby devices and raw diagnostic data; redact identifiers before sharing logs. A partial query result may be returned after an error; inspect the JSON rather than assuming success from exit code alone.

## Offline firmware inspection

```sh
python airreps_fota.py inspect /path/to/firmware.bin
python airreps_fota.py pair /path/to/left.bin /path/to/right.bin
python airreps_fota.py compare old_left.bin old_right.bin new_left.bin new_right.bin
```

For pair/compare, retain the original S505 filenames. The parser validates the container and section SHA-256 hashes, LZMA payload bounds, section destinations, embedded model and side tags, and the expected L/R difference. It was tested with V310.6.505.153 and V310.6.505.190. The filename version is not authenticated. Hashes establish consistency, not vendor authenticity or suitability for a particular upgrade path. Firmware binaries are not distributed here.


## Offline update preflight (v0.5 development)

Capture a fresh TWS diagnostic JSON file (logs remain on stderr):

```sh
python airreps_fota.py probe --address YOUR_DEVICE_ID --tws --attempts 5 --scan-timeout 10 > tws.json
python preflight.py tws.json /path/to/left.bin /path/to/right.bin > preflight.json
```

The offline assessment re-decodes the raw RACE replies, rejects partial or inconsistent snapshots, checks model and side mapping, compares full container sizes against both reported partition records, detects destination overlap, and lists proposed ranges for future backup research. It does not access Bluetooth. Neither a matching identity nor a fitting package establishes authenticity, an approved upgrade path or safe staging semantics. All reports deliberately retain `flash_allowed: false`. Never use the proposed ranges as instructions to erase or write flash.

On the tested S505 pair, record 0 has 1,814,528 bytes and does not overlap the package destination sections. Record 1 matches destination section 3 and must not be assumed to be free staging space. This is arithmetic from device-reported records and package metadata, not a verified flash map.

Keep diagnostic JSON and preflight reports local; they can contain device-derived metadata. No firmware binaries or private logs are committed.

## Tests

```sh
python -m unittest -v
# Optional private firmware fixtures (all four original S505 files):
FOTA_FIXTURES=/path/to/firmware python -m unittest -v
```

The public suite includes simulated BLE responses and a replay of the successful S505 `.23` BLE exchange with opaque identity metadata redacted. Tests requiring original firmware are skipped when private fixtures are absent. CI is offline and cannot validate real Bluetooth hardware.

## Roadmap

- [x] Native BLE build and TWS diagnostic queries
- [x] Offline inspection and integrity validation of S505 packages
- [x] Agent/Partner relay response handling
- [x] Offline capacity and destination-overlap assessment
- [ ] Independently corroborate partition and state semantics
- [ ] Verify supported upgrade path and recovery mechanism
- [ ] Read-only backup and verification of both units
- [ ] Offline simulation of the documented TWS update process
- [ ] Real FOTA only after the above gates have been verified

## References

- [RACE Toolkit](https://github.com/auracast-research/race-toolkit) — reference for RACE diagnostics and non-TWS FOTA limitations. Its updater explicitly does not support TWS.
- [Public 2025 app trace](https://www.scribd.com/document/934445546/AirPods-pro-20250704-120528) — observed same-model SPP diagnostic commands, not an official specification.

Independent research project; not affiliated with Apple, Airoha or TigerBuilder. Code licensing should be finalized by the repository owner after reviewing third-party provenance. No third-party firmware or personal Bluetooth logs are included.
