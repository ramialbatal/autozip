"""The judge: checks codec.py and scores it against zip -9, at three speed levels.

  python3 bench.py             score codec.py on data/dev
  python3 bench.py --test      score it on data/test, for milestones only (never tune on it). With --sandbox it
                               also checks the budgets there: a release must fit them on files it never saw
  python3 bench.py --log=NOTE  score on data/dev, add a row to results.tsv, and exit 0
                               only if the run is valid and beats the best kept run
  --sandbox                    run the codec in Docker containers with no network: the official clock
                               (research.sh uses this; build the image first). Only these runs are logged.
  --no-time-limit              skip the time budgets, for CI

Levels: codec.compress(data, level) is run at three levels, fast, normal and max. Each level has a
time budget for compressing all of data/dev, in multiples of zip -9's time for the same files, measured
alongside in the same way. The budgets were set once, before the first round, from zip -9 and zopfli
(docs/calibrate.py), and they never change: fast is twice zip -9's time, max is half of zopfli's,
and normal is the geometric middle, the last two rounded down to a tenth.

Score: for every file at every level, how much smaller the stream is than zip -9's, in percent.
The score is the mean over all files and levels, so every file and every byte counts.
A level over its budget fails the run. With the same score, a logged run is also kept if it is
tidier: codec.py at least 1% shorter than the committed one, or at least 10% less time in total,
and no worse on the other (time varies by up to about 6% between runs, so that much is not worse).

Time: codec.py may define build(folder), which runs once before any timing, in a container with no data and
no network: compiling there is off the clock, as for any installed program, and the timed runs read what it made.
Then in the sandbox each input runs in its own container, RUNS times, and its fastest run counts.
A run that would be kept is timed again and must fit its budgets both times, counting the slower time:
of many runs near a budget, the one kept would otherwise tend to be the one the clock favoured.
A container has one CPU, so its wall-clock time is an upper bound on its CPU time. Containers run on
half of Docker's CPUs at once, and zip -9 is timed the same way just before each level, so a busy machine
slows both alike and their ratio stays steady. Without the sandbox the ratio leaves out the start of a
container, so it reads higher, and the budgets are not checked.

Safety: everything the judge needs is read before the codec runs. The codec runs
in fresh, isolated processes (or containers) that only hand back raw bytes, and
every check on those bytes happens here.
"""
import argparse, ast, contextlib, datetime, functools, hashlib, io, os, random, subprocess, sys, tarfile, tempfile, threading, time, uuid, zlib
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).parent
LOG = ROOT / 'results.tsv'
LEVELS = ('fast', 'normal', 'max')
BUDGETS = {'fast': 2.0, 'normal': 3.3, 'max': 5.7}  # times zip -9's time for all of data/dev: see docs/calibrate.py
RUNS = 3                  # runs of every input: all must give the same stream, and the fastest time counts
HEADER = 'date\tscore\tfast\tnormal\tmax\tfast_x\tnormal_x\tmax_x\tstatus\tnote\n'
REFERENCE = b"""import zlib
def compress(data, level):  # zip -9, timed alongside the codec as the unit of time
    c = zlib.compressobj(9, zlib.DEFLATED, -15)
    return c.compress(data) + c.flush()
"""
MAX_CODE_BYTES = 64_000   # cap on codec.py, so data cannot hide in the code
ZIP9_BYTES = 15_180_505  # zip -9's total for data/dev with zlib 1.2.12 to 1.3.1: checks that the baseline is the same
ALLOWED_IMPORTS = set(sys.stdlib_module_names) | {'numpy'}
EDGE_CASES = [b'', b'a', b'ab' * 40_000, bytes(range(256)) * 300, random.Random(0).randbytes(100_000)]
# The worker: compress stdin with codec.py at the level in argv and write the stream to stdout.
# The codec's own prints go to stderr, so they cannot mix into the stream. Each process gets its own hash seed.
WORKER = """
import sys
out, sys.stdout = sys.stdout.buffer, sys.stderr
sys.path.insert(0, '.')
import codec
stream = codec.compress(sys.stdin.buffer.read(), sys.argv[1])
if type(stream) is not bytes:
    sys.exit(f'compress() returned {type(stream).__name__}, not bytes')
out.write(stream)
"""
# The builder: if codec.py has build(folder), call it once, before any timed run and with no data, so that
# compiling is off the clock, as for any installed program. It builds in its own /tmp and hands back a tar of
# the folder, which the judge unpacks into build/ next to codec.py. The timed runs can read build/, not change it.
BUILDER = """
import sys, tarfile, tempfile
out, sys.stdout = sys.stdout.buffer, sys.stderr
sys.path.insert(0, '.')
import codec
with tempfile.TemporaryDirectory() as folder:
    if hasattr(codec, 'build'):
        codec.build(folder)
    with tarfile.open(fileobj=out, mode='w|') as tar:
        tar.add(folder, arcname='.')
"""
BUILD_SECONDS, BUILD_BYTES = 300, 16 * 2**20  # limits on the build step and on the tar it hands back
WORKER_ENV = {'OMP_NUM_THREADS': '1', 'OPENBLAS_NUM_THREADS': '1', 'MKL_NUM_THREADS': '1'}  # one thread per worker
# A throwaway container per run: no network, read-only, one CPU, nothing but the codec and its build mounted.
# RESEARCH.md lists these limits for the agent. /tmp allows exec so a codec can load native code from there;
# that grants nothing new, since Python code can already run native code through ctypes.
SANDBOX = ['docker', 'run', '--rm', '-i', '--init', '--pull', 'never', '--network', 'none', '--log-driver', 'none', '--read-only',
           '--tmpfs', '/tmp:exec,size=512m', '--cpus', '1', '--memory', '2g', '--memory-swap', '2g', '--pids-limit', '64',
           '--cap-drop', 'ALL', '--security-opt', 'no-new-privileges']


