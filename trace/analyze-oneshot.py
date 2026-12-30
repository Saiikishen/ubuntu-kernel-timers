"""Check full set-timer-lat pairs and align one-shot results with WSL clock samples."""
import argparse
import csv
from pathlib import Path
import re
import runpy
from statistics import median
import oneshot_markers

HERE = Path(__file__).parent
clocks = runpy.run_path(str(HERE / 'analyze-nsleep-clocks.py'))
writer = runpy.run_path(str(HERE / 'analyze-tick-writer.py'))
lapic = runpy.run_path(str(HERE / 'oneshot-lapic.py'))
require = clocks['require']
tsv = clocks['tsv']
field = clocks['field']
LIMIT = 40_000_000
SECOND = 1_000_000_000
CLOCKS = ('REALTIME', 'MONOTONIC', 'BOOTTIME', 'REALTIME_ALARM', 'BOOTTIME_ALARM', 'TAI')
CASES = [('CLOCK_' + name, mode) for name in CLOCKS for mode in ('ABSTIME', 'RELTIME')]


def props(path):
    return dict(line.split('=', 1) for line in path.read_text().splitlines() if '=' in line)


def interrupts(path):
    line, = [s for s in path.read_text().splitlines() if s.strip().startswith('LOC:')]
    return sum(map(int, line.split()[1:3]))


def save(path, rows):
    with path.open('w', newline='', encoding='utf-8') as stream:
        table = csv.DictWriter(stream, list(dict.fromkeys(k for row in rows for k in row)),
                               delimiter='\t', lineterminator='\n')
        table.writeheader()
        table.writerows(rows)


def read_shots(tap, prefix=''):
    """Check every clock/mode separately, including the non-latency checks."""
    label = '^' + prefix + r'(CLOCK_\S+)\s+(ABSTIME|RELTIME) '
    require(len(re.findall('^' + prefix + '# Totals: .*$', tap, re.M)) == 1,
            'missing or duplicate selftest totals')
    shots = re.findall(label + r'ONE-SHOT max latency:\s+(\d+) ns : \[(OK|FAILED)\]$', tap, re.M)
    require([s[:2] for s in shots] == CASES, 'missing or out-of-order one-shot case')
    for clock, mode, late, verdict in shots:
        require((int(late) >= LIMIT) == (verdict == 'FAILED'), 'invalid latency verdict')
    for key, value in (('timer fired early', 0), ('count', 1)):
        checks = re.findall(label + rf'ONE-SHOT {key}:\s+{value} : \[OK\]$', tap, re.M)
        require(checks == CASES, 'unexpected one-shot ' + key)
    return shots


def guest(trial, variant, mode, boot, writes, window):
    require(field(trial, 'host-boot-id.txt') == boot, 'different host boots')
    require(field(trial, 'runner-exit.txt') == '0', 'incomplete guest run')
    for name in ('clocksource.txt', 'clocksource-after.txt'):
        require(field(trial, name) == 'kvm-clock', 'unexpected clocksource')
    tap = field(trial, 'timers.tap')
    require('[UNSUPPORTED]' not in tap and tap.count('PERIODIC max latency:') == 12,
            'expected a full set-timer-lat run')
    require(field(trial, 'test-exit.txt') == ('1' if '[FAILED]' in tap else '0'), 'incorrect selftest exit')
    shots = read_shots(tap)
    host = clocks['HostClocks'](trial)
    markers = oneshot_markers.read_markers(trial, 12)
    local = interrupts(trial/'interrupts-after.txt') - interrupts(trial/'interrupts-before.txt')
    all_marks = tsv(trial/'qemu-raw.tsv')
    require(window[0] <= int(all_marks[0]['before_ns']) < int(all_marks[-1]['after_ns']) <= window[1],
            'WSL adjustment observer did not cover guest measurement')
    seconds = (int(all_marks[-1]['before_ns']) - int(all_marks[0]['before_ns'])) / SECOND
    candidates = lapic['analyze'](trial) if mode == 'default' else None
    rows = []
    for index, (clock, flags, late, status) in enumerate(shots):
        group = markers[index]
        start, end = (int(m['before_ns']) for m in (group[0], group[-1]))
        elapsed = end - start
        mono = host.interpolate(end) - host.interpolate(start)
        count, ticks = host.sampled_ticks(start, end)
        require(count >= 2 and elapsed > 0 and mono > 0, 'clock sample gap')
        row = dict(pair=trial.parent.name, treatment=mode, guest=variant, clock=clock, flags=flags,
                   start_raw_ns=start, end_raw_ns=end, late_ns=int(late), verdict=status,
                   raw_excess_ns=elapsed-SECOND, marker_minus_guest_ns=elapsed-SECOND-int(late),
                   host_mono_elapsed_ns=mono, host_mono_ms_per_raw_s=round(1000*mono/elapsed, 4),
                   host_full_second_stretch_ns=round(SECOND*(elapsed/mono-1)),
                   tick_samples=count, tick_us=ticks,
                   host_writes=sum(start <= w <= end for w in writes))
        if candidates:
            c = candidates[index]
            require((c['clock'], c['mode'], c['guest_late_ns']) == (clock, flags, int(late)), 'bad trace join')
            row['lapic'] = c['status']
            for key in ('arm_raw_ns', 'vm_irq_events', 'vcpu_prearm_irq_events',
                        'final_mono_ns', 'stretch_est_ns', 'target_shift_est_ns', 'deadline_late_est_ns',
                        'stable_tick_us', 'stable_tick_stretch_ns', 'guest_minus_est_ns'):
                row[key] = c.get(key)
        rows.append(row)
    summary = dict(pair=trial.parent.name, treatment=mode, guest=variant,
                   kernel=field(trial, 'kernel-release.txt'), failed=sum(r['late_ns'] >= LIMIT for r in rows),
                   median_late_ms=round(median(r['late_ns'] for r in rows) / 1e6, 3),
                   max_late_ms=round(max(r['late_ns'] for r in rows) / 1e6, 3),
                   median_host_rate=round(median(r['host_mono_ms_per_raw_s'] for r in rows), 3),
                   local_irq_total=local, local_irq_per_second_both_cpus=round(local/seconds, 2))
    return rows, summary


