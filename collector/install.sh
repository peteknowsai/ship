#!/bin/bash
# install.sh: (re)start the launchd job that runs collector.py every 15 minutes.
# Run it from the main checkout: the job runs the script there, so a later change to
# collector.py is live on the next pull and only a plist change needs this again.
# `install.sh off` stops the job and removes it.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
plist=~/Library/LaunchAgents/com.pete.ship-collector.plist
job=gui/$(id -u)/com.pete.ship-collector
if [ "${1:-}" != off ]; then
  [ "$here" = "$HOME/Projects/ship/collector" ] || { echo "run it from ~/Projects/ship" >&2; exit 1; }
  python3 "$here/test.py"
fi
launchctl bootout "$job" 2>/dev/null || true
for i in $(seq 20); do launchctl print "$job" >/dev/null 2>&1 || break; sleep 0.5; done
if [ "${1:-}" = off ]; then rm -f "$plist"; echo "collector off"; exit; fi
mkdir -p ~/.ship/collector
cp "$here/com.pete.ship-collector.plist" "$plist"
launchctl bootstrap "gui/$(id -u)" "$plist"
echo "collector on: python3 $here/collector.py status"
