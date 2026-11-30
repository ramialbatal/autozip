"""Measures reference encoders the way the loop measures codec.py, and the time budgets that follow from them.

  python3 docs/calibrate.py        needs Docker and the autozip image (research.sh builds it)

It builds a second image with libdeflate and Google's zopfli, then runs each reference on every file with
bench.py's own clock: each file in its own container, RUNS times, the fastest run counting, in multiples
of zip -9's time.
Each reference is measured twice, and its faster time counts. The budgets in bench.py came from
the data/dev numbers, measured before round 1, and never change:
  fast    twice zip -9's time
  max     half zopfli's time: the goal is to beat zopfli in half its time
  normal  the geometric middle of the two
the last two rounded down to a tenth, so that "half zopfli's time" holds.
It also lists each file's zopfli numbers, which is how the files were split (see data/README.md).
It runs only reference encoders on data/test, never codec.py, so nothing is tuned on it.
"""
import math, subprocess, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import bench

IMAGE = 'autozip-calibrate'
DOCKERFILE = b"""FROM autozip
USER root
RUN apt-get update && apt-get install -y --no-install-recommends libdeflate-tools && rm -rf /var/lib/apt/lists/* \\
 && pip install --no-cache-dir zopfli==0.4.3
USER research
"""
GZIP = """import subprocess
def compress(data, level):  # libdeflate's gzip tool: a 10-byte header and an 8-byte trailer around the stream
    return subprocess.run(['libdeflate-gzip', '-LEVEL', '-c'], input=data, capture_output=True, check=True).stdout[10:-8]
"""
REFERENCES = {
    'zip -9': bench.REFERENCE.decode(),
    'libdeflate -6': GZIP.replace('LEVEL', '6'),
    'libdeflate -12': GZIP.replace('LEVEL', '12'),
    'zopfli': """import zopfli.zopfli
def compress(data, level):  # zopfli's default 15 iterations, in a zlib wrapper: 2 bytes before the stream, 4 after
    return zopfli.zopfli.compress(data, numiterations=15)[2:-4]
""",
}

subprocess.run(['docker', 'build', '-q', '-t', IMAGE, '-'], input=DOCKERFILE, check=True, capture_output=True)
sets = {part: bench.load_files(part) for part in ('dev', 'test')}
files = {f'{part}/{name}': data for part, found in sets.items() for name, data in found.items()}
datas = list(files.values())
zips = [len(bench.zip9(d)) for d in datas]
dev = [i for i, name in enumerate(files) if name.startswith('dev/')]


def fastest(code):
    """Each file's streams, and its fastest time of RUNS runs."""
    with bench.prepared(code.encode(), True, IMAGE) as (folder, error):
        if error:
            sys.exit(error)
        runs = [bench.compress_all(folder, datas, True, None, 'max', IMAGE) for _ in range(bench.RUNS)]
    return runs[0][0], [min(t) for t in zip(*(times for _, times in runs))]


ratio, each = {}, {}  # per reference: the time for data/dev, and each file's saving and time, in zip -9's times
for name, code in REFERENCES.items():
    for attempt in range(2):  # twice, the faster counting: a reference at its best makes the budgets strict
        unit = fastest(bench.REFERENCE.decode())[1]  # zip -9, timed just before, as bench.py does
        streams, seconds = fastest(code)
        if not all(bench.restores(s, d) for s, d in zip(streams, datas)):
            sys.exit(f'{name}: a stream did not restore its input')
        took = sum(seconds[i] for i in dev) / sum(unit[i] for i in dev)
        if name not in ratio or took < ratio[name]:
            ratio[name] = took
            each[name] = [(bench.saving(len(s), z), t / u) for s, z, t, u in zip(streams, zips, seconds, unit)]
    mean = sum(each[name][i][0] for i in dev) / len(dev)
    print(f'{name:16}{mean:7.3f}% smaller than zip -9 (mean per file){ratio[name]:7.2f}x zip -9\'s time on data/dev', flush=True)
top = math.floor(ratio['zopfli'] / 2 * 10) / 10
print(f'budgets: fast 2.0x, normal {math.floor(math.sqrt(2 * top) * 10) / 10}x, max {top}x\n')

# Each file, for the split (data/README.md): per kind, the practice files hold the slowest file and the extremes of gain.
print(f"{'file':32}{'zopfli: smaller':>16}{'time':>8}")
for i, name in sorted(enumerate(files), key=lambda f: (f[1].split('/')[1], each['zopfli'][f[0]][1])):
    print(f"{name:32}{each['zopfli'][i][0]:15.2f}%{each['zopfli'][i][1]:7.2f}x")
