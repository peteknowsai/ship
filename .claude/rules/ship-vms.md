---
paths:
  - "menubar/**"
  - "plugins/ship/skills/pipeline/scripts/mac-vm.sh"
  - "plugins/ship/skills/verify/reference/mac.md"
---

# ship-vms — the Mac VMs in the menu bar

`menubar/ship-vms.swift` is Pete's graphical menu bar watcher for the Mac VMs. Apple lets two run
at once, so ships get one slot (`ship-mac-1`), always a fresh clone, and Pete gets one VM of his
own, `pete-mac`, kept between uses with his Apple Account, `agent-chrome`, and apps in it. Agents
drive his VM through `agent-chrome` and `my-mac`, never a ship, since his logins and messages live
there; `mine` and `frame mine` refuse from a worktree with `.ship-stage`, a tripwire for accidents
rather than a lock. The menu bar icon shows an emerald dot and active VM count whenever an agent has
open tabs on `127.0.0.1:9333/json/list`, ran `mac-vm.sh mine run` recently (`mine.used`), or a ship
holds `ship-mac-1`. Clicking opens a popover with live JPEG thumbnails (`mac-vm.sh frame`), open
agent tabs, a safe read-only **Watch** window (with Pin on top; never invokes `lume attach` and
never forwards clicks), and one-click **Take Over** (`mac-vm.sh view mine` opens Apple's built-in
Screen Sharing at `vnc://lume@<ip>` for smooth resizing, fullscreen, and hardware HEVC without
blocking Mac restarts; `mac-vm.sh view <n>` opens Lume's native viewer for QA Sandbox). Closing or
quitting Lume's native window only hides it; the VM keeps running. The catch: a Taken-Over VM's Lume process then refuses to quit, so it holds up a logout or
restart until its ship returns the slot or Pete shuts his VM down (`lume stop ship-mac-<n>` ends a
ship's sooner, and its walk with it). Watching via the read-only Watch window avoids that catch. A
click while a slot is still booting says the VM isn't running yet. Only Pete's click opens one: a
ship never runs `view`, and nothing but that rule stops it. A launchd agent (`md.cells.ship-vms`,
plist in `menubar/`) starts it at login and calls `mac-vm.sh` in THIS main checkout, so a script
change goes live on the next click. A change to the Swift file goes live only after `bash
menubar/install.sh` from main, which rebuilds `~/.local/bin/ship-vms` and restarts the agent;
`~/.local/bin/ship-vms --selftest` is its check.

`mac-vm.sh base` rebuilds the base image in about 30 minutes, so run it in the background.
