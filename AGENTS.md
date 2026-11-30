# Contributor guide

For people and coding agents changing the project itself.
If `research.sh` started you, follow [`RESEARCH.md`](RESEARCH.md) instead.

## Layout

- `codec.py`: the encoder. Experiments change only this file.
- `bench.py`: the judge and the only definition of the score.
- `research.sh` and `RESEARCH.md`: the loop and its agent's instructions.
- `Dockerfile`: the throwaway box the agent and the encoder run in during the loop.
- `results.tsv`: every experiment, kept or not. Written by `bench.py --log`.
- `attempts/`: the diff of each reverted experiment, named by its line in `results.tsv`. Written by `research.sh`.
- `data/dev`: files the loop scores. `data/test`: files for milestone checks only, listed in its own README,
  since the agents' copy leaves out all of `data/test`. `data/README.md` says how the files were split.
- `docs/`: the README images, drawn from `results.tsv` by `python3 docs/make_images.py` (the loop runs it every round),
  and `calibrate.py`, which measured the reference encoders, the time budgets and the split of the files.

## Rules

1. **The test set is never used for tuning.** Nothing may be chosen, tried or adjusted because of `data/test` scores.
   Run `python3 bench.py --sandbox --test` only at milestones, and report the result as it is.
   A release must pass it, time budgets included. Once a hidden file has informed a decision, it is no longer
   a fair test: it joins `data/dev`, a new one is drawn by the same recipe, and the loop starts again from v0.
2. **The score is fixed.** The levels, their budgets, the clock, the scoring and `data/dev` were set before round 1.
   Changing any of them would make every result so far incomparable, and mean starting again from v0
   with a fresh `results.tsv` and an empty `attempts/`.
3. **Every version after v0 comes from the loop.** Change the judge, the loop or the docs by hand, never the encoder.
4. **New data** needs an open license, a row in `data/README.md` and a regenerated `SHA256SUMS`.
5. **Keep it small.** Short, plain code and docs. No em dashes or en dashes anywhere.
6. **Every change** passes `python3 bench.py` (with `--sandbox` for code the loop wrote), gets a code review,
   and reaches `main` through a pull request.
   A kept loop round or a local run counts as passing, so merges do not wait for CI, which reports afterwards.
