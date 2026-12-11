"""Central fail-closed outbound policy for repository-owned RACE BLE sends.

Independent of packet constructors. No firmware mutation is allowed. This
is a defense in depth for the existing CLI, not a sandbox for Python code or
a proof of firmware-side behavior.
"""
import struct

TX_UUID='43484152-2dab-3241-6972-6f6861424c45'
FIXED_DIRECT=frozenset(bytes.fromhex(s) for s in (
    '055a0200081e','055a02000103','055a0300001c00',
    '055a0400071c01ff','055a0400091c01ff','055a0700001c02ff00ff01',
    '055a0400041c01ff','055a0200000d','055a0300d60c00',
))
FIXED_RELAY=frozenset(bytes.fromhex(s) for s in (
    '055a0400071c01ff','055a0400091c01ff','055a0700001c02ff00ff01',
    '055a0400041c01ff','055a0300d60c00',
))
READ_RANGES=((0x14000,0x15000),(0x15000,0x163000),
             (0x19b000,0x1a6000),(0x1a6000,0x242000))


def _require(ok):
    if not ok:
        raise ValueError('Outbound RACE policy rejected command')


def _frame(raw):
    _require(type(raw) is bytes and 6<=len(raw)<=32 and raw[:2]==b'\x05\x5a'
             and int.from_bytes(raw[2:4],'little')==len(raw)-4)


def validate(raw):
    """Validate exactly one full immutable request, including relay payload."""
    _frame(raw)
    partner=raw[4:6]==b'\x01\x0d'
    if partner:
        _require(raw[6:8]==b'\x05\x07')
        raw=raw[8:]
        _frame(raw)
    if raw in (FIXED_RELAY if partner else FIXED_DIRECT):
        return 'diagnostic'
    command=raw[4:6]
    payload=raw[6:]
    if command==b'\x03\x04':
        _require(len(payload)==6)
        storage,pages,address=struct.unpack('<BBI',payload)
        _require(storage==0 and pages in (1,2,4,8,16,32,64,128) and address%256==0)
        end=address+pages*256
        _require(any(start<=address and end<=stop for start,stop in READ_RANGES))
        # Match the union of existing identity, fast and large benchmark modes.
        _require(pages==1 or (0x14000<=address and end<=0x15000 and pages<=16)
                 or (0x15000<=address and end<=0x1d000)
                 or (pages==16 and address%4096==0))
        return 'storage_read'
    if command==b'\x33\x04':
        _require(payload==struct.pack('<BBBI',1,255,0,0x244000))
        return 'workspace_status'
    if command==b'\x31\x04':
        _require(len(payload)==11)
        count,recipient,storage,address,length=struct.unpack('<BBBII',payload)
        _require((count,recipient,storage)==(1,255,0))
        # Exactly 28 bounded 64 KiB workspace windows; the final one
        # overlaps its predecessor and ends at the reported partition end.
        fixed=(address in (0x15000,0x244000) and length in (4096,16384,65536))
        window=(length==65536 and
                (address in range(0x244000,0x244000+27*65536,65536)
                 or address==0x244000+0x1bb000-65536))
        _require(fixed or window)
        return 'workspace_hash'
    raise ValueError('Outbound RACE policy rejected command')


async def send_readonly(client, tx, raw):
    _require(str(getattr(tx,'uuid','')).lower()==TX_UUID and
             'write' in getattr(tx,'properties',()))
    validate(raw)
    if not client.is_connected:
        raise ConnectionError('Disconnected before read-only RACE send')
    await client.write_gatt_char(tx,raw,response=True)
