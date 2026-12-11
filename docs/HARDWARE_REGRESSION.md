# Pending S505 hardware regression checklist

Run only when the physical pair is available. All commands below are read-only
with respect to the earbuds. Do not attempt an update, restore, unlock, erase
or commit. Keep the existing identity reference, 501-block backup and original
section archive unchanged. Stop concurrent BLE tools and use the same backup
directory for guarded commands. Keep diagnostic outputs and identity digests
private; do not commit them to Git.

## 1. Local sanity check (no earbuds)

```sh
python -m airreps --version
python -m unittest discover -s tests -v
python -m airreps link-check --help
python -m airreps combined-preflight --help
```

Private fixture tests may skip if the original packages are not present.
The outbound policy tests must pass. No firmware update CLI is provided.

## 2. Baseline read-only connection

Use the existing paired device address and reference/output directories. Keep
the case configuration and audio pairing consistent with earlier successful
runs. Open the case during scan if needed. Run sequentially, not in parallel.
Create a private diagnostic directory (choose a new name):

```sh
umask 077
mkdir diagnostics-043
python -m airreps backup --check-only --address YOUR_DEVICE_ID
python -m airreps probe --address YOUR_DEVICE_ID > diagnostics-043/probe.json
python -m airreps fota-info --address YOUR_DEVICE_ID > diagnostics-043/info.json
python -m airreps link-check --address YOUR_DEVICE_ID --cycles 3 > diagnostics-043/link.json
```

Use explicit `--reference` and `--out` for a nondefault backup location.
Check the exit status after every command; stop the sequence after an
unexpected error. Check that both sides still report 31.6.505.23, the
reference binding passes, the new outbound policy accepts legacy reads,
and the single-session observation completes all requested cycles. Agent and
Partner may swap between sessions; never assume they map to left/right.
The role-0 percentages do not establish physical battery mapping.

## 3. Experimental workspace diagnostics (separate runs)

Only after baseline success:

```sh
python -m airreps fota-info --address YOUR_DEVICE_ID --workspace > diagnostics-043/workspace.json
python -m airreps fota-info --address YOUR_DEVICE_ID --workspace-hash > diagnostics-043/hash.json
```

A failure is valuable evidence; stop and retain the phase/error. Do not
retry an unknown response by constructing arbitrary requests. The status
bitmap and hash commands are experimental; no erase or program is requested.
Do not infer workspace readiness from the bitmap or a single hash.

## 4. Offline combined preflight

Use the existing verified original-sections ZIP and the unchanged, original
catalog firmware filenames (replace the placeholders):

```sh
python -m airreps combined-preflight diagnostics-043/probe.json diagnostics-043/info.json ORIGINAL_ARCHIVE.zip LEFT_153.bin RIGHT_153.bin > diagnostics-043/preflight-153.json
```

The archive covers .153 target sections only. The .190 pair may be assessed
separately to report uncovered target ranges; do not treat a successful
package hash check as backup coverage or permission to flash. Even a clean
offline report must return flash_allowed=false. Do not repeat backup reads
solely because of this checklist.

## Record for later review

Record the AirRepsFOTA version, Python/OS version, whether the case was open
or charging, and the exact command that first failed if any. Keep output
JSON and stderr locally. Before sharing logs, remove device addresses,
identity hashes and private metadata unless specifically necessary. Preserve
the originals locally for offline preflight. A successful run establishes
observations only; no update, recovery, physical power readiness or future
link stability is verified.


## Consolidated option (0.44.0 and newer)

After the baseline `backup --check-only` succeeds, the separate probe/info/link commands above can be replaced by a single guarded session:

```sh
python -m airreps diagnostic-bundle diagnostics-044 --address YOUR_DEVICE_ID --cycles 3
python -m airreps diagnostic-inspect diagnostics-044
```

Use a new destination each time; use the same existing reference and backup paths. The resulting `probe.json` and `info.json` can be used with combined-preflight. Stop on an incomplete bundle and preserve it locally. Optional workspace experiments remain explicitly opt-in; do not enable them for the first baseline. Compare two successful captures with `python -m airreps diagnostic-compare diagnostics-044 diagnostics-045` (the names are examples, not mandatory versions). Raw reports contain private identity fields. Do not upload them unredacted. No firmware writes or recovery are authorized.


