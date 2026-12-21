# Ship

Take a product change from idea through implementation, review, verification and landing.
Ship runs in **T3 Code with Codex** and in **Claude Code**. Both use the same storyboard,
plan and review templates and the target repo's own checks and landing rules.

## T3 Code with Astra 6.3

Select Codex and Astra 6.3 in the composer. Type `/ship`, select **Ship** from the
skills menu, then add the request. The `$` menu works even with slash-menu skills hidden.

| Request | What happens |
| --- | --- |
| `$ship express Fix the typo on the receipt` | Make the small change and verify it directly. |
| `$ship design Let people reschedule a booking` | Show the whole flow as HTML frames and wait for design lock. Say “build it” to approve the design. |
| `$ship Retry failed imports without duplicating rows` | Choose the scope of planning, implement, review and prove the result. |

The [Codex skill](codex/ship/SKILL.md) uses the active session and reasoning effort.
It keeps small fixes local to the session and can divide independent work when authorized.
It honors a requested stopping point, such as a local patch or draft PR. A test pass
alone cannot authorize a release.

Use **New worktree** for new coding tasks. Ship reuses the thread's branch and
leaves cleanup to T3. When a local thread needs a fresh branch, Ship hands the
same thread to a T3 worktree and resumes there. Uncommitted files stay behind.
For an existing change, resume its thread or use **New thread in this worktree**.
T3 runs its own setup actions. Ship in T3 requires no Worktrunk installation.

### From kickoff to release

**Build it** approves the design. **Show me** presents a preview. **Ship it**
queues the tested version on HomeZero. The daily release checks the merged
changes before production. **Release now** requests that separate process early.
**Hold**, **resume**, **status** and **scrap it** work on the current feature.
See [commands and approval limits](codex/ship/references/commands.md) and
[collector setup and recovery](collector/README.md).

### Working through Claude Duet

Duet can start or steer any Ship mode. For example, in the HomeZero project
send `$ship design Compare two neighborhoods. Design only. Stop after round one.`
Keep feedback in that thread, referencing a frame by name or ID. Duet handles
spoken summaries. Ship keeps the full detail and ends every reply with
**Decisions needed**, listing the options and recommendation for each open
question, or **None**.

Each visual design gets a PNG and a plain-text walkthrough on the session host
under `~/.ship/designs/<repo>/<run>/<round>/<frame>.{png,txt}`. The reply includes
both absolute paths and the description itself for clients without file access.
These files survive worktree cleanup. Use safe sample data.

### Install for Codex

From this checkout, link the skill once so edits and shared resources stay in sync.

```sh
mkdir -p "${CODEX_HOME:-$HOME/.codex}/skills"
ln -s "$PWD/codex/ship" "${CODEX_HOME:-$HOME/.codex}/skills/"
```

Keep the checkout in place. Start a fresh session or run **Restart agent session** in
T3 Code's command palette. See [Commands and skills](https://t3.codes/docs/composer#commands-and-skills).

Claude inside T3 uses the same linked skill through `/launch` or `/ship:pipeline`.

## Standalone Claude Code

The Claude plugin uses `/ship:pipeline`. Pete's `/launch` shortcut avoids a collision
with Claude Code's built-in `/ship`. The hooks, model routing and setup below apply
to the Claude plugin.

### What it does

- **Design decisions.** Lock the storyboard after discovery, then say “go” if the plan still has a decision for you.
- **Three lanes.** Express handles a small fix, self-directed plans and builds independently, and gated waits on product decisions. Each stops at a tested draft by default.
- **You read the meta, never the diff.** Every checkpoint puts an HTML page in a background Chrome tab, never taking the screen — a **storyboard** (an artboard board of every screen and state, live mockups, not a document), a **plan card** when the plan has a call for you, and a **review card** at merge or when a ship parks. Never "go read the PR."
- **Gate notifications.** When a ship parks at a gate, a desktop notification taps you on the shoulder (Ghostty-native, with a macOS fallback) — so you can walk away.
- **Gate buttons.** At a gate, buttons appear above the prompt. Type a bare digit into an empty prompt (and pause), or click:

  | Gate | `1` | `2` |
  |---|---|---|
  | storyboard | show storyboard | lock it |
  | go | show plan card | go |
  | try it | open the app | — |

  "Show" brings that page's tab to the front (the newest of the preview and localhost for "open the app"). "Lock it" and "go" send those words as if you typed them, and the buttons hide until the turn they start ends. Reactions to a storyboard round still get typed, and "merge main" never gets a button. Since a lone digit in an empty prompt presses a button, a reply that is just `2` answers the gate.
