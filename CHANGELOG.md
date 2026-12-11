# Changelog

Development previews only. No version listed here implements a verified firmware update or recovery path. Versions are project versions, not earbud firmware versions. Dates for public commits are UTC.

## 0.68.2

- Add `capture-survey` to discover candidate RACE ATT handle pairs from existing Android btsnoop logs or bugreport ZIP members. Distinguish matching characteristic UUID declarations from recognizable frame heuristics; flag reused connection handles and never select a route automatically. Refactor ATT reassembly for per-connection epochs while preserving explicit selection for trace review. Three additional regression tests. No live commands or capture generation.

## 0.68.1

- Extend offline `update-trace` with optional `--left`, `--right`, `--agent-side` candidate payload comparison. Hash each decoded program page and compare address and digest against pinned .153 package bytes. Count distinct/missing nonblank pages, duplicates, mismatches and matching zero-status fixture replies separately. Explicit assumed Agent routing; no device readback or write authorization. Two additional regression tests.
- Operator's real 0.68.0 workspace review passed: both original archives match, map/checkpoint consistent, 340 historically erased nonmatching package sectors and 5,412 nonblank pages per side; 103 sectors beyond padded package. Actual capture and independent recovery still missing.

## 0.68.0

- Add `workspace-review`: offline cross-check of complete historical digest JSON and persisted observations against two byte-identical .153 target-section archives and pinned candidate packages. Derive per-window target SHA-256 using explicit FF-tail comparison, historical sector classification and conditional page estimates without authorizing live skip or program. Handle overlapping final window conservatively.
- Add `update-trace`: offline comparison of retained single-connection RACE JSONL or selected Android btsnoop traffic with source-derived program/erase/control response fixtures, including optional exact BullSuper APK pin validation. Report missing, nonzero, ambiguous and mismatched responses and unknown reset outcomes. Never replay captured commands or infer actual device effects. Six regression tests across both review tools.
- The completed 56/56 hardware map is historical only. Live program/activation, transaction resume and independent recovery remain unverified; outbound policy unchanged.

## 0.67.9

- Allow 1–14 additional windows per historical map batch; `--workspace-map-batch` without a value selects 10. Existing checkpoint format, explicit batch sizes, identity checks and wire policy remain unchanged. Test the 14-window limit, shorter final batch, completed-map no-op and default of ten.
- Hardware 0.67.8 logs show all 56 historical windows saved and final pair binding completed. Final digest summary still needs review.

## 0.67.8

- Add `--workspace-map-batch 1..6` for read-only digest map observation across short sessions. Preserve each window only after two matching hashes and post-sample identity binding in a private atomic, checksummed local checkpoint under the selected backup directory. Recalibrate both sides and recheck the first window anchors each session; bind persisted observations to identity, firmware, state and layout, allow current roles to swap. Interleave sides. Historical coverage is explicitly not an atomic or fresh snapshot, authenticated checkpoint or transaction resume. Three mock tests cover complete batched coverage, role swap, interrupted binding, profile/anchor changes and checkpoint corruption.
- Hardware 0.67.7 completed 64 KiB calibration and repeat samples on both sides. Two full map attempts disconnected after 157 and 158 seconds of BLE connection, with 17 and 18 additional windows confirmed respectively. No new wire commands or expanded addresses.

## 0.67.7

- Add fixed 64 KiB calibration (`fota-info --workspace-hash-64k`) and optional full-workspace digest map (`--workspace-hash-map`). The latter requires same-session 64 KiB calibration on both sides, covers the exact reported partition with 28 bounded 64 KiB windows per side (overlapping final window), repeats every digest and binds identities before, between and after additional samples. No arbitrary ranges, storage read expansion or firmware mutations. Map requires zero reconnects and remains digest evidence, not a backup, independent raw readback or atomic snapshot. Two new regression tests and expanded policy checks.
- Hardware 0.67.6 completed both 16 KiB calibrations, repeated first-four-sector workspace hashes equal to FF and final reference binding, without post-connect reconnects.

## 0.67.6

- Add explicit `fota-info --workspace-hash-range` for fixed 16 KiB samples at 0x15000 and 0x244000. Validate four local checkpoints and compare concatenated bytes against a fresh read and device SHA-256 before sampling workspace twice per side. Preserve all pair bindings, exact response range validation and fixed outbound policy; all other addresses and lengths remain prohibited. Two new tests plus expanded policy tests.
- Reported 0.67.5 hardware run completed both 4 KiB calibrations, all four workspace hashes matching FF, and final pair identity binding, without post-connect reconnects. Full workspace and actual recovery remain unverified.

## 0.67.5

- Stop both shared BLE probes immediately on typed unavailable-adapter errors (including powered-off Bluetooth); do not consume connection or guarded reconnect retry budgets. Provide an actionable error. Older Bleak without the typed exception retains prior behavior.
- Show six numbered hash queries, completion of per-side checks and final reference binding; keep verbose packets opt-in and suppress repeated low-level identity query INFO lines only in normal fota-info. Preserve all ten hash-sample pair bindings and the separate final binding. No changes to commands or allowed addresses.
- Hardware log evidence: both 0x15000 SHA-256 calibrations and both repeated 0x244000 samples on each side passed; all four workspace hashes equal SHA-256 of 4096 FF bytes. User interrupted during binding after the last hash, so no complete hash JSON. Later baseline passed. No independent workspace readback or whole-workspace proof.

