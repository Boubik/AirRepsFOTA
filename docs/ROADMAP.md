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
- [ ] Run independent candidate audit and private export.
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
- [ ] Build an offline simulator based on verified protocol evidence.
- [ ] Review power, transport, integrity and rollback gates before enabling any write operation.

No flash update is enabled. A complete target-section backup is not a restorable full image.
