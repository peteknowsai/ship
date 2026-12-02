#!/bin/bash
# stage.sh <worktree> <stage>: set the ship's stage marker, which the status line reads,
# and keep ship's own files (.ship-stage, .ship-shots, .ship-shown, .ship-route.json) out of git.
# stage.sh <dir> exclude: only the exclude line, no marker (a cross-repo ship's shots root).
# One plain command, so it never trips the harness's worktree-isolation guard the way
# `echo … >> $(git rev-parse …)` does.
set -eu
[ $# -eq 2 ] || { echo "stage.sh: expected 2 args, got $#" >&2; sed -n '2p' "$0"; exit 2; }
root=$(git -C "$1" rev-parse --show-toplevel)
common=$(git -C "$root" rev-parse --git-common-dir)
case "$common" in /*) ;; *) common="$root/$common" ;; esac
mkdir -p "$common/info"
grep -qxF '.ship-*' "$common/info/exclude" 2>/dev/null || echo '.ship-*' >> "$common/info/exclude"
[ "$2" = exclude ] && { echo "$root: .ship-* excluded"; exit 0; }
# A marker lives in a ship's worktree, never a main checkout: one fix/anthropic-google-connect
# wrote there after teardown (2026-11-19) read as a landed ship in every session in main.
[ "$(git -C "$root" rev-parse --path-format=absolute --git-dir --git-common-dir | uniq | wc -l)" -eq 2 ] ||
  { echo "stage.sh: $root is the main checkout, not a ship's worktree; once the worktree is gone there is no marker to write" >&2; exit 2; }
printf '%s' "$2" > "$root/.ship-stage"
# A session keeps the ship it loaded at startup; a long one can run on rules since fixed.
here=$(cd "$(dirname "$0")/../../.." && pwd)
new=$(jq -r '.plugins["ship@ship"][0].installPath // empty' "${SHIP_INSTALLED:-$HOME/.claude/plugins/installed_plugins.json}" 2>/dev/null || true)
case "$here" in */plugins/cache/ship/ship/*)
  if [ -n "$new" ] && [ "$(basename "$new")" != "$(basename "$here")" ] && [ -d "$new" ]; then
    echo "notice: ship was updated since this session loaded it ($(basename "$here") -> $(basename "$new")). Reread what changed, listed below by file and section under $new/skills/ (diff -ru $here/skills $new/skills for every line). Under a SKILL.md's sections are its changed lines, often mid-sentence: open the section for the whole rule. Every section applies, not only this stage's. Call scripts from $new from here on; the newer rules win. A changed rule for a stage this ship already passed does not redo that stage: a check or stop it adds runs before landing, and a record a later step reads is written from what was done, never invented." >&2
    lister="$new/skills/pipeline/scripts/what-changed.sh"; [ -f "$lister" ] || lister="$(dirname "$0")/what-changed.sh"
    bash "$lister" "$here" "$new" >&2 2>/dev/null || true
  fi
esac
echo "$root: $2"
# On a copy backend the worktree stays on shared dev until branch-db.py up finishes; stage 0's
# flip comes before that, and every later one up to the landing says so while it is still true.
case "$2" in discover|landed) ;; *) python3 "$(dirname "$0")/branch-db.py" check "$root" >&2 || true ;; esac
# gh's -R, read from origin at every stage: typed from memory it named the Vercel team.
r=$(git -C "$root" remote get-url origin 2>/dev/null | sed -nE 's#/+$##; s#\.git$##; s#^.*github\.com(:[0-9]+)?[:/]([^/]+/[^/]+)$#\2#p') || true
[ -z "$r" ] || echo "gh -R $r (origin's)"