## 0.67.4

- Experimental workspace status/hash: report subscription, GATT write acknowledgement, RACE reply and cleanup timeouts separately, including received chunk/frame counts and connection state. Optional `fota-info --verbose` logs raw diagnostic packets; normal progress remains visible. Two new timeout-context regression tests. No changes to outbound command bytes or allowed flash ranges.
- Reported hardware regression: both independently collected target-section archives match byte-for-byte (4,112,384 bytes across both sides). First workspace-status attempt timed out; later attempts stopped at partner readiness before any workspace/hash query. This is not evidence of unsupported hash commands or hardware recovery.

## 0.67.3

- Stream diagnostic stderr live while retaining separate stdout JSON and stderr logs. Preserve pipeline failures using pipefail; add optional leading --verbose for detailed CLI and BLE logs. Default output explains case positioning, connection and each query/cycle. Permit two pre-query connection attempts in the regression runner using existing alternate discovery logic; no diagnostic-session retries or new outbound commands.
- First private-input offline qualification passed on macOS: 486 tests, 123 source pins and 61 queue sites, two nominal virtual transactions with 10,838 exchanges each. Live probe reached direct identity but the partner relay returned 0xff; real pair qualification remains incomplete.

## 0.67.2

- Fix private firmware test discovery on machines with multiple AirFirmwareDL models: share exact original S505 filename selection, prefer catalog version directories, honor FOTA_FIXTURES and stop scanning the entire Downloads parent by default. Missing private fixtures remain explicitly skipped; selected invalid firmware still fails integrity checks. Two fixture-selection regression tests. No production protocol or write-policy changes.

## 0.67.1

- Add a staged first-regression shell runner with private exclusive output directories, separate stdout/stderr for each command, stop-on-error and explicit phase prerequisites. Reuses the existing offline and read-only commands, no new device operations. Four mock CLI regression tests.

## 0.67.0

- Final offline release audit: require paired FOTA states, installed versions and partition layouts to agree in combined preflight, even when each side matches its respective information capture.
- Recompute the complete virtual journal plan against supplied package and snapshot bytes after journaled runs; detect re-chained request digest changes when those inputs are available. Standalone inspection without inputs remains structural only.
- Add exhaustive minimal-frame command-ID allowlist regression (131,072 direct/relay contexts), mutation fixture rejection, full-capacity sparse virtual memory boundary checks and direct transport import checks. Seven new regression tests.
- Consolidate the hardware checklist and document the release boundary. Offline development preview, not a live updater or hardware recovery implementation.

## 0.66.0

- Add an exclusive, bounded, SHA-256 chained virtual exchange journal. Persist each planned request digest before apply and its confirmation after validation/readback; detect torn/changed records, invalid ordering, unfinished exchanges and external-head mismatch. Model three crash boundaries for every exchange and both role mappings (108 cases). No automatic retry or resume.
- Add privileged abstract boot and restoration trials with separate synthetic installed originals and staged candidates. Model mixed images after an ambiguous commit and interrupted restoration; verify original bytes and hashes. The independent restoration primitive is assumed, not an implemented hardware recovery path (30 cases).
- Integrate both matrices and optional retained journals into `ex1562-lab`; add read-only journal inspection and 15 regression tests. No live mutation permission, actual reset or hardware recovery.

## 0.65.0

- Add a stateful, isolated in-memory virtual AB1562 pair and host transaction harness. Decode actual fixture bytes, enforce synthetic per-side start/transaction/unlock/integrity/marker state transitions, model sector erasure and page programming in independent virtual memories, and check full padded readback before markers and optional virtual commit.
- Stop the virtual transport on malformed, lost, duplicate, wrong-route or rejected replies, corrupted requests and bad readback. Exercise 296 injected faults including loss before/after a virtual commit; keep the virtual device oracle separate from host evidence. Seven regression tests. Integrate both role mappings into the file-backed laboratory and the matrix into self-test. No real transport, reset, restore or live outbound permission.

## 0.64.0

- Implement a source-informed offline single-sector erase request fixture and strict synthetic response decoder for six control stages, erase and program. Pin 11 additional BullSuper method bodies (123 total). Check the source-observed address offsets, direct/relay header types and status classifications separately from conservative fixture requirements. Reset response remains unknown.
- Integrate erase fixture digests, synthetic control confirmations and cross-checks of the existing page replay into the existing laboratory. Exercise all 4096 status contexts, malformed frames, wrong addresses and relay ambiguity in seven new tests. No live write policy changes or recovery execution.

## 0.63.0

