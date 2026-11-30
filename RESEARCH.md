# Research agent guide

You were started by `research.sh` to run one experiment on `codec.py`.

**Goal:** make `codec.py` write smaller DEFLATE streams than `zip -9` at three speed levels, each within
its time budget for compressing all of `data/dev`, in multiples of zip -9's time for the same files:

| Level | Budget | What the budget is |
|---|---|---|
| `fast` | 2.0x | twice zip -9's time |
| `normal` | 3.3x | the geometric middle of the other two |
| `max` | 5.7x | half of zopfli's time |

**Score:** for every file at every level, how much smaller the stream is than zip -9's, in percent.
The score is the mean over the 15 files and the 3 levels: higher wins, so every byte on every file counts.
A level over its budget fails the run. With the same score, tidier code also wins: `codec.py` at least 1% shorter,
or at least 10% less time in total, and no worse on the other.
The best run so far is the best `keep` row in `results.tsv`, which also shows each level's saving and time.

For reference, measured the same way: libdeflate's level 12 is 6.01% smaller in 1.43x zip -9's time,
and Google's zopfli is 6.25% smaller in 11.44x. The headline goal is to beat zopfli at `max`, in half its time.
It can be done: ECT, a later encoder, matches zopfli's size in about a tenth of its time (see Techniques).

## Rules

1. Edit only `codec.py`. Keep `compress(data: bytes, level: str) -> bytes`, returning a raw DEFLATE stream
   (RFC 1951), where `level` is `'fast'`, `'normal'` or `'max'`.
