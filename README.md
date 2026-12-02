<div align="center">

<img src="docs/banner.svg" alt="autozip: smaller zip files, found by AI agents" width="760">

# An auto-research project

**TL;DR: an AI agent ran 277 experiments on its own to build a better zip compressor.<br>
Its best version matches Google's zopfli, a go-to tool for the smallest zip files, in about half of zopfli's time.<br>
And every file it makes still opens in any unzip tool.**

<a href="#how-we-measure"><img src="https://img.shields.io/badge/levels-fast_·_normal_·_max-8250df" alt="Three levels: fast, normal and max"></a>
<a href="#how-we-measure"><img src="https://img.shields.io/badge/goal-beat_zopfli_in_half_its_time-0969da" alt="Goal: beat zopfli in half its time"></a>
<a href="#the-score-never-changes"><img src="https://img.shields.io/badge/score-fixed_before_round_1-1a7f37" alt="Score fixed before round 1"></a>
<a href="#license"><img src="https://img.shields.io/badge/license-MIT-bc4c00" alt="MIT license"></a>

<table>
<tr>
<td align="center" width="33%"><h3>Smaller and faster</h3>than Google's zopfli: the goal for <code>max</code></td>
<td align="center" width="33%"><h3>3 speed levels</h3>each with a fixed time budget</td>
<td align="center" width="33%"><h3>Every version by AI</h3>after v0, zip's own algorithm in C</td>
</tr>
</table>