- Implement an offline BullSuper AB1562 nominal firmware control request codec for seven stages, direct and relay. Twelve shared one-record fixture requests match the legacy codec; detach/reset is distinct. Bind 17 additional constructor/generator pins (112 total). Integrated transfer and activation prefix rows validate and record request digests, never send them. Modern response bodies, actual partition selection and device acceptance remain unverified.
- Extend recovery-review with optional comparison of two validated .23 target-section archives, bound to the sealed baseline identity. Compare all eight sections byte for byte, reject corrupt or wrong-reference evidence and report changed blocks. A matching archive is not proof of live restoration or full-flash coverage. Eight new regression tests. No live write permission.

## 0.62.0

- Trace AB1562 stage serialization in the supplied BullSuper primary DEX: FotaStage.getData and the inner relay constructor use RacePacket.getRaw, not the alternate shared FOTA-mode serializer. Pin nine additional framing/scheduler methods (95 total). Add APK-only verification mode to ex1562-lab without private firmware inputs.
- Make probe exit nonzero for incomplete collections while preserving partial JSON evidence and explicit probe_complete status. Six new regression tests. No write, reset or restore commands added.

## 0.61.0

- Verify the BullSuper CRC8 tables and one-shot algorithm against the legacy codec (261 vectors); pin nine additional CRC/commit/reset/callback method bodies, for 86 integrated source pins. Record special commit statuses, battery-low branch and callback limitations. No new outbound frames.
- Integrate a separate hypothetical activation fault matrix (120 interrupted commit/reset prefixes); block phases after incomplete synthetic transfer, unresolved filesystem requirement or interrupted synthetic commit. Confirmations are placeholders, not verified modern wire responses.
- Add recovery-review for two retained complete read-only probes and a sealed original baseline, comparing reported sides, version labels, state and layout, allowing role changes between captures. Never infer image integrity, physical identity, freshness, successful activation or recoverability. Fourteen new regression tests.

## 0.60.0

- Integrate optional sealed diagnostic bundle qualification into the existing `ex1562-lab` file-backed command. Revalidate raw evidence and candidate/archive consistency, require three link cycles and aggregate advisory role-0 samples across information and link observations. Report blockers without revealing raw identity data in the qualification summary; inconsistent observations return nonzero.
- Give each BLE diagnostic exchange a single write-and-reply timeout budget, wake the receiver on malformed callbacks, and recheck late frames during notification cleanup before returning success or a retryable exact NACK. Ten new regression tests. No new live requests or firmware write permission.

## 0.59.0

- Extend integrated Ex1562 source evidence with 17 storage programming/integrity method pins (77 total), including packet-map completion, observed SDK success-status exceptions and integrity stage limitations. No modern wire serializer or new permitted commands.
- Require ordered relay acknowledgements in BLE diagnostic sessions; reject duplicate, unexpected, partial or overflowing streams. Preserve exact known unsolicited role-0 battery notifications and clean exact-NACK handling. Empty chunks are no-ops.
- Add a separate matrix of 104 synthetic storage faults across roles and modes, alongside the existing 216-case transfer matrix. Eleven new regression tests. All hardware qualification and recovery gates remain closed.

## 0.58.0

- Extend the integrated Ex1562 laboratory with 11 pinned BullSuper diagnostic constructor/relay/integrity methods and a static cross-check of four existing read-only command profiles. This corroborates IDs and payload field layouts, not the complete modern wire or response protocol.
- Fail closed when BLE notification cleanup fails or disconnects after a successful diagnostic; retain prior errors and revoke same-link retry permission. Five additional regression tests. No new live commands or write authorization.

## 0.57.0

- Add ex1562-lab, combining pinned BullSuper nominal transfer queues with the existing explicitly legacy synthetic workspace comparison, erase and page-replay model. Check exact candidate packages and original target-section archive before file-backed laboratory runs; validate the union of 49 method pins and 61 offer sites.
- Add standalone self-test covering 216 synthetic cases, including all workspace scenario pairs, each interruption boundary and readback faults. Ten regression tests; no modern wire protocol, filesystem transfer, live skip, commit, reset or recovery implementation.

## 0.56.0

- Inspect actual BullSuper PartialSkip digest-map branches, persistent difference flags and registered stage objects. Add pinned offline bullsuper-skip report for the per-role getSkipType decision, strict normalized-evidence completeness, flag/digest contradictions and static skip registrations.
- Ten pinned instruction bodies, 128 hypothetical map contexts and nine regression tests. No executable queue filtering, range selection, raw response parser, live skip, resume or firmware writes.

## 0.55.0

- Trace actual BullSuper Queue.offer object registers and method bodies; add pinned nominal dual-stage transfer, filesystem, commit and reset queue reports, with background-mode branches and hypothetical physical-side labels.
- Validate 15 method instruction digests and 61 exact Queue.offer call sites; compare legacy versus newer queue boundaries. Model 528 synthetic interruption prefixes without inferring live execution, retry, activation or recovery. Eight regression tests. No new live commands.

## 0.54.0

- Add pinned BullSuper settings and filesystem research: constructor defaults, mode mapping, distinct Typical/SpecialUpgrade paths and direct partition-response callback. Compare retained S505 raw partition replies against the hypothetical SDK heuristic without inferring filesystem compatibility.
- Identify NVKEY reclaim/write stages in BullSuper's information queue; do not port them to the read-only tool. Add bullsuper-settings, 16 method-body pins and seven regression tests. No live command changes or update permission.

