# Design output for every mode

For each visual option, screen and distinct state in each round, save a real PNG
of the rendered design and a matching plain-text description. Include revisions
and the implemented UI. Keep the usual interactive preview and verification.

1. Capture the frame at its intended size after assets and fonts load, from the rendered
   preview, browser test or device. For a storyboard capture each frame at full scale, not
   just the overview. Include mobile and desktop when applicable. Use safe test data. Inspect
   the PNG for clipping, broken assets and sensitive information before saving it.
2. Describe the actual image in plain language. Give the frame a stable ID and spoken name.
   Identify mockup or running app, viewport and state. Walk from top to bottom: hierarchy, key
   labels, colors, placement and emphasis. Explain what each main control does and what changes
   next. Distinguish proposed interactions from verified ones. Say how alternatives or
   revisions differ.
3. Run the active skill's `scripts/save-design.py` by absolute path, with the complete
   description on stdin. Reuse a unique run name (slug plus start time) across rounds. Use a
   new round for revisions and a distinct ID per viewport.

   ```sh
   python3 "$SKILL_DIR/scripts/save-design.py" hz compare-20261220T160000Z r1 A1-390 /path/to/capture.png < /path/to/description.txt
   ```

4. It keeps both files under `~/.ship/designs/`, outside worktree cleanup, and pushes them to a
   private repo that Duet can read, on a ref that isn't a branch. In the thread put the full
   description, the PNG embedded by its local path, and the `For Duet` lines exactly as printed.
   On a local-only run add `--local`. If it says NOT PUSHED, say Duet has only the words. Never use
   a public link or Pete's Share button instead. End with **Decisions needed**.

If capture or storage fails, retry the permitted capture path and identify any missing frame.
Give a provisional description from the design and continue discussion. Never claim an unseen
screen was captured or tested.
