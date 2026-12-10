#!/usr/bin/env python3
"""Experimental battery query; only role 0, no update or configuration commands."""
import argparse
import asyncio
import json
import logging
import sys
from airreps.airreps_fota import SERVICE, RX, TX, RaceFrames, require
from airreps.flash_probe import probe
from airreps.sector_backup import identities

REQUEST = bytes.fromhex('055a0300d60c00')
ACK = bytes.fromhex('055b0300d60c00')


def decode_battery(frame):
    require(len(frame) == 9 and frame[:6] == bytes.fromhex('055d0500d60c'), 'Unexpected battery notification layout')
    status, role, level = frame[6:]
    require(status == 0 and role == 0 and level <= 100, 'Invalid battery status/role/level')
    return level


async def read_battery(client, timeout):
    service = client.services.get_service(SERVICE)
    require(service is not None, 'Missing RACE service')
    rx, tx = service.get_characteristic(RX), service.get_characteristic(TX)
    require(rx is not None and tx is not None and 'notify' in rx.properties and 'write' in tx.properties, 'Unexpected characteristics')
    queue, frames = asyncio.Queue(), RaceFrames()
    def notify(_, data):
        try:
            for frame in frames.feed(data):
                queue.put_nowait(frame)
        except ValueError as exc:
            queue.put_nowait(exc)
    async def receive():
        ack = False
        while True:
            frame = await queue.get()
            if isinstance(frame, Exception): raise frame
            if frame[4:6] != b'\xd6\x0c': continue
            if frame[1] == 0x5b:
                require(frame == ACK and not ack, 'Battery ACK rejected or duplicated')
                ack = True
            elif ack:
                return decode_battery(frame)
            # Unsolicited battery notifications before ACK are not measurements.
    await asyncio.wait_for(client.start_notify(rx, notify), timeout)
    try:
        if not client.is_connected: raise ConnectionError('Disconnected before battery query')
        await asyncio.wait_for(client.write_gatt_char(tx, REQUEST, response=True), timeout)
        return await asyncio.wait_for(receive(), timeout)
    finally:
        if client.is_connected:
            await asyncio.wait_for(client.stop_notify(rx), 5)


async def sample(client, timeout):
    before = await identities(client, timeout)
    levels = [await read_battery(client, timeout), await read_battery(client, timeout)]
    require(await identities(client, timeout) == before, 'Roles changed during battery sample')
    return dict(agent=before[0][0], partner=before[0][1], firmware=before[1][0],
                role_0_percent_samples=levels, role_0_mapping_verified=False,
                left_percent=None, right_percent=None, case_percent=None,
                charging=None, lid_open=None, temperature=None,
                power_readiness_verified=False, flash_allowed=False)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--address',required=True); p.add_argument('--timeout',type=float,default=10)
    a=p.parse_args(); logging.basicConfig(level=logging.INFO)
    try:
        require(0<a.timeout<=60,'Invalid timeout')
        print(json.dumps(asyncio.run(probe(a.address,a.timeout,3,verifier=sample)),indent=2))
    except Exception as exc:
        print(f'ERROR: {type(exc).__name__}: {exc}',file=sys.stderr); return 1
    return 0

if __name__=='__main__': sys.exit(main())