## 0.53.0

- Add pinned BullSuper factory evidence: SDK AB1562/AB1562E branches select AB1562FotaControl and Ex1562, with distinct BLE/SPP link parameters. No S505 chip-enum mapping is inferred.
- Record separate transfer/apply API and activation-dispatch limitations, including absence of a partner-state check in the inspected dispatch and nonmatching-state reset branch. Add offline bullsuper-factory report pinned to 14 instruction bodies and six regression tests. No live operations or recovery authorization.

## 0.52.0

- Add pinned offline BullSuper base and Ex1562 dual-state handler models, preserving context-dependent notifications and distinguishing transfer, filesystem, commit and reset observations. Source validation checks the exact APK and seven instruction body SHA-256 digests.
- Verify the abstract effects against an independent restricted branch interpreter of the supplied APK in 9,600 contexts; pin the matrix digest in eight regression tests. No SDK calls, device semantics, activation or recovery verified; no transport permission changes.

## 0.51.0

- Analyze user-supplied BullSuper (19 valid DEX entries) and the exact prior AB1562_UT APK; document actual 1562 SDK differences, notably state-driven completion in BullSuper versus the 2020 inline commit queue.
- Add sdk-compare with explicit 1562 namespace selection, normalized symbolic call-list comparison and focused state/orchestration methods. Strict DEX defaults preserved; the special legacy path requires exact pinned APK and DEX SHA-256 and matching Adler-32 despite known SHA-1 discrepancy. Five regression tests. No new live commands or modern update permission.

## 0.50.0

- Add apk-survey for protected APK container metadata, DEX checksum status and bounded global resource text hints. Strict executable DEX inventory remains unchanged. Four synthetic regression tests.
- Record actual CloudCC 1.1.10 and FlyCC 2.0.29 static observations: both have four declared loader classes, Jiagu assets and SHA-1 mismatch; UI resources mention a distinct filesystem update. No modern SDK method or live command evidence.

## 0.49.0

- Add explicit opt-in Classic RFCOMM read-only diagnostic probe for macOS/Linux, with optional IOBluetooth backend, existing outbound policy, strict known TWS profiles and fragmented replies. No automatic fallback, memory access or update commands. Channel must be selected explicitly; S505 Classic support is unverified.
- Add offline transport-compare to re-decode complete BLE and Classic observations by reported physical side, without claiming identical device identity or transport equivalence. Eight regression tests use previously captured BLE responses and mock streams.

## 0.48.0

- Add opt-in Dalvik normal-flow analysis, signed conditional/goto offsets, packed/sparse switch and array payload validation, instruction-boundary reachability and catalog-matching integer literal candidates. No exception edges, dataflow or command-use inference.
- Add apk-callgraph for symbolic call sites, internal/external selected definitions and optional entry reachability; exclude normal-flow-unreached calls from traversal. Nine regression tests cover synthetic bytecode and graph cases. No real APK verification or new live commands.

## 0.47.0

- Add opt-in APK method inventory for relevant marker classes: encoded method definitions, signatures, access flags, instruction digests and symbolic invoke references. Walk standard Dalvik instruction boundaries and skip bounded switch/array payloads; reject unknown opcodes and malformed bounds. Dynamic invoke-custom sites remain unresolved.
- Add apk-compare --methods for added, removed and changed method inventories, explicitly not semantic equivalence. Bound method, instruction, reference and signature budgets. Six regression tests use synthetic DEX tables; real APK verification pending. No new live commands.

## 0.46.0

- Add conservative single-outstanding diagnostic correlation to race-capture, checking exact known request and response profiles and layered relay/battery acknowledgements. Report missing, overlapping and unmatched frames without claiming authenticated pairing or update success.
- Add btsnoop-inspect for standard HCI UART btsnoop v1 (1002), explicit ACL connection and ATT handle selection, bounded ACL/L2CAP reassembly and rejection of packet loss, truncation and observed handle reuse.
- Add apk-compare for static class, DEX digest and native library name differences. Ten regression tests use prior diagnostic fixtures and synthetic HCI/APK data. No new live commands or update authorization.

## 0.45.0

- Add an evidence-scoped catalog of 20 RACE command families and an offline capture analyzer with independent TX/RX fragment reassembly, relay classification, exact outbound-policy checks and uninterpreted state observations.
- Add static APK/DEX inventory with bounded ZIP inspection, DEX checksums and defined-class markers for Airoha/FOTA/RACE and possible protected loaders. No APK execution, extraction or publisher authentication.
- Add 14 regression tests and three offline CLI commands. No additional live command or flash authorization.

## 0.44.0

- Add diagnostic-bundle: collect raw FOTA replies, reference-bound info and repeated link observations in a single guarded BLE connection, with final binding and no automatic reconnect. Optional experimental workspace queries remain opt-in. Publish private JSON files and a hash/length manifest without overwriting existing files; retain partial evidence on handled failures.
- Add diagnostic-inspect and diagnostic-compare: validate retained files, re-decode raw replies and cross-check identities, roles, battery samples and timing counts. Compare state/layout by physical side and battery/timing by route, never infer flash readiness. Add ten regression tests including mock BLE capture, role swap, corruption and partial CLI failure.