def load_files(name):
    """The files listed in data/<name>/SHA256SUMS, each checked against its hash."""
    folder, files = ROOT / 'data' / name, {}
    for line in (folder / 'SHA256SUMS').read_text().splitlines():
        digest, path = line.split()
        files[path] = (folder / path).read_bytes()
        if hashlib.sha256(files[path]).hexdigest() != digest:
            sys.exit(f'data/{name}/{path} does not match its SHA256SUMS')
    return files


def code_errors(code):
    """Problems visible in codec.py's source. The import check catches honest mistakes, not determined cheats."""
    if len(code) > MAX_CODE_BYTES:
        return [f'codec.py is over {MAX_CODE_BYTES} bytes']
    try:
        tree = ast.parse(code)
    except (SyntaxError, ValueError, MemoryError, RecursionError) as e:
        return [f'codec.py does not parse: {e!r}']
    names = {a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
    names |= {n.module if n.level == 0 else '(relative import)' for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)}
    banned = sorted({name.split('.')[0] for name in names} - ALLOWED_IMPORTS)
    errors = [f'codec.py imports {", ".join(banned)}: only the standard library and numpy are allowed'] if banned else []
    defined = {n.name for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)}
    defined |= {n.id for n in ast.walk(tree) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store)}
    if 'compress' not in defined:
        errors.append('codec.py has no compress() function')
    return errors


def zip9(data):
    """The baseline: zlib at level 9, as most zip tools use. Info-ZIP's zip -9 lands within 0.15% per file."""
    c = zlib.compressobj(9, zlib.DEFLATED, -15)
    return c.compress(data) + c.flush()


def saving(size, zip_size):
    """How much smaller than zip -9, in percent (negative if larger)."""
    return 100 * (1 - size / zip_size)


def restores(stream, data):
    """True if standard inflate turns stream back into exactly data, with nothing left over."""
    if stream is None:
        return False
    d = zlib.decompressobj(-15)
    try:  # at most one byte more than data, so a stream that inflates to gigabytes cannot fill memory
        return d.decompress(stream, len(data) + 1) == data and d.eof and not d.unused_data and not d.unconsumed_tail
    except zlib.error:
        return False


def worker_command(folder, sandbox, limit, level, image='autozip', script=WORKER):
    """The command that runs script (WORKER by default) on the codec.py in folder at one level:
    a local process, or a container."""
    if not sandbox:
        return [sys.executable, '-I', '-c', script, level]
    return SANDBOX + [f'-e{k}={v}' for k, v in WORKER_ENV.items()] + ['-v', f'{folder}:/codec:ro,z', '-w', '/codec', image] + (
        ['timeout', '-s', 'KILL', str(limit)] if limit is not None else []) + ['python3', '-I', '-c', script, level]


def feed(pipe, data):
    """Writes data to the codec's stdin, in a thread of its own, so that reading its output cannot deadlock."""
    try:
        with pipe:
            pipe.write(data)
    except OSError:  # it stopped reading: its exit status says why
        pass


