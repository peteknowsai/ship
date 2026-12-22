# Ship

The skill lives in `codex/ship/`. `~/.claude/skills/ship`, `~/.codex/skills/ship` and
`~/.gemini/config/skills/ship` all link to it in this checkout, so `/ship` is the same skill on
Claude, Astra and Neon, and a merge is live for all three once main pulls here. Keep it
independent of Claude hooks and model routing.

If a custom `/ship` stops loading after a Claude Code update, check for a built-in of that name
first. That happened on 2.1.331.

`plugins/ship/` is what's left of the old Claude Code plugin, `/ship:pipeline`, removed on
2026-12-21. The status line, the Share button's helper and the Mac VM script stay at those paths
because the menu bar app, Chrome, `agent-chrome` and the Agent Mac server call them there.

## Checks

Most scripts under `codex/ship/scripts/` and `plugins/ship/skills/pipeline/scripts/` carry a
`--selftest`; run it for each one a change touches (`share.py` on `/usr/bin/python3`). Look for
it in the header first: a script without one takes the flag as an ordinary argument
(`share-host.sh` then waits on stdin). The rest: `node chrome/ship-tabs/test.mjs`,
`node share/worker/test.mjs`, `python3 collector/test.py`, `bash plugins/ship/statusline-test.sh`
and `~/.local/bin/ship-vms --selftest`.

## Side systems

Five systems ride along, each with notes in `.claude/rules/`. A rule loads by
itself only for a file inside the session's own working directory. The maintainer session
sits in main and edits worktrees by path, so none loads for it: Read the system's rule
before the first edit to one of its files. Pete's Mac runs all five from this main checkout,
so a worktree edit is live only once it merges and main pulls, plus the step its line names.

- **ship-tabs**, `.claude/rules/ship-tabs.md`: the Chrome extension in `chrome/ship-tabs/`
  that files ship's docs and local app tabs into groups. Live once Pete presses reload on it in
  `chrome://extensions`. Never connect to his own Chrome over CDP, and run `test.mjs --live`
  only when he is away from the screen.
- **ship-share**, `.claude/rules/ship-share.md`: his Share button (`share.js`, live with the
  extension's reload), `share.py` (the native host, live on the pull) and the Worker in
  `share/worker/` behind share.peteknowsai.xyz (live after `npx wrangler deploy` in that
  dir). Run `share.py install` only from this main checkout: it writes the host's path from
  where it runs, and one written from a worktree dies with it. Never echo the upload key.
- **ship-vms**, `.claude/rules/ship-vms.md`: the menu bar item in `menubar/` and
  `mac-vm.sh`. A script change is live on the next click, a Swift change only after `bash
  menubar/install.sh` from main. Never run `mac-vm.sh view`; Pete's own VM, `pete-mac`, is
  driven only through his `my-mac` skill.
- **Collector**, `.claude/rules/collector.md`: `collector/`, the launchd job that merges
  finished HomeZero PRs, with no AI in the loop, and once Pete turns `rules` on holds the rest
  for Claude Duet. A script change is live on the pull, a plist change after `bash
  collector/install.sh` from main. Never run `collect --apply`, `set` or `clear` by hand to
  test it: those are real.
- **Status line**, `.claude/rules/status-line.md`: `plugins/ship/statusline.sh`. It reads the
  stage marker `stage.sh` writes and is live on the next refresh, through the
  `~/.claude/statusline.sh` symlink.

## House rules

- In T3 Code use the thread's worktree and leave its cleanup to T3.
- Add to the skill only after the same thing has gone wrong twice, and take out as much as you
  add. What only some runs need goes in a reference file.