## Consolidated qualification (0.60.0)

First, run without hardware:

```sh
python -m airreps --version
python -m unittest discover -s tests -v
python -m airreps ex1562-lab --self-test
```

When the pair is available, run `backup --check-only` and then `diagnostic-bundle` with three cycles as above. Stop on error. After a complete bundle, run the offline qualification using retained private inputs and the original firmware filenames:

```sh
python -m airreps ex1562-lab BullSuper.apk ORIGINAL_ARCHIVE.zip LEFT_153.bin RIGHT_153.bin --bundle diagnostics-044 > qualification-060.json
```

This combines the pinned source, candidate/backup cross-check and synthetic laboratory with sealed retained diagnostics. The JSON qualification summary reports observation blockers. A nonzero exit means a failed check or inconsistent observations; preserve stderr and the report. A zero exit is NOT permission to flash. The reference archive is not a verified recovery image. All command examples remain read-only toward the earbuds, and no actual update is part of this checklist. The stricter shared query deadline and late-notification checks require real-hardware regression; do not compensate by blindly retrying a failed query.


## Post-event read-only review (0.61.0)

Only collect these observations when the device responds normally to existing diagnostics. Do not create an actual interrupted update just to exercise recovery. The original .23 diagnostic bundle remains the baseline. Obtain two separate read-only `probe` reports sequentially, with no concurrent BLE applications, retaining the original files privately. Use `--attempts 1` for these observations, and stop on incomplete output or errors:

```sh
umask 077
python -m airreps probe --address YOUR_DEVICE_ID --attempts 1 > after-1.json
python -m airreps probe --address YOUR_DEVICE_ID --attempts 1 > after-2.json
python -m airreps recovery-review ORIGINAL_BASELINE_BUNDLE after-1.json after-2.json
```

These commands can also be tested on the unchanged pair; expect consistent original version labels if the reported metadata/layout/state remain consistent. An absent peer or unresponsive device is an unresolved observation, not a reason to try arbitrary reset or bootloader requests. No recovery or firmware update command is authorized. Do not supply a guessed candidate version label. Different captures alone do not prove physical pair identity or freshness.


## Source-only precheck (0.62.0)

Run `python -m airreps ex1562-lab --source-only BullSuper.apk` locally with the exact private research APK before the file-backed qualification. This validates the repository parser's source pins without needing any of the original firmware inputs. It is not an update or a recovery test. As of 0.62.0, an incomplete `probe` has a nonzero exit status and preserves its JSON output; retain it and stop the checklist on failure. Do not use a guessed header, device reset, or a firmware write to test the static findings.


## Original section re-observation (0.63.0)

The optional `recovery-review` archive comparison is for the unchanged or again-reporting-.23 pair only. For a future separate observation, use a new reference and new backup checkpoint directory, never reuse the original checkpoints as fresh evidence. Audit/export the complete .153 target coverage with the original pinned candidate pair, then compare the newly exported ZIP with the original ZIP using `--original-archive` and `--observed-archive`. Preserve both archives and stop on any mismatch. This is a read-only byte comparison, not an instruction to perform a recovery or intentionally interrupt an update. No independent recovery route has been demonstrated.


## 0.67.0 first regression after the offline milestone

This is the recommended consolidated path. All actual device operations are read-only. Do not run an update, deliberately interrupt firmware, or send a guessed recovery request. No need to repeat the original 501-block backup. Use the same existing reference and checkpoint directories and original .153 catalog filenames. Keep them private and unchanged. Start from a clean checkout of the intended version. Commands are POSIX shell examples; substitute real paths and address first. Stop at the first nonzero exit status (the JSON/stderr are evidence, not permission to retry). Run each stage separately.

**A — Offline, no connection needed**

```sh
python -m airreps --version
python -m unittest discover -s tests -v
umask 077
python -m airreps ex1562-lab --self-test --journal-dir virtual-067 > self-test-067.json
python -m airreps ex1562-lab --source-only BullSuper.apk > source-067.json
```

