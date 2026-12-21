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
  scope. Neither authorizes merging or releasing.
- **Show me** presents the current design or working preview with its description.
  **Save it for review** preserves the current version and pauses before integration.
- **Status** reports what changed, proof, queue state, blockers and next step.
  **Hold** pauses new work and withdraws a queued approval first. Verify the actual
  PR state before reporting a pause. **Resume** rechecks the checkout, approvals,
  tests and PR. Never queue, land or release on resume.
- **Scrap it** does everything **Hold** does first. Identify the exact feature, unsaved work, PR and
  resources. Get explicit confirmation before closing or discarding anything.
  Leave app-owned checkout cleanup to T3.
- **Ship it** at a verified draft authorizes integration of that specific reviewed
  head. On a collector repo follow its queue procedure. Else follow the repo's
  integration contract and tell Pete if no queue exists. If merging
  deploys to production, tell Pete before he says it. “Ship it” then covers that
  deploy. If you didn't tell him, stop and ask. Preserve any stricter approval
  requirement for money, irreversible operations, messages to real people or
  unverified changes.
- **Release now** is separate. Require explicit production authorization and
  release checks. Promote only the exact tested commit. Stop on a failed check.

## HomeZero on Pete's Mac

Only after direct approval of the tested head, confirm the draft PR's remote head is
that commit, then mark it ready and apply `ready-to-ship` using T3's PR tools. Record the approval with that full SHA:

```sh
python3 ~/Projects/ship/collector/collector.py queue NUMBER SHA
```

A label alone cannot authorize a merge. Report failure and withdraw the label
if queueing fails. On success remove this run's marker, release its temporary
resources, unwatch the PR and settle the thread, leaving its worktree and branch. Say **queued**, with the PR
link. The collector owns merging. Report **merged** and **live** only after
independent verification of each. For hold, run `collector.py hold NUMBER`,
remove the label, and recheck that the PR did not merge first. The collector
brings an approved branch up to date with main by itself. After any other push,
repeat checks and obtain fresh approval. For status, inspect the PR and run
`collector.py status`, which also lists leftover worktrees.