## 0.43.0

- Add bounded single-session read-only link-check with repeated identity bindings, destination queries, role-0 battery readings and per-operation latency summaries. Stop on interruption or binding change without reconnecting.
- Add combined-preflight to independently validate captured probe replies, pinned firmware hashes and original section archive, cross-check diagnostics and report exact uncovered target ranges and padded staging fit. No update permission.
- Retain reference identity digests in successful private fota-info reports for archive binding. Add 11 regression tests and a deferred hardware regression checklist.

## 0.42.0

- Centralize all eight existing live RACE send sites behind an independent exact-frame read-only policy: validate characteristic, direct/relay envelope, fixed query payloads, bounded storage reads and fixed workspace samples. Reject unknown or mutating frames before transport.
- Add fota-info diagnostic evidence summary: known layout, roles, destination pattern, reconnect history and two route-bound battery samples per side. Advisory thresholds are 80% and 5 percentage points spread, not validated battery or flash requirements.
- Add seven outbound-policy and six diagnostic-summary regression tests, including a source AST check for direct GATT write bypasses. No new live commands, update permission or recovery.

## 0.41.0

- Connect validated retained synthetic journals to reconciliation, bind previous reports to both physical package hashes, and distinguish a next unconfirmed stage from a recorded stage begin. Never resume or infer actual device state.
- Expose retained journal head SHA-256 and optional independently supplied expected head; read back nominal fota-plan journals and cross-check their confirmed history. Seven regression tests include 240 retained-prefix/role combinations and valid suffix removal with an external head. No authentication, live recovery or writes.

## 0.40.0

- Add an optional private append-only synthetic stage journal with exclusive creation, per-record SHA-256 chaining and fsync. Record stage start before replay and confirmation only after acceptance; offline inspection reconstructs confirmed history and ambiguous interruption, never resumes.
- Add fota-plan --journal-dir and journal-inspect. Seven regression tests cover 120 interruption boundaries, corruption, reordered records, no overwrite and valid suffix loss. No authenticity or full suffix-loss detection, live recovery or flash writes.

## 0.39.0

- Add offline post-interruption evidence classification using two consistent synthetic pair observations, physical identity binding and changed Agent/Partner roles. Preserve confirmed commit prefix and distinguish mixed, unexpected, unknown and original/candidate version labels.
- Classify workspace bytes without modeling repairs; reject stale sessions, changed observations and invalid transaction prefixes. Exercise 96 scenarios and eight regression tests in fota-plan. No live reconnect, recovery, retry, resume or activation is implemented.

## 0.38.0

- Add an offline sector-erasure interruption model for loss before/during/after simulated erasure and readback mismatch. Preserve confirmed sector indices, withhold uncertain bytes, and terminate before programming the affected side.
- Exercise 32 integrated erase fault scenarios and seven regression tests; expose matrix in fota-plan. No live erasure, retry, resume or recovery.

## 0.37.0

- Integrate offline workspace comparison and modeled erasure with page replay and transaction confirmation. Preserve exactly matching sectors; require full padded-image readback even with zero page transfers. Unknown synthetic snapshots terminate before that side is programmed.
- Add mixed matching-prefix/dirty replay of both input packages to fota-plan for both Agent assignments. Seven regression tests include 32 known state combinations, unknown snapshots, dirty padding and interrupted transfers. All snapshots are synthetic; no live erase/program, resume or activation.

## 0.36.1

- Exercise all 200 synthetic control fault scenarios across both Agent assignments, including 16 failures after a simulated Partner commit. Verify the exact confirmed stage prefix, reconciliation requirements and absence of retry or resume.
- Include the control fault matrix in fota-plan and add a regression test. No live commands or new hardware requirements.

## 0.36.0

- Add seven fixed legacy dual-FOTA control request profiles from AB1562_UT DEX: start, transaction start, unlock, integrity, write state, stop and commit.
- Model the distinct CommitRelay response type, reject synthetic malformed/negative responses and integrate control replay into the existing offline transaction.
- Seven regression tests include failures at every modeled control stage for both roles/sides and low battery on commit. No live command dispatch or activation.

## 0.35.1

- Fail fota-plan if integrated replay does not complete both sides or differs from the expected simulated commit order. No live change.

## 0.35.0

- Connect offline transaction confirmation to actual package page replay and readback-derived evidence for both role assignments.
- Fail closed on incomplete transfer, swapped package, wrong digest or route; exercise 68 small-payload fault scenarios across both sides and roles.
- Distinguish ambiguous in-flight mutation from confirmed earlier mutation requiring reconciliation after cancellation; ignore late cancellation of completed model.
- Recheck legacy DEX framing call path. Seven new regression tests. No live write or activation.

## 0.34.0

