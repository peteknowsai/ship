# Ship

Take a product change from idea through implementation, review, verification and landing.
`/ship` is one skill for Claude, Astra and Neon, in **T3 Code** or a plain Claude Code session.
It uses the target repo's own checks and landing rules.

## T3 Code

Type `/ship` and say what you want. It's the same command and the same skill on Claude, Astra
and Neon threads. The model you start with drives, and it brings in the others when they'd help.

| Type | What happens |
| --- | --- |
| `/ship Retry failed imports without duplicating rows` | Ship sizes the work, builds it, has another model review it, proves it and hands the finished PR to the merge step. |
| `/ship fast Fix the typo on the receipt` | A small fix, straight to a finished PR. “Express” and “micro” mean the same. |
| `/ship design Let people reschedule a booking` | Design options first. Nothing gets built until you say “build it”. |

Then answer in plain words. **Build it** approves the design. **Show me** brings up a preview.
**Release now** is separate. A draft PR means not yet and a ready one means it will merge. Ship
leaves a draft and asks if it has a new screen, flow or product choice you haven't seen, it spends
money, messages people or deletes data, you wanted to try it first, or something is unproven.
**Ship it** clears that draft to merge.
**Hold**, **resume**, **status** and **scrap it** work on the current feature.
See [commands and approval limits](codex/ship/references/commands.md) and
[collector setup and recovery](collector/README.md).

Use **New worktree** for new coding work. For an existing change, go back to its thread. T3 makes
and cleans up the worktrees.

### Working through Claude Duet

Duet can start or steer any Ship mode, and hand over a short plan: which pieces to use (spec, design,
build, test, review, merge, deploy), which to skip, and one or two checkpoints. For example, in the HomeZero project
send `/ship design Compare two neighborhoods. Design only. Stop after round one.`
Keep feedback in that thread, referencing a frame by name or ID. Duet can approve
for Pete, including "ship it" and "release now", by quoting his words. Duet handles
spoken summaries. Ship keeps the full detail and ends every reply with
**Decisions needed**, listing the options and recommendation for each open
question, or **None**.

Each visual design gets a PNG and a plain-text walkthrough on the session host
under `~/.ship/designs/<repo>/<run>/<round>/<frame>.{png,txt}`, and a copy on a ref in the private
`agent-home` repo, which Duet can open from the cloud. The reply gives the repo, ref and paths, and
the description itself. These files survive worktree cleanup. Use safe sample data.

### Install in T3 Code

All three models link to one folder in this checkout, so an edit here reaches all of them.

```sh
ln -s "$PWD/codex/ship" ~/.claude/skills/ship
ln -s "$PWD/codex/ship" ~/.codex/skills/ship
ln -s "$PWD/codex/ship" ~/.gemini/config/skills/ship
```

Keep the checkout in place. Start a fresh session, or run **Restart agent session** in T3 Code's
command palette.

## Status line

`plugins/ship/statusline.sh` shows which ship you're in and its phase, ships in flight and how
many wait on you, your context, effort and weekly quota. Point Claude Code's `statusLine` at it.

## Tab groups in Chrome

`chrome/ship-tabs/` is a small Chrome extension that keeps ship's pages tidy. It
reads ship docs from their paths and local apps from the `#ship=<repo>/<slug>/<kind>` tag
`quiet-open.sh` adds. Each window gets at most two
groups, whatever the app: blue **📐 docs** (storyboards, plan and review cards, shots, any
doc) and green **🧪 test** (the running apps, localhost and previews). A page joins at the
group's end, so the last tab in docs is the newest thing ship showed you. Each tab is
titled with its kind, app and ship, then the page's own title
(`🎨 cells-app · smarter-search · storyboard r2`, `🧪 cells-app · smarter-search · Find a class`).
The extension
hands you back the tab you were on and closes the tab a new one replaces, so a redrawn
storyboard or a restarted dev server is one tab, never two.

A sweep runs at startup and every five minutes. It reads ship docs from their paths: `designs/` is a
storyboard, `plans/go-card-*` a plan card, `plans/review-*` a review card, anything else
in a `specs/` or `docs/` home a doc of that repo. It files loose ones into docs or test
(tabs still in an earlier version's per-app groups included), labels them, closes older copies of the same page so only the newest stays, and closes a
worktree's pages nobody has looked at in three days. Your own tabs, and ship tabs you
dragged into a group of your choosing, are never moved.

Pete's `~/.claude/hooks/quiet-open.sh` (a PreToolUse hook on Bash) catches any session's
plain `open <page>` and makes it `open -g -a "Google Chrome"`, tagging a localhost URL with
the checkout's repo and branch, so Chrome never comes to the front.

Install once: `chrome://extensions`, turn on Developer mode, **Load unpacked**, pick
`chrome/ship-tabs` in this repo's main checkout, and turn on **Allow access to file URLs**
in its Details: Chrome lets it label local docs only with that on. After a change, press its reload button. `node chrome/ship-tabs/test.mjs`
checks the tag rules; `--live` also runs the real grouping in Chrome for Testing, launched
in the background.