`virtual-067` must be new. Expected: version 0.67.0, passing tests (private-input tests may skip), successful virtual results and 123 source body pins plus 61 queue sites. Source-only uses the exact original APK. If any pin mismatches, retain the failure; do not bypass it. If candidate packages and archive are available, run the full offline lab before hardware as well:

```sh
python -m airreps ex1562-lab BullSuper.apk ORIGINAL_ARCHIVE.zip LEFT_153.bin RIGHT_153.bin > offline-067.json
```

**B — Read-only pair binding and sealed observation**

Use an awake Mac, previously successful case arrangement, both earbuds charged, no concurrent Bluetooth tools or phone applications. Use the original reference and checkpoint paths explicitly if nondefault. Replace the example address and filenames. Do not use the optional workspace experiments initially.

```sh
python -m airreps backup --check-only --address YOUR_DEVICE_ID --reconnects 0 --connect-attempts 1
python -m airreps diagnostic-bundle diagnostics-067 --address YOUR_DEVICE_ID --cycles 3
python -m airreps diagnostic-inspect diagnostics-067
```

Expected: original .23 on both sides, successful reference binding, complete sealed bundle and three link cycles. Roles may swap between sessions; the role-0 telemetry is not established physical battery measurement. Retain errors rather than blindly retrying. Do not compare an incomplete bundle as if complete.

**C — Offline combined report using the actual retained inputs**

```sh
python -m airreps ex1562-lab BullSuper.apk ORIGINAL_ARCHIVE.zip LEFT_153.bin RIGHT_153.bin --bundle diagnostics-067 > qualification-067.json
```

Expected: complete source check, candidate and archive coverage checks, synthetic nominal completion and no observation blockers. Paired FOTA state/layout disagreement is now an observation blocker. Even a successful result has flash_allowed=false, and does not establish snapshot freshness, physical power, vendor authenticity, actual update compatibility or recovery. Optional original-section re-observation and separate experimental workspace queries are not prerequisites for this first regression. Preserve local raw evidence; share only the relevant error and redacted summary unless further raw analysis is required.

**D — Stop here.** An actual update or restore is not part of this release. The missing evidence is a matching S505 update trace/verified protocol semantics (including filesystem and activation), and an independent demonstrated recovery path. A read-only regression alone does not remove these blockers.


## 0.67.1 convenient staged runner

From the repository root with the existing Python environment active:

```sh
bash scripts/first-regression.sh offline run-0671 [BullSuper.apk]
bash scripts/first-regression.sh hardware run-0671 ADDRESS REFERENCE BACKUP_DIR
bash scripts/first-regression.sh qualify run-0671 BullSuper.apk ORIGINAL.zip LEFT.bin RIGHT.bin
```

Square brackets indicate the optional offline APK argument; omit brackets in an actual command. Use the same new run directory throughout. If the APK is missing, the offline stage can run without it; qualification requires the exact pinned APK and all private input files. Each stage captures stdout and stderr separately and creates an `ok` marker only on successful exit of every command in that stage. This is a convenience runner, not an evidence authenticator: existing markers are not proof of actual device state. Do not manually fabricate them. A failed stage stops before subsequent commands; use a new run directory for a deliberate fresh run after review. The hardware phase runs the existing check-only backup with no reconnects and a three-cycle diagnostic bundle, not a full backup or update. Keep all logs private and share only necessary redacted output. No automatic upload, reset or recovery.


### 0.67.2 private fixture discovery fix

For local unit tests with the original catalog files, set `export FOTA_FIXTURES="$HOME/Downloads/AirFirmwareDL"` (adjust to the actual root). Test fixture lookup uses exact S505 filenames and prefers the catalog version subdirectory. It no longer matches arbitrary model suffixes or scans all of Downloads by default. Missing fixtures are skipped, but the explicitly selected firmware and archive must still pass the file-backed qualification. On the reported 0.67.1 run (484 tests), four legacy firmware tests failed because the selected paths did not satisfy the expected S505 filename and side checks. Other offline tests passed or skipped; no hardware commands ran. After pulling the fix, use a new RUN directory and repeat the offline stage; do not create phase success markers manually.


