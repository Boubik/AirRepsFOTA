"""Discover BLE candidates without connecting; require an explicit selection."""
import argparse
import asyncio
import sys
import logging
from dataclasses import dataclass


def bluetooth_unavailable(exc):
    """Typed Bleak adapter failures are terminal, not device link retries.

    Older supported Bleak releases may lack this exception; do not classify
    arbitrary strings as adapter failures.
    """
    try:
        from bleak.exc import BleakBluetoothNotAvailableError
    except ImportError:
        return False
    return isinstance(exc,BleakBluetoothNotAvailableError)


def log_bluetooth_unavailable(exc):
    reason=getattr(getattr(exc,'reason',None),'name',None)
    if reason is None:
        reason=next((getattr(arg,'name',None) for arg in exc.args
                     if getattr(arg,'name',None)),None)
    if reason=='POWERED_OFF':
        logging.error('Bluetooth is turned off. Enable Bluetooth on this computer and rerun; no automatic retry.')
    else:
        logging.error('Bluetooth adapter unavailable (%s). Check adapter, Bluetooth settings and permissions; no automatic retry.',
                      reason or 'unknown reason')


@dataclass(frozen=True)
class Candidate:
    address: str
    name: str
    rssi: int
    likely: bool


async def scan(timeout=6):
    from bleak import BleakScanner
    if not 0 < timeout <= 30:
        raise ValueError('Scan timeout must be within (0, 30] seconds')
    print(f'Scanning BLE for {timeout:g}s. Open the earbud case now.', file=sys.stderr)
    found = await BleakScanner.discover(timeout=timeout, return_adv=True)
    rows = []
    for device, adv in found.values():
        name = (adv.local_name or device.name or '').strip()
        likely = any(x in name.casefold() for x in ('airpod', 'cc ultra', 's505', 'airoha')) or any(u.casefold() == '5052494d-2dab-0341-6972-6f6861424c45' for u in adv.service_uuids)
        # Names and advertisements are hints only, never identity proof.
        rows.append(Candidate(device.address, name or '(unnamed)', adv.rssi, likely))
    return sorted(rows, key=lambda r: (not r.likely, r.name == '(unnamed)', -r.rssi, r.address))


def show(rows):
    for i, row in enumerate(rows, 1):
        name = ''.join(c if c.isprintable() else '?' for c in row.name)
        print(f'{i:3}. {name} | {row.address} | {row.rssi} dBm' + (' | possible earbuds' if row.likely else ''), file=sys.stderr)


async def choose(address=None):
    if address:
        return address
    if not sys.stdin.isatty():
        raise ValueError('No interactive terminal; use devices to list addresses, then pass --address')
    while True:
        rows = await scan()
        show(rows)
        if not rows:
            print('No BLE devices found. Open the case or check Bluetooth.', file=sys.stderr)
        print('Select device number, r to rescan, q to quit: ', end='', file=sys.stderr, flush=True)
        try:
            answer = input().strip().lower()
        except EOFError:
            raise KeyboardInterrupt from None
        if answer == 'q':
            raise KeyboardInterrupt
        if answer == 'r':
            continue
        if answer.isdecimal() and 1 <= int(answer) <= len(rows):
            selected = rows[int(answer)-1]
            print(f'Selected {selected.address}; live identity will be checked by the requested operation.', file=sys.stderr)
            return selected.address
        print('Invalid selection. Choose a number from the list or rescan.', file=sys.stderr)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--timeout', type=float, default=6)
    a = p.parse_args()
    try:
        rows = asyncio.run(scan(a.timeout))
        show(rows)
        if not rows:
            print('No BLE devices found.', file=sys.stderr)
        return 0
    except KeyboardInterrupt:
        return 130
    except Exception as exc:
        print(f'ERROR: {type(exc).__name__}: {exc}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
