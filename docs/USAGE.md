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


## Multi-page read benchmark (0.18.0)

Stop the backup before running the benchmark. Use the same existing output directory so the advisory lock prevents concurrent guarded backup. The benchmark always includes 256 B baseline reads and then tests the requested larger sizes. It reads only the existing 4 KiB identity sector, twice per side per size, and requires byte-for-byte equality with the validated local reference. It reports per-side throughput excluding identity checks; these rates are not full-backup throughput. Any malformed reply, timeout or mismatch stops the test and prints completed measurements. No checkpoints or firmware bytes are written.

```sh
python read_benchmark.py --address YOUR_DEVICE_ID --reference backups/identity-sector-01 --out backups/range-pilot-01 --pages 2 4 8 16
```

Normal backups still use 256-byte requests. Connection attempts now use backend timeouts of 12, 20 and 30 seconds; these are not guaranteed total discovery deadlines. The already verified readiness result is reused within the same BLE session; the final identity query of a block is combined with the immediately following binding check. Two independent data reads per side, boundary identity checks and checkpoint verification remain required.

## Optional audio activity experiment

On macOS select the earbuds as the current sound output, keep them out of your ears for this test, and append `--audio-keepalive` to the guarded backup command. This loops a very quiet generated audio signal with afplay, without altering system volume or sending RACE power commands. It stops on normal exit or Ctrl-C. Output routing and wakefulness cannot be verified, and playback may fail or be suppressed in the case. If the audio process fails, backup continues without it and logs a warning. This is not a verified keep-awake mechanism or FOTA power requirement. Do not combine it with check-only.

### Multi-frame benchmark responses (0.19.0)

The first hardware run passed both 256-byte baselines but rejected the 512-byte response length. The actual response layout was not captured. The benchmark now accepts either a single correctly sized frame or a sequence of consecutive 256-byte frames, with the same strict address, status, envelope and reference checks. It waits for every page before sending another request. Missing pages time out; malformed and duplicate replies stop the run. A failed larger read does not establish that other sizes work. For a focused retest use `--pages 2`; the baseline is still included. Normal backup behavior is unchanged.

## Fast backup (0.20.0)

All benchmark sizes passed on both earbuds of the tested .23 pair. The 4 KiB request returned 16 sequential 256-byte frames, with raw read throughput of 12.052 KiB/s Agent and 10.907 KiB/s Partner. Those measurements exclude identity checks and disk saves. The first new block of every session compares a standard 256-byte pass against a 4 KiB pass on both sides. Later blocks use two 4 KiB passes per side. Only aligned allowlisted blocks may be read; existing checkpoint format is unchanged. Unknown or inconsistent replies stop the run. Ordinary transport failures may reconnect using the existing policy; each new session repeats the cross-check. No automatic downgrade on a validation error. Remove the flag to return to standard reads.

```sh
python guarded_backup.py --address YOUR_DEVICE_ID --reference backups/identity-sector-01 --out backups/range-pilot-01 --target-sections --limit-blocks 16 --fast-read
```

Start with a small batch before requesting the remaining blocks. Full-range fast backup is not yet hardware verified; the benchmark covered the identity sector only. Firmware writes remain disabled.


## Default fast backup and large benchmark (0.21.0)

The guarded backup now defaults to 4 KiB reads. The first new block in every session is cross-checked with a 256-byte pass on both sides; later blocks still require two matching reads and identity checks. `--no-fast-read` explicitly selects the old 256-byte path. `--fast-read` remains accepted. Check-only does not use fast reads. Existing checkpoints need no migration. Full-range fast backup has not yet been verified on hardware.

After stopping the backup, test larger requests:

```sh
python read_benchmark.py --address YOUR_DEVICE_ID --reference backups/identity-sector-01 --out backups/range-pilot-01 --pages 32 64 128
```

With any request size above 16 pages, the tool uses the fixed 32 KiB pilot window 0x15000–0x1cfff and validates all eight existing checkpoints before connecting. It includes a 16-page (4 KiB) baseline and tests 32/64/128 pages (8/16/32 KiB), twice on each side against the same local data. All requested pages must arrive in order and match the reference. Larger sizes are NOT enabled in normal backup. Failure stops the benchmark and reports completed measurements; it does not rewrite checkpoints or retry a malformed response. Use a smaller size in a fresh run if needed. A 32 KiB cap is a conservative research limit, not a confirmed hardware maximum. The old identity-sector benchmark still works with --pages 2 4 8 16.

The implementation now lives under `airreps/`, tests under `tests/`. Existing root scripts remain compatible entry points; `python -m airreps.guarded_backup` is equivalent. Backup paths remain relative to the working directory.


## Simplified CLI and grouped backup (0.22.0)

