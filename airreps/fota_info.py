"""Read-only FOTA information collection for the tested S505 pair."""
import argparse
import asyncio
from airreps.outbound_policy import send_readonly
from airreps.diagnostic_readiness import evaluate as evaluate_readiness
import json
import logging
from pathlib import Path
import sys

from airreps.airreps_fota import SERVICE, RX, TX, RaceFrames, require, session, TWS_SEQUENCE
from airreps.devices import choose
from airreps.flash_probe import probe
from airreps.guarded_backup import guard, readiness, recoverable
from airreps.range_backup import bind, reference
from airreps.telemetry import read_battery
from airreps.workspace_status import read_status
from airreps.workspace_hash import sample as sample_hash,LARGE_SAMPLE,WIDE_SAMPLE,scan_workspace,MAX_MAP_BATCH,DEFAULT_MAP_BATCH

# Same-model SPP application trace, 2025-07-04. Exact destination response verified on S505 BLE.
DEST_REQUEST = bytes.fromhex('055a0200000d')
OBSERVED_PARTNER_FOUND = bytes.fromhex('055b0800000d000005070305')


def decode_destinations(frame):
    require(len(frame) >= 7 and frame[:2] == b'\x05\x5b' and
            frame[4:6] == b'\x00\x0d' and
            len(frame) == 4 + int.from_bytes(frame[2:4], 'little'),
            'Invalid available-destinations response')
    require(frame[6] == 0, f'Available-destinations query rejected: 0x{frame[6]:02x}')
    require(len(frame) <= 22, 'Unknown available-destinations layout')
    return dict(payload_hex=frame[6:].hex(),
                matches_partner_found_trace=frame == OBSERVED_PARTNER_FOUND,
                destination_mapping_verified=False)


async def read_destinations(client, timeout):
    service = client.services.get_service(SERVICE)
    require(service is not None, 'Missing RACE service')
    rx, tx = service.get_characteristic(RX), service.get_characteristic(TX)
    require(rx is not None and tx is not None and 'notify' in rx.properties and 'write' in tx.properties,
            'Unexpected characteristics')
    queue, assembler = asyncio.Queue(), RaceFrames()
    def notify(_, data):
        try:
            for frame in assembler.feed(data):
                queue.put_nowait(frame)
        except ValueError as exc:
            queue.put_nowait(exc)
    async def receive():
        while True:
            frame = await queue.get()
            if isinstance(frame, Exception):
                raise frame
            if frame[4:6] == DEST_REQUEST[4:6]:
                return decode_destinations(frame)
    await asyncio.wait_for(client.start_notify(rx, notify), timeout)
    try:
        if not client.is_connected:
            raise ConnectionError('Disconnected before destination query')
        await asyncio.wait_for(send_readonly(client, tx, DEST_REQUEST), timeout)
        result = await asyncio.wait_for(receive(), timeout)
    finally:
        if client.is_connected:
            await asyncio.wait_for(client.stop_notify(rx), 5)
    require(client.is_connected, 'Disconnected during destination query')
    return result


def summarize_queries(queries, initial):
    require(set(queries) == set(TWS_SEQUENCE) and not any('error' in r for r in queries.values()),
            'Incomplete FOTA information: ' + ', '.join(name for name in TWS_SEQUENCE
                if name not in queries or 'error' in queries[name]))
    result = {}
    for i, suffix in enumerate(('', '_partner')):
        ident = queries['identity'+suffix]
        version = queries['version'+suffix]['version']
        require(ident['side'] == initial[0][i] and version == initial[1][i],
                'Identity or version changed during FOTA information query')
        state = queries['state'+suffix]['state_hex']
        result[ident['side']] = dict(role=ident['role'], model=ident['model'], hardware=ident['hardware'],
            version=version, state_hex=state, state_interpretation='UNKNOWN (same-model trace)' if state=='ffff' else 'UNINTERPRETED',
            candidate_partitions=queries['tws_partition'+suffix]['records'])
    return result


def new_report():
    return dict(information_complete=False, reference_binding_verified=False,
                upgrade_path_verified=False, power_readiness_verified=False,
                fota_state_ready_verified=False, recovery_verified=False, flash_allowed=False)


