#!/usr/bin/env bash
# The research loop. Each round, an agent tries one idea in codec.py,
# bench.py judges it, and git keeps the change, or reverts it and files its diff in attempts/.
#
#   ANTHROPIC_API_KEY=... ./research.sh [rounds]      needs Docker; run it on a research branch
#   (or CLAUDE_CODE_OAUTH_TOKEN from `claude setup-token`, to use a Claude subscription)
# It stops early after PATIENCE rounds in a row without a keep (default 15), so an unattended run does not idle.
# It also stops if the judge cannot run, for example when Docker is down, rather than blame the agent's idea.
#
# Only the untrusted parts run in throwaway containers built from the Dockerfile:
# - the agent gets a copy of the project without data/test and hands back only codec.py and a note
# - bench.py --sandbox runs that codec.py with no network and checks every byte it returns here
# git, the judge's checks and results.tsv stay on this machine, out of their reach.
set -euo pipefail
cd "$(dirname "$0")"
[ -n "${ANTHROPIC_API_KEY:-}${CLAUDE_CODE_OAUTH_TOKEN:-}" ] || { echo 'Set ANTHROPIC_API_KEY or CLAUDE_CODE_OAUTH_TOKEN first.' >&2; exit 1; }
command -v timeout > /dev/null || { echo 'Needs GNU timeout (on macOS: brew install coreutils).' >&2; exit 1; }
branch=$(git symbolic-ref --short HEAD) || { echo 'Check out a branch first.' >&2; exit 1; }
[ -z "$(git status --porcelain)" ] || { echo 'Commit or stash your changes first.' >&2; exit 1; }
docker build -q -t autozip . > /dev/null
box=$(mktemp -d)
trap 'rm -rf "$box"' EXIT

# The agent's turn: it works on a copy inside a container and returns codec.py and note.txt as a tar.
agent_turn() {
  git archive HEAD ':!data/test' | timeout 50m docker run --rm -i --init \
    -e ANTHROPIC_API_KEY -e CLAUDE_CODE_OAUTH_TOKEN -e MODEL --read-only --tmpfs /tmp:exec --tmpfs /home/research:exec,mode=1777,size=4g \
    --cap-drop ALL --security-opt no-new-privileges --pids-limit 1024 --memory 8g autozip bash -c '
      mkdir ~/repo && cd ~/repo && tar -x
      timeout -s KILL 45m claude -p "Read RESEARCH.md, then run exactly one experiment and stop." \
        --allowedTools "Read,Edit,Write,Bash(python3:*)" ${MODEL:+--model "$MODEL"} > /dev/null 2>&1
      tar -c codec.py note.txt 2> /dev/null'
}

# Progress lines for the person watching.
say() { printf '[%s] %s\n' "$(date +%H:%M)" "$*"; }
mins() { echo "$(( (SECONDS - $1) / 60 )) min"; }
best() {  # the best keep row in results.tsv
  awk -F'\t' '$9 == "keep" && (!n || $2 >= s) { n = 1; s = $2; f = $3; m = $4; x = $5 }
    END { if (n) printf "score %s (smaller than zip -9: fast %s%%, normal %s%%, max %s%%)", s, f, m, x; else printf "none yet" }' results.tsv
}

rounds=${1:-10}
patience=${PATIENCE:-15}
round=0
kept=0
misses=0
started=$SECONDS
say "Starting $rounds round$([ "$rounds" = 1 ] || echo s) on $branch. Best so far: $(best)."
for round in $(seq "$rounds"); do
  [ "$(git symbolic-ref --short HEAD)" = "$branch" ] || { echo 'Stopped: the branch changed.' >&2; exit 1; }
  rm -rf "${box:?}"/*
  start=$SECONDS
  echo
  say "Round $round of $rounds started. The agent has up to 45 min."
  agent_turn > "$box/turn.tar" || true
  tar -x -C "$box" -f "$box/turn.tar" codec.py note.txt 2> /dev/null || true
  for f in codec.py note.txt; do  # keep only plain files; anything else counts as empty
    [ -f "$box/$f" ] && [ ! -L "$box/$f" ] || { rm -rf "${box:?}/$f"; : > "$box/$f"; }
  done
  # One line of printable ASCII, at most 200 bytes: safe for the log, the commit message and the charts.
  note=$(head -c 200 "$box/note.txt" | head -n 1 | LC_ALL=C tr -c '[:print:]' ' ' | LC_ALL=C tr -s ' ' | sed 's/^ //; s/ $//') || note=
  note=${note:-no note}
  [ -s "$box/codec.py" ] || say "The agent returned no code. A usage limit or an error, maybe."
  say "Agent done after $(mins "$start"): $note. Judging it now."

  cp "$box/codec.py" codec.py
  git diff --no-color --no-ext-diff -- codec.py > "$box/attempt.diff"
  rows=$(wc -l < results.tsv)
  for _ in 1 2; do  # a judge that stops without a row, other than for time, gets one more try
    code=0
    timeout 2h python3 bench.py --sandbox --log="$note" || code=$?
    [ "$(wc -l < results.tsv)" -eq "$rows" ] && [ "$code" != 124 ] || break
    say "The judge stopped without a result (exit $code)."
  done
  [ "$code" = 0 ] || git checkout -q -- codec.py
  if [ "$(wc -l < results.tsv)" -eq "$rows" ]; then
    [ "$code" = 124 ] || { say 'Stopped: the judge cannot run (see its message above). This round was not counted.'; exit 1; }
    printf '%s\t\t\t\t\t\t\t\tfail\t%s (the judge ran out of time)\n' "$(date +%F)" "$note" >> results.tsv
  fi
  status=$(tail -n 1 results.tsv | cut -f 9)
  # A reverted change is kept as a diff, so later rounds can see why it lost and fix or grow it.
  # It is named by its row's line in results.tsv. No code, no change or an oversized codec.py means nothing to keep.
  if [ "$status" != keep ] && [ -s "$box/codec.py" ] && [ -s "$box/attempt.diff" ] \
    && [ "$(wc -c < "$box/codec.py")" -le 64000 ]; then
    mkdir -p attempts
    cp "$box/attempt.diff" "attempts/$(wc -l < results.tsv | tr -d ' ').diff"
    git add attempts
  fi
  python3 docs/make_images.py > /dev/null || say "Could not redraw the README charts."  # they show results.tsv
  git add codec.py results.tsv docs
  git commit -qm "Round $round: $note"
  case $status in
    keep) kept=$((kept + 1)); misses=0; say "Round $round kept. New best: $(best). Took $(mins "$start")." ;;
    discard) misses=$((misses + 1)); say "Round $round discarded: it worked but was not better. Took $(mins "$start")." ;;
    *) misses=$((misses + 1)); say "Round $round failed a check, so it was discarded. Took $(mins "$start")." ;;
  esac
  if [ "$misses" -ge "$patience" ]; then
    say "Stopping early: $patience rounds in a row without a keep."
    break
  fi
done
echo
say "Done: $round round$([ "$round" = 1 ] || echo s) in $(mins "$started"), $kept kept. Best: $(best)."
