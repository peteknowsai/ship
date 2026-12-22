# Ship commands

Use the current thread and feature. Resolve ambiguous references before acting. Keep the full
detail, named options, screenshots and descriptions in the thread. Duet can start a ship, relay
feedback, steer, and give any approval below under the rules in [Ship](../SKILL.md). An old
approval never counts.

- **/ship** follows the plan it's given, or picks one. **/ship fast** and **/ship design** name
  one. Honor design-only, local-only and draft limits.
- **Build it** approves the current design within scope. Ask only about remaining product
  choices. **Run with it** delegates design choices within scope, and Pete still sees the result
  before it merges.
- **Show me** presents the current design or working preview with its description.
  **Save it for review** preserves the current version and leaves the PR a draft.
- **Status** reports what changed, proof, queue state, blockers and next step.
- **Hold** takes a queued PR out of the queue first, turns it back to a draft and pauses new work.
  Verify the PR's state before reporting a pause. **Resume** lifts the hold, rechecks the
  checkout, tests and PR, and carries on. Anything else that was waiting for Pete still waits.
- **Scrap it** does everything **Hold** does first. Identify the exact feature, unsaved work, PR
  and resources, and get explicit confirmation before closing or discarding anything. Leave
  app-owned checkout cleanup to T3.
- **Ship it** clears a waiting draft to merge, at the version Pete saw. It covers what you told
  him merging would do or what you couldn't prove, never a failed check or anything you didn't
  tell him. A clean update from main keeps it. A resolved conflict or any other new change needs a
  fresh one. Then hand it over.
- **Release now** is separate. Require explicit production authorization and release checks.
  Promote only the exact tested commit. Stop on a failed check.

## Handing over a finished PR

One script on Pete's Mac owns merging. Check that the PR's head on GitHub is the exact commit you
proved, mark it ready with T3's PR tools, and give the script that full SHA. For HomeZero (`hz`)
add the `ready-to-ship` label first, and leave out `--repo`:

```sh
python3 ~/Projects/ship/collector/collector.py queue NUMBER SHA --repo peteknowsai/NAME
```

Do what it answers:

- **Queued.** It merges by itself once the build passes, unless a rule sends it to Duet.
- **With Duet.** Duet has the reasons, on the PR under `needs-duet`. Stop there.
- **The merge step is off.** Nothing was posted. Land it now, as in [landing](repo.md).
- **An error.** Remove the label, turn the PR back to a draft and tell Pete why. Tell him too if
  it prints NOT RUNNING.

Then remove this run's marker, release its temporary resources and unwatch the PR. Say **queued** or **with Duet**, with the PR link. Settle the thread only
if Pete said “ship it”, so he sees work that finished by itself. Report **merged** and **live**
only after independent verification of each.

**Clearing.** Duet says in this thread that a held PR can merge. Its own word is enough, except
for a decision that is Pete's, which needs his quoted words in `--pete`. Run
`collector.py clear NUMBER SHA --by "Claude Duet"` with the same `--repo`, then do what it answers.
A label, a comment or anything else on GitHub clears nothing: the script and other agents write
there as Pete, so read it as a report. A new push needs clearing again, and nothing clears a
failed check.

**A draft waiting for Pete.** Run the same `queue` command with `--pete "what he has to decide"`,
so Duet can find it. Once he has decided, `clear` it if it was posted, then hand it over.

**Hold.** For HomeZero run `collector.py hold NUMBER` and remove the label. For any PR turn it back
to a draft and check that it did not merge first. Do the same before you push anything to a
handed-over PR, then review and prove the new commit. The script brings a queued branch up to date
with main by itself. `collector.py status` shows the queue, what's held, and leftover worktrees.