2. Python standard library and numpy, plus C that `codec.py` holds as source, compiles with `cc` in `build()` and loads
   with `ctypes`.
   The C links only libc and libm. No zopfli, libdeflate or other compression packages or libraries,
   and no code copied from them (the standard library's zlib is fine).
3. `python3 bench.py` must pass: every file restores exactly at every level, the same input always gives the same stream,
   and `codec.py` is at most 32,000 bytes. In the loop, each level must also fit its budget.
   There, each file runs at each level in its own new container, with no network, one CPU, 2 GB of memory,
   64 processes and a 512 MB `/tmp`, so stay within those too.
   The loop's clock is each container's whole run time, including its start and the import of `codec.py`.
   zip -9 is timed the same way, and each input's fastest of three runs counts.
   Compiling is off the clock: `codec.py` may define `build(folder)`, which the judge calls once before any timing,
   with an empty folder, in a container with no data and no network, for at most 5 minutes and 16 MB of files.
   The timed runs find those files in `build/` next to `codec.py`, and can read them but not change them.
   v0 compiles its C there.
   The clock varies by up to about 6% between runs, and a level over its budget fails by any amount, so leave a 10% margin.
   A run that would be kept is timed twice and must fit its budgets both times.
   `python3 bench.py` in your copy runs without containers, so it cannot check the budgets, and its times read higher
   than the loop's: compare your change with what it shows for the unchanged `codec.py`, and the loop's own times
   are in `results.tsv`.
4. Never look for, read or tune on the test set (`data/test`). It exists to check that gains are general.
5. No tricks for specific files: no file names, hashes, sizes or content patterns that only fit these files.
6. Keep the code short and plain. A newcomer should follow it in minutes: small functions, clear names, comments that say why.

## One experiment

You have 45 minutes. Then you are stopped, and the loop judges whatever `codec.py` and `note.txt` hold,
so leave time for a last `python3 bench.py`.

1. Read `codec.py` and `results.tsv` to see what was already tried. Never repeat a change a row already tried.
   If the last few `keep` rows each gained very little, that approach is used up:
   pick a new technique, not another setting of an old one.
   **If none of the last 10 rows is a `keep`, your experiment must be a technique from the list below
   that no row has tried yet.** Small changes to what exists are used up by then, and only a new technique can move.
   A discarded or failed row on line N of `results.tsv` may have its change in `attempts/N.diff`.
   A promising idea that lost may just have had a bug: fixing it is a new experiment, so say what is new in the note.
2. Pick one idea and write it as one line in `note.txt`, for example `lazy matching with 2 bytes of lookahead at max`.
3. Implement it in `codec.py` and run `python3 bench.py`.
4. Stop, and leave the change in `codec.py` even if it lost, so the loop can file it in `attempts/`.
   `note.txt` must describe the change `codec.py` holds at that moment.
   The loop keeps the change if the score beats the best, and reverts it otherwise.

A new technique rarely beats a tuned old one on its first try, and a change that does not win is reverted.
So build it next to what works and keep the smaller output, per level, per file or per block. The levels help here:
a new technique can start at one level while the others keep what works, and it is kept as soon as it wins there.
To make room, rewrite old code so it is shorter or faster with the same output: that is kept too.

## Techniques

Known ways to write smaller DEFLATE streams, roughly from cheap to expensive. Where a tool is named, the idea
is public, but write your own code for it (rule 2).

- **zlib's own settings:** its levels, memory level, strategies and window. Free to try, but zlib is not the limit.
- **Your own encoder, in C for speed:** a hash table of earlier positions to find matches, then greedy or lazy
  matching, then Huffman codes from the symbol counts. Python loops are far too slow for megabytes of data.
- **Binary-tree match finding:** keep earlier positions in a binary tree per hash, sorted by the bytes that follow
  them, as libdeflate and ECT do. It finds the longest matches with far less searching than a long hash chain, and
  gives every useful match length at once, which is what optimal parsing needs. libdeflate keeps a small separate
  table for length-3 matches, which are only worth it when near, and builds its trees for lengths 4 and up.
- **Optimal parsing:** price every literal and match in bits and find the cheapest way through the data as a
  shortest path over every length from 3 up to the longest match, then repeat it with prices from the result.
  The largest known gain. As in zopfli: for each length, use the nearest match that gives it, since nearer
  distances cost fewer bits. When passes stop improving, perturb the prices a little and keep the best pass found.
- **Few passes, from a good start:** zopfli needs many passes because it starts far from the answer.
  ECT matches zopfli's size in about a tenth of its time, mainly by needing only 2 or 3:
  - start each block from the symbol counts of a cheap lazy parse, or from a table of typical prices
    (libdeflate picks one by how many distinct literals there are and how often matches occur);
  - price with the code lengths the block will really get (length-limited Huffman), not with entropy (-log2 of each
    symbol's share), which zopfli uses;
  - keep the prices of the best pass, not the last, and start the next block from the best prices of this one;
  - stop when a pass gains less than a few bits (libdeflate: under 1 bit; ECT: under 80).
  libdeflate's levels 10 to 12 are this idea with a lighter search and 2 to 10 passes, and are a good fit
  for a level with a tight budget.
- **Find matches once:** match finding is most of the time. ECT stores every match the first pass finds in one
  flat array, and later passes only read it, with no hashing at all. (Zopfli's cache keeps less, and it searches
  again on every pass.) Long runs of one byte, common in images, make searches slow: detect them, and matches of
  the full 258 bytes, and fill in many positions at once instead of searching each.
- **Block splitting:** a new block can start anywhere, with codes fitted to its own data. Choosing where pays.
  - Split first on a cheap parse, scoring each choice with real Huffman code lengths plus the exact header size.
  - After optimal parsing, split again and parse each block again with its own prices (zopfli only re-splits).
  - Refine the boundaries with three local moves, each kept only if the total shrinks: split a block in two, merge
    two neighbours, or move the boundary between two neighbours (turtledeflate, which beats ECT by 0.02 to 0.3%,
    mostly this way). Exact boundaries are where much of what is left lies.
  - Or treat splitting itself as a shortest path: a few hundred candidate cut points, with each block's cost
    computed from prefix sums of the symbol counts, re-parsed and repeated.
- **Try other forms of each block:** besides the dynamic code, also the fixed code with a parse priced for it
  (it often wins on small blocks), stored, and all literals, and keep the smallest.
- **Clean up after the final code:** once a block's code is known, a short match (3 to 7 bytes) can cost more than
  its bytes as literals under that code. Turn those into literals, rebuild the code, and repeat (ECT).
- **Better codes:** length-limited optimal Huffman codes (package-merge). Choose each block's code lengths from
  several versions (with and without smoothing the counts, and with lower maximum lengths) by their exact header
  plus data size. Write the header with every combination of the repeat codes 16, 17 and 18, including splitting
  a run (7 as 4 plus 3). A few bits per block, on every block.
- **Best of several per block:** run a few variants per block (lazy or not, other smoothing, other start prices)
  and keep the smallest, as zopfli-KrzYmod does. Expensive, so best at `max`.
- **Time:** measure where it goes before tuning it. Fewer passes from a better start save more than any
  low-level trick. Then: extend matches 8 bytes at a time (XOR and count trailing zeros), integer prices in
  fixed point, tables per length and distance code, and skipping lengths whose price cannot win.

Keep the compile flags plain (`cc -O2 -shared -fPIC`, no `-march=native` or `-ffast-math`) and initialise all memory:
the output must be the same on every run and machine.
