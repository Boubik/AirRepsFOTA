# Historical notes through 0.16

Archived development README. Some earlier recommendations and test status are superseded by the current usage guide.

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


## Experimental flash read (v0.6 development)

```sh
python flash_probe.py --address YOUR_DEVICE_ID
```

This narrowly scoped experiment sends the RACE storage-page read request (0x0403, storage type 0) for the single 256-byte page at 0x14800 on the directly connected Agent. It checks model and side metadata, requires two matching reads, and checks reported Agent/Partner identities before and after. Only a digest and verification flags are printed; raw flash contents are not saved. No arbitrary addresses, Partner flash reads, retries after a read failure, or mutating commands are exposed.

The packet format is documented by [RACE Toolkit's packet definitions](https://github.com/auracast-research/race-toolkit/blob/main/librace/packets.py). The address and marker offsets come from the analyzed S505 .153/.190 packages. On the tested S505 pair running .23, the Agent returned two identical 256-byte pages with the correct right-side model marker; the reported roles stayed unchanged. This verifies the read command and the marker location on that Agent, not the entire flash layout. A rejection or timeout should stop the experiment, not trigger another command or a firmware update. Even a successful read does not establish that the complete flash is readable or recoverable.

## Experimental two-earbud flash probe (v0.7 development)

```sh
python partner_probe.py --address YOUR_DEVICE_ID
```

Reads the same fixed page on the Agent and attempts to relay that read to the Partner. Requires two identical reads per side, a successful relay ACK, a correctly nested storage-page response, distinct identity markers and unchanged reported roles before/after. Only hashes and flags are printed. The relay of the storage command has now been confirmed on the tested S505 .23 pair: both sides returned two matching pages and the correct side marker, with unchanged reported roles. Other hardware remains unverified. A timeout, rejected ACK, or unexpected response aborts without retrying the read or sending mutating commands. Matching page reads are not a complete backup or a recovery guarantee.

## Experimental identity-sector backup (v0.8 development)

```sh
mkdir -p backups
python sector_backup.py --address YOUR_DEVICE_ID --out backups/identity-sector-01
```

The tool reads only the fixed 4 KiB range 0x14000–0x14fff on each side of the tested S505 pair running 31.6.505.23. The range is inferred from the firmware package sections; only its identity page has previously been read on hardware. Each side is read twice in separate passes (64 total page requests); replies are checked for address, length, status and relay acknowledgement. Identity and version are checked between passes. Both images must match their respective repeated reads before saving. The output directory must not exist. The binary files and manifest are local, with restrictive POSIX permissions; the manifest is written last. An interrupted disk write can leave incomplete files, which must not be treated as a verified backup.

Keep the binaries private; do not upload device-specific flash contents to GitHub or issue reports. Report timing, hashes and verification flags only. This is a small partial backup, not a complete or restorable firmware image. The tool implements no restore or flash update commands. No read is retried after failure.

## Resumable range pilot (v0.9 development)

```sh
python range_backup.py --address YOUR_DEVICE_ID --reference backups/identity-sector-01 --out backups/range-pilot-01 --limit-blocks 2
```

The identity-sector backup succeeded on both sides of the tested .23 pair. This new pilot reads only 0x15000–0x24fff (64 KiB per side), the beginning of a destination section in both analyzed packages. It reads 4 KiB blocks twice on each side, compares complete data, checks role/version and matches live identity-page hashes to the prior local reference. Verified blocks are saved individually with SHA-256 manifests. Repeat the same command to resume, or omit --limit-blocks to finish all 16 blocks. Existing checkpoints are revalidated on disk, not reread from hardware; resumed data is not an atomic snapshot. Do not run concurrent backups. Incomplete .partial-* directories are not checkpoints. Keep all backups private. The pilot is not a full backup or a restore mechanism, and no write or update operations are implemented.

## Guarded backup and power precautions (v0.10 development)

```sh
python guarded_backup.py --address YOUR_DEVICE_ID --reference backups/identity-sector-01 --out backups/range-pilot-01
```

This POSIX (macOS/Linux) wrapper resumes the same pilot checkpoints. It checks existing hashes and disk capacity, locks the output against another guarded process, and on macOS starts caffeinate to inhibit idle sleep. Keep the Mac lid open; this does not prevent forced sleep. It reconnects up to three times by default only for classified transport timeouts/disconnections, always using a fresh session and rechecking the live identity against the reference before reading. It never automatically retries validation failures, unknown errors or disk errors. Ctrl-C retains completed checkpoints. Do not run other backup scripts concurrently: the lock is advisory and scoped to this output directory. Use --verbose for diagnostic details.

Battery, charging, lid and temperature telemetry are not established for this hardware. The tool cannot verify those conditions; charge both earbuds and case before a long read, keep the case open if that reliably keeps them connected, and charge between sessions if necessary. Do not change charging/case state mid-session until behavior has been tested. Keep the Mac connected to power, other phones disconnected and the earbuds nearby. A timeout alone cannot identify whether a lid closed, an earbud slept, or the connection failed. Never treat this read-only pilot as approval for a firmware update. Actual update operations remain disabled.

## Progress and extended target-section backup (v0.11 development)

The S505 .23 pilot is now complete: all 16 checkpoints verified, including the last two after a manual restart. The initial connection retry succeeded; automatic reconnection during a running read has not been verified on hardware.

```sh
python guarded_backup.py --address YOUR_DEVICE_ID --reference backups/identity-sector-01 --out backups/range-pilot-01 --target-sections --limit-blocks 16
```

This opt-in read-only mode extends the same checkpoint directory to the 501 4 KiB blocks in the non-identity destination sections of the inspected .153 package: 0x15000–0x162fff, 0x19b000–0x1a5fff and 0x1a6000–0x241fff. The separate identity-sector reference covers 0x14000–0x14fff. No arbitrary addresses, gaps or FOTA staging region are read. The installed .23 contents at the additional addresses are not yet verified. Each run reads up to the requested number of new blocks; existing checkpoints are checked and reused. Default batch size is 16. A completed target-section backup is neither a complete flash image nor an atomic snapshot or proven recovery path.

Default logging now includes BLE scan/connection, identity checks, per-side passes, checkpoint verification, percentage, saved-data throughput across both sides and approximate remaining time for the current batch. --verbose additionally shows diagnostic requests. Elapsed time includes reconnections; the displayed batch ETA is based on completed blocks in the current session, not a promise. Low disk space or symlinked checkpoint files stop processing. Cleanup failures do not hide the original validation error. Battery/lid state remains unverified. Do not upload raw backups. No update operations are implemented.

## Connection policy (v0.12 development)

The next 16 extended blocks were verified on hardware (32/501 total). Scoped GATT discovery succeeded after full discovery timed out in the observed run. The flash probe now tries RACE-only discovery first, then full, then RACE-only. This is a preference based on one observed session, not a guarantee.

Guarded backup defaults to three scan/connect attempts per session (`--connect-attempts 3`) and three extra sessions after classified transport failures (`--reconnects 3`). These are separate limits, not three attempts total. Validation and disk failures are still fatal. Guarded backup requires POSIX file locking and is explicitly unsupported on Windows; the POSIX-only lock test is skipped there, while other offline tests still run.

## Troubleshooting identity failures (v0.13 development)

A connected BLE link does not guarantee both earbuds are awake or that their TWS relay is ready. For a longer read, try both fully charged earbuds outside the case, connected to the Mac as audio devices, with other phones disconnected. An open case worked in earlier hardware tests but is not required by the read protocol; power behavior is not verified. Charge the empty case separately if needed. The exact cause of the latest identity failure is not yet known.

The backup now identifies the failed diagnostic query and reports validation errors and observed status codes even without verbose logging. A protocol or identity validation failure remains fatal; only classified timeouts/disconnections can trigger a bounded read-only reconnect. To investigate without reading any flash, run `python airreps_fota.py probe --address YOUR_DEVICE_ID --tws --attempts 3 --debug`. Redact raw identity metadata and device identifiers before sharing debug logs. No update operations are implemented.

## TWS readiness gate (v0.14 development)

Hardware logs show that BLE can connect and return a valid Agent identity while the Partner identity relay is explicitly rejected by the seven-byte response `05 5b 03 00 01 0d ff`. Its exact device-side meaning remains unknown. It may indicate a transient TWS link state, but is not proof that a particular earbud is asleep or that the lid is closed.

Guarded read-only backup now allows a bounded fresh-session retry for that exact rejection of the Partner identity query, within the existing reconnect budget. Other nonzero statuses, malformed replies, identity mismatches and disk failures remain fatal. Every new session waits briefly, checks both live identities and identity-page hashes against the reference twice, and requires stable roles. These checks do not prove future connection stability or battery readiness.

To test a physical arrangement without saving additional blocks:

```sh
python guarded_backup.py --address YOUR_DEVICE_ID --reference backups/identity-sector-01 --out backups/range-pilot-01 --target-sections --check-only
```

This reads only the previously verified identity pages plus diagnostics, not the extended backup ranges. Compare both earbuds in an open case with both outside the case, keeping the audio connection to the Mac and other phones disconnected. Change one condition at a time; allow the buds to reconnect before testing. No case or battery telemetry is inferred. A passing result is valid only for the observed session, not for a firmware update. All write/update operations remain disabled.

## Physical arrangement and same-link readiness retry (v0.15 development)

One controlled series on the tested S505 .23 pair yielded these results:

| Arrangement | Observed outcome |
| --- | --- |
| Both buds in open, unplugged case | Readiness passed after initial discovery timeout |
| Both buds outside case | Partner relay rejected with 0xff; subsequent scans failed |
| Both buds worn | Device not found; test interrupted |
| Both buds in open, charging case | Four BLE connections, four Partner relay rejections |

For now, prefer both buds in the open, unplugged case and recharge between backup sessions. This small experiment does not establish causation, a universal rule for other devices, or an approved FOTA power configuration.

On an exact 0xff rejection during the initial read-only readiness check, the guarded backup now retains the BLE connection for up to three readiness attempts (3s and 6s delays), each restarting the identity check. If the notification cleanup failed, the retry permission is revoked. Other errors are not retried on the same link. The second stability check must succeed without a same-link retry; a classified failure may use the existing bounded fresh-session policy. A readiness pass is not a promise of stable transfer, and no firmware write commands are enabled. Check-only mode reports that no new blocks will be saved and returns the number of initial readiness attempts.

## Battery research and offline backup audit (v0.16 development)

The latest backup reached 46/501 blocks before CoreBluetooth raised `BleakError: disconnected`. Guarded backup now classifies that exact Bleak error as a retryable transport interruption, using the existing fresh-session budget. Other Bleak errors remain fatal.

The experimental `telemetry.py --address YOUR_DEVICE_ID` reads only RACE battery role 0 with command 0x0CD6, after validating both identities. The response layout is described in [hyper_headset's Bluetooth code](https://docs.rs/hyper_headset/latest/src/hyper_headset/bluetooth.rs.html), and a matching unsolicited 100% notification was observed on our S505. The query itself and role mapping are not yet confirmed on the S505. The tool requires an explicit success ACK before accepting an indication, takes two samples and checks roles afterward. Left/right/case battery mapping, charging, lid and temperature are deliberately unknown. Do not run this concurrently with a backup. No power-readiness or update permission is inferred.

After stopping a backup, audit its checkpoint coverage offline:

```sh
python backup_audit.py --reference backups/identity-sector-01 --out backups/range-pilot-01 /path/to/left.bin /path/to/right.bin
```

Supply the original .153 filenames. The audit validates package and checkpoint integrity, checks coverage of every target section, and computes original/target section hashes where complete. It supports partial coverage; it never connects to hardware, exports raw data or claims a recoverable/atomic/full-flash backup. Do not run it concurrently with another process modifying the backup directory. All write/update operations remain disabled.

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
- [x] Fixed-page Agent read implementation and offline tests
- [x] Verify fixed-page Agent read on hardware
- [x] Fixed-page Partner relay implementation and simulated tests
- [x] Verify fixed-page Partner read on hardware
- [x] Bounded identity-sector backup implementation and offline tests
- [x] Verify multi-page backup on hardware (both identity sectors, roles swapped between sessions)
- [x] Resumable bounded range pilot implementation
- [x] Verify pilot range backup on hardware (16/16 after manual resume)
- [x] Progress logging and bounded .153 destination-section backup implementation
- [ ] Verify extended destination-section backup on hardware
- [x] Guarded resume, bounded reconnect and idle-sleep prevention implementation
- [ ] Verify reconnect behavior and battery/case telemetry on hardware
- [ ] Read-only backup and verification of both units
- [ ] Offline simulation of the documented TWS update process
- [ ] Real FOTA only after the above gates have been verified

## References

- [RACE Toolkit](https://github.com/auracast-research/race-toolkit) — reference for RACE diagnostics and non-TWS FOTA limitations. Its updater explicitly does not support TWS.
- [Public 2025 app trace](https://www.scribd.com/document/934445546/AirPods-pro-20250704-120528) — observed same-model SPP diagnostic commands, not an official specification.

Independent research project; not affiliated with Apple, Airoha or TigerBuilder. Code licensing should be finalized by the repository owner after reviewing third-party provenance. No third-party firmware or personal Bluetooth logs are included.