async def collect(client, timeout, refs, report, *, initial=None, workspace=False, hash_root=None, raw_queries=None, hash_large=False, hash_wide=False, hash_map=False, hash_batch=None):
    report['phase'] = 'initial_binding'
    logging.info('Checking both live identities against the local backup')
    if initial is None:
        initial = await bind(client, timeout, refs)
    report['initial_reference_binding_verified'] = True
    logging.info('Querying available TWS destinations (experimental BLE query)')
    report['phase'] = 'destinations'
    report['available_destinations'] = await read_destinations(client, timeout)
    logging.info('Reading FOTA identity, version, partition and state information')
    report['phase'] = 'fota_queries'
    queries = await session(client, TWS_SEQUENCE, timeout)
    if raw_queries is not None:
        raw_queries.update(queries=queries,flash_allowed=False)
    report['sides'] = summarize_queries(queries, initial)
    logging.info('Reading battery role 0 on Agent and Partner twice (sensor mapping unverified)')
    levels, remote = [], []
    report['battery'] = dict(role_0_percent_samples=levels, partner_role_0_percent_samples=remote,
                             agent_side=initial[0][0], partner_side=initial[0][1],
                             route_binding_verified=False, physical_mapping_verified=False,
                             left_percent=None, right_percent=None, case_percent=None, charging=None)
    for i in range(1,3):
        report['phase'] = f'battery_agent_{i}'
        logging.info('  Battery sample %d/2: Agent (%s)', i, initial[0][0])
        levels.append(await read_battery(client, timeout))
        report['phase'] = f'bind_after_agent_{i}'
        logging.info('  Agent route returned %d%%; verifying identities', levels[-1])
        require(await bind(client, timeout, refs, expected=initial) == initial,
                'Roles changed between battery samples')
        report['phase'] = f'battery_partner_{i}'
        logging.info('  Battery sample %d/2: Partner (%s)', i, initial[0][1])
        remote.append(await read_battery(client, timeout, partner=True))
        report['phase'] = f'bind_after_partner_{i}'
        logging.info('  Partner route returned %d%%; verifying identities', remote[-1])
        require(await bind(client, timeout, refs, expected=initial) == initial,
                'Roles changed between battery samples')
    if workspace:
        report['workspace_status'] = {}
        for i,side in enumerate(initial[0]):
            report['phase'] = 'workspace_status_'+side
            logging.info('Reading experimental workspace erase status: %s',side)
            report['workspace_status'][side] = await read_status(client,timeout,report['sides'][side]['candidate_partitions'],partner=bool(i))
            require(await bind(client,timeout,refs,expected=initial)==initial,'Identity changed during workspace status')
    if hash_root is not None:
        report['phase'] = 'workspace_hash_calibration'
        report['workspace_hash'] = await sample_hash(client,timeout,refs,initial,report['sides'],hash_root,**({'length':WIDE_SAMPLE} if hash_wide or hash_map else {'length':LARGE_SAMPLE} if hash_large else {}))
        if hash_map:
            report['phase'] = 'workspace_hash_map'
            report['workspace_hash_map'] = await scan_workspace(client,timeout,refs,initial,report['sides'],report['workspace_hash'],**({'progress_root':hash_root/'workspace-map-v1','batch_limit':hash_batch} if hash_batch is not None else {}))
    report['phase'] = 'final_binding'
    logging.info('Final identity verification on both earbuds; finishing report')
    require(await bind(client, timeout, refs, expected=initial) == initial,
            'Identity changed during FOTA information collection')
    report['battery']['route_binding_verified'] = True
    if 'workspace_hash' in report:
        report['workspace_hash']['route_binding_verified'] = True
    if 'workspace_hash_map' in report:
        if hash_batch is not None:
            report['workspace_hash_map']['current_session_final_binding_verified'] = True
            logging.info('Historical workspace coverage: %d/%d windows',report['workspace_hash_map']['observed_windows'],report['workspace_hash_map']['total_windows'])
        else:
            report['workspace_hash_map']['route_binding_verified'] = True
    report.update(information_complete=True, reference_binding_verified=True, phase='complete',
                  reference_identity_sha256=dict(refs))
    logging.info('FOTA information complete; all requested observations and final binding verified')
    return report