def run_codec(command, folder, data, sandbox, limit, cap=None):
    """Runs command on data, for at most limit seconds (None: no limit).
    Returns the stream (or None if it failed) and the wall-clock seconds. Output over cap bytes (by default,
    more than any stream could need) fails at once, so a runaway codec cannot fill the judge's memory."""
    cap, late = cap or 2 * len(data) + 2**20, []
    name = f'autozip-{uuid.uuid4().hex}'  # in the sandbox, so a run can be stopped: killing docker run leaves it running
    if sandbox:
        command = command[:2] + ['--name', name] + command[2:]

    def stop():
        p.kill()
        if sandbox:
            subprocess.run(['docker', 'kill', name], capture_output=True)

    start = time.monotonic()
    with subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, cwd=folder,
                          env=None if sandbox else {**WORKER_ENV, 'PATH': os.defpath}) as p:
        writer = threading.Thread(target=feed, args=(p.stdin, data))
        timer = threading.Timer(limit + 60 if limit is not None else threading.TIMEOUT_MAX, lambda: (late.append(1), stop()))
        writer.start(), timer.start()
        stream = p.stdout.read(cap + 1)
        if len(stream) > cap:
            stop()
        p.wait(), timer.cancel(), writer.join()
    seconds = time.monotonic() - start
    if late:
        print(f'codec.py ran over {limit:.0f} seconds on one input', file=sys.stderr)
    elif len(stream) > cap:
        print(f'codec.py wrote more than {cap} bytes of output', file=sys.stderr)
    elif p.returncode in (137, -9):  # killed without a traceback, by the sandbox's time or memory limit
        print('codec.py was killed for using too much time or memory', file=sys.stderr)
    return (None if p.returncode or late or len(stream) > cap else stream), seconds


@functools.cache
def docker_cpus(image='autozip'):
    """How many CPUs Docker has, after checking that the image exists."""
    try:
        subprocess.run(['docker', 'image', 'inspect', image], capture_output=True, check=True)
        return int(subprocess.check_output(['docker', 'info', '--format', '{{.NCPU}}'], text=True))
    except (OSError, subprocess.CalledProcessError):
        sys.exit(f'--sandbox needs Docker and the {image} image: run docker build -t autozip .')


@contextlib.contextmanager
def prepared(code, sandbox, image='autozip'):
    """A folder with codec.py and whatever its build() made, for the timed runs. Yields (folder, error or None).
    The build runs once, untimed, with no data and no network, and its files are unpacked here as plain files."""
    if sandbox:
        docker_cpus(image)  # exits if Docker or the image is missing, rather than blame the codec
    with tempfile.TemporaryDirectory() as folder:
        Path(folder, 'codec.py').write_bytes(code)
        os.chmod(folder, 0o755)  # readable by the container's user, writable by no one else
        os.chmod(Path(folder, 'codec.py'), 0o644)
        command = worker_command(folder, sandbox, BUILD_SECONDS, 'build', image, BUILDER)
        built, _ = run_codec(command, folder, b'', sandbox, BUILD_SECONDS, cap=BUILD_BYTES)
        error = 'build() failed or made more than 16 MB (see the message above)' if built is None else None
        try:
            with tarfile.open(fileobj=io.BytesIO(built or b''), mode='r:') as tar:
                tar.extractall(Path(folder, 'build'), [m for m in tar if m.isfile() or m.isdir()], filter='data')
        except tarfile.TarError:
            error = error or 'build() handed back something that is not a tar'
        Path(folder, 'build').mkdir(exist_ok=True)
        for path in [Path(folder, 'build'), *Path(folder, 'build').rglob('*')]:
            os.chmod(path, 0o755 if path.is_dir() else 0o644)
        yield folder, error