- **Stage-aware status line.** Which ship, what phase (`designing → planning → building → reviewing → testing → landing`), ships-in-flight and how many of them wait on you (`✋ 2 wait on you · oldest 3d`), your context + weekly budget, effort level. A bold banner when the ship you're in needs you.
- **Opus 5.5 drives; Fable 5.2 builds half the hard tasks and reads.** The main session builds in its own loop, and a Fable 5.2 subagent builds half the tasks whose heading ends `(hard)`, the ones `route.py plan` prints as `fable`. A fresh Fable 5.2 subagent reads the plan before BUILD and the branch at REVIEW, since a reader that wrote the code shares its blind spots. `scripts/route.py` keeps the ledger: each task's time and first-pass gates, filled from the clock and `route.py gate` runs, the reader's real and false finds, and the two engines side by side on hard tasks (`route.py report`).
- **Draft PR early.** Open a draft on the first working commit when authorized. Verify it and wait for approval. A repository with a collector owns merging queued changes.

### What's in the plugin

- `skills/pipeline` — the pipeline playbook, its scripts, and the storyboard / plan-card / review-card templates.
- `skills/verify` — the QA run: writes a QA script, walks the running app the way Pete would, fixes what fails and reruns; its iPhone, Mac and browser extras load only when a repo needs them.
- `hooks/` — the gate desktop-notification hook, and the gate-buttons mod (`register.ts`, a Claude Code mod; `claude plugin test plugins/ship` runs its tests).
- `statusline.sh` — the stage-aware status line, with Anthropic quota.

### Requires

Standalone Claude uses the Worktrunk CLI (`wt`). Leave its Claude plugin disabled when using T3.

Declared as plugin `dependencies` (Claude Code will prompt/handle them): **superpowers**, **ponytail**, and **mattpocock-skills** (`pr` for the PR body and its merge-danger call, `diagnosing-bugs` for a finding that comes back, `writing-for-agents` for briefs; install it from Matt's own marketplace, `claude plugin marketplace add mattpocock/skills`, since the official one lags). Optional but recommended: **impeccable** (the craft floor, and its detector in BUILD's pre-flight) for the discovery stage — without it, the storyboard is drawn from the product's stylesheet alone, still fine.

### Your standing stack stays personal

`/launch` reads your **standing stack** (your default frameworks — never re-asked) from your own agent instructions, *not* from this plugin. In Claude Code that's usually `~/.claude/CLAUDE.md`. A repo's own `CLAUDE.md` / `AGENTS.md` overrides it. The plugin is the *process*; your stack is *you*.

### Install

```
/plugin marketplace add peteknowsai/ship
/plugin install ship@ship
```

The plugin can also start on a change request. For the personal shortcut, `~/.claude/commands/launch.md` invokes `ship:pipeline` with `$ARGUMENTS`.

If you want the bundled status line, point your `statusLine` at it (or let the plugin's `statusLine` field wire it).

### Tab groups in Chrome

`chrome/ship-tabs/` is a small Chrome extension that keeps ship's pages tidy. Ship opens
every page through `pipeline/scripts/show.sh`, which uses `open -g` (Chrome never comes
forward) and tags the URL `#ship=<repo>/<slug>/<kind>`. Each window gets at most two
groups, whatever the app: blue **📐 docs** (storyboards, plan and review cards, shots, any
doc) and green **🧪 test** (the running apps, localhost and previews). A page joins at the
group's end, so the last tab in docs is the newest thing ship showed you. Each tab is
titled with its kind, app and ship, then the page's own title
(`🎨 cells-app · smarter-search · storyboard r2`, `🧪 cells-app · smarter-search · Find a class`).
The extension
hands you back the tab you were on and closes the tab a new one replaces, so a redrawn
storyboard or a restarted dev server is one tab, never two. When a ship lands, its review
card closes the rest of that ship's tabs.

A sweep runs at startup and every five minutes. It reads ship docs that arrived untagged
(an older session's plain `open`, a click in Finder) from their paths: `designs/` is a
storyboard, `plans/go-card-*` a plan card, `plans/review-*` a review card, anything else
in a `specs/` or `docs/` home a doc of that repo. It files loose ones into docs or test
(tabs still in an earlier version's per-app groups included), labels them, closes older copies of the same page so only the newest stays, and closes a
worktree's pages nobody has looked at in three days. Your own tabs, and ship tabs you
dragged into a group of your choosing, are never moved.

Pete's `~/.claude/hooks/quiet-open.sh` (a PreToolUse hook on Bash) catches any session's
plain `open <page>` and makes it `open -g -a "Google Chrome"`, tagging a localhost URL with
the checkout's repo and branch, so even sessions that predate show.sh never pull Chrome
to the front.

Install once: `chrome://extensions`, turn on Developer mode, **Load unpacked**, pick
`chrome/ship-tabs` in this repo's main checkout, and turn on **Allow access to file URLs**
in its Details: Chrome lets it label local docs only with that on. After a change, press its reload button. `node chrome/ship-tabs/test.mjs`
checks the tag rules; `--live` also runs the real grouping in Chrome for Testing, launched
in the background.
