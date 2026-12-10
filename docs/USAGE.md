# Usage and troubleshooting

All commands below are read-only with respect to flash. Do not run multiple BLE clients or backups concurrently. Use your actual CoreBluetooth UUID or platform-specific device address instead of YOUR_DEVICE_ID. Keep firmware filenames unchanged.

## Prepare

Charge both earbuds and case. On the tested S505 pair, open/unplugged case worked best; outside-case and charging-case arrangements were unreliable. Open the case during the BLE scan, not while a block is being read. If the connection drops and the earbuds appear asleep, briefly close and reopen the case during the next scan. Do not manipulate them while the transfer is progressing. Charge between sessions. These are observations, not verified power requirements for firmware updates.

Keep the Mac lid open and other phones disconnected (turn Bluetooth off in Settings if needed). Do not forget a working pairing. macOS guarded backup inhibits idle sleep with caffeinate, but cannot prevent forced sleep or keep the earbuds awake. Battery, charging and lid telemetry are not established.

## Diagnostics and firmware inspection

```sh
python airreps_fota.py probe --address YOUR_DEVICE_ID --tws --attempts 3 > tws.json
python airreps_fota.py inspect /path/to/firmware.bin
python airreps_fota.py pair /path/to/left.bin /path/to/right.bin
python preflight.py tws.json /path/to/left.bin /path/to/right.bin
```

Inspect diagnostic JSON for partial results. Use --debug only for troubleshooting; logs may contain private device data. Hash checks do not authenticate firmware or approve an upgrade path.

## Back up the identity sector first

```sh
mkdir -p backups
python sector_backup.py --address YOUR_DEVICE_ID --out backups/identity-sector-01
```

The output must be a new directory. This reads the same 4 KiB twice on each side.

## Check readiness and continue the backup

```sh
python guarded_backup.py --address YOUR_DEVICE_ID --reference backups/identity-sector-01 --out backups/range-pilot-01 --target-sections --check-only
python guarded_backup.py --address YOUR_DEVICE_ID --reference backups/identity-sector-01 --out backups/range-pilot-01 --target-sections --limit-blocks 64
```

Use 501 to request all remaining target blocks. Keep the same reference and output paths when resuming. Existing checkpoints are checked locally and skipped, so an interruption costs at most the unfinished block; this is not an atomic snapshot. Three connection attempts per session and three extra sessions are default; these are separate limits. Unknown errors, wrong identity, bad hashes and disk errors stop the run. Ctrl-C preserves completed checkpoints. The advisory lock applies only to guarded backup using the same output directory.

## Offline audit and battery experiment

After stopping backup:

```sh
python backup_audit.py --reference backups/identity-sector-01 --out backups/range-pilot-01 /path/to/.153_left.bin /path/to/.153_right.bin
python telemetry.py --address YOUR_DEVICE_ID
```

Replace the example paths with original .153 filenames. The audit checks section coverage and saved hashes; it does not prove recovery. The battery query is an experiment; role 0 is not yet mapped to a physical earbud. Do not run it simultaneously with backup.

## Troubleshooting

- Device not found: confirm audio pairing, open case during scan. Targeted scan now returns on the first matching advertisement; ten seconds remains the timeout.
- Connection timeout: scoped/full GATT discovery alternates. Connection retries are bounded.
- Partner relay 0xff: explicit rejection; exact meaning unknown. Read-only readiness can retry within defined bounds. Other malformed or nonzero responses are fatal.
- Interrupted transfer: restart the same command; do not delete completed checkpoints.
- Do not assume BLE traffic prevents the earbud firmware from sleeping. No proven keep-awake command exists in this project. A separate normal audio playback experiment could test the hypothesis, but avoid concurrent RACE requests.
- Keep raw binaries, logs, diagnostics and backup manifests private.