def compress_all(folder, inputs, sandbox, limit, level, image='autozip'):
    """Runs the prepared codec in folder on every input at one level, in parallel.
    Returns the streams and the seconds each one took.
    It uses half the CPUs at once, so the machine's own work fits beside and does not slow the clock."""
    workers = max(1, (docker_cpus(image) if sandbox else os.cpu_count()) // 2)
    command = worker_command(folder, sandbox, limit, level, image)
    with ThreadPoolExecutor(workers) as pool:
        runs = list(pool.map(lambda data: run_codec(command, folder, data, sandbox, limit), inputs))
    return [stream for stream, _ in runs], [t for _, t in runs]


def timed_runs(folder, inputs, sandbox, limit, level, image='autozip'):
    """RUNS runs of every input at one level. Returns the streams of each run, and the seconds for all inputs.

    Each input's fastest run counts, which steadies the clock. In the sandbox its containers are new each time,
    so one run cannot leave anything behind that makes another faster."""
    runs = [compress_all(folder, inputs, sandbox, limit, level, image) for _ in range(RUNS)]
    return [streams for streams, _ in runs], sum(map(min, zip(*(times for _, times in runs))))


def best_kept(log_text):
    """(score, row, time) of the best kept run, or None, time being the sum of the levels' ratios to zip -9.
    Higher is better; of equal runs, the latest counts."""
    rows = [r.split('\t') for r in log_text.splitlines()[1:]]
    return max(((float(r[1]), i, sum(map(float, r[5:8]))) for i, r in enumerate(rows) if len(r) == 10 and r[8] == 'keep'),
               default=None)


def committed_size():
    """The size of codec.py as last committed (the best kept code, in the loop), or None outside git."""
    try:
        p = subprocess.run(['git', 'show', 'HEAD:codec.py'], cwd=ROOT, capture_output=True)
    except OSError:
        return None
    return len(p.stdout) if p.returncode == 0 else None


def beats(score, took, size, best, old_size):
    """True if a valid run beats the best kept one: a higher score.
    With the same score it also wins if it is tidier, so code can shrink or speed up without losing bytes:
    at least 1% shorter with at most 10% more time, or at least 10% less time and no longer.
    The same code's time varies by up to about 6% between runs, hence the margins."""
    if best is None or score != best[0]:
        return best is None or score > best[0]
    was, shorter = best[2], old_size is not None and size <= 0.99 * old_size
    return (shorter and took <= 1.1 * was) or (took <= 0.9 * was and (old_size is None or size <= old_size))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--test', action='store_true', help='score on data/test instead of data/dev')
    ap.add_argument('--log', metavar='NOTE', help='record this run in results.tsv')
    ap.add_argument('--sandbox', action='store_true', help='run the codec in Docker containers')
    ap.add_argument('--no-time-limit', action='store_true', help='skip the time budgets (for CI)')
    args = ap.parse_args()
    if args.test and args.log is not None:
        ap.error('test runs are never logged')
    if args.no_time_limit and args.log is not None:
        ap.error('runs without the time budgets are never logged')
    if args.log is not None and not args.sandbox:
        ap.error('only --sandbox runs are logged: that is the official clock')
    timed = args.sandbox and not args.no_time_limit  # when the budgets are checked: on data/test too, as a release gate

    # Read everything before the codec runs, so it cannot change what is judged.
    part = 'test' if args.test else 'dev'
    files = load_files(part)
    code = (ROOT / 'codec.py').read_bytes()
    log_text = (LOG.read_text(errors='replace') if LOG.exists() else '') or HEADER
    old_size = committed_size() if args.log is not None else None

    datas, n = list(files.values()), len(files)
    inputs = datas + EDGE_CASES
    zips = [len(zip9(d)) for d in datas]
    if part == 'dev' and sum(zips) != ZIP9_BYTES:
        sys.exit(f'zip -9 gives {sum(zips)} bytes for data/dev, not {ZIP9_BYTES}: this zlib ({zlib.ZLIB_RUNTIME_VERSION}) '
                 'differs from the one the score was set with, so its scores would not compare')
    errors = code_errors(code)
    with contextlib.ExitStack() as folders:  # the prepared codecs, removed when the run ends
        unit_folder, broken = folders.enter_context(prepared(REFERENCE, args.sandbox))
        if broken:
            sys.exit(f'zip -9 could not be prepared ({broken}): is Docker working?')
        codec_folder, build_error = (None, None) if errors else folders.enter_context(prepared(code, args.sandbox))
        errors += [build_error] if build_error else []

        def timing(level):
            """The codec's runs on every input at one level, and its time for the files in zip -9's times, measured just before."""
            reference, unit = timed_runs(unit_folder, datas, args.sandbox, None, level)
            if any(None in r for r in reference):
                sys.exit('zip -9 failed, so nothing can be timed: is Docker working?')
            limit = BUDGETS[level] * unit if timed else None  # per input, besides the total checked below
            runs, seconds = timed_runs(codec_folder, datas, args.sandbox, limit, level)
            edges = timed_runs(codec_folder, EDGE_CASES, args.sandbox, limit, level)[0]  # on their own, so the files are timed alone
            return [r + e for r, e in zip(runs, edges)], seconds / unit

        # Per level: the first run's streams, whether each restores its input, and the time in zip -9's times.
        streams, ok, ratio = {}, {}, {}
        for level in LEVELS:
            if errors:  # no point running code that already failed a check: the source's, or an earlier level's
                streams[level], ok[level], ratio[level] = [None] * len(inputs), [False] * len(inputs), None
                continue
            runs, ratio[level] = timing(level)
            streams[level] = runs[0]
            ok[level] = [restores(s, d) for s, d in zip(runs[0], inputs)]
            errors += [f'{level}: {msg}' for bad, msg in [
                (not all(ok[level]), 'a stream did not restore its input (see FAILED below, or an edge case)'),
                (any(None in r for r in runs[1:]), 'a later run failed on an input (see the message above)'),
                (any(r != runs[0] for r in runs[1:] if None not in r), 'the same input gave different streams'),
                (timed and ratio[level] > BUDGETS[level],
                 f'compressing data/{"test" if args.test else "dev"} took {ratio[level]:.3f}x zip -9\'s time, over its budget of {BUDGETS[level]}x'),
            ] if bad]

        print(f"{'file':26}{'size':>10}{'zip -9':>10}" + ''.join(f'{level:>9}' for level in LEVELS))
        for i, (name, d, z) in enumerate(zip(files, datas, zips)):
            cells = [f'{"-":>9}' if ratio[lv] is None else f'{saving(len(streams[lv][i]), z):8.2f}%' if ok[lv][i] else '   FAILED'
                     for lv in LEVELS]
            print(f'{name:26}{len(d):10}{z:10}' + ''.join(cells))
        totals = ['', '', '', '']  # the score and each level's mean: only for runs where every file restored
        if all(all(ok[level][:n]) for level in LEVELS):
            means = [sum(saving(len(s), z) for s, z in zip(streams[level], zips)) / n for level in LEVELS]
            score = float(f'{sum(means) / len(means):.6f}')  # as logged, so ties compare equal
            totals = [f'{score:.6f}'] + [f'{m:.3f}' for m in means]
            print(f"{'mean':46}" + ''.join(f'{m:8.2f}%' for m in means))
        print(f"{'time (x zip -9)':46}" + ''.join(f'{"-":>9}' if ratio[lv] is None else f'{ratio[lv]:8.2f}x' for lv in LEVELS) + '   (budgets: ' +
              ', '.join(f'{BUDGETS[lv]}x' for lv in LEVELS) + ('' if timed else ', not checked in this run') + ')')
        if totals[0]:
            print(f'score {totals[0]}: the mean saving over all files and levels')
        for msg in errors:
            print('INVALID:', msg)

        if args.log is None:
            sys.exit(bool(errors))
        best = best_kept(log_text)
        status = 'fail' if errors else 'keep' if beats(score, sum(ratio.values()), len(code), best, old_size) else 'discard'
        if status == 'keep':
            # The winner's curse: of many runs near a budget, the one kept tends to be the one the clock favoured.
            # So a keep is timed once more, must fit both times, and counts its slower time.
            for level in LEVELS:
                runs, again = timing(level)
                ratio[level] = max(ratio[level], again)
                errors += [f'{level}: {msg}' for bad, msg in [
                    (any(r != streams[level] for r in runs), 'the confirmation run gave different streams'),
                    (ratio[level] > BUDGETS[level], f'the confirmation run took {again:.3f}x zip -9\'s time, over its budget of {BUDGETS[level]}x'),
                ] if bad]
            print(f"{'confirmed (x zip -9)':46}" + ''.join(f'{ratio[lv]:8.2f}x' for lv in LEVELS) + '   (the slower of two timings)')
            for msg in errors:
                print('INVALID:', msg)
            status = 'fail' if errors else 'keep' if beats(score, sum(ratio.values()), len(code), best, old_size) else 'discard'
        note = ' '.join(args.log.encode(errors='replace').decode().split())  # one line of valid text, no tabs
        times = ['' if ratio[lv] is None else f'{ratio[lv]:.2f}' for lv in LEVELS]  # blank: not run
        row = '\t'.join(map(str, [datetime.date.today(), *totals, *times, status, note]))
        tmp = LOG.with_suffix('.tmp')  # write a new file, then swap it in, so a failed write loses nothing
        tmp.write_text(log_text + ('' if log_text.endswith('\n') else '\n') + row + '\n')
        tmp.replace(LOG)  # the whole file is rewritten, which also undoes any tampering during the run
        print(status, f'(best kept so far: score {best[0]:.6f})' if best else '')
        sys.exit(status != 'keep')


if __name__ == '__main__':
    main()
