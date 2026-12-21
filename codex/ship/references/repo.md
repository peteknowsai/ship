# Repository contract

Use the target repo's commands and base branch. Recheck its instructions when the
base changes. Paths under `scripts/` below are relative to the installed skill.
Run [branch-db.py](../scripts/branch-db.py) with the absolute worktree path after
its subcommand. Only provision resources within the task's authorization.

## Setup

- Check whether T3 started a setup action. Wait for it and verify the result
  before installing anything. If needed run the repo's frozen dependency install.
  T3 can skip Worktrunk hooks, so check required local configuration explicitly. Keep
  ignored environment files local. Pass them to the tool that needs them. Check
  that inherited variables don't point this branch to another checkout's server.
- For `backend: copy` (the default with `convex.json`), run
  `scripts/branch-db.py up <worktree> [app-dir]` for each app before server startup
  or any data writes. Confirm the new dev target. Until then the worktree may
  point at shared dev. Use `push` on the copy after function changes and `diff`
  before landing to catch functions a shared push would drop. Stop on a mismatch.
  A webhook still reaching shared dev cannot prove the copy works.
- For `per-branch` use the repo's provision and teardown pair. For `shared-dev`
  (default otherwise), isolate test records and check for competing writers before
  schema or function changes. Never substitute a live production backend.
- Use `dev:` on an isolated port and read back its URL. Run `preview:` after pushes
  unless marked on demand. Check the preview revision before testing. Use `ios:`
  or `mac:` to build the branch's app against that target. Run the repo's `stack:`
  with [stack-check.sh](../scripts/stack-check.sh) when specified before QA and
  before landing. A crossed or unchecked environment blocks a pass.
- Use `gates:` and `smoke: branch` as declared. Keep a production build from
  wiping the running dev server's output. When a land script runs the full gates
  on the integrated tree, cover checks it omits without duplicating its suite.

## Landing

1. Check the actual effects of merging, including `live:` and `deploy:`. If Pete
   asked to try it or landing touches money or irreversible state, show the
   verified result and wait for explicit approval of this action in this conversation unless already
   approved for this scope. Respect an explicit `land: auto` waiver for reversible
   trial checks on a non-deploying repo. Money always needs approval. Honor
   `release:` only on its own release instruction.
2. Confirm the target, branch head, diff and required checks. If the base moved,
   integrate according to the repo's policy, resolve conflicts and repeat affected
   review and QA. Rerun full gates on a changed integrated tree. Never land an
   unreviewed replacement head. If the effects changed, revisit approval.
3. **Collector first.** At the tested draft wait for “ship it”. In a collector
   repo follow [Ship commands](commands.md), then stop at confirmed queue handoff.
   Skip all direct merge, release and post-merge steps here. In other repos
   mark `land` once authorized. A repo's landing script owns integration, including
   when it merges the PR itself. Run it from the required checkout on the pushed
   head. Never follow it with a second merge. With `land: direct`, rebase, recheck
   and fast-forward the target without a PR. Otherwise use the repo's PR flow
   (default squash on green). In T3 hand pending checks and reviews to the PR
   watcher. Include the evidence and rollback risk in the PR.
   With no remote, follow the local integration contract or report the tested branch.
4. Verify the merged revision on the intended base. Observe the authorized deployment
   of that revision and run `smoke: main` where declared. Restart a configured
   `worker:` only when idle. Report merged and live separately.
5. Preserve evidence, stop only this run's services, release its temporary resources
   and remove its marker. Leave T3 worktrees and local branches to T3, even after
   merge or settlement. Skip checkout removal and pruning in repo cleanup recipes.
   Outside T3 only remove a clean checkout created by this run, from outside it,
   after confirming the exact head landed. Preserve app-managed and sibling work.
