---
paths:
  - "collector/**"
---

# Collector: merges finished HomeZero PRs

`collector/collector.py` replaced an AI agent that woke 96 times a day. launchd runs
`collect --apply` every 15 minutes. [README](../../collector/README.md) has the commands
and recovery.

- **A queued PR has a local receipt**, `~/.ship/collector/queued/<PR>.json`, naming the exact
  commit. The `ready-to-ship` label only puts a PR in the queue, so an old habit or another
  agent adding it merges nothing.
- **It fails closed.** Anything it does not recognise is a status, never a merge. The one new
  head it accepts is the merge of main it just made itself: GitHub's merge call returns that
  commit, and its parents must be the queued commit and main. Never go back to recognising
  such a commit afterwards. A signature doesn't prove who asked for it or that it was clean.
- **No build is needed where CI never runs:** `.md`, `homezero/docs/` and anything outside
  `homezero/`, which the site doesn't use. Ship's review and proof are the check there. CI
  skips more than that (`homezero/tools/ci/README.md` in hz), such as `homezero/mac/`, but
  that is real app code with no check, so a person merges it. The same goes for `.github/`,
  which holds the release workflow.
- **Leaving the queue ends it.** A PR read as closed, unlabelled or back in draft loses
  its receipt. Missing from the queue list alone isn't enough, since that list can lag.
- **Every status is told, waiting or stuck.** A problem two passes in a row, or anything not
  merged after two hours. A new kind of wait belongs in `WAITING`.
- **One gap is accepted.** GitHub's merge call checks the commit, not the labels or the target
  branch, so a change in the last instant is missed. Branch rules on GitHub would close it.
- **Gemini gives advice on a red build and nothing else.** It gets failure counts, never
  logs, names or PR text. The judge is separate, and only two settings that are off let it read
  private code or clear a PR that is too big.
- **`rules` is off by default, and off means exactly the behaviour above.** On, `rules.py` decides
  what merges by itself and `held/<repo>-<PR>.json` holds the rest for Duet. A record is about one
  commit. Nothing reads a PR's text, labels or comments to clear it, and a damaged setting or
  record stops the PR. A question of Pete's blocks `queue` whether `rules` is on or off. Tune the
  patterns with `replay`, and keep its hz results out of this repo.
- **`reconcile` reports and never removes.** T3 owns its worktrees.

Checks: `python3 collector/test.py`, then `python3 collector/collector.py collect` for a
read-only pass over the real queue.