### 0.67.3 live progress and connection fallback

The runner now streams stderr to the terminal while preserving separate stdout JSON and stderr log files. Use `bash scripts/first-regression.sh --verbose hardware RUN_DIR ADDRESS REFERENCE BACKUP_DIR` for detailed BLE logs; without `--verbose`, normal progress remains visible. Keep both earbuds in the open, unplugged case and audio connected to the Mac throughout the test; do not repeatedly move the lid during a session. The runner allows two connection attempts before any diagnostic query, alternating scoped and full discovery, but no reconnect/retry after entering the diagnostic session. `probe --verbose` is an alias for `--debug`; use `python -m airreps probe ... > probe.stdout 2> >(tee probe.stderr >&2)` in bash/zsh to see progress and retain JSON separately. Standalone diagnostic-bundle supports `--verbose` and `--connect-attempts` (default 1). Preserve failed hardware directories by renaming them before repeating the hardware stage after review; never fabricate success markers. Existing valid offline reports may be retained when applying this logging-only fix. The reported macOS run verified all 486 tests, 123 source pins, 61 queue sites and the full file-backed virtual qualification (two 10,838-exchange virtual commits); actual read-only probe reached right Agent identity but Partner relay returned 0xff. This does not establish the exact cause of relay rejection or live update readiness.


### 0.67.4 experimental workspace diagnostics

Charge the case and buds before testing; role-0 battery samples do not establish case charge. First run a normal `fota-info` without experimental flags. Stop if readiness or reference binding fails. If it passes, run `fota-info --workspace-hash --verbose --reconnects 0` with the existing reference/checkpoint paths and capture stdout JSON and stderr separately. A prior bitmap timeout does not preclude independent hash calibration. Do not run concurrent BLE clients. The hash calibration is limited to the known backed-up sector at 0x15000; only if it matches does the existing experiment sample the first workspace sector. The new logging reports GATT acknowledgement separately from RACE response and includes frame counts on timeout. GATT acknowledgement is not proof that the firmware implemented a RACE command. Raw verbose logs can contain identifiers; keep private. Stop after a failed experimental query. No new live commands, writes or recovery implementation.


### 0.67.5 compact hash progress

A powered-off or unavailable adapter reported by the typed Bleak exception now stops immediately with an instruction, without connection or guarded reconnect retries. Normal fota-info shows stage progress including Hash 1/6 through Hash 6/6 and a final identity check; --verbose still shows raw diagnostic packets. All ten sample-specific pair bindings and the separate final binding remain. Use direct stdout redirection (rather than piping JSON through tee) with live stderr to avoid a broken stdout pipe on Ctrl-C. After the command returns, inspect the JSON file. Reported hardware evidence: both backed-up sector calibrations passed and all four first-workspace-sector hashes matched SHA-256 of 4096 FF bytes. The operator interrupted during the last sample's post-hash binding; the completed JSON is still needed. Later baseline passed; no full-workspace or independent readback proof. Only rerun the finite hash sample, not the backup.


### 0.67.6 fixed 16 KiB hash experiment

The complete 0.67.5 hardware report confirms both 4 KiB calibration hashes, repeated first-workspace-sector hashes equal to FF, and final reference binding. The next experiment is `python -m airreps fota-info --address ADDRESS --reference REFERENCE --out BACKUP_DIR --workspace-hash-range --timeout 20 --reconnects 0`. Keep both earbuds awake and the case charged. This is an explicit separate experiment; do not combine with --workspace or --workspace-hash. Four verified backup checkpoints at 0x15000 through 0x18000 are concatenated in address order and freshly read to calibrate the 16 KiB device hash before two equal-sized workspace samples per side at 0x244000. Six hash requests, ten pair bindings and final binding; no arbitrary ranges or firmware mutations. Stop on any failure. A successful report with sampled_length=16384 and matches_erased_digest=true would establish only the digest evidence for the first four workspace sectors on each side, not complete workspace contents, independent readback, actual activation or recovery. Full-range hash remains disallowed pending further evidence.