```sh
python -m airreps --help
python -m airreps devices
python -m airreps probe
python -m airreps identity
python -m airreps backup
```

The launcher uses the existing default paths backups/identity-sector-01 and backups/range-pilot-01. Create identity only for a new backup; existing references are never overwritten. Backup resumes all remaining target-section blocks by default in the unified launcher. Use --limit-blocks 16 for a smaller session or --pilot-only for pilot coverage. Omitting --address opens an interactive BLE list: select a number, r to rescan or q to quit. Names and advertisements are hints, not identity verification. Noninteractive use requires an explicit address. Existing scripts and explicit path arguments remain accepted.

Fast backup now groups up to four adjacent 4 KiB blocks in each pass (16 KiB total per side). Each request remains 4 KiB. The first new block of every BLE session is still cross-checked at 256 B and 4 KiB. Each group is read twice per side, compared in full, checked for role/identity changes, then split into the existing individual 4 KiB checkpoints. A failed group is discarded and a transport interruption may start a fresh session. No group crosses an address gap or saved checkpoint. Up to four unfinished blocks may need rereading after interruption. This is not a full atomic flash snapshot. Use --batch-blocks 1 for identity binding after each block, or --no-fast-read for original 256-byte single-block mode. Double reads are mandatory in all modes. Unknown validation failures stop the run.

```sh
python -m airreps backup --limit-blocks 16
python -m airreps backup --batch-blocks 1
python -m airreps benchmark --pages 32 --timeout 20
```

The first two 8 KiB hardware attempts timed out; 16 and 32 KiB were not reached. The benchmark now distinguishes a GATT write-ack timeout from a response timeout and reports the number of validated pages. It never saves new checkpoints. The exact Bleak service-discovery error observed after a transfer is retryable only through a new session with full readiness checks. Other unexpected Bleak errors remain fatal.


## Read-only FOTA information (0.23.0)

After the active backup stops, run:

```sh
python -m airreps fota-info
```

The command uses the existing default reference and backup directory, with interactive device selection or explicit --address. It takes the same advisory lock as backup. It checks both live identities against the reference, queries available destinations (experimental), obtains both sides' FOTA information, samples battery role 0 twice, and rechecks identities. A partial report is printed if a query fails; unknown state values and physical battery mappings are not interpreted as ready. No new backup checkpoints or firmware writes are performed. Do not run against an active backup or a device you do not own. The exact new queries require hardware verification.


## FOTA info reconnects and candidate verification (0.24.0)

The first hardware fota-info run failed during the initial Partner identity query with 0xff; no experimental destination or battery request was sent. A subsequent normal backup showed the same failure. fota-info now uses the same two-check readiness gate as backup and permits three extra sessions for classified transport failures. Use --reconnects 0 to disable fresh-session retries. Reports never combine partial results from different connections. The last session's partial data and earlier retry errors are reported separately.

Offline candidate verification:

```sh
python -m airreps firmware-check /path/to/original_left_FotaPackage.bin /path/to/original_right_FotaPackage.bin
```

Use the original filenames. This requires an exact match with pinned community catalog entries for .153 or .190 and validates internal package integrity. After backup stops, append --audit-backup for .153 to audit target coverage using the existing default checkpoint paths (or provide --reference and --out). Do not audit concurrently with backup or modify input files during verification. The .190 layout is not fully covered by the current backup plan. No report authorizes writes or guarantees recovery.


### Both battery routes (0.25.0)

Run the same `python -m airreps fota-info` command after stopping backup. The direct battery query and available-destination query passed on the tested S505 BLE pair. The new collector reads role 0 twice on both the Agent and relayed Partner routes and rechecks identities between samples. The fields role_0_percent_samples and partner_role_0_percent_samples refer to the two routes; agent_side and partner_side record the observed physical side identifiers. route_binding_verified requires the final successful reference check. Physical sensor mapping and charging state remain unverified; left_percent/right_percent remain null. A failed Partner query leaves a partial report or starts a bounded fresh session for classified transport errors. Do not interpret a full report as permission to update.


## Graceful pause (0.26.0)

During guarded backup, press Ctrl+C once to request a pause. The current group (up to four 4 KiB checkpoints) finishes both reads and all identity checks before being saved, provided the transport remains healthy. The program then leaves the BLE context, prints the verified checkpoint count and exits with status 130 when paused. A second Ctrl+C invokes normal interrupt cancellation. If a transport failure occurs while pausing, discard unfinished data and do not reconnect. Validation errors still stop the program. Previously published checkpoints remain intact. No new group begins after the stop request is observed. A pause during discovery or readiness can take until the current bounded operation returns.

