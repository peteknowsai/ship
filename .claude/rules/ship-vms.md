---
paths:
  - "menubar/**"
  - "plugins/ship/skills/pipeline/scripts/mac-vm.sh"
  - "codex/ship/references/mac.md"
---

# ship-vms — the agent VMs in the menu bar

`menubar/ship-vms.swift` is Pete's graphical menu bar watcher for his agent VMs: **Agent Chrome**
(lightweight Linux VM `agent-chrome`, driven via `~/bin/agent-chrome`), **Agent Mac** (`pete-mac`,
optional macOS VM fallback), and **QA Sandbox** (`ship-mac-1` and `ship-mac-2`, fresh macOS clones
for `/ship`). Apple lets two macOS VMs run at once; with `agent-chrome` on Linux and Mac apps on
`MacAppsAPI.app`, `pete-mac` stays off and `/ship` gets two parallel QA slots (automatically capped
to one if `pete-mac` is running).
Agents drive `agent-chrome` and `pete-mac` through the `agent-chrome` and `my-mac` skills, never a
ship (`mine`, `frame mine`, and `agent-chrome` all refuse from a worktree with `.ship-stage`).
The menu bar icon shows an emerald dot and active VM count whenever Agent Chrome has open tabs on
`127.0.0.1:9333/json/list`, `pete-mac` ran `mac-vm.sh mine run` recently (`mine.used`), or a ship
holds `ship-mac-1`. Clicking opens a popover with live JPEG thumbnails (`agent-chrome frame` /
`mac-vm.sh frame`), open agent tabs, a safe read-only **Watch** window (with Pin on top; never
invokes `lume attach` and never forwards clicks), and one-click **Take Over** (`agent-chrome view`
/ `mac-vm.sh view <n>|mine`) into Lume's native 60 fps interactive window. Closing or quitting
Lume's native window only hides it; the VM keeps running. The catch: a Taken-Over VM's Lume process
then refuses to quit, so it holds up a logout or restart until its ship returns the slot or Pete
shuts the VM down (`agent-chrome down` or `lume stop ship-mac-<n>`). Watching via the read-only
Watch window avoids that catch. A click while a slot is still booting says the VM isn't running
yet. Only Pete's click opens one: a ship never runs `view`, and nothing but that rule stops it. A
launchd agent (`md.cells.ship-vms`, plist in `menubar/`) starts it at login and calls `mac-vm.sh`
and `~/bin/agent-chrome`, so a script change goes live on the next click. A change to the Swift
file goes live only after `bash menubar/install.sh` from main, which rebuilds
`~/.local/bin/ship-vms` and restarts the agent; `~/.local/bin/ship-vms --selftest` is its check.

`mac-vm.sh base` rebuilds the base image in about 30 minutes, so run it in the background.