def analyze(root):
    samples, totals = [], []
    common, images, seen = {}, {}, set()
    for pair in sorted(p.parent for p in root.glob('*/pair.txt')):
        mode = props(pair/'pair.txt')['mode']
        require(mode in ('default', 'periodic', 'plain'), 'unexpected mode')
        captured = pair/'discipline'
        writer['analyze'](captured)
        boot = props(captured/'host.txt')['boot_id']
        writes = [int(r['apply_raw_ns']) for r in tsv(captured/'tick-writes.tsv')]
        samples_host = tsv(captured/'samples.tsv')
        window = int(samples_host[0]['raw_after_ns']), int(samples_host[-1]['raw_before_ns'])
        for variant in ('baseline', 'custom'):
            trial = pair/variant
            meta = props(trial/'host-manifest.txt')
            require(meta['variant'] == variant, 'wrong variant')
            for key in ('image_sha256', 'qemu_sha256', 'shim_sha256'):
                require(common.setdefault(key, meta[key]) == meta[key], 'different '+key)
            for name in ('probe.sha256', 'selftest-source.txt'):
                value = field(trial, name)
                require(common.setdefault(name, value) == value, 'different '+name)
            settings = meta['settings'].removesuffix(r'\ nohz=off')
            require(common.setdefault('settings', settings) == settings, 'different arguments')
            cmdline = field(trial, 'kernel-cmdline.txt').split()
            require([arg for arg in cmdline if arg.startswith('nohz=')] ==
                    (['nohz=off'] if mode == 'periodic' else []), 'unexpected guest tick mode')
            options = [arg for arg in cmdline if arg != 'nohz=off']
            require(common.setdefault('cmdline', options) == options, 'different guest command lines')
            require(images.setdefault(variant, meta['kernel_sha256']) == meta['kernel_sha256'], 'different kernel')
            identity = field(trial, 'boot-id.txt')
            require(identity and identity not in seen, 'duplicate guest boot')
            seen.add(identity)
            rows, summary = guest(trial, variant, mode, boot, writes, window)
            samples.extend(rows)
            totals.append(summary)
            print(pair.name, mode, variant, summary['failed'], '/12 failed')
    require(len(set(images.values())) == 2, 'need two different kernel images')
    save(root/'cases.tsv', samples)
    save(root/'boots.tsv', totals)
    compare_cases(root, samples)


def compare_cases(root, rows):
    """Use measured clock rates. Concurrent boots do not imply identical per-shot windows."""
    lookup = {(r['pair'], r['guest'], r['clock'], r['flags']): r for r in rows}
    require(len(lookup) == len(rows), 'repeated observation')
    comparisons = []
    for a in rows:
        if a['guest'] != 'baseline':
            continue
        b = lookup[a['pair'], 'custom', a['clock'], a['flags']]
        overlap = min(a['end_raw_ns'], b['end_raw_ns']) - max(a['start_raw_ns'], b['start_raw_ns'])
        # A sensitivity check around the dominant clock rate, separately
        # sampled in each guest's observation window. No verdict selection.
        slow = all(r['tick_us'] == '9167' and abs(r['host_mono_ms_per_raw_s'] - 916.667) < .5
                   for r in (a, b))
        comparisons.append(dict(pair=a['pair'], treatment=a['treatment'], clock=a['clock'], flags=a['flags'],
                                overlap_ns=max(0, overlap), both_near_916_667=int(slow),
                                baseline_late_ns=a['late_ns'], custom_late_ns=b['late_ns'],
                                custom_minus_baseline_ns=b['late_ns'] - a['late_ns']))
    save(root/'matched.tsv', comparisons)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root', type=Path)
    analyze(parser.parse_args().root)
