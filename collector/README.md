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
| `collector.py queue PR SHA --repo peteknowsai/NAME` | Put another repo's finished PR in front of Duet |
| `collector.py queue PR SHA --pete "what"` | Put a draft that waits on a decision of Pete's in front of Duet |
| `collector.py clear PR SHA --by WHO` | WHO says that held commit can merge |
| `collector.py clear PR SHA --pete "his words" --question "what"` | Record Pete's answer. Give `--by` too once Duet says merge |
| `collector.py set NAME on` | Change a setting below |
| `collector.py replay [PR ...]` | Read-only. What the rules would have said about past merges |
| `collector.py status` | Last pass, settings, what's held, and leftover worktrees. Says STALE if the job stopped |
| `collector.py collect` | Read-only pass. Says what it would do |
| `collector.py audit` | Look for leftover worktrees now |

## The merge step

Off by default, and then every PR merges as it always has. One step turns it on, and one
turns it off:

```sh
python3 ~/Projects/ship/collector/collector.py set rules on
python3 ~/Projects/ship/collector/collector.py set rules off
```

On, a queued HomeZero PR merges by itself only if every rule in [rules.py](rules.py) passes: the
build is green on that exact commit, it's small, and it touches nothing sensitive. No AI is asked.
Anything else is held for Claude Duet, with the `needs-duet` label and one comment on the PR that
gives the reasons and the commit. Duet clears it in the PR's T3 thread, where Ship runs `clear`.
Another repo's finished PR always goes to Duet and never merges from here. On a public repo the
comment only says the reasons are in the T3 thread, where Ship prints them.

- **A clearance is for one commit.** A new push voids it. The collector's own clean update from
  main keeps it. `~/.ship/collector/cleared.jsonl` records who cleared what, and adds a line for
  each such update.
- **A failed check can't be cleared**, nor can a commit with no checks at all. Fix or rerun it. A
  missing build goes to Duet after two hours, and Duet can take the PR without one, which is how a
  Mac app change gets in.
- **Pete's own decisions** need his words in `--pete`, with the question as it was asked. Until then `queue` refuses the PR. His answer
  settles only the question it answers, never the reasons that are Duet's. This holds with the merge step off too, where the question is kept on
  this Mac and nothing is posted.
- **Turning it off** leaves what's already held where it is. Queue it again to merge it the old way.

Two more settings are off until Pete decides them. `judge-reads-diffs` lets `gemini-decision-2`
read HomeZero's private code and add what it flags to the comment. Off, it isn't asked about
HomeZero at all, since its answers from counts alone were wrong. It does read public repos.
`judge-clears-size` lets a PR that failed only on size merge when the judge read all of it and
flagged nothing.

## What Pete hears

A Mac notification, once per problem, after it shows up on two passes in a row. Anything
still not merged after two hours says so once, as `stuck`. `queue` warns if the script has
stopped running.

| Status | What to do |
| --- | --- |
| `needs rebase` | Conflicts with main. Fix the branch, then finish it with Ship again |
| `head changed since it was queued` | Someone pushed. Finish it with Ship again |
| `held for Duet` | Nothing. Duet has it, and it only reaches Pete as `stuck` after two hours |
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

State, settings and the log are in `~/.ship/collector/`. Only one thing may merge the queue: with this
on, T3's scheduled "PR Collector" task stays off.
