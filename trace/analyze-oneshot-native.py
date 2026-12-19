"""Verify the original-binary controls independently of COM2 markers."""
from pathlib import Path
from statistics import median
import argparse
import csv
import re
import runpy

HERE = Path(__file__).resolve().parent
tools = runpy.run_path(str(HERE/'analyze-oneshot.py'))
activity = runpy.run_path(str(HERE/'analyze-oneshot-activity.py'))
require, props, field, tsv = (tools[key] for key in ('require','props','field','tsv'))
REFERENCE = HERE.parent/'results/v1-comparison'


def analyze(root):
    results = []
    details = []
    identities = set()
    common = {}
    for pair in sorted(p.parent for p in root.glob('*/pair.txt')):
        mode = props(pair/'pair.txt')['mode']
        require(mode in ('original','observe','awake','quiet'), 'unexpected native mode')
        host = props(pair/'discipline/host.txt')['boot_id']
        tools['writer']['analyze'](pair/'discipline')
        for variant in ('baseline', 'custom'):
            path = pair/variant
            require(field(path,'host-boot-id.txt') == host, 'different WSL boots')
            boot = field(path,'boot-id.txt')
            require(boot and boot not in identities, 'reused guest boot')
            identities.add(boot)
            meta = props(path/'host-manifest.txt')
            original = props(REFERENCE/variant/'host-manifest.txt')
            require(meta['variant'] == variant, 'wrong variant')
            for key in ('kernel_sha256','qemu_sha256'):
                require(meta[key] == original[key], 'different ' + key)
            require(common.setdefault('image',meta['image_sha256']) == meta['image_sha256'], 'different native images')
            for name in ('clocksource.txt','clocksource-after.txt'):
                require(field(path,name) == 'kvm-clock', 'wrong guest clock')
            arg = '' if mode == 'original' else ' lab.native=' + mode
            require(field(path,'kernel-cmdline.txt') == field(REFERENCE/variant,'kernel-cmdline.txt') + arg,
                    'unexpected guest command line')
            hashes = set(field(path,'probe.sha256').splitlines())
            require(len(hashes) == 3 and hashes <= set(field(REFERENCE/variant,'test-files.sha256').splitlines()),
                    'the installed binary or runner changed')
            tap = field(path, 'timers.tap')
            verdicts = re.findall(r'^(ok|not ok) 1 selftests: timers: set-timer-lat\b', tap, re.M)
            require('1..1' in tap.splitlines() and verdicts == ['not ok' if '[FAILED]' in tap else 'ok'],
                    'test output and program status disagree')
            shots = re.findall(r'^# (CLOCK_\S+)\s+(ABSTIME|RELTIME) ONE-SHOT max latency:\s+(\d+) ns : \[(OK|FAILED)\]', tap, re.M)
            require([s[:2] for s in shots] == tools['CASES'], 'incomplete one-shot case list')
            for key, value in (('timer fired early', 0), ('count', 1)):
                require(len(re.findall(r'ONE-SHOT ' + key + rf':\s+{value} : \[OK\]', tap)) == 12, 'unexpected ' + key)
            pm = []
            if mode != 'original' and variant == 'baseline':
                activity['analyze'](path)
                by_case = {int(row['shot']): row for row in tsv(path/'oneshot-pm.tsv')}
                require(set(by_case) == set(range(1, 13)), 'incomplete PM summary')
                pm = [by_case[i] for i in range(1, 13)]
            power = [line.split('\t') for line in field(path,'serial-power.tsv').splitlines()]
            changed = sum(r[1:3] == ['auto','on'] for r in power)
            require(bool(changed) == (mode == 'awake' and variant == 'baseline'),
                    'power policy change inconsistent with mode')
            timing = tools['clocks']['HostClocks'](path)
            rate = (timing.mono[-1]-timing.mono[0]) / (timing.middle[-1]-timing.middle[0])
            for i,(clock, flags, value, outcome) in enumerate(shots):
                require((int(value) >= 40_000_000) == (outcome == 'FAILED'), 'incorrect threshold result')
                if pm:
                    require((clock, flags) == (pm[i]['clock'], pm[i]['mode']), 'incorrect PM case order')
                details.append(dict(pair=pair.name, mode=mode, guest=variant, clock=clock, flags=flags,
                                    late_ns=value, verdict=outcome, prior_pm_count=pm[i]['prior_pm_count'] if pm else ''))
            late = [int(s[2]) for s in shots]
            results.append(dict(pair=pair.name, mode=mode, guest=variant,
                                failed=sum(x >= 40_000_000 for x in late), median_ms=round(median(late)/1e6,3),
                                maximum_ms=round(max(late)/1e6,3), changed_devices=changed,
                                pm_windows=sum(int(r['prior_pm_count']) > 0 for r in pm) if pm else '',
                                host_mono_ms_per_raw_s_entire_boot=round(rate*1000,3)))
    require(results, 'missing native runs')
    tools['save'](root/'native-boots.tsv',results)
    tools['save'](root/'native-cases.tsv',details)


if __name__ == '__main__':
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('root',type=Path)
    analyze(cli.parse_args().root)