- Add opt-in read-only calibrated workspace SHA256 sampling. Compare one backed-up sector with an independent live storage read and device-reported hash, then sample the first FOTA workspace sector twice per physical side.
- Limit the experimental query to two fixed sectors, require known partition layout and repeated role binding. Report digest agreement without authorizing resume, writes or full workspace verification.
- Include expected first-sector candidate and erased-sector digests in offline fota-plan. Seven regression tests.

## 0.33.0

- Cross-check legacy transaction phases against supplied FlyCC 2.0.29 resources; record protected-code and download limitations.
- Add offline transaction event guard: exact session/index/side/role, package digest evidence, ordered stop and commit, terminal cancellation and stale-response rejection.
- Exercise eight cancellation categories at all normal queue boundaries for both roles. Add eight tests. No live mutation or automatic resume.

## 0.32.0

- Inspect legacy SDK SHA-256 comparison stage and add conservative offline workspace model for erased, matching-prefix, identical, dirty and unknown contents.
- Add strict synthetic hash-response parser, aligned workspace bounds and exact modeled readback. Unknown workspace never resolves or authorizes skipping.
- Integrate per-package workspace scenarios into fota-plan; eight regression tests. No live hash queries, erase, program or commit commands added.

## 0.31.0

- Add offline page-confirmation parser and synthetic response replay with address, status, relay envelope and page-count checks.
- Model loss before/after apply, incorrect replies, unknown 0xD1 status, CRC rejection and final readback mismatch. No blind retry or resume.
- Integrate confirmation replay into fota-plan for both physical packages and both routes. Add eight regression tests.
- No live update commands or new hardware requirements.

## 0.30.0

- Derive legacy 256-byte page serialization and CRC8 from the supplied AB1562_UT bytecode. Add bounded offline page encoder/decoder and simulated erased-workspace reconstruction for direct and relayed routes.
- Extend fota-plan with real package round-trip statistics and stream hashes. No live programming, flash activation, or raw packet export.
- Add six regression tests for known CRC vectors, exact frames, corrupted data, workspace bounds and original package fixtures.
- v0.29.1 CI passed. Modern S505 write compatibility and recovery are still unverified.

## 0.29.1

- Correct synthetic firmware-diff identity marker (missing +); fixed-size sector test fixture now matches the supported format. No runtime change.

## 0.29.0

- Derive dual-FOTA stage queue, partition metadata and workspace erase-status query from static inspection of supplied AB1562_UT 2020 APK.
- Add offline fota-plan with candidate/backup validation, physical side routing, full-package staging model and failure-boundary simulation.
- Add optional read-only fota-info --workspace query with strict bounds and relay validation. Modern S505 response still needs hardware confirmation.
- Add eight focused tests. No live firmware mutation or recovery operation.

## 0.28.0

- Add offline firmware-diff for verified original section ZIPs and pinned .153/.190 packages. Report identical and changed bytes, differing 4 KiB blocks, uncovered candidate tails, and original left/right differences without exporting raw contents.
- Record completed hardware audit and static inspection of the user-supplied 2020 AB1562_UT APK. No live firmware update operations added.

## 0.27.0

- Record complete 501-block target backup and successful dual-route battery query on hardware. The identity sector is additional; recovery is not demonstrated.
- Document observed recovery workaround: close both earbuds in a charging case for about one minute, then reopen during scan. Cause not established.
- Report exact diagnostic phase and per-route battery samples without weakening identity checks.
- Add optional private verified ZIP export of the eight original target sections to firmware-check --audit-backup --export. No firmware writes or recovery commands.

## 0.26.0

- First Ctrl+C in guarded backup requests a cooperative stop at the next fully verified checkpoint-group boundary; the second uses ordinary interrupt cancellation. No incomplete group is published.
- Do not start another connection or reconnect after a stop request. Interruptible retry waits and explicit normal BLE disconnect logging.
- Run interactive selection and communication in the same asyncio loop for backup and fota-info.
- Preserve all double reads, identity checks and existing checkpoint format. No new firmware commands. Hardware shutdown behavior still needs verification.

## 0.25.0

- Confirm direct battery and available-destinations queries on tested S505 BLE hardware.
- Extend fota-info with two role-0 samples through each direct/Partner route using an exact same-model SPP trace. Require outer/inner acknowledgements, stable identities and valid percentages.
- Reject direct unsolicited battery notifications as Partner evidence. Keep physical mapping and all flash-approval flags false pending further verification.
- Add five focused relay regression tests and extend full simulated information replay. No changes to backup or update support.

## 0.24.0

- Reuse backup readiness and bounded fresh-session retries in fota-info. Reset partial data at each new session; preserve prior retry error descriptions. Unknown validation failures remain fatal.
- Add offline firmware-check for .153 and .190 candidates against pinned AirFirmwareDL community SHA-256 entries; optional .153 backup audit.
- All four original candidate files match the catalog. This is not vendor authentication or proof of upgrade compatibility.
- Six additional regression tests. No changes to backup transport or firmware write support.

## 0.23.0

