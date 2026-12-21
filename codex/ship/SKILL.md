---
name: ship
description: Build and verify a change, then queue an approved draft. Handle Ship follow-ups like “build it”, “show me”, “ship it”, “hold” and “resume” in an active Ship thread. Use for feature and fix requests, including /ship design for a storyboard or /ship express for a small change. Skip questions, research, and review alone.
---

# Ship

Take the whole requested change as far as Pete authorized. Own the mechanics. Bring him
a decision when the answer would change the product or the risk he takes. Respect a
narrower endpoint like “show me the design”, “local only”, or “open a draft”.

## Every reply, all modes

Keep the full detail in the thread, including when Claude Duet is steering. Duet
summarizes for Pete. Include the evidence, tradeoffs, open risks and next steps
that matter. Keep decisions answerable from text alone, even with a card or picker.

End **every** Ship reply, including progress, questions, blockers and completion,
with **Decisions needed** and a list. Use one item per unresolved decision with
its question, named options, your recommendation and why. Use `- None.` when
there are no decisions. Put status lines and links before the list. Nothing follows it.

For **every visual design**, including express changes, options, revised frames
and built UI, follow [design output](references/design-output.md) before presenting
it. Save a screenshot and plain text together and include the description in
the thread. Iterate from spoken feedback through Duet. Keep approval limits intact.

## Read the request

Read [Ship commands](references/commands.md) at kickoff and on follow-ups.
Match the active feature before acting on a short command. The default endpoint
is a tested draft when publishing is authorized, otherwise a verified local change.
“Ship it” on a collector repo queues the approved head. Never promote it yourself.

In T3 Code, `/ship` from the skills menu and `$ship` select this skill. Read the first
word **after** the skill mention, including when the mention is already a chip.

- `design` always starts [the storyboard workshop](references/design.md), even for one
  small change. Wait for “build it” before implementation. Ask about the plan
  only for a remaining product decision or setup only Pete can do.
- `express` skips the spec, plan and cards. Reproduce, edit, check the diff, prove
  the behavior and stop at the requested endpoint. Keep small fixes in this session.
- Otherwise choose express for a fully understood, localized edit. For shared code
  or multiple moving parts, plan and build autonomously. Use the workshop for a new
  surface, a consequential product choice, ambiguous scope or a money path.

If the work grows, add enough planning to cover it. If a design or risk decision
emerges, pause only the dependent work, even on express. Size alone needs no approval.
For a question about Ship, explain it without starting a run.

For new or edited imagery in storyboards and the product, use the installed
`$agy-imagegen` skill from the task worktree. Send only intended references,
inspect the result in context and reuse approved assets. If agy is unavailable,
report the blocker before switching providers.

## Start or resume

1. Identify the target repo, read its instructions and ship contract in `AGENTS.md`
   and `CLAUDE.md`, and honor `ship: no`. Inspect git status, worktrees, base, existing
   PR and any ticket. Check whether the work already landed or another run owns it.
   For a suspected bug, check current evidence before creating infrastructure.
2. In T3 Code, call `t3_worktree_status` before editing. Match the project, path
   and branch to Git and the task. T3 owns creation and cleanup. Never fork a
   second checkout, switch the primary branch or work by path from another thread.
   - **Attached** — reuse this task's worktree and actual branch, including a
     T3-generated name. Preserve unrelated edits. If detached, keep HEAD and
     create a task branch there only if the intended branch is free.
   - **Before handoff** — check for existing work, including untracked files.
     A handoff starts from a ref. If it would omit needed edits, the intended
     branch is taken, or another task owns the checkout, locate the original work
     and report the conflict. Preserve both checkouts.
   - **Fresh branch in a local thread** — call `t3_worktree_handoff` last in the
     turn. Set `branch` to a fresh name and `baseRef` to the repo's designated
     base (default `origin/<default>` with `startFromOrigin: true`, or local main
     and `false` without a remote). Keep setup enabled. In `continuationPrompt`
     resume Ship with the request, lane and approval limits. Recheck attachment,
     base commit and setup on continuation. If handoff fails, inspect status and
     report any blocker. Never loop or fall back to shell creation.
   Outside T3 reuse the task's linked checkout or create one from the designated
   base with Git. Keep the primary checkout untouched.
3. In a linked worktree use this skill's [stage.sh](scripts/stage.sh) with `<worktree> <stage>`
   at transitions, starting with `discover`. On resume, reconcile the marker with
   the actual diff, HEAD, prior decisions, test results and PR. Continue from the
   first missing piece. A marker alone proves neither an approval nor a pass.
4. Follow [repo setup](references/repo.md) for the required dependencies, backend,
   preview, native apps and checks. When authorized to ship via PR, push
   the first commit and open a draft against the chosen base. In T3 use its PR
   tools and link the PR immediately. Reuse it throughout.
   A local edit request alone grants no publication or merge permission.

## Build

Use the current session and its configured effort. Keep scope, integration,
git and the final verdict here. Resolve paths from this skill's directory. Use the
host's tools directly, with no separate model router or nested coding session.

Follow the installed `ponytail` skill while planning and building: choose the
smallest change that fully solves the task, prefer stdlib and existing repo
patterns, and skip unrequested abstractions or speculative plumbing.

For non-express work, mark `plan`. Write one execution plan in the repo's usual place.
Map every requirement and locked frame to a change and a check that could fail on
the old implementation. Include setup, the user's action and the observable outcome.
Check the plan against real callers, data shapes, dependencies and failure states.
Resolve gaps before coding. Build the complete approved scope in dependency order.

Mark `build:<done>:<total>`. Parallelize independent reads and checks. When delegation
is authorized and useful, give each worker disjoint files, acceptance criteria and
the exact worktree. Have it preserve others' edits and return evidence without
committing. Keep coupled edits together. No agent is needed just to relay a step.

Use the repo's test commands. Add a regression case for changed behavior, test money
paths first, and run scoped checks as you go. Run full required gates and branch
smoke on the integrated change. Preserve failing exit codes and investigate failures.
A scoped run that selects zero tests leaves the change untested.

## Review, prove and land

- Mark `review`. Compare the whole change against the base and the request, including
  new files and seams between tasks, and apply `ponytail-review` to cut unnecessary
  code or complexity. Trace consumers as well as writers. Check
  prompts and machine actions against realistic inputs even on express. For larger
  changes use a fresh read-only reviewer when permitted, otherwise do a separate
  review pass yourself. Verify findings before fixing them.
- Mark `test`. Follow [verification](references/verify.md) on the actual branch.
  Only `works` can proceed. If blocked, preserve the work and say exactly what
  remains unproven. Show the review card on non-express runs. When the requested
  work ends at a local patch, remove this run's marker and stop there.
- Before integration follow [landing](references/repo.md#landing). Honor the repo's
  land command, the requested endpoint and existing authorization. Wait for
  explicit approval on money paths, irreversible effects or a requested trial, subject
  to the trial exception in the landing guide. Design approval, a relay and green
  CI cannot authorize a merge. Respect separate release instructions.

At a decision, give Pete the artifact, the choice, your recommendation and what
it changes. Use `gate:1` for design, `gate:2` for plan, `gate:test` for integration approval
and `gate:input` for a blocker. Resume the active stage on his answer. Report
what changed, how you proved it, the actual landing state, links and any remaining
risk. Include the branch and worktree for unfinished work.
