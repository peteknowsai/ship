---
paths:
  - "plugins/ship/statusline.sh"
  - "plugins/ship/statusline-test.sh"
  - "codex/ship/scripts/stage.sh"
---

# Status line

`plugins/ship/statusline.sh` is the one copy. Pete's `~/.claude/statusline.sh` is a symlink
to it in THIS main checkout, so a merge goes live on the next refresh with no deploy step.
Line 1 is where you are: ship stage, else `📁 repo  main` in the main checkout (amber `⚠`
when it's off main) or `🌳 repo ⎇ branch` in a linked worktree; `🚢 N` counts worktrees
with a live `.ship-stage`, and `✋ N wait on you · oldest 3d` counts those whose marker is a
`gate:*` stop. Line 2 is model, effort, context, then Anthropic quota, `O 2% · F 2% ↻5d`,
from its OAuth usage endpoint (token from the Keychain entry under `$USER`). Gray numbers
with a trailing `?` mean that cache is over 30 minutes old,
so a dead token can't pass off old numbers as live. `bash plugins/ship/statusline-test.sh`
is its check.
