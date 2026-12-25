import re, json, os
from pathlib import Path

SUMMARY_KEYS = {
    'Input Token Throughput': 'itt',
    'Output Token Throughput': 'ott',
    'Total Token Throughput': 'ttt',
    'TTFT': 'ttft',
    'TPOT': 'tpot',
    'ITL': 'itl',
    'E2EL': 'e2el',
}

LINE_RE = re.compile(r'^.*?│\s*([A-Za-z0-9 ]+?)\s*│\s*total\s*│\s*([0-9.]+)\s*(token/s|ms)?\s*│')

def split_phases(txt):
    """Return (recipe_txt, sit_txt, used_fallback)."""
    # Actual resolved config lines, not the echoed shell script lines.
    recipe_m = None
    sit_m = None
    for m in re.finditer(r'Running YAML-driven test with config: ([^\r\n]+)', txt):
        path = m.group(1).strip()
        if path.startswith('/tmp/test-logs/recipe.'):
            recipe_m = m
            break
    if recipe_m:
        # find first resolved SIT config after recipe start
        tail = txt[recipe_m.end():]
        m = re.search(r'Running YAML-driven test with config: tests/SIT/[^\r\n]+', tail)
        if m:
            sit_pos = recipe_m.end() + m.start()
            return txt[recipe_m.start():sit_pos], txt[sit_pos:], True
        return txt[recipe_m.start():], '', False
    # no recipe run; find SIT resolved config line
    m = re.search(r'Running YAML-driven test with config: tests/SIT/[^\r\n]+', txt)
    if m:
        return '', txt[m.start():], False
    return '', txt, False

def parse_phase_metrics(txt):
    """Parse aisbench summary tables from one phase slice."""
    metrics = {}
    # Split into benchmark segments from "Starting benchmark: X" to the next
    # "Starting benchmark". A failed benchmark does not print a "Finished" line,
    # so we must handle both finished and failed segments.
    starts = [(m.start(), m.group(1)) for m in re.finditer(r'Starting benchmark: ([A-Za-z0-9_]+)', txt)]
    interesting = {
        'perf': 'perf',
        'prefill_16k': 'prefill_16k',
        'prefill_128k_prefix90': 'prefill_128k_prefix90',
        'decode_16k_low_latency': 'decode_16k_low_latency',
        'decode_128k_low_latency': 'decode_128k_low_latency',
        'perf_TPOT20_16k_1': 'perf_TPOT20_16k_1',
        'perf_TPOT20_128k_1_prefix90': 'perf_TPOT20_128k_1_prefix90',
    }
    last_seen = {}
    for idx, (spos, name) in enumerate(starts):
        if name not in interesting:
            continue
        epos = starts[idx + 1][0] if idx + 1 < len(starts) else len(txt)
        seg = txt[spos:epos]
        vals = {}
        for line in seg.splitlines():
            m = LINE_RE.match(line)
            if not m:
                continue
            key = SUMMARY_KEYS.get(m.group(1).strip())
            if key:
                vals[key] = float(m.group(2))
        if vals:
            last_seen[interesting[name]] = vals
    # Map to dashboard metric keys
    for name, vals in last_seen.items():
        if name == 'perf':
            for k in ('itt', 'ott', 'ttt', 'ttft', 'tpot', 'itl', 'e2el'):
                if k in vals:
                    metrics[f'perf.{k}'] = vals[k]
        else:
            for k in ('itt', 'ott', 'ttt', 'ttft', 'tpot', 'itl', 'e2el'):
                if k in vals:
                    metrics[f'{name}.{k}'] = vals[k]
    # accuracy: take last "accuracy gen X" in the phase
    acc = re.findall(r'accuracy\s+gen\s+([0-9.]+)', txt)
    if acc:
        metrics['acc-gpqa.accuracy'] = float(acc[-1])
    return metrics

def read_log_text(path):
    """Read an Actions job log written by PowerShell (UTF-16) or gh (UTF-8)."""
    raw = Path(path).read_bytes()
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        return raw.decode("utf-16", errors="replace")
    if raw.startswith(b"\xef\xbb\xbf"):
        return raw.decode("utf-8-sig", errors="replace")
    # BOM-less UTF-16LE from some Windows redirects; gh output has no NULs here.
    if raw[:200].count(b"\x00") > 20:
        return raw.decode("utf-16", errors="replace")
    return raw.decode("utf-8", errors="replace")


def parse_log(path):
    txt = read_log_text(path)
    recipe_txt, sit_txt, used_fallback = split_phases(txt)
    recipe_metrics = parse_phase_metrics(recipe_txt) if recipe_txt else {}
    sit_metrics = parse_phase_metrics(sit_txt) if sit_txt else {}
    return {
        'used_fallback': used_fallback,
        'recipe_metrics': recipe_metrics,
        'sit_metrics': sit_metrics,
    }

if __name__ == '__main__':
    import sys
    for log_path in sys.argv[1:]:
        r = parse_log(log_path)
        print(log_path, 'fallback', r['used_fallback'])
        for phase in ('recipe_metrics','sit_metrics'):
            if r[phase]:
                print('  ', phase, {k:round(v,2) for k,v in r[phase].items()})
