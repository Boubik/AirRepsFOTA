# TWS FOTA research and next-step gates

Research snapshot: 2026-12-11. This is an evidence ledger, not a flashing procedure. The current tool only reads flash. Do not use the non-TWS updater as a substitute for a verified S505 update procedure.

## Hardware evidence

- Tested model: S505 / cc ultra / AB1562AE_ENC+, both sides running 31.6.505.23.
- Native BLE identity, version, partition and state queries on both sides are verified; physical sides can exchange Agent/Partner roles.
- Hardware confirmed 4 KiB requests (16 ordered 256-byte replies) and grouped backup using four separate requests per pass.
- A run of v0.22.0 advanced from 177 to at least 190 verified checkpoints, reaching 3.35 KiB/s saved across both sides. The backup remains incomplete at this observation.
- An 8 KiB request timed out twice. No evidence establishes the maximum supported request size.
- The current backup covers target destination sections, not the entire device or a verified restorable image. No recovery mechanism has been tested.

## New source findings

### Same-model application trace

The publicly posted [July 2025 SPP trace](https://www.scribd.com/document/934445546/AirPods-pro-20250704-120528) shows the application requesting battery information and available TWS destinations before obtaining the two sides' FOTA information. The available-destination query is a useful next read-only research target. Its response format and BLE behavior have not been verified on our hardware.

In that trace, both sides report FOTA state FF FF. The SDK labels the resulting status UNKNOWN. Our observed FF FF is therefore not sufficient evidence of a ready or idle updater. Do not translate it into an authorization to start an update. The trace exposes information collection, not a complete successful transfer/commit/recovery transaction.

### Independent older TigerBuilder package analysis

[Xiaofufufu/yuehu-1562a-firmware](https://github.com/Xiaofufufu/yuehu-1562a-firmware) documents a different, older S30/AB1562A package. It independently corroborates the outer SHA-256 coverage beginning at offset 0x100, LZMA payload, TLV section descriptors and integrity hashes, placeholder version field, and model/side marker locations in the decompressed image. Its flash destinations and number of sections differ from S505. The author's validation is offline; their report explicitly does not demonstrate boot behavior on hardware. Do not transfer their flash map, rollback claims or power requirements to S505.

### Inspection of our original packages

Decompressing the original .153 and .190 left packages locally reproduced 2,056,192 and 2,072,576 bytes respectively. Both contain the same identifiable FOTA-related log strings, including a workspace label and a protected-address diagnostic. The strings occur at different image offsets between versions. This supports investigating the firmware's workspace/partition handling but does not identify a callable update function, safe write range or transaction sequence. We have not modified either package.

### Existing updater

[ERNW RACE Toolkit](https://github.com/auracast-research/race-toolkit) explicitly limits its firmware updater to non-TWS headphones. Its implementation provides evidence of a staged update architecture, with device-side integrity validation before activation. It is not evidence that its state transitions, write addressing or activation order apply to this pair. Its own source contains uncertainties in state handling. Treat it as a reference, not a working TWS updater.

## Recommended next steps

1. Finish the current read-only backup. Run the existing offline audit against the original .153 left/right files after the backup has stopped. Keep a second private copy of both checkpoint directories and firmware packages. Never publish raw dumps or debug logs.
2. Resolve upgrade provenance: obtain a reproducible vendor or community manifest that explicitly maps installed 31.6.505.23 and both S505 hardware identities to the exact target pair. The filename, successful decompression and hashes prove neither authenticity nor an approved upgrade path. .153 remains a candidate, not an approved target.
3. Validate read-only telemetry on this pair: role mapping for battery readings, available TWS destinations and live state interpretation. Confirm behavior with the case open and with roles swapped. Do not use estimated battery percentages as a flash gate.
4. Obtain a successful, authorized TWS FOTA transaction trace or applicable SDK documentation for the matching hardware family. Determine package routing by physical side, workspace semantics, progress reporting, interruption handling, verification and coordinated activation. Do not infer these from a single-ear updater.
5. Establish a recovery path independent of the normal application firmware if possible. The backup audit is necessary but does not prove recovery. If that path cannot be established, clearly state the residual risk before any update is considered.
6. Model the verified transaction offline, including failures and device role changes, without any BLE write/update implementation. Only implement live operations after the corresponding evidence and safety gates are satisfied.

## Acceptance gates

| Gate | Status |
| --- | --- |
| Both identities and versions verified | Yes, on tested hardware |
| Original candidate package internal integrity | Verified offline |
| All target destination sections backed up and audited | In progress |
| Approved upgrade path and target authenticity | Unknown |
| Battery, TWS and FOTA readiness semantics | Incomplete |
| Successful matching TWS update sequence | Not established |
| Recovery independently demonstrated | No |
| Firmware writes enabled | No |

The next live tests should be read-only and run only after the active backup stops. Do not run multiple RACE clients simultaneously. No source or protocol research requires interrupting the current backup.


## Read-only information collector (0.23.0)

The same-model SPP trace shows an exact available-destinations request (0x0D00, frame `055a0200000d`) and reply `055b0800000d000005070305`, followed by the application's partner-found event. This is one observed response, not a complete definition of the destination list. Other successful layouts remain uninterpreted. The trace also confirms the existing battery request and success ACK followed by a role-0 level notification. It does not establish physical battery mapping, case charging status, or a safe minimum battery level.

A new unified `fota-info` command binds the live pair to the existing identity reference, queries available destinations, reads both identities/versions/candidate partitions/states, samples battery role 0 twice, and checks the live reference again. Reports are partial on failure; no raw identity metadata is included. The command requires the same advisory lock as the active backup. New destination and battery queries are not yet verified over BLE on the tested pair. An information-complete result cannot authorize an update.

A targeted public search did not independently establish the exact .23-to-.153 vendor upgrade mapping. The target remains a candidate. No FOTA write or activation operations were added.


## Community catalog corroboration (0.24.0)

The original four local .153/.190 candidate files were hashed and matched the [AirFirmwareDL checksum catalog pinned at cbf41944](https://github.com/rcky844/AirFirmwareDL/blob/cbf41944bd087700751cac835a4939e4f0c1a41b/checksums.json). The catalog associates them with S505_cc ultra. The new offline checker pins those four hashes and rejects mismatches. This is independent catalog agreement, not cryptographic vendor authentication, and does not establish a .23 upgrade path. The .153 destination coverage audit may be combined with this check.

The first live fota-info attempt failed before new queries, at the same known Partner relay 0xff rejection seen during backup. Readiness and retry handling have been reused; no change to the active backup algorithm. Latest observed checkpoint count: 342/501. The additional destination and battery queries remain unverified on BLE.

Public sources still do not demonstrate a complete successful S505 TWS FOTA transaction or recovery. The same-model SPP trace mentions a TWS connection-status event, but a complete exact request/reply definition was not obtained in this search. Do not implement a guessed command.


## Direct and relayed battery query (0.25.0)

Hardware result from v0.24.0: both reference identities matched, the destination payload was 000005070305 (exact same-model trace match), both candidate partition layouts matched, both state values were ffff, and direct role-0 battery samples were 100/100. No reconnect was required. This confirms direct battery and destination queries over BLE on the tested pair, not physical sensor mapping or update readiness.

The [same-model July 2025 SPP log](https://www.scribd.com/document/934445546/AirPods-pro-20250704-120528) additionally shows a direct battery sample of 63 and a relayed sample of 74. The relay request is 055a0b00010d0507055a0300d60c00, with outer ACK 055b0300010d00, wrapped inner ACK 055d0b00010d0507055b0300d60c00 and wrapped level 055d0d00010d0507055d0500d60c00004a. The collector now samples each route twice and checks both identities between samples. Unsolicited direct notifications cannot count as Partner replies. Physical battery sensor mapping, charging and case telemetry remain unverified. New relay query needs hardware confirmation.

The public log ends its information stage but reports null left/right firmware paths when the SDK attempts to proceed. Although the SDK logs an internal flash-operation permission flag, this is not a successful transfer or activation trace, and ffff still has no verified readiness meaning. No live FOTA mutation is implemented.


## Completed target backup and next research lead (0.27.0)

Hardware completed all 501 additional checkpoints (2,052,096 bytes per side), plus the separate 4 KiB identity sector, for 2,056,192 bytes per side. The final session had left Agent/right Partner and no reconnect. A subsequent local checkpoint scan also verified 501/501. Independent package audit is still required; the backup is neither full-flash nor a tested recovery image.

After approximately one minute in a closed charging case, the v0.26.0 live FOTA info query succeeded with right Agent/left Partner. Direct and relayed role-0 battery samples were 100/100 on both routes. Route binding was verified; physical sensor mapping, charging telemetry and readiness remain unverified. Closing/charging for about 60 seconds is an observed workaround for repeated relay rejection, not a diagnosis. The prior failure occurred during an identity check in the battery phase, not an explicitly failed battery command.

A public distribution listing for [AB1562_UT 1.2.2.2020071618](https://www.pgyer.com/apk/apk/com.airoha.ab1562/download) and [older MCSync documentation](https://www.71xun.com/index.php/archives/51/) identify a separate older Android utility with dual-ear FOTA support. These sources do not establish compatibility with S505 .23 or provide the full wire transaction. The APK itself was not obtained or authenticated in this research. Static inspection of a legitimately obtained copy is the next promising source; no need to run it on the earbuds. The modern FlyCC decompilation previously supplied was largely a protected loader and application resources.

An offline export option creates one private ZIP of the original eight target sections, only after successful candidate verification and complete audit. The export includes addresses, lengths and SHA-256 values and is read back before publication. It does not fabricate bytes in the unbacked regions or claim to be a flashable image. Retain the original checkpoint directories too.


## Original/candidate comparison and older SDK analysis (0.28.0)

The user completed the independent audit and verified eight-section export. Both original main sections share the same digest; identity and 0x19b000 sections differ between sides. The original 0x1a6000 section matches both .153 and .190. The .190 main section extends 16 KiB beyond .153 backup coverage. These are section-level observations, not evidence that specific update steps can be skipped. The raw original ZIP was not available to the analysis runtime at this observation.

Static DEX inspection of the user-provided AB1562_UT 2020071618 APK found concrete implementations of Airoha1562FotaMgr and AirohaFotaMgrEx, separate single/dual and filesystem/FOTA paths, and stage classes for comparisons, integrity checks and coordinated completion. Method bytecode references partial-skip logic. This is more substantial evidence than the information-only 2025 trace, but the 2020 implementation is not yet established as applicable to the 2023 SDK build on S505. The APK was not executed, and its publisher/signature provenance has not been independently verified. No APK or raw backup is included in the repository.

The offline firmware-diff command validates the export manifest, exact section coverage, per-section hashes, identity pages and pinned target package hashes, then compares bytes at matching absolute section offsets. It does not interpret relocated code, infer a safe patch, or establish a recovery mechanism.


## Bytecode-backed FOTA queue and workspace status (0.29.0)

Analyzed the user-provided AB1562_UT 2020071618 APK statically (SHA-256 33c30b01384b1c7c9e0de8022dd1de6af58a2da453eb9704058c0b7b6455209b). No APK execution and no APK or private dumps in the repository. This is evidence from an older SDK, not proof of modern S505 behavior.

- RespQueryPartitionInfo.extractRespPartitionInfo parses Recipient, PartitionID, StorageType, Address, Length. Airoha1562FotaMgr.createQueryFotaPartitionInfo and createQueryFileSystemPartitionInfo select IDs 0 and 1. This corroborates the candidate labels; actual workspace behavior must still be verified.
- startUpdateDualFotaPartition calls configAgentReady and configPartnerReady, then configUpdateAgentFotaPartitionStages and configUpdatePartnerFotaPartitionStages, then queues Partner/Agent battery, Partner/Agent stop, Partner/Agent commit. Follow Queue.offer order, not object allocation order. DSP suspension is conditional on isBackgroundMode. Per-side queue is partition query, FOTA start, start transaction, erase status, compare, lock/unlock, erase, write, integrity, write state. The Partner branch queries available destinations first. State-writing branch values 0x0211/0x0311 are not treated as validated S505 semantics.
- FotaStage_13_GetEraseStatus.genRacePackets reads the input stream in 4096-byte FF-initialized buffers and starts at the returned partition address. FotaStage_12_WriteFlash builds StoragePageData and RaceCmdStoragePageProgram. The comparison phase uses SHA-256 for existing workspace content, not installed destination sections. Do not derive a live delta plan from the original/target diff.
- FotaStage_13_GetEraseStatus uses RACE 0x0433, response type 0x5d; request count then recipient, storage type, partition address. Response layout is status, count, recipient, storage, address, length, bitmap-byte length, bitmap. The SDK interprets bits MSB first. FotaStage_23_GetEraseStatusRelay inherits this parser and wraps via 0x0d01. New optional workspace query uses only the exact observed S505 partition layout, verifies the response bounds, and reports set/clear bit counts without claiming modern erase semantics.
- Offline fota-plan models the old dual queue with original complete package bytes, explicit physical routing, bounds and integrity checks, simulated failure at every stage, and no automatic resume across an ambiguous commit. It does not reproduce device firmware, live state mutations, partial-skip branches or wire-level update operations. No hardware writes implemented.
- The uploaded archive was independently checked in the analysis runtime: inner archive SHA-256 agrees with the user's export report. Exact original distributed .23 package remains unavailable in the searched catalog.


## Legacy program-page codec (0.30.0)

Static DEX inspection: StoragePageData.toRaw serializes CRC byte, four-byte address, and 256 data bytes; RaceCmdStoragePageProgram builds a storage type/count prefix and command 0x0402. FotaStage_12_WriteFlash defaults to one page per request, creates 256-byte FF-padded data, skips all-FF pages, and pushes pages onto a per-sector stack before popping. Converter.intToByteArray uses little endian. Relay stage wraps the same packet through the peer route. CRC8(0) uses a table generated by polynomial 0x31 with an initially zero accumulator and final byte bit reversal. All 256 table entries were independently compared with the supplied APK's embedded table. This is not the commonly substituted reflected-input CRC-8/MAXIM algorithm.

The new codec is offline only. It validates frame size, address bounds, route and CRC, reconstructs the original package in an explicitly simulated erased workspace, and reports counts and stream hashes. It does not send program commands. Both original .153 packages have 5,440 aligned pages, of which 5,412 are nonblank and 28 all-FF. The modeled direct requests total 1,455,828 bytes and relay requests 1,499,124 bytes per package, excluding responses and other stages. Actual transport fragmentation, retry semantics, state and activation remain unverified on S505. All-FF omission is conditional on an erased destination; do not assume the real workspace is erased.

The older SDK integrity stage builds its own partition-selector request rather than transmitting a host-calculated page CRC as the final package integrity proof. The offline model does not claim to reproduce the device-side integrity operation.


## Offline page confirmation and ambiguous outcomes (0.31.0)

Reopened the supplied APK and inspected FotaStage_12_WriteFlash.parsePayloadAndCheckCompeted, FotaStage_22_WriteFlashRelay.<init>, FotaStage.handleResp, and RelayRespExtracter.extractRelayRespPacket. The direct programming stage expects RACE 0x0402 type 0x5b. It reads page count at full-frame offset 8 and looks up commands by their four-byte returned addresses starting at offset 9. The relay stage expects an inner 0x0402/0x5b, extracted at offset 8 of the outer frame. The legacy parser treats status 0 and 0xD1 as successful; the meaning of 0xD1 on modern S505 remains unknown. Commit parser separately recognizes status 0x15 as BATTERY_LOW. Neither is validated on S505.

The offline confirmation profile deliberately accepts only status zero, one page, expected address, exact lengths and (for partner) an explicit successful relay acknowledgement followed by the matching nested response. Byte 7 is assumed zero for the synthetic profile; its semantics are not established by the legacy write parser. The synthetic response is not a captured response. Unknown 0xD1 is rejected rather than guessed. The older RacePacket also contains a conditional FOTA-mode header path; which transport mode applies to modern live writes remains unresolved.

The replay model uses one outstanding page, models two indistinguishable lost-response cases (before and after applying a page), rejects wrong-address, wrong-route, duplicate, error-status and corrupt frames, and requires exact final simulated readback. It performs no retries, no device access and no actual recovery. Successful synthetic responses do not establish real flash success. The real packages are replayed in both route assignments by fota-plan. Earlier user output demonstrated the 30-stage queue model for each role and 60 stage-boundary failures, but not a live workspace query or a program confirmation. These remain hardware gates.


## Workspace SHA-256 comparison (0.32.0)

Reopened the supplied AB1562_UT APK (SHA-256 33c30b01384b1c7c9e0de8022dd1de6af58a2da453eb9704058c0b7b6455209b) and inspected RaceCmdGetStoragePartitionSHA256 constructors and FotaStage_14_ComparePartition.generateCmd / parsePayloadAndCheckCompeted. Command 0x0431 requests the SHA-256 of an address/length range. The TWS-aware constructor contains count, recipient, storage type, four-byte address and four-byte length. There is also an older 10-byte constructor with a different field order. The compare parser expects notification type 0x5d, recipient at full-frame offset 8, storage at 9, address at 10, length at 14, and 32 digest bytes at 18. The original code builds a combined comparison region and separately hashes the last non-erased sector. Exact modern grouping, status handling and the meaning of the remaining fields are not established.

The new workspace_compare module includes a conservative synthetic response profile with exact range and digest-length validation, but does not send a query. It deliberately models each 4 KiB sector independently rather than claiming to reproduce the legacy grouping algorithm. It compares known synthetic workspace bytes (including FF padding), preserves exact matches, models erase only for dirty mismatching sectors, counts nonblank page transfers and checks complete simulated readback. Unknown or incomplete data cannot authorize skipping or resume. Real package statistics computed independently from the local .153 files: 340 sectors, 5,412 nonblank pages per side; synthetic first 170 matching sectors leave 2,706 pages. These are not measurements of actual earbud workspace contents. No actual device access or mutations.


## FlyCC cross-check and transaction event guard (0.33.0)

Re-inspected the supplied FlyCC-source.zip (SHA-256 27fd55ff791c98351471d2427c2f58bebd68dda6b4d8ff28f2c4ee6b81827200). Manifest: com.airoha.twshelper, versionName 2.0.29, versionCode 2023052214, compile/target SDK 33, application com.stub.StubApp. There are 1,584 non-directory files excluding __MACOSX, and only five Java files (StubApp, R, DtcLoader, Configuration, a). The archive contains Jiagu native libraries, not the actual Java FOTA implementation. Resources include fragment_tws_fota_1562, yfy_fragment_tws_fota_1562, yfy_fragment_tws_fota_157x and fragment_flycc_tws_fota. English strings identify cancellation on agent/SP loss, timeout, not allowed, FOTA failure, Bluetooth off and unexpected RHO ongoing/done. They also distinguish transfer completion from commit/reboot. These are UI-level evidence only, not numeric status codes or verified wire formats.

Public listings: https://flycc.net.cn/ advertised 2.0.35 (2026-10-15); https://flycc.vip/download/ links to https://apkdown.198509.xyz/index_zh.html; https://www.pgyer.com/apk/apk/com.airoha.twshelper lists older builds. Attempts to retrieve the Android binary failed (network/DNS and download errors). No new APK inspected or executed. Do not claim modern protocol equivalence.

Rechecked AB1562_UT bytecode (APK SHA-256 already pinned above): single FotaStart expects notification 0x1c08, StartTranscation 0x1c0a, WriteState 0x1c06, Stop 0x1c03, Commit response 0x1c02; relay stage constructors use distinct inner IDs/types (CommitRelay expects outer 0x0d01 type 0x5b, unlike other listed relay stages using 0x5d). This is an important reason not to reuse a generic read-only notification envelope for every transaction reply. No new live packet encoder or command dispatch.

The offline transaction guard consumes typed *synthetic* events bound to session, queue index, side, role and stage. It requires exact package hash evidence before marking each simulated side, both sides marked before stop, both sides stopped before commit, and Partner then Agent commits. The digest field is simulator evidence, not asserted device response content. Unknown nonzero status, unexpected event, duplicate response, or cancellation terminates the model. No retry/resume, no physical state claim. The eight FlyCC UI-derived categories are exercised at every stage boundary for both roles (480 modeled cancellations total for the normal 30-stage queue). The model is not a verified SDK implementation or actual recovery mechanism.


## Calibrated SHA256 sampling (0.34.0)

Reopened actual AB1562_UT DEX and confirmed the 11-byte payload of RaceCmdGetStoragePartitionSHA256's TWS-aware constructor: count=1, recipient, storage type, address and length. FotaStage_14_ComparePartition parses type 0x5d, address at offset 10, length at 14, digest at 18. The stricter status/count/recipient profile is still experimental. An independent live check is needed; earlier synthetic replies alone cannot validate it.

The opt-in fota-info --workspace-hash path checks both known partition records, verifies local checkpoint 0x15000, rereads that 4 KiB sector through the already tested storage read, and requires its SHA256 to match both checkpoint and device-reported SHA256. Only after that calibration for a route does it sample the first candidate workspace sector at 0x244000 twice, with both physical identities rechecked between operations. The legacy SDK normally hashes workspace ranges; the device may reject a calibration query outside workspace, in which case the diagnostic stops. No alternative command is guessed. No arbitrary range or raw storage export. This does not independently verify workspace bytes or establish all workspace contents, readiness or resumability. Hardware compatibility of the hash query is pending.

Local independent calculations on supplied original .153 packages: first 4 KiB SHA256 left d8e6f3cb22a3d9e02d4fc511f7f1b6baa77c4fa3bf7c654522745562cb31ae7d, right 3f0fce9f454769d294c402b088f08f7dbb4d7aede47da34cd5e439d84b44d012. The SHA256 of 4096 FF bytes is f47a8ec3e9aff2318d896942282ad4fe37d6391c82914f54a5da8a37de1300c6. The plan emits these from input bytes; no hard-coded comparison against a live side. v0.33.0 CI passed.


## Integrated offline transfer and transaction (0.35.0)

Reopened the supplied AB1562_UT APK (SHA-256 33c30b01384b1c7c9e0de8022dd1de6af58a2da453eb9704058c0b7b6455209b) and inspected DEX call sites. FotaStage.getData polls a RacePacket, marks it Sent, starts a response timer if needed, and returns RacePacket.getRaw(). RaceCmdRelayPass also calls the inner packet's getRaw(). The zero-argument getRaw invokes getRaw(0), whose first byte is 5 + the argument. getRawFotaMode conditionally uses mCmdHeader, initialized to 0x10, but the only direct caller found by the DEX scan is RacePacket.toHexString. No direct calls to setIsFotaStarted were found. This resolves the apparent alternative-header question for the inspected legacy stage send path, not for every SDK/transport/version. The SDK does contain a reSendCmd method handling Error packet states, with a special 0xD0 branch; this is not evidence that a blind retransmission is safe on S505.

The integrated replay now drives the queue guard with the actual reconstructed package digest and confirmed page count from the offline page replay. It does not synthesize successful integrity evidence directly from the expected package hash. Non-data stages still use synthetic confirmations, and the replay assumes erased model storage. Both real input packages are replayed in both role assignments when fota-plan runs. A 68-case small-payload fault matrix covers first/last nonblank page failures (plus final readback failure), both sides and both roles. No simulated commit may follow a transfer failure. Cancellation after an earlier confirmed mutating stage requires reconciliation even if no command is currently in flight; late cancellation after model completion does not reopen it. No live firmware commands, resume or recovery implementation. v0.34.0 CI passed.


## Fixed legacy control request profiles (0.36.0)

Re-inspected the exact supplied AB1562_UT APK, SHA-256 33c30b01384b1c7c9e0de8022dd1de6af58a2da453eb9704058c0b7b6455209b, using DEX code units. Sources: FotaStage_00_FotaStart.genRacePackets, FotaStage_01_StartTranscation.genRacePackets, FotaStage_01_Lock_Unlock.createRacePacket, FotaStage_04_CheckIntegrityStorage.genRacePackets, FotaStage_WriteState.genRacePackets, FotaStage_06_Stop.genRacePackets, FotaStage_05_Commit.genRacePackets, Converter.shortToBytes and the corresponding relay constructors. Manager startUpdateDualFotaPartition passes true to configUpdateAgentFotaPartitionStages, selecting 0x0311 rather than the alternative 0x0211; the Partner branch selects 0x0311. Converter writes low byte first. The normal dual Stop constructor receives reason 4, and its builder prepends 7 before the recipient count. Unlock uses count/recipient/storage/flag, with flag zero selected by the manager. Integrity uses count/recipient/storage, not a host SHA256 payload. These are request facts for the old SDK, with the tested partition recipient/storage substituted. They do not establish modern device semantics.

Direct control constructors expect notification type 0x5d except Commit, which expects 0x5b. Corresponding relay constructors expect outer 0x0d01 and nested command/type; CommitRelay uses 0x5b at both layers. The legacy relay extractor strips eight bytes. The fixed offline codec generates requests only in memory, and deliberately models a minimal status-only synthetic response (not an independently captured response, no claim about ACK sequencing). Status 0x15 is labeled BATTERY_LOW by the old Commit parser. Other nonzero statuses are conservatively rejected. No live control parser/dispatch, erase or activation API is exposed. The integrated model checks each selected control confirmation before progressing; simulated integrity still depends on page replay evidence. Live transport negotiation, exact response bodies, recovery and compatibility remain unverified. v0.35.1 CI passed.


## Integrated synthetic workspace replay (0.37.0)

The earlier workspace comparison and page replay now share an explicit synthetic workspace snapshot for each side. At the compare stage unknown contents terminate the transaction. At the modeled erase stage only dirty mismatching sectors are cleared; the subsequent offline page replay independently requires each prepared sector to be entirely erased or identical to its target. Even a zero-page transfer requires exact full padded-image readback before synthetic integrity and commit. Mixed matching-prefix/dirty inputs run through the original package replay in fota-plan with both role assignments. Seven new tests cover 32 known snapshot combinations, unknown contents, dirty padding, failure after a remaining page is applied, and zero-transfer readback failure. These are simulated snapshots, not evidence of live workspace state or a safe skip/resume procedure. No live write or erase implementation has been added; compatibility and recovery remain unverified.


## Synthetic erase interruption model (0.38.0)

The offline preparation stage now models each dirty mismatching sector separately. Loss before or after a modeled erase, illustrative partial change during simulated power loss, and failed readback produce indistinguishable host-visible reports: the previously confirmed sector indices, the current ambiguous index, and no prepared bytes or digest. The transaction terminates before the affected side's program stage; earlier peer evidence is preserved without implying a rollback. The offline fota-plan exercises 32 first/last-sector fault cases across both roles and physical sides. This is not a model of actual flash physics, wire acknowledgement behavior, or a recovery procedure. No device mutation, automatic retry or resume is added.


## Synthetic post-interruption reconciliation (0.39.0)

The offline classifier consumes an interrupted integrated replay and two consistent synthetic pair observations. It validates the confirmed queue prefix, physical identities, role binding and distinct synthetic session, then classifies workspace bytes without erasing or programming them. A changed Agent between sessions does not change the original physical commit history. Missing or changed observations are insufficient; mixed version labels and unresolved commit outcomes require manual review. Even two candidate labels and fully matching workspaces prove neither device activation nor recovery. The 96-case matrix uses synthetic labels rather than assuming a mapping from the candidate filename to a real reported firmware version. No real freshness, live reconnection, FOTA state decoding, or restart procedure has been established. All recovery, resume and flash approval flags remain false.


## Durable synthetic stage journal (0.40.0)

The optional single-writer local journal records a schema and package hashes, then each synthetic stage begin and accepted confirmation; explicit failure records an abort. Each canonical JSON line has a chained SHA-256 and is flushed and fsynced before proceeding. File creation is exclusive and private, and the parent directory is synced where directory descriptors are supported. Read-only inspection reconstructs the queue prefix and commit history, reports a pending stage or interruption between stages, and never returns a resumable transaction. Torn lines, modified records and impossible queue transitions are rejected. The tests exercise 120 retained prefixes (before and during each of 30 stages for each Agent assignment). This is not authenticated logging: malicious rewriting or loss of an entire valid suffix may be undetectable; filesystem/hardware durability is not guaranteed. No live device access, recovery or flash authorization is added.


## Journal-bound reconciliation (0.41.0)

Interrupted integrated replay reports now include both physical package hashes. The offline reconciliation adapter validates a retained journal before accepting a synthetic pair observation and rejects mismatched package bindings or completed histories. The next unconfirmed queue boundary is distinguished from a recorded stage begin; it is not evidence that a command was sent. A retained Partner commit remains tied to its physical side even after a role swap. The reported final chain hash can optionally be compared with an independently supplied expected head, detecting a removed valid suffix relative to that checkpoint, but not proving authenticity or device state. The seven new regression tests include 240 combinations of retained prefixes and reconnect roles, external head mismatch, corruption and changed observations. Completed nominal journals are independently inspected by fota-plan when opted in. No real reconnect, flash operation or automatic recovery is implemented.


## Central read-only outbound policy and diagnostic summary (0.42.0)

All eight existing live RACE send sites now use a common outbound validator. Fixed direct and relay query profiles are independently pinned, with exact length, nesting, selector and storage-range checks. The variable storage-read envelope is restricted to the union of previously supported identity, backup and benchmark windows; narrower caller-level checks remain in place. The experimental workspace status and hash queries retain their fixed address/length profiles. Mutating legacy control profiles and page programming are rejected, including inside a relay. A source-level AST regression test checks for direct write_gatt_char references outside the policy module within the implementation package. This is not a security boundary against arbitrary Python code or firmware behavior. No new hardware commands are introduced. A conservative fota-info summary separates observed diagnostics from actual flash readiness; role-0 battery thresholds are illustrative, and reconnect-free observation is not proof of future link stability. Physical battery mapping, FOTA state interpretation, upgrade path and recovery remain unverified. Seven outbound and six diagnostic-summary regression tests were added; live hardware regression is pending.


## Combined offline preflight and bounded link observation (0.43.0)

The combined offline report independently invokes the existing raw probe re-decoder, pinned catalog check and original archive validator. Candidate hashes must agree across checks; successful fota-info now includes reference identity page digests which are compared with the archived pages. Captured version, state and partition records are compared by physical side, allowing a role change between sessions. The raw probe alone is not reference-bound, and reports cannot prove freshness or common-session identity. Target coverage is computed by exact byte intervals rather than assuming .153 coverage applies to other packages; padded staging fit is checked against the known candidate layout. Link-check is a bounded single-session read-only observation with no reconnect, repeating destination and role-0 battery queries with reference binding after each battery read. It reports completed cycles and whole-operation timing; neither these measurements nor diagnostic cross-checks establish physical power readiness, future link stability, live update compatibility or recovery. Hardware regression checklist is deferred until the pair is available. No new RACE commands or mutation APIs.


## Single-session diagnostic evidence bundle (0.44.0)

Opt-in capture reuses existing reference binding, FOTA queries, battery sampling and link observation within one guarded BLE connection. Raw probe replies are retained only when explicitly requested by the bundle collector; the normal fota-info report remains free of raw identity metadata. The link observation must match the earlier physical role/version mapping, and a final binding precedes success. The private bundle publishes three JSON reports followed by a hash/length manifest with exclusive names; handled failures preserve partial reports and an incomplete manifest. Unsealed directories after process kill or publication failure are not treated as valid. Offline inspection checks file integrity and re-decodes complete raw evidence; comparison requires two complete bundles with matching reference digests and compares per-side fields independently of roles, while battery and timing remain route/operation observations. Local checksums are not authenticated, local-clock timestamps do not prove chronology, and matching reports do not prove real state semantics, freshness, update compatibility or recovery. No new RACE request profiles or flash operations were introduced.


## Evidence catalog, capture analysis and APK inventory (0.45.0)

The command-family catalog separates exact-profile S505 hardware observations, legacy diagnostic profiles, experimental workspace queries and offline update profiles. Catalog membership does not grant outbound permission. The offline capture analyzer reconstructs TX/RX streams independently from one connection's JSONL payload chunks, validates the envelope and classifies direct, relayed and relay-ACK observations. It compares outgoing captured frames to the existing read-only policy and reports state bytes without interpreting their semantics; it does not infer request/reply correlation or successful update stages. Prior redacted S505 BLE responses are used for regression tests.

A bounded static APK inventory checks standard DEX header/table bounds and internal checksums, lists relevant defined class descriptors and native library names, and flags possible Jiagu/StubApp markers. It is not a complete DEX validator, decompiler, unpacker or publisher authentication mechanism. Protected dynamically loaded methods may not be visible. No APK execution or inclusion in the repository.

Public source check 2026-12-11: https://flycc.net.cn/ advertises Android 2.0.35 dated 2026-10-15; the community app list at https://airpodsreplicas.com/useful-apps also links FlyCC. Both download redirects (https://flycc.net.cn/go/android and https://airreps.link/flycc) were inaccessible in the research environment. No modern APK bytes, signature or SDK implementation were obtained. The RACE Toolkit upstream still describes its updater as non-TWS only. These listings add no evidence for S505 .23-to-.153 activation or recovery. No new live commands added.


## Capture correlation and APK comparison (0.46.0)

The offline capture classifier now includes conservative diagnostic correlation using a single outstanding exact request profile, route, command ID, strict known response decoder and applicable relay/battery acknowledgements. Unsupported requests, overlaps, missing/unmatched replies and duplicate acknowledgements cannot produce an overall successful correlation. Identical delayed or unsolicited replies may still be indistinguishable; no authenticated pairing, device freshness or update-stage success is inferred. HCI UART btsnoop v1 import requires independently selected ACL and ATT handles, reassembles fixed ATT CID 4 data across ACL fragments and rejects truncation, reported drops and observed selected-handle reuse. No automatic characteristic UUID mapping or connection-epoch proof. Real Android HCI capture regression remains pending; tests wrap existing diagnostic data in synthetic HCI records. Static APK comparison reports marker class and library name differences and identical DEX hashes, not method equivalence, publisher authenticity or dynamically loaded implementations. No modern FlyCC binary or successful S505 update trace obtained in this iteration. No live write or recovery path.


## Static DEX method and symbolic invocation inventory (0.47.0)

The optional method inventory is based on the AOSP [DEX format](https://source.android.com/docs/core/runtime/dex-format) and [Dalvik bytecode reference](https://source.android.com/docs/core/runtime/dalvik-bytecode). It reads encoded class-data methods and prototype tables in marker-matching classes, records exact signatures, access flags and instruction-only SHA-256, walks standard instruction boundaries and skips aligned switch/array data payloads. Ordinary and polymorphic invoke instructions yield symbolic method references, not resolved runtime callees; invoke-custom sites remain unresolved. No control-flow reachability, exception-handler analysis, semantic hashing, native analysis or dynamic loading is implemented. Comparison by signature reports changed fields, not behavioral equivalence. Bounds on selected methods, code units, references, signatures and report text limit analysis; malformed/unsupported data is rejected rather than guessed. Six regression tests use synthetic DEX table fixtures. The original private AB1562_UT and modern FlyCC APK bytes were not available for this implementation, so real-file coverage is unverified. No new evidence of the S505 update sequence, activation or recovery, and no live command changes.


## Static normal-flow and symbolic call-site graph (0.48.0)

The opt-in flow analyzer extends the standard Dalvik instruction walker with signed goto and conditional targets, packed/sparse switch target/key validation and array payload validation. Edges must target executable instruction boundaries, and reachable fallthrough into payload data or outside the method is rejected. Reachability starts at offset zero and excludes exception-handler edges; it is an overapproximation of normal flow, not a runtime trace. Exact integer literals matching catalog command IDs are reported as candidates only, without register propagation or evidence of use. The APK call-site graph distinguishes signatures present in selected definitions from external references, reports symbolic call sites and optionally traverses normal-flow-reachable internal references from an explicitly selected method. It does not resolve virtual dispatch, invoke-custom, reflection, native or protected code. Nine synthetic regression tests cover branches, payloads and graph traversal. Original APK bytes remain unavailable; the actual modern FOTA state machine, activation and recovery remain unverified. No new BLE commands or mutation paths.


## Community update guide and app-family leads (2026-12-11)

User supplied [AirReps firmware update guide](https://airpodsreplicas.com/articles/how-to-update-fake-airpods-firmware). It describes a community workflow, not a vendor specification or a successful S505 transaction trace. The recommended charge level (80% or higher for buds and case), open powered case, awake host, sequential earbud transfers and a closed-case post-update wait are practical test hypotheses. The existing role-0 battery advisory remains unverified physically; neither case charge nor safe charging behavior during an S505 update is known. The guide's left/right transfer description must not be substituted for the legacy SDK's Agent/Partner order. The guide mentions retry/reset/reflash recovery; its linked [reset guide](https://airpodsreplicas.com/articles/how-to-reset-fake-airpods) emphasizes pairing-state resets and model-dependent behavior, not proof of an independent bootloader or restoration of flash. Do not test by deliberately interrupting an update.

The [app directory](https://airpodsreplicas.com/useful-apps) distinguishes TigerBuilder/Airoha FlyCC from HR Airoha builds using BullSuper/G&Link, with CloudCC retained as a TigerBuilder workaround. AB1562AE silicon alone does not identify the firmware vendor or prove an approved .23-to-.153 path. Compare model-specific evidence before selecting a utility. The [FlyCC guide](https://airpodsreplicas.com/articles/flycc-app-guide) and [configuration note](https://airpodsreplicas.com/articles/airpods-popup-toggle) report settings loss after updates on Pro 3 V7 TB/YFY, a different model; this motivates pre/post configuration observations but does not establish S505 configuration locations or permission to write them. The linked open-source airreps-popup utility is a potential reference for transport research only; do not transfer its model-specific settings commands or modify serials. FlyCC and CloudCC download redirects remain inaccessible in this research environment; no APK obtained. No implementation or outbound policy changes in this documentation update.


## Alternate Classic transport research (0.49.0)

Reviewed the public [airreps-popup](https://github.com/airpodsreplicas/airreps-popup) README and transport implementations (`airreps_popup/transport/ble_gatt.py` blob d1bed298455cc7833e8806e94e00fb0afe409412; `classic_macos.py` blob 1dd010f1128593bfb0225e5ab8661a61d44133df; `rfcomm_socket.py` blob 9020a81a68901b5d208643e97ffc0bbde22f6ee4). Its BLE service and TX/RX UUIDs agree with ours; it also uses Classic RFCOMM channel 21 on a different Airoha 1571/YFY model. This establishes a useful alternative transport lead, not S505 channel availability, compatibility or stability. A separate experimental Classic probe uses explicit device/channel selection and the existing nine TWS diagnostic requests, validated by the independent outbound policy at send time. No memory or model-specific settings operations are ported. Strict reply framing and relay ACK checks stop on unexpected data; delayed identical responses cannot always be distinguished. Linux sockets and optional macOS IOBluetooth backend are implemented, but only mock stream tests are available. No automatic switching or retries. macOS synchronous OS calls lack a hard end-to-end timeout. The offline transport comparison re-decodes both raw observations and compares reported physical sides, build, version, layout and state without assuming common identity or equivalent behavior. The community guide remains practical evidence only; no new modern FlyCC binary, verified activation sequence or recovery mechanism was obtained.


## Actual CloudCC and FlyCC APK observations (0.50.0, 2026-12-11)

User supplied CloudCC_v1.1.10.apk (SHA-256 85d1489227c72a7786617e099bd348217817f018702b99849b627a1b34351683) and FlyCC_v2.0.29.apk (29d220a948b47562085c3cd0acff520ed3646b041a5282eed66d8fdeed1de092). Both ZIP CRC scans completed without errors. Both have one DEX 035 entry, four declared classes (StubApp and three loader utility classes; CloudCC qihoo, FlyCC tianyu), assets/.jgapp and four Jiagu architecture assets. The DEX Adler-32 matches but internal SHA-1 does not in either file. CloudCC DEX is 1,785,468 bytes, declared data end 24,980; FlyCC 1,996,748 bytes, declared data end 20,812. The bytes after these ends are 1,760,488 and 1,975,936 respectively; both have entropy approximately 8 bits/byte. This is consistent with protected containers, not proof of a particular cipher or recoverable executable format. No loader was executed or opaque bytes unpacked. Publisher authenticity unverified. The existing strict DEX analyzer correctly rejects these files; new apk-survey reports metadata and bounded global string-pool UI hints without treating them as verified code.

The actual resources in both APKs include Agent/Partner firmware labels, local firmware selection and a message instructing the user to update the filesystem after firmware success. This is useful corroboration of distinct firmware/filesystem workflows already observed in the legacy SDK, not proof of S505 needing a filesystem update or its sequencing. FlyCC contains YfyDataCode and additional ANC/map native library names absent from CloudCC; native behavior has not been established. No live operations changed. The older AB1562_UT 1.2.2.2020071618 listing is https://www.pgyer.com/apk/apk/com.airoha.ab1562/download ; a separate forum listing https://apk.tw/thread-967847-1-1.html mentions AirohaSDK_UT 1.4.4.2020121515, not yet obtained. APKs remain private and are not committed.


## Actual BullSuper 1562 SDK comparison (0.51.0, 2026-12-11)

User supplied AB1562_UT 2020071618 SHA-256 33c30b01384b1c7c9e0de8022dd1de6af58a2da453eb9704058c0b7b6455209b (exact prior research copy), BullSuper SHA-256 3e95f13914fcf8ff3154eeec9cbb0426ca2006e620e5db5206f6e4ed152eb61c. Both ZIP CRC checks passed. Legacy classes.dex SHA-256 7d5a2f73b41dbd744626d6f0046a8733e77d4c94dec65b1887f60075d3137f6e, 4128 class definitions, declared data spans entire file, Adler-32 matches, SHA-1 mismatch. BullSuper has 19 DEX 035 files, 12449 class definitions total, all standard SHA-1/Adler-32 checks match; primary DEX SHA-256 2971991a724b61f8880138168074692777210b65b20f0db6c9ac97eb127cd17b. It contains real libfota155x, libfota1562 and libfota1568 definitions (not only protected stubs). Publisher authenticity and S505 firmware compatibility are unverified.

Independent local static instruction/table inspection: legacy libfota namespace 118 classes/512 methods, BullSuper libfota1562 107 classes/541 methods. Normalize the namespace only: 437 common signatures, 387 equal ordered symbolic invoke target lists, 50 changed lists, 104 added and 75 removed signatures. Class renaming beyond the namespace is not normalized; equal lists are not semantic equivalence. configAgentReady, configPartnerReady, configUpdateAgentFotaPartitionStages and configUpdatePartnerFotaPartitionStages have equal target lists. startUpdateDualFotaPartition differs: legacy calls Agent readiness before Partner and contains six explicit final Queue.offer calls for battery/stop/commit stages; BullSuper calls Partner readiness before Agent, configures both transfer sequences, and its two final offers refer to direct/relay state queries. The filesystem entry method also differs. BullSuper startTwsCommit is separate and includes battery, integrity and commit stage references; handleTwsQueriedStates includes comparisons of both integer state fields and references to RestoreNewFileSystem, startTwsCommit and startTwsReset. Its Ex1562 manager has a distinct state-driven handler and transfer-completed notifications. These are static observations, not evidence of live firmware transitions or authorization. In particular the existing 2020 queue simulation must not be promoted as a BullSuper or modern S505 sequence. Keep state values uninterpreted on actual S505 until corroborated. No hardware commands added.

New sdk-compare reproduces selected namespace symbolic-reference comparison using bounded DEX parser, preserving strict default inventory validation and an explicit exact legacy APK+DEX digest exception for the known SHA-1 discrepancy. Real APK analysis above used an independent local table/instruction parser; repository CLI and five regression tests are separately tracked by CI. No APK bytes committed.
