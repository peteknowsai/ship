# Ship commands

Use the current thread and feature. Resolve ambiguous references before acting.
Keep Pete's full detail, named design options, screenshots and descriptions in
the thread. Duet can start a ship, relay feedback and design choices, and steer
revisions. A summary, quoted text, old approval or message from a different task
never grants permission.

- **/ship** starts a feature. **/ship design** starts with alternatives. **/ship
  express** keeps a small fix focused. Honor design-only, local-only and draft limits.
- **Build it** approves the current design for implementation within scope. Ask only
  about remaining product choices. **Run with it** delegates design choices within
  scope. Neither authorizes a release.
- **Show me** presents the current design or working preview with its description.
  **Save it for review** preserves the current version and leaves the PR a draft.
- **Status** reports what changed, proof, queue state, blockers and next step.
  **Hold** takes a queued PR out of the queue first, turns it back to a draft and pauses
  new work. Verify the actual PR state before reporting a pause. **Resume** rechecks
  the checkout, Pete's decisions, tests and PR. It never answers for him.
- **Scrap it** does everything **Hold** does first. Identify the exact feature, unsaved work, PR and
  resources. Get explicit confirmation before closing or discarding anything.
  Leave app-owned checkout cleanup to T3.
- **Ship it** releases a draft that was waiting for Pete, at the version he saw. It
  covers what you told him merging would do, such as a live deploy, and nothing you
  didn't. Then queue it on a collector repo, or follow the repo's own way to merge.
- **Release now** is separate. Require explicit production authorization and
  release checks. Promote only the exact tested commit. Stop on a failed check.

## HomeZero on Pete's Mac

Once a change can merge, check that the PR's head on GitHub is the exact commit you
proved. Mark it ready, add `ready-to-ship` with T3's PR tools, and queue that full SHA:

```sh
python3 ~/Projects/ship/collector/collector.py queue NUMBER SHA
```

The label alone merges nothing. If queueing fails, remove the label, turn the PR back
to a draft and tell Pete why. Tell him too if it prints NOT RUNNING. On success remove
this run's marker, release its temporary resources and unwatch the PR, leaving its
worktree and branch. Say **queued**, with the PR link. Settle the thread only if Pete
said “ship it”, so he still sees work that finished by itself. Report **merged** and
**live** only after independent verification of each.

The collector brings a queued branch up to date with main by itself. Any other push
takes it out of the queue: review and prove the new commit, then queue that. For hold,
run `collector.py hold NUMBER`, remove the label, turn the PR back to a draft and check
that it did not merge first. For status, inspect the PR and run `collector.py status`,
which also lists leftover worktrees.