For comparison, the earlier v0.25 log stopped during the second Agent read with 432/501 checkpoints. Subsequent diagnostic connections showed missing service discovery and Partner relay 0xff. Causality is unproven; graceful shutdown addresses one possible contributor. [Bleak troubleshooting](https://bleak.readthedocs.io/en/stable/troubleshooting.html) recommends a single asyncio loop, and [issue #1969](https://github.com/hbldh/bleak/issues/1969) describes a macOS notification-state reconnect issue. Backup and fota-info now use one loop for device selection and communication. We have not verified the installed Bleak version or the underlying cause of the Partner rejection.


## Completed-backup export (0.27.0)

After backup has stopped, run firmware-check with the original .153 left/right files and append:

```sh
--audit-backup --export backups/S505-original-target-sections.zip
```

The complete command starts with python -m airreps firmware-check LEFT RIGHT. Export requires the complete 501-block backup plus identity reference, successful pinned catalog check and audit, and a new ZIP destination. The archive contains original target-section bytes for both earbuds, a manifest with addresses and SHA-256, and no padding for missing flash regions. On POSIX the temporary/archive file is private (0600). The filesystem must support hard links for exclusive publication. Keep the archive private and retain a separate copy of the original checkpoint directories. The archive is not an installable firmware package or proven recovery image.

For repeated Partner relay rejection, the tested pair recovered after about a minute with both buds in the closed case on charge, then reopening during scan. Do not alter case or power during a live transfer. The new FOTA info logs each individual battery route and its following identity check.


## Offline original firmware comparison (0.28.0)

```sh
python -m airreps firmware-diff backups/S505-original-target-sections.zip LEFT_PACKAGE RIGHT_PACKAGE
```

Use the original .153 or .190 filenames. Reports include equal/changed bytes, differing 4 KiB blocks, uncovered tails and left/right differences. No BLE access, raw byte output or update commands. Absolute-offset differences can overstate semantic changes when code moves; an identical section is not permission to skip a stage in the device's actual update protocol.


## Legacy dual-FOTA model and experimental workspace query (0.29.0)

Offline: `python -m airreps fota-plan backups/S505-original-target-sections.zip LEFT_PACKAGE RIGHT_PACKAGE`. Use original .153 package names. Both role assignments and failure at each legacy queue boundary are simulated. No device access. A successful simulation is not authorization to update.

Live read-only: `python -m airreps fota-info --workspace`. This additionally asks both sides for the candidate workspace erase-status bitmap (0x0433, derived from the supplied 2020 SDK). It does not erase anything. Unexpected response, partition map, ACK or role fails closed. Normal fota-info remains unchanged. No modern bitmap semantics or update readiness implied.


### Offline page codec (0.30.0)

The same fota-plan command now includes offline_page_roundtrip for both routes of each physical package. It models one 256-byte page per request, checks CRC and framing, reconstructs the original package in simulated erased memory, and reports request byte counts and stream hashes. No device access, actual flash operations, or raw command export. The actual workspace must not be presumed erased.


### Confirmation replay (0.31.0)

The existing offline fota-plan additionally reports offline_confirmation_replay per physical package and route. All responses are synthetic; status, address, relay acknowledgement and final readback are checked in a model. A missing confirmation is ambiguous even if the model applied the page. There is no automatic retry or resume. The output never grants flash permission. No new hardware tests are required to use this offline functionality.


### Offline workspace comparison (0.32.0)

The same fota-plan command includes offline_workspace_scenarios for each physical package: unknown, erased, matching_prefix (first half of sectors), identical, and dirty. All known inputs are synthetic. A matching sector is preserved, a dirty mismatch is modeled as erased then programmed, and complete padded bytes must match at final simulated readback. Unknown contents are unresolved, not assumed blank. No live workspace hash query, update or resume permission is provided.


### Transaction event guard (0.33.0)

The offline fota-plan now includes offline_transaction_events per role assignment. It uses synthetic stage confirmations, package digest evidence and terminal cancellation events; the normal queue is tested against eight cancellation categories at each boundary. It is not a live transport implementation. No actual transaction or resume permission is implied.


### Calibrated hash query (0.34.0)

Optional read-only test: `python -m airreps fota-info --workspace-hash --reconnects 0`. Requires the existing verified 0x15000 checkpoint in --out. The experimental SHA256 query must agree with both the checkpoint and a live reread on each route before sampling the corresponding first workspace sector twice. The command may fail if legacy SHA256 requests are unsupported or calibration outside workspace is rejected. It sends no erase, programming or activation commands. Normal fota-info behavior is unchanged. Compare reported workspace_sha256 with candidate_first_sector_sha256 in fota-plan or erased_sector_sha256. One sector is not the complete workspace. Do not infer readiness or resume permission.


### Integrated replay (0.35.0)

The offline fota-plan output includes integrated_replay for each role assignment and integrated_fault_matrix. The model obtains integrity evidence from page replay, rejects mismatched package digest or incomplete confirmation, and stops before simulated commit on failure. The small-payload fault matrix is synthetic. Other transaction confirmations remain synthetic and successful model execution never authorizes device changes. Existing read-only commands are unchanged.


### Fixed control request profiles (0.36.0)

The offline fota-plan integrated_replay report now contains control_replays with stage/route, request size/hash and synthetic confirmation result. Seven legacy control request profiles were extracted from the old SDK. Responses are deliberately synthetic, including the different CommitRelay type. No raw command export or live dispatch. A control failure stops the simulation; a second commit failure after the first simulated commit requires reconciliation rather than retry.


### Offline stage journals (0.40.0)

Use the existing `fota-plan` command with `--journal-dir NEW_DIRECTORY` to create a new private directory containing `left-agent.jsonl` and `right-agent.jsonl` for the two nominal synthetic replays. Existing directories/files are never overwritten. Inspect a retained journal with `python -m airreps journal-inspect NEW_DIRECTORY/left-agent.jsonl`. A crash may leave only a subset of the expected files. Inspection checks the retained record chain and queue order, reports incomplete stages and confirmed synthetic commits, and never resumes. A torn final record is rejected rather than repaired. SHA-256 chaining is not authentication and cannot detect deletion of a whole valid suffix. This is a single-writer local filesystem diagnostic, not a live FOTA journal or recovery mechanism. No raw firmware bytes or hardware identifiers are recorded.


From 0.41.0, `journal-inspect` reports `retained_head_sha256` and `next_unconfirmed_stage`. If you independently retained a trusted expected head at the relevant checkpoint, pass `--expected-head SHA256` to reject a different retained chain head. A hash copied from the same potentially altered file provides no independent check. This does not authenticate the journal. `fota-plan --journal-dir` also reads back both completed nominal journals and includes inspection reports in its output. The internal synthetic reconciliation adapter uses these validated histories, but offers no live reconnect or resume command.


### Read-only outbound policy and diagnostic summary (0.42.0)

Existing BLE diagnostics and backup commands now pass through one outbound validator immediately before the GATT write. It permits only the previously implemented diagnostic profiles, bounded storage reads and fixed experimental workspace samples. Call-site checks and opt-in experimental flags still apply; the validator is defense in depth, not a Python sandbox or proof of real device behavior. `fota-info` additionally emits `diagnostic_readiness` for complete and partial collections. It reports observed route binding, known partition layout and destination pattern, reconnect history, and the minimum/maximum/spread of two role-0 battery readings per route. The 80% minimum and 5 percentage point spread are conservative illustrative software advisory thresholds, not vendor-defined limits or verified physical battery values. No report authorizes an update; physical battery mapping, readiness semantics, upgrade compatibility and recovery remain unverified.


### Link observation and combined preflight (0.43.0)

`python -m airreps link-check --address YOUR_DEVICE_ID --cycles 3` uses the existing reference and guarded backup directory, performs at most ten explicitly requested read-only observation cycles in one connection, and stops on the first unexpected error without reconnecting. Timings measure whole diagnostic operations, not packet-level BLE RTT. `python -m airreps combined-preflight PROBE.json INFO.json ORIGINAL.zip LEFT.bin RIGHT.bin` runs offline and requires a new successful fota-info report containing reference identity digests to match the verified original archive. It compares captured version/state/layout by physical side, validates candidate package hashes and padded fit, and reports uncovered ranges. A successful cross-check is not live proof or flash readiness. Keep all diagnostic files private. See [hardware regression checklist](HARDWARE_REGRESSION.md) for the deferred test order.


### Private diagnostic bundle (0.44.0)

`python -m airreps diagnostic-bundle NEW_DIRECTORY --address YOUR_DEVICE_ID --cycles 3` captures the raw probe, bound FOTA information and link observations in one guarded connection, then writes three JSON reports and a manifest in a new directory. `--workspace` and `--workspace-hash` are separate opt-in experiments; run the baseline first. No automatic reconnect is attempted. A handled failure or Ctrl-C publishes available partial reports with an incomplete manifest; an abrupt process kill or storage failure can leave an unsealed directory, which inspection rejects. Keep these files private (raw identity replies and reference hashes are included). `python -m airreps diagnostic-inspect NEW_DIRECTORY` checks retained hashes and, for complete bundles, re-decodes and cross-checks evidence. `python -m airreps diagnostic-compare OLD_DIRECTORY NEW_DIRECTORY` requires two complete bundles with matching reference hashes and reports physical-side field changes plus route-level battery and operation timing summaries. It does not prove chronology, freshness, authenticity, battery mapping, recovery or flash readiness. The manifest records tool/Python/platform and local-clock UTC timestamps, not an independently trusted time source.


### Offline protocol research (0.45.0)

`python -m airreps race-catalog` lists command families and the scope of their evidence; it is not a permission list. `python -m airreps race-capture CAPTURE.jsonl` reads one connection's ordered RACE payload chunks, each JSON line containing exactly `direction` (`tx` or `rx`) and `hex` (even-length hexadecimal bytes without separators). It handles fragmented/coalesced frames independently by direction, rejects malformed headers rather than resynchronizing, reports incomplete tails, and emits counts and raw state observations without raw payloads. It does not parse btsnoop/HCI containers, pair replies with requests, prove device identity or authorize an update. Keep input captures private. `python -m airreps apk-inventory APP.apk` statically inventories supported standard DEX versions (035, 037–040), verifies their internal checksums, and identifies relevant defined class descriptors and native library names. It does not install, execute, extract or authenticate the application, inspect dynamically loaded code or decompile method implementations.


### Capture correlation and static APK comparison (0.46.0)

`race-capture` now includes a conservative diagnostic correlation report. Matching known profiles in a sequential capture is not proof of request/reply identity, freshness or a successful update. Unsupported commands, overlaps, unexpected responses, missing ACKs and incomplete tails are reported instead of guessed. `python -m airreps btsnoop-inspect CAPTURE --connection 0xNN --tx-handle 0xNN --rx-handle 0xNN` accepts standard HCI UART btsnoop v1 (datalink 1002); replace all placeholders with independently identified handles from a single connection. The importer supports fixed ATT CID 4 writes and notifications/indications, not arbitrary Bluetooth transports, RFCOMM, EATT or automatic GATT discovery. It rejects truncation, reported drops and observed handle reuse. Keep captures private. `python -m airreps apk-compare OLD.apk NEW.apk` compares static class descriptors, native library names and exact DEX digests. Matching class or library names do not establish binary or method equivalence; protected code remains uninspected.


### Static DEX method inventory (0.47.0)

`python -m airreps apk-inventory APP.apk --methods` optionally inventories encoded methods in classes whose descriptors match the existing research markers. `python -m airreps apk-compare OLD.apk NEW.apk --methods` compares selected signatures, access flags, raw instruction SHA-256 and symbolic invoke references. Standard Dalvik instruction widths and data payloads are handled; unsupported opcodes or malformed selected tables stop the analysis. This is not a full DEX verifier, control-flow analysis or decompiler. Symbolic references are not resolved runtime dispatch, and invoke-custom sites are counted without resolution. Raw instruction digests can change with reference-table reordering and cannot prove semantic equivalence, even when equal. Protected, native and dynamically loaded code is not analyzed. The parser is bounded and does not install or execute APKs.


### Static normal-flow and call graph (0.48.0)

`python -m airreps apk-inventory APP.apk --flow` implies method inventory and adds normal-flow instruction edges, entry reachability and integer literals matching the RACE catalog. `python -m airreps apk-callgraph APP.apk` aggregates symbolic invoke references across selected DEX definitions; optionally supply `--entry` with an exact method signature to traverse selected references whose call sites are reachable in normal flow. The analysis excludes exception-handler edges, does not resolve dynamic dispatch or prove actual execution. Unreached code may execute via an omitted exception edge. Matching literal values are research leads, not verified RACE command uses. Unsupported or malformed selected code fails analysis. No live operations.


### Experimental Classic RFCOMM diagnostics (0.49.0)

`classic-probe` is separate from BLE and requires an explicitly selected Classic Bluetooth MAC address, independently identified RFCOMM channel and the existing backup lock directory. On macOS it additionally requires an already paired/connected device and optional `pyobjc-framework-IOBluetooth`; on Linux the Python Bluetooth socket backend is used. Only the nine existing TWS information queries can be sent. No memory reads, automatic reconnect, automatic fallback, configuration writes or FOTA operations. The channel used by the unrelated Airoha 1571 airreps-popup implementation is a research lead, not a verified S505 channel. Do not guess a channel or run concurrent BLE tools. macOS synchronous OS open/write calls may exceed the reply timeout; actual backend behavior requires hardware testing. `python -m airreps transport-compare BLE.json CLASSIC.json` re-decodes both complete observations and compares captured build, versions, partition layout and state by reported side. It cannot prove same physical pair, freshness or transport equivalence. Retain outputs privately; raw identity metadata may be present.


### Protected APK survey (0.50.0)

`python -m airreps apk-survey APP.apk` reports declared DEX table metadata, SHA-1/Adler-32 comparisons, bytes outside declared data, protection marker paths and relevant UI resource strings. This separate metadata mode does not relax the strict DEX inventory or interpret opaque data as executable code. Resource labels are not verified protocol behavior. No loader execution, extraction, unpacking or publisher authentication.


### 1562 SDK namespace comparison (0.51.0)

`python -m airreps sdk-compare LEGACY_AB1562_UT.apk CANDIDATE.apk` compares selected `com.airoha.libfota` and `com.airoha.libfota1562` definitions after normalizing that namespace only. The legacy input must be the exact pinned research APK and DEX; its known SHA-1 discrepancy is not repaired or ignored for other files, and its Adler-32 must match. The candidate must satisfy strict DEX checks. Symbolic call lists are in bytecode order, not actual runtime order or proof of behavioral equivalence. Differences in state handlers/commit orchestration are research leads; this command does not modify files or communicate with hardware.


### BullSuper state-handler research (0.52.0)

`python -m airreps bullsuper-state BullSuper.apk ffff ffff --manager ex` evaluates a hypothetical abstract Java field context, only after checking the exact research APK and seven method instruction digests. Input states are two raw little-endian bytes in hex (e.g. `ffff`, not a numeric enum string). Optional flags describe hypothetical manager fields; never infer them from a device state or use the output to perform an operation. `base` and `ex` represent distinct handlers. No calls are executed and no commands are transmitted. An SDK notification such as transfer completed is not proof of successful activation or recovery. This is not a live readiness check.


### BullSuper SDK factory evidence (0.53.0)

`python -m airreps bullsuper-factory BullSuper.apk` is an offline source-evidence report for the exact pinned APK and primary DEX. It checks 14 instruction-body digests and describes hypothetical SDK enum/controller selection, BLE/SPP link parameters and limitations of the separate activation API. The chip label `AB1562AE_ENC+` from S505 is not automatically mapped to a BullSuper enum. This is not a device detection, compatibility, update or recovery command. An observed reset branch does not establish a recovery mechanism.


### BullSuper settings and filesystem evidence (0.54.0)

`python -m airreps bullsuper-settings BullSuper.apk` validates the pinned research APK and 16 method instruction digests before reporting observed settings and the filesystem flag source. Optionally add `--probe PROBE.json` using a retained complete raw probe; the two partition replies are re-decoded independently. The direct-stage callback is modeled only as a hypothetical SDK rule. The same rule applied to relay data is counterfactual, not evidence of relay-handler behavior. Neither establishes a physical filesystem requirement, device identity, freshness, upgrade path or readiness. The SDK's default battery threshold is not our physical battery policy. The SDK's information queue includes NV mutation stages; our existing read-only diagnostic sequence and outbound policy remain unchanged.


### BullSuper nominal stage queues (0.55.0)

`python -m airreps bullsuper-queue BullSuper.apk` checks the exact pinned research APK/DEX, 15 method instruction digests and 61 Queue.offer invoke offsets. It reports independent transfer, filesystem, commit and reset nominal constructed queues for active/background mode, using a hypothetical left Agent solely to label rows. It also exercises synthetic interruption prefixes; no bytes are sent and no SDK stage is executed. Stage labels and potentially-mutating classifications are research/policy annotations, not verified S505 behavior. Dynamic partial-skip decisions, timers, device responses and callbacks are not modeled. The filesystem, commit and reset reports are separate source observations, not a suggested update sequence or recovery procedure. No live authorization follows from any report.


### BullSuper PartialSkip research (0.56.0)

`python -m airreps bullsuper-skip BullSuper.apk` checks the exact APK/primary DEX and ten method instruction digests before reporting a synthetic matrix and static stage-object registrations. The per-role `getSkipType` transcription uses hypothetical normalized map entries, not live responses; missing digest/address evidence withholds the SDK label. A retained false `mIsDiff` may conflict with a later mismatched digest; this is explicitly flagged, never accepted as proof of workspace contents. The report does not reproduce the final completion/skip aggregation, erase-status range generation, or actually filter a queue. `actual_skip_allowed`, `resume_verified` and `flash_allowed` remain false.


### Integrated Ex1562 offline laboratory (0.57.0)

`python -m airreps ex1562-lab --self-test` runs the small synthetic matrix without APK, firmware files, backup or hardware. `python -m airreps ex1562-lab BullSuper.apk ORIGINAL.zip LEFT.bin RIGHT.bin` additionally checks the exact pinned APK and DEX, union of 49 method pins, 61 queue offer sites, pinned .153 candidate pair and validated original target-section archive. It models nominal transfer for both hypothetical Agent sides with erased synthetic workspaces. The underlying page encoder and confirmation replay are from the legacy SDK, not an implementation of the BullSuper wire format. Ordinary control stages are unexecuted placeholders, state writes are synthetic markers, and post-transfer handler inputs are hypothetical. Neither a complete modeled transfer nor a transfer callback authorizes activation. No automatic retry, SDK skip-based queue filtering, filesystem transfer, commit/reset, recovery or live writes. The report lists remaining blockers. Backup validation does not establish authenticity or recoverability.


### Integrated laboratory protocol corroboration (0.58.0)

The existing file-backed `ex1562-lab` command now checks 60 distinct pinned method signatures/digests (49 previous plus 11 constructor/relay/integrity methods). Its report cross-checks four existing read-only query profiles against observed BullSuper IDs and payload field layouts. The relay check compares existing requests, not an independent reproduction of SDK relay serialization. No claim of modern response parser equivalence, integrity semantics or write compatibility. Diagnostic BLE session cleanup failures and disconnects now invalidate otherwise successful results; existing errors retain their original context and lose same-link retry permission.


### Storage evidence and stricter diagnostics (0.59.0)

`ex1562-lab --self-test` retains the 216-case matrix and adds `storage_fault_matrix` (104 cases; eight readback-fault contexts overlap in category with the original matrix). File-backed laboratory runs validate 77 distinct pinned method signatures/digests. The new storage observations are static source facts, not a modern wire implementation. The existing legacy simulator still rejects nonzero programming statuses even where the inspected SDK marks them successful. BLE diagnostic sessions now require ordered relay ACKs and stop on unexpected queued replies, duplicate ACKs, partial frame boundaries and receive queue overflow. The exact known role-0 battery notification is ignored during other diagnostic queries; empty chunks contain no protocol evidence. A delayed indistinguishable reply can still be ambiguous. New live hardware regression is required; no new outbound permission.


### Consolidated retained-evidence qualification (0.60.0)

`python -m airreps ex1562-lab BullSuper.apk ORIGINAL.zip LEFT_153.bin RIGHT_153.bin --bundle DIAGNOSTIC_DIRECTORY` adds sealed diagnostic-bundle inspection and combined preflight to the existing offline laboratory. Use original catalog firmware filenames. The bundle must be complete and its file hashes and raw/decoded evidence must agree. The candidate digests must agree between checks. The qualification summary uses at least three retained link cycles and combines their role-0 battery observations with the information samples (80% advisory minimum, five percentage points maximum spread). These are conservative project policies, not validated physical thresholds. Changed destination patterns, insufficient cycles, inconsistent samples or failed preflight result in nonzero exit status; malformed or incomplete evidence is rejected. Without `--bundle` the laboratory retains its prior offline-only behavior. `--self-test` accepts no file inputs. Neither a clean result nor synthetic success establishes freshness, authenticity, physical power, an upgrade path, activation, or recovery. The per-query BLE timeout now covers write and response together; subscription and cleanup have separate limits, and cooperative cancellation is not a hard OS-level deadline.


### Activation laboratory and post-event review (0.61.0)

The existing `ex1562-lab --self-test` also checks the CRC table digests and 261 one-shot vectors and runs 120 hypothetical activation interruption cases. File-backed runs validate 86 method bodies. The phase model does not transmit commit or reset, and a completed synthetic prefix is not a device acknowledgement. A synthetic complete transfer with unresolved filesystem need is not eligible for the hypothetical commit phase. A separate reset test requires the nominal synthetic commit in this harness; this is a project test prerequisite, not proof of actual SDK phase order.

`python -m airreps recovery-review BASELINE_BUNDLE FIRST_PROBE.json SECOND_PROBE.json` compares two complete retained probes from separately collected read-only sessions with the sealed .23 baseline. Optional `--expected-version` is an exact independently established installed-version label, not a filename-derived guess. Different roles are permitted between captures; changed identity metadata, inconsistent observations, mixed version labels and changed partition layouts are flagged. Incomplete or modified decoded evidence is rejected. Distinct files do not prove independent acquisition. An exit status of zero indicates consistent original or explicitly expected version labels only, not successful activation, physical identity, image integrity, or a recovery path. No restore is implemented. Keep raw reports private.


### Source-only qualification (0.62.0)

`python -m airreps ex1562-lab --source-only BullSuper.apk` validates the exact pinned APK and primary DEX, 95 method signature/body digests and 61 queue offer sites without needing the original archive, candidate packages or a diagnostic bundle. It reports static framing, storage and activation observations. The inspected AB1562 stage uses ordinary RacePacket.getRaw; the shared alternate FOTA-mode serializer is not used by that particular stage method. This is not a live trace or a qualified wire implementation. The full file-backed laboratory remains required for candidate and backup checks. `probe` now reports `probe_complete` and returns nonzero on incomplete collection while retaining the partial JSON; do not proceed to recovery-review or preflight on incomplete output.


### Modern control fixture codec and recovery byte comparison (0.63.0)

`ex1562-lab --source-only BullSuper.apk` now validates 112 method signature/body pins, including 17 newly inspected control generators and constructors. The integrated lab serializes seven nominal dual firmware control request fixtures for both routes, compares twelve shared requests with legacy fixtures and records validated digests per modeled control stage. This uses one hypothetical FF recipient, storage type 0 and the observed nominal dual transfer state branch; not the two-record general diagnostic reply. Every fixture is rejected by the central read-only outbound policy. Response bodies, relay acknowledgement order for mutation, actual selected storage/recipient and live effects are unverified. No live updater or reset API.

For a pair still reporting the original .23 version, `recovery-review BASELINE_BUNDLE FIRST_PROBE.json SECOND_PROBE.json --original-archive ORIGINAL.zip --observed-archive OBSERVED.zip` additionally compares all eight target sections in two distinct archives, each validated by the existing original archive loader. The first archive must match the baseline bundle identity reference. The second must come from a separately collected fresh complete backup, not reused checkpoints; file equality or distinct filenames alone cannot prove freshness. A mismatch yields a nonzero status. The archive format covers 2,056,192 bytes per side, not full flash; the comparison does not restore data. No candidate-version archive support or demonstrated recovery transport.


### Modern response fixtures (0.64.0)

`ex1562-lab --source-only BullSuper.apk` verifies 123 pinned method bodies and 61 queue offer sites. `ex1562-lab --self-test` additionally exercises 4096 synthetic status contexts across eight response profiles and two hypothetical routes. The new offline erase fixture assumes one aligned synthetic workspace sector and one FF/storage-0 record. Address offsets, command IDs and response types derive from selected BullSuper methods; exact minimal response lengths, reserved bytes and ordered relay ACKs are conservative fixture assumptions, not actual modern S505 captures. SDK status 0xd0/0xd1 is classified as SDK success but rejected as confirmation by this stricter laboratory; commit 0x15 is classified battery low. No reset response profile is asserted. The full file-backed laboratory reports modern control and response evidence and exercises the existing simulated memory, never sending frames. This does not qualify a live update or recovery.


### Stateful virtual transaction (0.65.0)

The existing `python -m airreps ex1562-lab --self-test` now includes a 296-case virtual transaction fault matrix. The virtual pair has separate in-memory workspaces and checks fixture requests against its own state and bytes. The host checks replies and exact padded readback before proceeding. Loss before/after a modeled apply is indistinguishable in host evidence; the separate virtual oracle exists only for tests. No external transport can be passed to this harness. The file-backed laboratory also runs nominal virtual transactions using the pinned packages and synthetic erased workspaces for both hypothetical role mappings. Commit is an optional virtual phase, not a real activation. A filesystem requirement blocks the virtual commit; reset, restore, actual diagnostic stage wire exchanges and actual firmware behavior remain unmodeled. No live send, retry or resume.


### Durable virtual journal and abstract recovery (0.66.0)

`python -m airreps ex1562-lab --self-test --journal-dir virtual-journals` runs the existing synthetic laboratory and retains two nominal virtual journals in a new directory (one for each Agent mapping). Without `--journal-dir`, the crash matrix uses temporary journals. The same option works with the full file-backed laboratory, not `--source-only`. No Bluetooth communication occurs. Existing directories are rejected.

Inspect a retained journal without running or resuming any transaction:

```sh
python -m airreps ex1562-lab --inspect-journal virtual-journals/agent-left.jsonl
```

Optionally supply `--expected-head SHA256` from an independently retained final report. A valid complete suffix removed from a journal cannot be detected by the chain alone; a missing terminal record still requires review. Interrupted/failed evidence and filesystem-blocked commit yield nonzero inspection exit status. Even a complete journal proves only the modeled exchange sequence, not actual device effects or readiness. Local file mode 0600, directory mode 0700, exclusive creation, flush/fsync per record and directory fsync where supported; local filesystem durability depends on the operating system and storage. SHA-256 chaining is not authentication. The virtual recovery matrix assumes a hypothetical boot rule and an independent direct-memory restore primitive; the original synthetic installed images are separate from staged bytes. No physical reset, bootloader, real restore, or firmware write route is provided.


### Offline qualification milestone (0.67.0)

The combined preflight now flags disagreements between the two reported installed versions, FOTA states or partition layouts even when the per-side reports agree. These are conservative observation checks, not decoded FOTA readiness semantics. Journaled virtual runs additionally regenerate their expected exchange plan from the exact supplied package and snapshot bytes and compare it against the retained journal. Standalone `--inspect-journal` still has no original input bytes and therefore cannot claim input-plan verification; the optional expected head is only an external digest check. The release audit tests minimal frames for every 16-bit command ID on both routes, rejects the implemented mutation fixtures and exercises full workspace bounds. These finite tests are not a security proof for arbitrary payloads or firmware behavior. See the consolidated hardware checklist before using the device. The offline milestone does not enable live updates, reset or restore.