### 0.67.7 64 KiB and bounded workspace map

First run `fota-info --workspace-hash-64k --reconnects 0` with the existing reference and backup paths. Calibration validates 16 checkpoints from 0x15000, rereads them in four existing 16 KiB read passes with identity binding between passes, then compares the exact 64 KiB device digest and samples the first workspace window twice on each side. If this completes successfully on both sides, run `fota-info --workspace-hash-map --reconnects 0` separately. The map repeats same-session calibration and then measures 27 additional windows per side, twice each, with three identity bindings per additional window. Total 114 hash queries including calibration; progress counts 54 additional window pairs. The final window overlaps the previous one by 20 KiB and ends at the reported workspace boundary. No arbitrary ranges, no hash of the entire 1.8 MB in one request, and no expanded storage reads. Stop on a failure; do not resume from partial observations. A complete map whose every window matches the erased digest is strong hash evidence for the entire reported workspace but does not independently read its raw bytes, establish an atomic snapshot, or prove actual erase, programming, activation or recovery. The reported 0.67.6 run completed both 16 KiB calibrations and repeated erased-digest samples with final binding. All flash mutation remains prohibited.


### 0.67.8 bounded historical map batches

The 64 KiB experiment passed on both earbuds. Two long maps disconnected 157 and 158 seconds after BLE connection, despite successful hashes. Use `fota-info --workspace-hash-map --workspace-map-batch 6 --reconnects 0` with the same reference and existing backup paths. This creates a private `workspace-map-v1/observations.json` subdirectory under the selected backup directory, protected by its existing advisory lock. Backup bytes and manifests remain unchanged. Repeat the identical command to collect up to six new additional windows per invocation, plus the first two anchors from fresh same-session calibration. Windows are interleaved by side; current roles can swap. Each saved row follows two equal digests and successful post-window binding. A failed or interrupted operation leaves earlier rows intact; an unfinished window must be reread. State, identity, layout, firmware, or changed anchor rejects reuse. To deliberately start over, archive the entire workspace-map-v1 directory while no operation is active. Old text logs are not imported as checkpoints. A complete historical map is 56 windows, with 1,814,528 covered bytes per side; nine successful batches of six additional windows suffice from empty progress. The final report marks `current_session_final_binding_verified` separately from historical coverage. `information_complete=true` indicates a successful requested batch, not necessarily the whole map; inspect `digest_coverage_complete`. Historical observations do not certify fresh contents of all windows at once, independent raw readback or recovery. No write or activation authorization. Stop on failures and retain logs.


### 0.67.9 configurable batch size

The optional `--workspace-map-batch [N]` now accepts 1–14 additional windows, with 10 when the flag is supplied without a number. The flag remains opt-in; omitting it entirely retains single-session map behavior. Use 14 for fewer calibration sessions, or 6–10 if connection stability is poor. From empty progress, the two calibration anchors plus batches of 14, 14, 14 and 12 cover all 56 windows. A larger batch may disconnect before its end; completed checkpoints remain intact. The user's 0.67.8 run already saved 56/56 windows and completed final binding; do not repeat it solely to test a bigger batch. Review `workspace_hash_map` in the final JSON, especially `all_windows_match_erased_digest`, `digest_coverage_complete`, and `covered_bytes_per_side`. All historical/freshness and write restrictions remain unchanged.

### Completed S505 historical map — reported 2026-12-12 (v0.67.8)

Operator's final JSON confirms both sides on 31.6.505.23, 56/56 repeated 64 KiB windows over nine contributing sessions, 1,814,528 distinct bytes per side covering [0x244000, 0x3ff000), every observed digest matching SHA-256 of 65,536 FF bytes, and successful final binding in the last session. Both calibration ranges matched the backup and fresh storage reads. The report explicitly sets digest_coverage_complete and all_windows_repeat_match true, but atomic_snapshot_verified, live_freshness_verified, checkpoint_authenticity_verified, workspace_independent_readback_verified, resume_verified and flash_allowed false. No claim of current full-workspace blankness or independent raw readback. This completes the planned historical read-only map experiment; no need to repeat it to qualify batch size. Retain the original JSON, observations file and both original-section backups privately. Remaining qualification needs actual matching updater transaction evidence, including program/response semantics, integrity, activation and recovery, plus approved upgrade path and physical power/state semantics. No additional live flash authorization follows from the map.


