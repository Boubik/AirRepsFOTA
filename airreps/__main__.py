"""Friendly command launcher; individual legacy entry points remain available."""
import argparse
import asyncio
import importlib
from pathlib import Path
import sys

from airreps.devices import choose

COMMANDS = {
    'devices': ('devices', 'List nearby BLE devices'),
    'identity': ('sector_backup', 'Create the initial identity-sector backup'),
    'backup': ('guarded_backup', 'Resume verified target-section backup'),
    'benchmark': ('read_benchmark', 'Measure read throughput against existing backup'),
    'transport-compare': ('transport_compare', 'Compare raw BLE and Classic observations offline'),
    'classic-probe': ('classic_probe', 'Experimental read-only Classic RFCOMM diagnostics'),
    'probe': ('airreps_fota', 'Read both earbud identities and firmware versions'),
    'battery': ('telemetry', 'Experimental battery query'),
    'recovery-review': ('recovery_review', 'Compare two retained post-event probes with a sealed baseline'),
    'diagnostic-bundle': ('diagnostic_bundle', 'Capture a private single-session diagnostic bundle'),
    'diagnostic-inspect': ('diagnostic_compare', 'Validate a retained diagnostic bundle offline'),
    'diagnostic-compare': ('diagnostic_compare', 'Compare two retained diagnostic bundles offline'),
    'apk-callgraph': ('apk_callgraph', 'Analyze symbolic method references and normal-flow reachability'),
    'ex1562-lab': ('ex1562_lab', 'Run integrated offline Ex1562 transfer laboratory'),
    'bullsuper-skip': ('bullsuper_skip', 'Inspect pinned SDK PartialSkip evidence offline'),
    'bullsuper-queue': ('bullsuper_queue', 'Inspect pinned SDK stage queues and synthetic interruptions offline'),
    'bullsuper-settings': ('bullsuper_settings', 'Inspect pinned SDK settings and filesystem evidence offline'),
    'bullsuper-factory': ('bullsuper_factory', 'Inspect pinned BullSuper factory and activation evidence offline'),
    'bullsuper-state': ('bullsuper_states', 'Inspect hypothetical pinned BullSuper state-handler effects offline'),
    'sdk-compare': ('sdk_compare', 'Compare pinned legacy and candidate 1562 SDK namespaces offline'),
    'apk-compare': ('apk_compare', 'Compare two APK inventories offline'),
    'capture-survey': ('capture_survey', 'Find RACE handle candidates in an existing btsnoop log or Android bugreport'),
    'btsnoop-inspect': ('btsnoop_import', 'Analyze selected ACL/ATT traffic in HCI UART capture'),
    'apk-survey': ('apk_survey', 'Survey protected APK metadata and resource text offline'),
    'apk-inventory': ('apk_inventory', 'Inspect APK DEX class inventory offline'),
    'race-catalog': ('race_catalog', 'List known RACE command families and evidence'),
    'race-capture': ('race_capture', 'Analyze captured RACE payload chunks offline'),
    'link-check': ('link_check', 'Observe bounded read-only BLE link cycles'),
    'combined-preflight': ('combined_preflight', 'Cross-check diagnostics, firmware and archive offline'),
    'workspace-review': ('workspace_review', 'Review historical digest map and candidate packages offline'),
    'update-trace': ('update_trace', 'Compare captured updater exchanges with SDK-derived profiles offline'),
    'fota-info': ('fota_info', 'Read FOTA information and experimental TWS/battery telemetry'),
    'fota-plan': ('fota_plan', 'Simulate the legacy dual-FOTA queue offline'),
    'journal-inspect': ('transaction_journal', 'Inspect a synthetic stage journal offline; never resume'),
    'firmware-diff': ('firmware_diff', 'Compare original audited sections with candidate firmware offline'),
    'firmware-check': ('firmware_check', 'Verify candidate packages against pinned public hashes'),
    'audit': ('backup_audit', 'Audit local backup against firmware pair'),
    'inspect': ('airreps_fota', 'Inspect a local firmware package'),
    'preflight': ('preflight', 'Offline firmware compatibility checks'),
}


def main():
    p = argparse.ArgumentParser(prog='python -m airreps', description='AirRepsFOTA — experimental read-only research toolkit', epilog='First run: identity. Then backup. No firmware writes are implemented.')
    p.add_argument('command', nargs='?', choices=COMMANDS, help='; '.join(f'{k}: {v[1]}' for k,v in COMMANDS.items()))
    p.add_argument('--version', action='store_true')
    args = sys.argv[1:]
    if not args or args[0] in ('-h','--help','--version'):
        a = p.parse_args(args)
        if a.version:
            print((Path(__file__).resolve().parent.parent/'VERSION').read_text().strip())
        else:
            p.print_help()
        return 0
    if args[0] not in COMMANDS:
        p.error('Unknown command: '+args[0])
    command, rest = args[0], args[1:]
    def has(flag):
        return any(x == flag or x.startswith(flag+'=') for x in rest)
    if '-h' not in rest and '--help' not in rest:
        try:
            if command in ('identity','probe','battery') and not has('--address'):
                rest += ['--address',asyncio.run(choose())]
            if command == 'identity':
                if not has('--out'):
                    Path('backups').mkdir(exist_ok=True)
                    rest += ['--out','backups/identity-sector-01']
            if command == 'backup':
                if not has('--target-sections') and not has('--pilot-only'):
                    rest += ['--target-sections']
                if not has('--limit-blocks'):
                    rest += ['--limit-blocks','16' if has('--pilot-only') else '501']
                rest = [x for x in rest if x != '--pilot-only']
        except KeyboardInterrupt:
            return 130
        except Exception as exc:
            print(f'ERROR: {exc}',file=sys.stderr)
            return 1
    if command in ('probe','inspect'):
        if command == 'probe' and '--inventory' not in rest and '--tws' not in rest:
            rest += ['--tws']
        rest = [command]+rest
    mod = importlib.import_module('airreps.'+COMMANDS[command][0])
    old = sys.argv
    try:
        sys.argv = ['python -m airreps '+command]+rest
        return mod.inspect_main() if command=='diagnostic-inspect' else mod.main()
    finally:
        sys.argv = old


if __name__ == '__main__':
    raise SystemExit(main())
