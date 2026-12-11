#!/usr/bin/env python3
"""Experimental battery query; role 0 on direct and relayed targets; no update or configuration commands."""
import argparse
import asyncio
from airreps.outbound_policy import send_readonly
import json
import logging
import sys
from airreps.airreps_fota import SERVICE, RX, TX, RaceFrames, require
from airreps.flash_probe import probe
from airreps.sector_backup import identities

REQUEST = bytes.fromhex('055a0300d60c00')
ACK = bytes.fromhex('055b0300d60c00')
# Exact request and layered ACK sequence observed in same-model SPP trace.
PARTNER_REQUEST = bytes.fromhex('055a0b00010d0507055a0300d60c00')
RELAY_ACK = bytes.fromhex('055b0300010d00')
RELAY_PREFIX = bytes.fromhex('010d0507')


def unwrap_battery_relay(frame):
    require(len(frame) >= 14 and frame[:2] == b'\x05\x5d' and
            frame[4:8] == RELAY_PREFIX and
            len(frame) == 4 + int.from_bytes(frame[2:4], 'little'),
            'Invalid battery relay envelope')
    inner = frame[8:]
    require(inner[0] == 5 and inner[4:6] == b'\xd6\x0c' and
            len(inner) == 4 + int.from_bytes(inner[2:4], 'little'),
            'Invalid inner battery frame')
    return inner


def decode_battery(frame):
    require(len(frame) == 9 and frame[:6] == bytes.fromhex('055d0500d60c'), 'Unexpected battery notification layout')
    status, role, level = frame[6:]
    require(status == 0 and role == 0 and level <= 100, 'Invalid battery status/role/level')
    return level


async def read_battery(client, timeout, *, partner=False):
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
        relay_ack = False
        while True:
            frame = await queue.get()
            if isinstance(frame, Exception): raise frame
            if partner:
                # Direct battery notifications can be unsolicited; never use
                # them as evidence of a Partner response.
                if frame[4:6] != b'\x01\x0d':
                    continue
                if frame[1] == 0x5b:
                    require(frame == RELAY_ACK and not relay_ack, 'Battery relay ACK rejected or duplicated')
                    relay_ack = True
                    continue
                require(relay_ack, 'Missing battery relay ACK')
                frame = unwrap_battery_relay(frame)
            elif frame[4:6] != b'\xd6\x0c':
                continue
            if frame[1] == 0x5b:
                require(frame == ACK and not ack, 'Battery ACK rejected or duplicated')
                ack = True
            elif ack:
                return decode_battery(frame)
            elif partner:
                raise ValueError('Missing inner battery ACK')
            # Unsolicited direct battery notifications before ACK are not measurements.
    await asyncio.wait_for(client.start_notify(rx, notify), timeout)
    try:
        if not client.is_connected: raise ConnectionError('Disconnected before battery query')
        await asyncio.wait_for(send_readonly(client, tx, PARTNER_REQUEST if partner else REQUEST), timeout)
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