### 0.68.0 review retained evidence without Bluetooth

Run `python -m airreps workspace-review MAP_REPORT BACKUP_DIR/workspace-map-v1 ORIGINAL_ARCHIVE SECOND_ARCHIVE LEFT_PACKAGE RIGHT_PACKAGE`. The command recomputes map summary from checksummed local checkpoint observations, binds to archive identity pages, compares two distinct original archives, validates the pinned .153 candidate, and derives expected SHA-256 for each window from package bytes padded to sectors and then FF for the comparison tail. It estimates program pages only for historically erased nonmatching package sectors. Matching digest alone does not establish fresh contents, allow a skip, or prove actual program/commit/recovery. No BLE connection. Retain the output privately.

For an existing updater capture, `python -m airreps update-trace CAPTURE.jsonl --apk BullSuper.apk` checks exact source pins and compares ordered frames from one connection. Alternatively use Android HCI UART btsnoop with explicit `--connection HANDLE --tx-handle HANDLE --rx-handle HANDLE`; verify selection against characteristic UUIDs independently. It reports fixture profile matches, not actual device effects or authenticated capture provenance. Pipelining is not supported: overlapping requests, mismatches, missing responses, nonzero status and reset outcomes require review. No request replay. Do not run an unqualified update just to produce a trace; obtain an existing matching capture or use a sacrificial unit with established independent recovery. A commit response, even zero, does not prove successful boot. No .23 recovery package or independent restore route has been established.


### 0.68.1 candidate program payload comparison

Operator's real 0.68.0 review passed all retained consistency checks for V310.6.505.153: 1,388,928 package bytes, 1,392,640 padded bytes, 340 package sectors, 5,412 nonblank pages and 28 blank pages per side; 103 sectors outside the padded package. This is a conditional estimate from the historical erased map, not a permission to omit erase or other SDK stages. No further blanket read-only scans needed for this milestone.

For a retained matching updater RACE JSONL capture, add `--left LEFT_PACKAGE --right RIGHT_PACKAGE --agent-side right` to `update-trace` if right was independently identified as Agent in that connection. For btsnoop also supply the existing three selectors. Inspect `candidate_payload_comparison`: expected/matching/missing nonblank pages, mismatches, duplicate requests and zero-status fixture replies. Counts reflect decoded requests in the selected capture, not physical writes or verified route mapping. A full capture is still needed for actual protocol comparison. Do not initiate an update of the only working pair solely to obtain a capture; seek existing evidence or a test pair with independent restore capability. No live changes.


### 0.68.2 find existing capture handles

`capture.jsonl` in earlier examples is a placeholder for a genuine retained capture, not a generated file. Search existing private capture files first. `python -m airreps capture-survey PATH` accepts a standard Android btsnoop HCI UART log or Android bugreport ZIP containing supported btsnoop log members. It reports candidate connection, TX and RX handles and whether matching characteristic UUID declarations were observed. Cached discovery may yield only heuristic candidates. Multiple epochs must be isolated before the existing update-trace command; do not assume a physical Agent side from ATT handles. If a suitable capture exists, use its actual path with `update-trace` and the explicit selectors. A read-only Android capture of app connection and firmware availability can qualify discovery but cannot prove erase/program/commit. To collect one, enable Android Developer options and Bluetooth HCI snoop logging (full, if offered), restart Bluetooth, connect the earbuds and open the app without initiating an update, then collect `adb bugreport` or the device's built-in bug report. See https://source.android.com/docs/core/connect/bluetooth/verifying_debugging . Keep the full bugreport private; it may contain unrelated sensitive data. Disable snoop logging afterwards. A real matching updater trace and independent recovery route remain necessary for live update qualification. Do not initiate an update on the only working pair merely to produce evidence.