**[In one minute](#in-one-minute) · [Where it stands](#where-it-stands) · [How we measure](#how-we-measure) · [How it works](#how-it-works) · [Run it yourself](#run-it-yourself)**

</div>

---

## In one minute

Zip files are everywhere. The way they compress data, called DEFLATE, dates from 1990 and cannot change.
But the program that *writes* a zip file has a lot of freedom: a smarter one finds shorter ways to describe
the same data, and writes a smaller file that **every unzip tool still opens**. autozip is a search for that smarter program, done by AI.

Smaller is not enough: it must also be quick. So, like a real zip tool, autozip has three levels, `fast`, `normal`
and `max`, and each must finish within a fixed time. The headline goal is for `max` to beat zopfli, Google's best
encoder of this kind, in half of zopfli's time.

Think of it as a small lab that runs itself:

- **The researcher** is an AI agent. Each round it reads what was tried before, picks one new idea and builds it into the encoder.
- **The referee** is a test program. It compresses a set of sample files at every level with the new encoder, checks
  that each one unzips back to exactly the original, times it, and compares the size with `zip -9`, zip's strongest setting.
- **The notebook** records every attempt, good or bad. Better versions are kept. The rest are undone,
  but their changes are saved, so later rounds can learn from them.

Then the next round starts. A night of running is a dozen experiments or more, with nobody at the keyboard.

**The starting point** is v0: the classic algorithm that `zip` itself uses, written in plain C. It finds repeats
through hash chains, uses lazy matching, and writes each block in whichever of DEFLATE's three forms is smallest.
It comes out within 0.03% of `zip -9` and inside every time budget. Every version after it comes from the loop.

<img src="docs/round.svg" alt="One round: try one idea, check it, score it, keep or undo it, then start again">

## Where it stands

<img src="docs/progress.svg" alt="Every experiment's score, and the best so far">

<img src="docs/levels.svg" alt="The best version at its three levels, against zip -9, libdeflate and zopfli, with each level's time budget">

Both charts are drawn from [`results.tsv`](results.tsv) after every round, so they are always up to date.
Experiments run on the `research` branch and reach `main` at milestones, so `research` is usually a little ahead.

| Milestone | Score | fast | normal | max | Hidden files: score | Hidden files: time (fast, normal, max) |
|---|---|---|---|---|---|---|
| v0: zip's own algorithm in C | 0.02% | 0.02% | 0.02% | 0.02% | 0.02% | 1.14x, 1.36x, 1.13x |
| v1: optimal parsing and block splitting | 5.99% | 5.51% | 6.19% | 6.27% | 5.11% | 1.78x, 3.07x, 5.69x |
| v2: finer block splits and leaner headers | 6.04% | 5.58% | 6.23% | 6.31% | 5.21% | 1.81x, 3.15x, 6.00x (over 5.7x) |

At v2, `max` is smaller than zopfli on the practice files (6.31% against 6.25%) in under half its time,
and nearly level on the hidden files (5.55% against 5.56%).

v2 did not pass every check: `normal` went over its budget in one of the two practice runs (3.32x against 3.3x),
and `max` went over on the hidden files (6.00x against 5.7x). It was merged anyway, by the maintainer's decision,
because both overruns are small.

A release is the best kept version that passes the judge twice in a row, run again from scratch,
and that also fits every time budget on the hidden files.

## How we measure

autozip is tested on 21 openly licensed sample files: text, images and PDFs.

- **15 practice files** (`data/dev`). The agents see these, and every round is scored on them.
- **6 hidden files** (`data/test`). The agents never see these. They are checked only at milestones,
  to show that a gain, and the speed, also hold on files nobody could tune for.

Each kind of file has 5 practice files and 2 hidden ones, split so the two sets are alike. The practice files
include each kind's slowest file and the ones with its smallest and largest gain, so every hidden file is like
something the agents practise on ([how](data/README.md#how-the-files-were-split)).

Each level has a time budget for compressing all 15 practice files, in multiples of `zip -9`'s time for the same files:

| Level | Budget | What the budget is |
|---|---|---|
| `fast` | 2.0x | twice zip -9's time |
| `normal` | 3.3x | the geometric middle of the other two |
| `max` | 5.7x | half of zopfli's time |

**The score** is how much smaller than `zip -9` each file comes out, in percent, averaged over the 15 files and the
3 levels. A level over its budget fails the round. Every file counts the same, so a gain on a small file matters
as much as one on a large file.

**The clock** runs `zip -9` on the same files just before each level, and measures the encoder in multiples of its time.
Both run the same way: each file in its own sandbox, three times, the fastest run counting, on half the CPUs at once.
The encoder's C code is compiled once beforehand, off the clock, as for any installed program, in a sandbox with no data and no network.
A busy computer slows both alike, so the ratio stays steady to within about 6%, and it means the same on any machine.
A run that would be kept is timed a second time, must fit its budgets both times, and counts the slower time.
Otherwise, of many tries close to a budget, the one kept would tend to be the one the clock happened to favour.
The reference encoders were measured the same way before round 1, twice, the faster counting ([`docs/calibrate.py`](docs/calibrate.py)):

| Encoder | Smaller than zip -9 (mean per file) | Time, in zip -9's times |
|---|---|---|
| zip -9 | 0% | 1x |
| libdeflate, level 6 | 1.00% | 0.82x |
| libdeflate, level 12 | 6.01% | 1.43x |
| zopfli (Google) | 6.25% | 11.44x |

### The score never changes

The levels, the budgets, the clock and the scoring were set before round 1, and they stay fixed.
With the same score, tidier code wins: at least 1% shorter, or at least 10% faster, and no worse on the other.
That lets the agents make room for new ideas without losing any bytes.

## How it works

### The pieces

<img src="docs/how-it-works.svg" alt="How one round works: the AI agent and the encoder run in throwaway containers, your computer decides">

Everything that **decides** stays on your computer: the loop, the referee, git and the notebook.
Everything that **runs code written by an AI** runs in a throwaway container that is deleted afterwards.
The agent works on a copy and hands back only two files. The encoder runs with no network and strict limits,
and hands back only bytes, which the referee checks itself.

### One round, step by step

1. `research.sh` starts the agent in a container, with a copy of the project minus the hidden files. The agent has 45 minutes.
2. The agent reads [`RESEARCH.md`](RESEARCH.md), the encoder, the notebook and the saved attempts. It picks one idea,
   describes it in one line and changes `codec.py`.
3. `bench.py` compresses every practice file at every level, plus a few tricky inputs such as an empty file,
   each in its own sandbox. It does this three times, because the same input must always give the same output,
   and checks that standard unzip (zlib) restores every file exactly.
4. It adds a row to `results.tsv`: **keep** if the score beats the best so far, **discard** if it works but is not better,
   **fail** if a check failed.
5. git commits the round, with the charts redrawn. A kept change stays in `codec.py`. Anything else is undone,
   and its diff is saved as `attempts/N.diff`, where N is its line in `results.tsv`.

The loop stops by itself after 15 rounds in a row without a keep, so it can run overnight without idling.

### Fair play and safety

- **The hidden files stay hidden.** The loop only scores `data/dev`. The 6 files in `data/test` are removed from the agent's copy,
  never used for tuning, and checked only at milestones with `python3 bench.py --sandbox --test`. Even their list is kept from the agents.
- **Nothing from the sandbox is trusted.** The referee unzips and compares every byte on your computer.
- **The encoder is written here.** Python with numpy, plus C that `codec.py` compiles from its own source.
  No zopfli, libdeflate or other compression libraries.
- **Answers cannot hide in the code.** `codec.py` is capped at 64,000 bytes (32,000 up to v1), and tricks that only fit these files are banned.
- **Limits are strict.** Each level within its budget. Each file runs in a new container with no network,
  a read-only disk, one CPU, 2 GB of memory and 64 processes.

The full rules are in [`RESEARCH.md`](RESEARCH.md) for the agents and [`AGENTS.md`](AGENTS.md) for anyone changing the project.

### The files

| File | Role |
|---|---|
| [`codec.py`](codec.py) | The encoder. The only file agents change. |
| [`bench.py`](bench.py) | The referee, and the only definition of the score. |
| [`research.sh`](research.sh) | The loop that runs the rounds. |
| [`RESEARCH.md`](RESEARCH.md) | Rules and techniques for the agents. |
| [`results.tsv`](results.tsv) | The notebook: every experiment, kept or not. |
| `attempts/` | The changes behind experiments that were undone, named by their line in `results.tsv`. |
| [`Dockerfile`](Dockerfile) | The throwaway container the agent and the encoder run in. |
| [`AGENTS.md`](AGENTS.md) | Rules for anyone changing the project. |
| [`data/`](data) | 21 openly licensed files (text, images, PDFs): 15 practice, 6 hidden. |
| [`docs/`](docs) | The charts and diagrams, and the calibration of the budgets. |

## Run it yourself

You need Python 3.12+ and a C compiler, on Linux or macOS. The loop also needs Docker, GNU `timeout`
(on macOS: `brew install coreutils`), and an Anthropic API key or a Claude subscription.

```sh
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt   # numpy
python3 bench.py                  # score the current encoder on the practice files
python3 bench.py --sandbox        # the same in Docker containers, with the official clock and time budgets
python3 bench.py --sandbox --test # milestone check on the hidden files, with their time budgets

git switch -c research            # the loop runs on a research branch, never on main
ANTHROPIC_API_KEY=... ./research.sh 100   # up to 100 rounds
```

Without `--sandbox`, the encoder runs as a normal program on your computer. That is fine for v0, but for code
an AI wrote, use `--sandbox`.

To use a Claude subscription, set `CLAUDE_CODE_OAUTH_TOKEN` from `claude setup-token` in place of the API key.
On a Mac, `caffeinate -is ./research.sh 100` keeps the machine awake overnight.
`PATIENCE=30 ./research.sh 100` waits 30 rounds without a keep before stopping, instead of 15.

## From experiment to release

- **Experiments run on `research`.** Each kept round builds on the one before, so the tip of `research` is always the best version.
- **Milestones go to `main`.** When the score moves, pick the best kept version that passes the judge twice in a row,
  check it once with `python3 bench.py --sandbox --test`, which must also pass, and open one pull request to `main`
  with a row for the milestone table above.
- **CI double-checks.** GitHub runs the bench on pull requests and on `main` when the encoder, the referee or the data change.
  Merges do not wait for it, because the loop has already run the stricter check in its sandbox.

## Roadmap

1. **A better zip:** same format, smarter encoder. (now)
2. **Any format:** beat zstd and xz.
3. **The Hutter Prize:** compress Wikipedia.

## License

Code: [MIT](LICENSE). Data: see [`data/README.md`](data/README.md).
