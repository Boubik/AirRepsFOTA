"""Bounded, read-only link observation on the reference-bound S505 pair."""
import argparse
import asyncio
import json
import logging
from pathlib import Path
import statistics
import time

from airreps.airreps_fota import require
from airreps.devices import choose
from airreps.flash_probe import probe
from airreps.guarded_backup import guard
from airreps.range_backup import bind, reference
from airreps.fota_info import read_destinations
from airreps.telemetry import read_battery


def timing_summary(samples):
    if not samples:
        return None
    return dict(count=len(samples),minimum_ms=round(min(samples)*1000,2),
                median_ms=round(statistics.median(samples)*1000,2),
                maximum_ms=round(max(samples)*1000,2))


async def observe(client,timeout,refs,report,*,cycles=3,expected=None):
    require(type(cycles) is int and 1<=cycles<=10,'Cycles must be 1..10')
    report.update(scope='single_read_only_ble_session',requested_cycles=cycles,completed_cycles=0,
                  cycles=[],phase='initial_binding',observation_complete=False,
                  future_link_stability_verified=False,flash_allowed=False)
    timings={}
    async def measured(name,operation,*args,**kwargs):
        report['phase']=name
        require(client.is_connected,'Disconnected before '+name)
        start=time.monotonic()
        result=await operation(*args,**kwargs)
        require(client.is_connected,'Disconnected during '+name)
        elapsed=time.monotonic()-start
        timings.setdefault(name,[]).append(elapsed)
        report['operation_timing']={k:timing_summary(v) for k,v in timings.items()}
        return result
    initial=await measured('initial_binding',bind,client,timeout,refs)
    require(expected is None or initial==expected,'Role or version changed before link observation')
    report['agent_side'],report['partner_side']=initial[0]
    for index in range(1,cycles+1):
        logging.info('Link observation cycle %d/%d: destinations, battery and identity binding',index,cycles)
        dest=await measured('destinations',read_destinations,client,timeout)
        a=await measured('battery_agent',read_battery,client,timeout)
        require(await measured('binding_after_agent',bind,client,timeout,refs,expected=initial)==initial,
                'Role or version changed')
        b=await measured('battery_partner',read_battery,client,timeout,partner=True)
        require(await measured('binding_after_partner',bind,client,timeout,refs,expected=initial)==initial,
                'Role or version changed')
        report['cycles'].append(dict(index=index,destination_pattern_matches=dest['matches_partner_found_trace'],
                                     agent_role_0_percent=a,partner_role_0_percent=b))
        report['completed_cycles']=index
        logging.info('Link observation cycle %d/%d complete (role-0 samples: Agent %d%%, Partner %d%%)',index,cycles,a,b)
    report.update(phase='complete',observation_complete=True,reference_identity_sha256=dict(refs))
    return report


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--address')
    p.add_argument('--reference',type=Path,default=Path('backups/identity-sector-01'))
    p.add_argument('--out',type=Path,default=Path('backups/range-pilot-01'))
    p.add_argument('--cycles',type=int,choices=range(1,11),default=3)
    p.add_argument('--timeout',type=float,default=15)
    a=p.parse_args()
    logging.basicConfig(level=logging.INFO)
    report=dict(observation_complete=False,flash_allowed=False,future_link_stability_verified=False)
    status=0
    try:
        require(0<a.timeout<=60,'Invalid timeout')
        require(a.out.is_dir(),'Use existing backup directory')
        refs=reference(a.reference)
        with guard(a.out):
            async def start():
                address=await choose(a.address)
                async def verify(client,timeout):
                    return await observe(client,timeout,refs,report,cycles=a.cycles)
                return await probe(address,a.timeout,1,verifier=verify)
            asyncio.run(start())
    except KeyboardInterrupt:
        report['error']='Cancelled'
        status=130
    except Exception as exc:
        report['error']=f'{type(exc).__name__}: {exc}'
        status=1
    if status:
        report['observation_complete']=False
    print(json.dumps(report,indent=2))
    return status
