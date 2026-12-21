---
paths:
  - "collector/**"
---

# Collector: merges approved HomeZero PRs

`collector/collector.py` replaced an AI agent that woke 96 times a day. launchd runs
`collect --apply` every 15 minutes. [README](../../collector/README.md) has the commands
and recovery.

- **Approval is a local receipt**, `~/.ship/collector/approvals/<PR>.json`, naming the exact
  commit. The `ready-to-ship` label only puts a PR in the queue, so an old habit or another
  agent adding it merges nothing.
- **It fails closed.** Anything it does not recognise is a status, never a merge. The one new
  head it accepts is GitHub's own signed merge of main into the approved commit, and only
  after it asked for that update.
- **Docs-only means `.md` or `homezero/docs/`.** HomeZero's CI skips more paths than that
  (`homezero/tools/ci/README.md` in hz). Code in the others has no check at all, so a person
  merges it. `homezero/mac/` and `.github/` are the usual ones.
- **Gemini gives advice on a red build and nothing else.** It gets failure counts, never
  logs, names or PR text, and its answer is only ever printed.
- **`reconcile` reports and never removes.** T3 owns its worktrees.

Checks: `python3 collector/test.py`, then `python3 collector/collector.py collect` for a
read-only pass over the real queue.