- Add read-only `fota-info`: reference binding, available TWS destinations, per-earbud FOTA state and partition information, battery role-0 samples, and final identity verification.
- Report partial information on failure; never authorize a firmware write based on telemetry. New queries remain experimental on BLE.
- Add seven regression tests, including full simulated trace replay and identity mismatch handling.
- Corroborate available-destination and battery queries with the same-model SPP trace. Exact upgrade path and recovery remain unverified.


- Document TWS FOTA evidence, independent package-format corroboration, unknown state semantics and remaining update/recovery gates.
- Record successful grouped hardware reads and passing v0.22.0 CI. No executable changes.

## 0.22.0

- Default fast backup to groups of up to four contiguous 4 KiB blocks (16 KiB per side per pass), with a maximum 4 KiB per individual request. First block of each connection still cross-checks 256 B against 4 KiB. Two full passes per side, intermediate role checks, final identity binding and individual hashed checkpoints remain mandatory.
- Add `--batch-blocks 1` for per-block checks; `--no-fast-read` defaults to single-block mode. A failed group is not published; prior checkpoints remain compatible.
- Retry the exact observed Bleak missing-service-discovery error in a fresh session. Report original transport error and partial-page counts on timeouts.
- Add interactive BLE selection, default backup paths, and unified `python -m airreps` command launcher.
- Consolidate version history into this changelog. Large hardware benchmark confirmed 4 KiB requests but 8 KiB timed out twice; 16/32 KiB untested. Grouped backup is locally tested; hardware verification pending.

## 0.21.0