async def collect_with_reconnect(address, timeout, refs, report, reconnects=3, *, workspace=False, hash_root=None, hash_large=False, hash_wide=False, hash_map=False, hash_batch=None):
    require(0 <= reconnects <= 10, 'Invalid reconnect limit')
    failures = []
    for attempt in range(reconnects + 1):
        # A partial report belongs to one session only; never merge data across roles.
        report.clear()
        report.update(new_report(), reconnects=attempt, prior_transport_errors=list(failures))
        async def verify(client, reply_timeout):
            report['phase'] = 'readiness'
            ready = await readiness(client, reply_timeout, refs)
            initial = ((ready['agent'], ready['partner']), (ready['version'],)*2)
            return await collect(client, reply_timeout, refs, report, initial=initial, **({'workspace':True} if workspace else {}), **({'hash_root':hash_root} if hash_root is not None else {}), **({'hash_large':True} if hash_large else {}), **({'hash_wide':True} if hash_wide else {}), **({'hash_map':True} if hash_map else {}), **({'hash_batch':hash_batch} if hash_batch is not None else {}))
        try:
            return await probe(address, timeout, 3, verifier=verify)
        except Exception as exc:
            report.update(information_complete=False, reference_binding_verified=False)
            if not recoverable(exc) or attempt == reconnects:
                raise
            failures.append(f'{type(exc).__name__}: {exc} (phase={report.get("phase", "connect")})')
            delay = min(5 * 2**attempt, 30)
            logging.warning('FOTA info interrupted (%s); fresh session %d/%d in %ds. Reopen case during scan if asleep.',
                            exc, attempt+1, reconnects, delay)
            if isinstance(exc, (TimeoutError, ConnectionError)) or '0xff' in str(exc).lower():
                logging.info('If repeated failures persist, stop, close case with both buds seated and charge about 60s; reopen for scan.')
            await asyncio.sleep(delay)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--address', help='BLE address/UUID; omit to choose interactively')
    p.add_argument('--reference', type=Path, default=Path('backups/identity-sector-01'))
    p.add_argument('--out', type=Path, default=Path('backups/range-pilot-01'), help='Existing backup directory for advisory lock only')
    p.add_argument('--workspace',action='store_true',help='Experimental read-only FOTA workspace bitmap from 2020 SDK')
    p.add_argument('--workspace-hash', action='store_true', help='Experimental calibrated SHA256 query on two fixed sectors')
    p.add_argument('--workspace-hash-range',action='store_true',help='Experimental fixed 16 KiB calibration and workspace sample')
    p.add_argument('--workspace-hash-64k',action='store_true',help='Experimental fixed 64 KiB calibration and workspace sample')
    p.add_argument('--workspace-hash-map',action='store_true',help='Calibrate 64 KiB on both sides, then cover workspace with repeated fixed windows')
    p.add_argument('--workspace-map-batch',type=int,nargs='?',const=DEFAULT_MAP_BATCH,choices=range(1,MAX_MAP_BATCH+1),help='Persist historical digest observations; up to N additional windows per session (default 10 when flag supplied; requires --workspace-hash-map)')
    p.add_argument('--timeout', type=float, default=15)
    p.add_argument('--reconnects', type=int, choices=range(11), default=3)
    p.add_argument('--verbose',action='store_true',help='Show detailed BLE and raw packet diagnostics')
    a = p.parse_args()
    logging.basicConfig(level=logging.DEBUG if a.verbose else logging.INFO, format='%(asctime)s %(levelname)s %(message)s', datefmt='%H:%M:%S')
    logging.getLogger('airreps').setLevel(logging.DEBUG if a.verbose else logging.WARNING)
    report = new_report()
    status = 0
    try:
        require(0 < a.timeout <= 60, 'Invalid timeout')
        require(sum((a.workspace,a.workspace_hash,a.workspace_hash_range,a.workspace_hash_64k,a.workspace_hash_map))<=1, 'Run one workspace experiment at a time')
        require(not a.workspace_hash_map or a.reconnects==0, 'Workspace map requires --reconnects 0')
        require(a.workspace_map_batch is None or a.workspace_hash_map, 'Batch requires --workspace-hash-map')
        require(a.out.is_dir(), 'Use existing backup directory')
        refs = reference(a.reference)
        with guard(a.out):
            async def start():
                address = await choose(a.address)
                return await collect_with_reconnect(address, a.timeout, refs, report, a.reconnects, workspace=a.workspace, hash_root=a.out if (a.workspace_hash or a.workspace_hash_range or a.workspace_hash_64k or a.workspace_hash_map) else None, hash_large=a.workspace_hash_range, hash_wide=a.workspace_hash_64k, hash_map=a.workspace_hash_map, hash_batch=a.workspace_map_batch)
            asyncio.run(start())
    except KeyboardInterrupt:
        report['error'] = 'Cancelled'; status = 130
    except Exception as exc:
        report['error'] = f'{type(exc).__name__}: {exc}'; status = 1
        logging.error('FOTA information stopped at %s: %s',report.get('phase','connect'),report['error'])
    if status:
        report.update(information_complete=False, reference_binding_verified=False)
        if 'battery' in report:
            report['battery']['route_binding_verified'] = False
        if 'workspace_hash' in report:
            report['workspace_hash']['route_binding_verified'] = False
        if 'workspace_hash_map' in report:
            report['workspace_hash_map']['route_binding_verified'] = False
            if 'current_session_final_binding_verified' in report['workspace_hash_map']:
                report['workspace_hash_map']['current_session_final_binding_verified'] = False
    report['diagnostic_readiness'] = evaluate_readiness(report)
    print(json.dumps(report, indent=2))
    return status


if __name__ == '__main__':
    raise SystemExit(main())
