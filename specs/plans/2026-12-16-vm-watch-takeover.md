# Mac VM Watcher & Takeover Implementation Plan

**Goal:** Upgrade Pete's `ship-vms` menu bar app so he can see at a glance when agents are working on either Mac VM (`pete-mac` or `ship-mac-1`), peek at live screen thumbnails and open browser tabs in a graphical popover, watch a VM live in a safe read-only floating window, and click **Take Over** into Lume's native 60 fps interactive window.

**Locked Storyboard:** `specs/designs/2026-12-16-vm-watch-takeover.html` (Round 1, locked 2026-12-16: **B1** read-only Watch window → one-click Take Over, **C1** emerald dot + active VM count in menu bar, **D1** 1+1 VM split with Ship Slot 1 collapsed while free, **C1–C3** calls).

## Changes

### Task 1: `plugins/ship/skills/pipeline/scripts/mac-vm.sh`
- Record an activity timestamp (`$dir/mine.used`) whenever `mac-vm.sh mine run` executes so `ship-vms` knows when `my-mac` is actively driving `pete-mac` without changing `mac-vm.sh status` output format.
- Add `mac-vm.sh frame <n>|mine`: streams a JPEG screenshot directly to stdout via `sshv "$name" 'f=/tmp/f-$$.jpg; screencapture -x -t jpg "$f" && cat "$f"; rm -f "$f"'` (~267 ms measured on live `pete-mac`, no host temp file, no VNC port). `frame mine` checks `not_a_ship`, matching `view mine`.
- Add selftest assertions in `mac-vm.sh --selftest`:
  - `mine run` updates `$dir/mine.used`
  - `frame mine` refuses inside a `.ship-stage` worktree (exit 2)
  - `frame mine` and `frame 1` invoke `ssh` with `screencapture`

### Task 2: `menubar/ship-vms.swift`
- **Activity & state monitor (`VMMonitor`):**
  - Runs `mac-vm.sh status` off the main thread on a 5 s timer (plus immediate refresh when popover opens).
  - Queries `http://127.0.0.1:9333/json/list` (1.5 s timeout) and parses active agent page tabs (`parseAgentTabs`), ignoring `newtab`, `new-tab-page`, `about:blank`, `omnibox-popup`, `iframe`, and `service_worker`, returning unique hosts in order + count.
  - Reads `~/.config/ship-mac/mine.used` mtime (< 45 s = `my-mac` active).
  - Computes `activeVMCount`: +1 if `pete-mac` is running and has active agent tabs or recent `mine.used`; +1 for each held `ship-mac-<n>` slot.
- **Menu bar icon (`A1` / `C1`):**
  - Quiet monochrome `macwindow` when `activeVMCount == 0`.
  - Renders `macwindow` + emerald status dot + active count (`1` / `2`) when `activeVMCount > 0`.
  - Clicking toggles the graphical `NSPopover` (and closes on outside click / Esc).
- **Graphical Popover (`A2` / `D1`, SwiftUI in `NSHostingController`, 340 pt wide):**
  - **Your Mac (`pete-mac`):** live status badge (`Agent working` / `Running` / `Stopped` / `Starting…` / `Shutting down…`), live ~2 s JPEG thumbnail (captured only while popover is open; clicking thumbnail opens Watch), active tab summary (`4 tabs: dash.cloudflare.com, platform.openai.com` or `my-mac active`), **Watch** (primary), **Take Over** (`mac-vm.sh view mine`), and compact power button (`Shut down` / `Start`).
  - **Ship Slot 1 (`ship-mac-1`):** collapses to a quiet 1-line row while free; expands to a full card with live thumbnail, repo/branch + recency, **Watch**, and **Take Over** while held.
  - Footer: `2 VMs max` + `Quit` button.
- **Read-only Watch Window (`A3` → `A4` / `B1`):**
  - Native resizable `NSWindow` per VM (`Your Mac` / `Ship Slot 1`) streaming `mac-vm.sh frame <mine|n>` continuously (~3–4 fps) on a serialized background loop that stops immediately on window close.
  - Top bar: VM title, `Watching` read-only pill, live activity text, **Pin on top** toggle (`window.level = .floating`), and **Take Over** primary button (closes Watch window and runs `mac-vm.sh view <mine|n>`).
  - Clicking the canvas never sends input to the VM; gently flashes a transient bottom pill (`Read-only — click Take Over to control`).
- **Selftests (`--selftest`):**
  - Preserves all existing `parse()` and `mineState()` tests.
  - Adds pure unit tests for `parseAgentTabs()`, `activeVMCount()`, and `formatActivity()`.

### Task 3: Docs & verification
- Update `.claude/rules/ship-vms.md` to reflect the popover, activity badge, and Watch → Take Over behavior.
- Gates: `bash plugins/ship/skills/pipeline/scripts/mac-vm.sh --selftest`, `swiftc -O menubar/ship-vms.swift -o /tmp/ship-vms-test && /tmp/ship-vms-test --selftest`, live `frame` verification against `pete-mac` (outside `.ship-stage` after merge/deploy), and `bash menubar/install.sh` from `main` after merge.
