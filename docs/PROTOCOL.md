# Protocol and hardware evidence

## Scope

Observed on a single S505 cc ultra AB1562AE_ENC+ pair running 31.6.505.23. Physical left/right markers were confirmed across swapped Agent/Partner roles. No vendor specification, approved upgrade path or restore procedure has been verified.

| RACE command | Purpose | Evidence |
| --- | --- | --- |
| 0x1e08 | SDK build | Actual command ID is 0x1e08 when bytes 08 1e are read little-endian; see code |
| 0x1c09 | Identity | Direct and relayed responses verified |
| 0x1c07 | Version | Both sides verified |
| 0x1c00 | Candidate partition info | Both sides verified; semantics unknown |
| 0x1c04 | State | Observed ffff; meaning unknown |
| 0x0d01 | TWS relay | ACK and inner response verified |
| 0x0403 | Storage page read | 256-byte read verified on both sides |
| 0x0cd6 | Battery role 0 | Matching unsolicited notification observed; query and physical mapping unverified |

The relay ACK 0xff is an observed rejection, not proof of sleep. The read-only readiness gate checks both identities and identity-page hashes twice. No mutating FOTA operations are implemented.

## Backup plan for .153

| Section | Start | Length |
| --- | --- | --- |
| Identity | 0x14000 | 0x1000 |
| Main | 0x15000 | 0x14e000 |
| Section 2 | 0x19b000 | 0xb000 |
| Section 3 | 0x1a6000 | 0x9c000 |

The identity sector is separate from 501 additional checkpoint blocks. All are inferred destination ranges from inspected packages, not a complete flash map. Candidate partition record 0: 0x244000/0x1bb000; record 1: 0x1a6000/0x9c000 (overlaps section 3). Never infer write permission from these records. Both target packages passed internal hash checks; authenticity and compatibility remain unverified.

## Performance research

The existing page protocol uses 256-byte reads. Upstream RACE Toolkit's ReadFlashPage constructor encodes a size-derived page count. Larger reads may reduce round trips, but the S505 response framing, relay limits and stability must be measured before changing the backup path. Do not pipeline requests without proven correlation. Two independent reads, physical-side checks and durable checkpoints remain required.

The reported observed throughput was roughly 0.6–0.8 KiB/s saved across both earbuds, excluding or including different session overhead depending on the log. Targeted scanning can avoid the fixed wait; it does not speed up flash reads. No firmware keep-awake command is verified.

## References

- [RACE Toolkit packet definitions](https://github.com/auracast-research/race-toolkit/blob/main/librace/packets.py)
- [Public same-model SPP trace](https://www.scribd.com/document/934445546/AirPods-pro-20250704-120528) (observational, not specification)
- [Battery research reference](https://docs.rs/hyper_headset/latest/src/hyper_headset/bluetooth.rs.html)
- [Bleak scanner API](https://bleak.readthedocs.io/en/stable/api/scanner.html)

### Confirmed multi-page behavior (0.20.0)

All 256/512/1024/2048/4096-byte request sizes passed two independent comparisons against the saved identity sector on both sides. The 4 KiB request returns 16 consecutive 256-byte response frames, not a single large response. Measured read-only KiB/s Agent/Partner: 1.506/1.656, 2.269/3.547, 9.554/6.131, 6.769/9.202, 12.052/10.907 respectively. This is a small-sector benchmark, not an end-to-end backup speed guarantee.


### Larger request research (0.21.0)

The page count is encoded in one byte. The new benchmark conservatively caps requests at 128 pages (32 KiB) and limits all larger reads to a previously verified 32 KiB pilot window. This does not establish the firmware's maximum page count, buffer capacity or supported relay size. Normal backup uses at most 16 pages per request and retains mixed-size cross-checking on the first new block of each connection. No firmware writes are enabled.


### Grouping versus request size (0.22.0)

A 32 KiB benchmark window with 4 KiB requests measured 22.689 KiB/s Agent and 18.276 KiB/s Partner in the better run. The 8 KiB request timed out twice before a complete result; 16/32 KiB were not tested. The hardware limit is unknown. Backup now defaults to groups of four contiguous 4 KiB requests per side/pass, not a 16 KiB request. This amortizes identity and notification setup overhead while retaining two full matching reads and identity checks at group boundaries. Grouped hardware performance is unverified.
