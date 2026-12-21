# Collector

Merges HomeZero pull requests after Pete says **ship it**. A script on his Mac, every 15
minutes, with no AI unless a build is red.

For each queued PR it checks that the commit is the one he approved, that HomeZero's CI
passed on it, and that nothing conflicts. If main moved, it merges main in, waits
for CI again, then merges. One merge per pass. It never touches `release`, so nothing here
goes live.

| Command | What it does |
| --- | --- |
| `collector.py queue PR SHA` | Record approval of that exact commit |
| `collector.py hold PR` | Withdraw it |
| `collector.py status` | Last pass, and leftover worktrees. Says STALE if the job stopped |
| `collector.py collect` | Read-only pass. Says what it would do |
| `collector.py audit` | Look for leftover worktrees now |

## What Pete hears

A Mac notification, once per problem, after it shows up on two passes in a row. Anything
still not merged after two hours says so once, as `stuck`. `queue` warns if the script has
stopped running.

| Status | What to do |
| --- | --- |
| `needs rebase` | Conflicts with main. Fix the branch, then "ship it" again |
| `head changed since approval` | Someone pushed after approval. Review, then "ship it" again |
| `missing local approval` | Labelled but never approved here. Run `queue`, or remove the label |
| `remote CI failure` | Rerun a flaky build and it merges by itself. Otherwise fix it |
| `stuck, missing HomeZero CI` | CI skips those files, such as the Mac app or `.github/`. Merge by hand |
| `check or merge failed` | GitHub refused or didn't answer. The reason is in the log |
| `queue: unavailable` | GitHub or its login. `gh auth status` |

Once a day it lists worktrees that look finished or lost. It never deletes one.

## Set up

```sh
bash collector/install.sh      # from ~/Projects/ship, after the tests pass
bash collector/install.sh off  # stop it
```

State and the log are in `~/.ship/collector/`. Only one thing may merge the queue: with this
on, T3's scheduled "PR Collector" task stays off.