- Default guarded backup to 4 KiB reads with first-block mixed-size cross-check on every session. Use `--no-fast-read` for the original 256-byte mode; `--fast-read` still works.
- Extend benchmark to 8, 16 and 32 KiB requests against a fixed, already-backed-up 32 KiB pilot window. Use 4 KiB as the large benchmark baseline. Larger sizes remain experimental and are not used by backup.
- Move implementation to `airreps/` and all tests to `tests/`. Preserve existing CLI scripts as thin wrappers; module invocation also works.
- Add bounds, split and combined response, missing frame, reference-integrity, whole-window and default-mode regression tests.
- Hardware verification of full-range fast backup and new benchmark sizes remains pending. No firmware update commands.
- Snapshot: [`8f4f888`](https://github.com/Boubik/AirRepsFOTA/tree/8f4f888df2f093209bec7cfd100265c1431a0cbf).


## 0.20.0

- Hardware benchmark passed all five request sizes on both sides, twice against the verified identity sector. 4 KiB requests returned 16 ordered 256-byte frames; Agent 12.052 KiB/s and Partner 10.907 KiB/s versus 1.506 and 1.656 KiB/s baselines.
- Add opt-in `--fast-read` to guarded backup. First new block in each BLE session cross-checks 256 B against 4 KiB requests; subsequent blocks use two 4 KiB requests per side.
- Restrict fast backup reads to aligned, allowlisted 4 KiB blocks. Keep per-frame address/status validation, identity checks, checkpoint integrity and reconnect policy. No automatic downgrade after validation failure.
- Existing checkpoints remain compatible. Full-range fast reading is not yet verified on hardware. Firmware writes remain disabled.
- Snapshot: [`6a0eff0`](https://github.com/Boubik/AirRepsFOTA/tree/6a0eff06dd6aa8e3d9fadd1e66c8fab97004e083).


## 0.19.0

- Hardware benchmark confirmed 256-byte reads on both sides and early-exit scanning; the first 512-byte request returned a response with unexpected length.
- Support either one combined frame or consecutive individually addressed 256-byte frames in the experimental benchmark. Log frame sizes and addresses, never raw flash data.
- Require all requested pages in order before sending the next request. Abort on malformed, missing, duplicate or out-of-order frames.
- Normal backup remains on 256-byte requests. Multi-page behavior is not yet hardware verified.
- Snapshot: [`0f3ec7d`](https://github.com/Boubik/AirRepsFOTA/tree/0f3ec7d6c92d4551b3a2077c348d56f73bb909b3).


## 0.18.0 — 2026-12-10

- Add bounded identity-sector read benchmark for 256, 512, 1024, 2048 and 4096-byte requests. Both sides must match the existing verified sector on two passes.
- Use adaptive BLE backend timeouts (12/20/30s).
- Reuse readiness within a session and combine adjacent identity checks without dropping block-boundary verification.
- Add opt-in macOS audio activity experiment; no unverified RACE power command.
- Preserve 256-byte normal backup reads, checkpoints and fail-closed validation. Hardware performance and audio effect remain unverified.
- Snapshot: [`53179d4`](https://github.com/Boubik/AirRepsFOTA/tree/53179d428470ee5e4b49d01ac172ce2b6c6a2795).


## 0.17.0 — 2026-12-10

- Reorganize documentation into quick start, usage, protocol notes, roadmap and historical development notes.
- Reconstruct version history for all public snapshots and document pre-repository prototypes.
- Use targeted BLE discovery that returns when the selected device is found; retain the 10-second upper bound and existing connection retry policy.
- Give case-opening guidance during scan/reconnect. This is an observed workaround, not a verified keep-awake command.
- Add scan-policy regression coverage and a version marker. Checkpoints and read verification remain unchanged.
- Snapshot: [`97df05f`](https://github.com/Boubik/AirRepsFOTA/tree/97df05f1e5286fee3c0827fb26745149b1a92fda).


## 0.16.0 — 2026-12-10

- Handle exact Bleak disconnected error; experimental battery role-0 probe and offline backup audit.
- Snapshot: [`e5d5b53`](https://github.com/Boubik/AirRepsFOTA/commit/e5d5b53ea6d460966aa7a2ef6b30676e5747421d).

## 0.15.0 — 2026-12-10

- Bounded same-link retry for exact initial identity relay NACK; case arrangement observations.
- Snapshot: [`7fb2db7`](https://github.com/Boubik/AirRepsFOTA/commit/7fb2db70c66ea910cf183259df4b6805c76398c0).

## 0.14.0 — 2026-12-10

- Two-check TWS readiness gate, check-only mode and bounded fresh-session retry for exact identity relay 0xff rejection.
- Snapshot: [`e0cf0bf`](https://github.com/Boubik/AirRepsFOTA/commit/e0cf0bf780416e2f407d5fd3ea2e08b71be10b26).

## 0.13.0 — 2026-12-10

- Named diagnostic failures and explicit relay status codes; fail-closed validation.
- Snapshot: [`e874d47`](https://github.com/Boubik/AirRepsFOTA/commit/e874d476ed2c214b7ab441ad20a7226f673d2f24).

## 0.12.0 — 2026-12-10

- Three default connect attempts and reconnect sessions; scoped/full discovery alternation; Windows POSIX guard handling.
- Snapshot: [`ee108bb`](https://github.com/Boubik/AirRepsFOTA/commit/ee108bb33df706ed0e4388990f860526374d447d).

## 0.11.0 — 2026-12-10

- Progress logging and opt-in .153 destination-section backup (501 additional 4 KiB blocks); preserved pilot checkpoints.
- Snapshot: [`8152a67`](https://github.com/Boubik/AirRepsFOTA/commit/8152a67fd906baa48b53b53cd47655e24d892115).

## 0.10.0 — 2026-12-10

- Guarded resume, bounded transport reconnects, POSIX output lock and macOS idle-sleep protection.
- Snapshot: [`0cbe837`](https://github.com/Boubik/AirRepsFOTA/commit/0cbe837dc8f751b1d69c01b0c75d4987063c023e).

## 0.9.0 — 2026-12-10

- Resumable 64 KiB range pilot with verified block checkpoints and live identity binding.
- Snapshot: [`0cce4c5`](https://github.com/Boubik/AirRepsFOTA/commit/0cce4c55b1d37a45f21ebba83adc3387381a36d4).

## 0.8.0 — 2026-12-10

- Two-pass 4 KiB identity-sector backup on both sides; local binary files and manifest.
- Snapshot: [`a530bb0`](https://github.com/Boubik/AirRepsFOTA/commit/a530bb0784fd25a8bcf16b6e0a9c6dd22a111698).

## 0.7.0 — 2026-12-10

- Partner flash page via TWS relay; exact ACK and nested response validation.
- Snapshot: [`772a0fa`](https://github.com/Boubik/AirRepsFOTA/commit/772a0fa3dd4d66cc76153a0170aeb84e7b1e15ee).

## 0.6.0 — 2026-12-10

- Fixed 256-byte Agent flash identity-page probe; two reads with address and identity checks.
- Snapshot: [`b530cde`](https://github.com/Boubik/AirRepsFOTA/commit/b530cde957d2a1a07f5f1a913fdf84dadadc56c2).

## 0.5.0 — 2026-12-10

- Offline TWS preflight: re-decode recorded replies, verify package/side mapping and candidate partition capacity and overlap.
- Snapshot: [`20ed166`](https://github.com/Boubik/AirRepsFOTA/commit/20ed16619027494a8ca352d05c8b4c1ca193f724).

## 0.4.0 — 2026-12-10

- First public snapshot: strict package parser, native BLE diagnostics, verified direct and relayed S505 identity/version/partition/state queries.
- Snapshot: [`d4ab2e3`](https://github.com/Boubik/AirRepsFOTA/commit/d4ab2e3dc665336d482c44fe1abce14fff0d0906).

## 0.3.0 — pre-repository prototype

- Improved BLE retry behavior and RACE framing; strict package identity checks and offline diagnostics.
- Distributed as a local development archive, not a public Git commit.

## 0.2.0 — pre-repository prototype

- Early firmware pair inspection, basic BLE probe and local tests.
- Local development archive; no corresponding public Git commit.

## 0.1.0 — pre-repository prototype

- Initial AirRepsFOTA experimental package inspection and diagnostic utility.
- Local development archive; no corresponding public Git commit.

## Versioning

This changelog is the canonical version history, including links to historical commits. Versions 0.1–0.3 predate GitHub. Historical tags can be created with `python tools/tag_history.py` and published using `--push`. The script refuses conflicting local tags and never force-pushes. See [GitHub tags](https://github.com/Boubik/AirRepsFOTA/tags) for published tags. No production updater release exists.
