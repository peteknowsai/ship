# Prove the change

Pin the branch, revision, uncommitted changes, app build, backend and test account.
Use the repo's checks and the cases written before implementation. Run a small
express case directly. For larger work, record each action, expected result,
observation and evidence in the repo's QA format. Cover every requirement and
approved frame, including paths that cross components. A mockup is design evidence only.

Review and verification can share a frozen build if neither changes the other's
inputs. Isolate accounts and test data. Use an authorized session or the repo's
`test-auth:` route. Keep credentials and private data out of reports and screenshots.

- **UI.** Start at a real entry point. Exercise the changed path and verify the
  visible outcome, including reload or return when state persists. Use repo browser
  tests for routine checks. When what's on screen changes, save
  [design output](design-output.md) from the actual build, including express work.
  For requested browser work in T3 use its preview tools.
  For simulator or emulator work use the host's device tools and the branch build.
  For a Mac app borrow the clean Mac, as in [mac](mac.md).
  Record the trigger and result. A screenshot of the destination alone misses a
  broken path into it.
- **API, CLI or state.** Drive the real caller and inspect its output and durable
  effect. Test the negative path. For ordering fixes exercise both orders and ties.
  For transformations check a representative corpus, including unchanged inputs.
- **Skills, docs or tests.** Try realistic requests in a scratch checkout, check
  claims against their source, or run the changed tests. Confirm a regression test
  fails on the old behavior. A docs-only change needs no app walkthrough.
- **External effects.** Use a sandbox or dry run for messages, payments and destructive
  actions. Prove the reversible part first. Split out a physical action only Pete can
  perform and ask whether he wants it before landing or explicitly accepts it after.

Give one verdict for the requested behavior.

- `works` means all required checks passed and the intended outcome was observed.
- `broken` means observed behavior contradicts the request. Fix the cause, rerun
  affected checks and replay the failing path. After three unsuccessful fix rounds
  on one step, stop with the failure and evidence.
- `unverifiable` means required evidence is missing. Try available permitted routes,
  then name the precise obstacle. An inaccessible app, failed login or missing
  device can't count as a pass.

For a feature, not a small fix, fill [review-card.html](../assets/review-card.html) in the
repo's QA docs with the verdict, what changed, evidence, remaining decisions and
actual status in `LANDING_STATUS`. Remove unused slots. Keep proof reachable after
cleanup. Render as in [design](design.md). The card reports the outcome without
creating an extra approval step.
