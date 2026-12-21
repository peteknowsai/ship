# Collector

Merges finished HomeZero pull requests. A script on Pete's Mac, every 15 minutes, with no AI
unless a build is red.

Ship queues a PR once it's reviewed and proven. For each one this checks that the commit is
the one that was queued, that HomeZero's CI passed on it, and that nothing conflicts. If main moved, it merges main in, waits
for CI again, then merges. One merge per pass. It never touches `release` itself.

HomeZero's 6am release is a T3 schedule, and T3 skips it if the Mac is asleep. When T3 records a
missed one, the next pass starts it in the same release thread, once. That thread runs its usual
tests before anything goes live. Pausing the schedule in T3 pauses this too.

| Command | What it does |
| --- | --- |
| `collector.py queue PR SHA` | Queue that exact commit |
| `collector.py hold PR` | Take it out |
| `collector.py status` | Last pass, and leftover worktrees. Says STALE if the job stopped |
| `collector.py collect` | Read-only pass. Says what it would do |
| `collector.py audit` | Look for leftover worktrees now |

## What Pete hears

A Mac notification, once per problem, after it shows up on two passes in a row. Anything
still not merged after two hours says so once, as `stuck`. `queue` warns if the script has
stopped running.

| Status | What to do |
| --- | --- |
| `needs rebase` | Conflicts with main. Fix the branch, then finish it with Ship again |
| `head changed since it was queued` | Someone pushed. Finish it with Ship again |
| `not queued here` | Labelled but never queued. Run `queue` if it's finished, or remove the label |
| `remote CI failure` | Rerun a flaky build and it merges by itself. Otherwise fix it |
| `stuck, missing HomeZero CI` | If CI skips those files, such as the Mac app or `.github/`, Pete merges by hand. If not, rerun the build |
| `check or merge failed` | GitHub refused or didn't answer. The reason is in the log |
| `release: catch-up failed` | T3 wouldn't start the missed release. Say "release now" in a HomeZero thread |
| `queue: unavailable` | GitHub or its login. `gh auth status` |

Once a day it lists worktrees that look finished or lost. It never deletes one.

## Set up

```sh
bash collector/install.sh      # from ~/Projects/ship, after the tests pass
bash collector/install.sh off  # stop it
```

State and the log are in `~/.ship/collector/`. Only one thing may merge the queue: with this
on, T3's scheduled "PR Collector" task stays off.
