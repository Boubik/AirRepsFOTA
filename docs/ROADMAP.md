# Roadmap

## Completed or observed

- [x] Package inspection and internal integrity checks.
- [x] Native BLE diagnostics, Agent/Partner routing and identity verification.
- [x] Fixed-page reads and identity-sector backups on both sides.
- [x] Resumable checkpoint backup and bounded reconnect; resume observed on real hardware.
- [x] Offline target-coverage audit implementation.
- [x] Experimental battery role-0 query implementation.

## Next

- [x] Complete .153 target-section backup on the tested pair.
- [x] Run independent candidate audit and private export (observed for .153).
- [x] Implement bounded multi-page benchmark and adaptive BLE connection timeout.
- [x] Verify early-exit scan and larger read sizes on the identity sector of both earbuds.
- [x] Implement default 4 KiB backup reads with per-session cross-check and 256-byte opt-out.
- [x] Implement separate 8–32 KiB benchmark against verified checkpoints.
- [ ] Investigate 8 KiB timeouts with partial-page diagnostics; larger sizes untested.
- [x] Implement default grouped backup and interactive device selection.
- [x] Verify grouped backup on hardware (partial coverage; not a completed backup).
- [ ] Verify extended fast backup and optional audio activity on hardware.
- [x] Implement unified read-only FOTA information collector.
- [x] Verify destination and direct/relayed role-0 battery queries over BLE on tested hardware.
- [ ] Establish battery mapping, charging/case telemetry and any documented keep-awake behavior.
- [ ] Corroborate TWS FOTA transaction semantics and upgrade path (see [research ledger](FOTA_RESEARCH.md)).
- [ ] Establish a real recovery mechanism.
- [x] Build an offline legacy SDK simulator (synthetic; live applicability unverified).
- [x] Add synthetic transaction journals, reconciliation and read-only outbound policy.
- [x] Add diagnostic bundles, combined preflight and offline capture analysis.
- [x] Add explicit-handle HCI UART import and diagnostic profile correlation.
- [x] Add static APK inventory and class comparison.
- [ ] Validate modern SDK method behavior and a real matching TWS update trace.
- [ ] Hardware regression of post-backup diagnostics and experimental workspace queries.
- [ ] Review power, transport, integrity and rollback gates before enabling any write operation.

No flash update is enabled. A complete target-section backup is not a restorable full image.

## Convergence plan (0.57.0)

The goal is a bounded, evidence-driven completion path rather than more standalone research commands. The read-only tool and the synthetic update laboratory are distinct deliverables.

1. **Offline qualification:** integrated Ex1562 laboratory, exact APK/method/offer pins, original archive and .153 candidate checks are implemented. Require CI success and a local file-backed run on the retained private inputs. Remaining protocol work: compare the actual BullSuper serialization, response matching and integrity semantics with the legacy simulator; distinguish a complete transfer from activation. Do not infer compatibility from the model.
2. **Read-only hardware qualification:** run the existing hardware regression checklist, verify reference binding, workspace queries, role changes and actual battery/power observations. RFCOMM is optional; BLE remains the known transport. No update or deliberate interruption of an actual update.
3. **Update qualification:** require model-specific evidence of the upgrade path, packet profiles, filesystem requirements, activation and post-reset version/identity verification, plus a demonstrated independent recovery route. A target-section archive is not that route. Until these are established, keep every mutating command blocked. If these cannot be established, finish as a read-only diagnostic/backup tool with an offline laboratory, not an advertised live updater.


## Qualification consolidation (0.60.0)

- [x] Integrate retained diagnostic bundle validation, original archive and candidate preflight with the existing Ex1562 offline laboratory; aggregate link observations and conservative advisory thresholds.
- [x] Use a shared diagnostic write/response timeout and fail closed on late ambiguous notification evidence.
- [ ] Run file-backed qualification using the exact private APK, .153 packages, backup archive and a new complete three-cycle diagnostic bundle. The test fixture path is not proof that the actual private inputs pass.
- [ ] Establish modern S505 program/integrity response semantics, filesystem requirements, activation/post-reset checks and an independent recovery mechanism before implementing a live update route.

Do not add further research commands solely to increase coverage counts. Prioritize actual evidence and the existing integrated report. No mutating command is enabled.


## Stateful test transport (0.65.0)

- [x] Implement in-memory virtual pair with independent memory/state, host reply validation and readback, optional synthetic commit, and fail-closed transaction behavior.
- [x] Integrate the virtual fault matrix into ex1562-lab self-test and nominal file-backed qualification.
- [x] Add durable transaction evidence and simulate post-event recovery/reconciliation without inventing a reset response or hardware restore path.
- [ ] Verify exact private APK/package/archive inputs and actual read-only hardware diagnostics; independent recovery and real update compatibility remain open. No live mutation route is enabled.


## Durable test transaction and abstract recovery (0.66.0)

- [x] Add write-ahead virtual exchange journal with durable begin/confirmation records, bounded inspection and optional external head validation.
- [x] Model crashes before apply, after apply and after confirmation (108 cases); reject incomplete or ambiguous outcomes rather than retrying.
- [x] Model separate installed images and abstract boot/restore (30 cases), explicitly assuming independent restoration. No actual reset response or hardware restore implementation.
- [x] Final offline integration and audit: automated laboratory regression, boundary/qualification checks, minimal-frame outbound allowlist sweep, and consolidated read-only hardware checklist. Exact private input run remains pending.
- [ ] Real hardware qualification: exact private input run, read-only S505 regression and independent recovery evidence. Actual updater remains unqualified; do not enable mutations on the basis of synthetic results.


## Offline development milestone (0.67.0)

The read-only tool and virtual update laboratory are the completed scope of this preview, subject to the private-input and hardware regression. Freeze feature-count-driven simulation expansion. Next: use the consolidated 0.67.0 checklist to gather actual evidence, resolve source pin mismatches if any, and establish update compatibility and independent recovery before considering live mutation. Do not interpret the virtual updater as the missing real transport or the abstract restoration primitive as a bootloader implementation. No promise of a successful live update on this specific pair.


## Hardware evidence to candidate review (0.68.0)

- [x] Operator reported two matching .23 target-section archives and complete 56-window repeated 64 KiB historical digest map. Integrate retained reports and checkpoints into candidate-specific SHA-256 expectations and conditional erase/program estimates (`workspace-review`). No fresh-snapshot or live skip authorization.
- [x] Compare actual retained updater capture frames to SDK-derived fixtures (`update-trace`), including missing/overlapping exchanges, nonzero status and reset ambiguity. Optional source pin review; no actual update capture supplied yet. Existing synthetic tests are not hardware evidence.
- [ ] Obtain matching original updater trace and a verified independent recovery route; determine actual program/erase/control response profiles, power/state semantics, filesystem requirements and upgrade compatibility. Verify activation using post-event device identity/version observations. Never equate commit ACK or staged digest equality with successful boot. No live mutation, automatic retry of ambiguous operations or firmware restore is enabled.
