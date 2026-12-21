# Design output for every mode

For each visual option, screen and distinct state in each round, save a real PNG
of the rendered design and a matching plain-text description. Include revisions
and the implemented UI. Keep the usual interactive preview and verification.

1. Capture the frame at its intended size after assets and fonts load. Use the
   rendered preview, browser test or device screenshot. For a storyboard capture
   each frame at full scale, not just the overview. Include mobile and desktop
   when applicable. Use safe test data. Inspect the PNG for clipping, broken
   assets and sensitive information before saving it.
2. Describe the actual image in plain language. Give the frame a stable ID and
   spoken name. Identify mockup or running app, viewport and state. Walk from top
   to bottom, describing hierarchy, key labels, colors, placement and emphasis.
   Explain what each main control does and what changes next. Distinguish proposed
   interactions from verified ones. Say how alternatives or revisions differ.
3. Run the active skill's `scripts/save-design.py` by absolute path. Supply the
   complete description on stdin. Reuse a unique run name (slug plus start time)
   across rounds. Use a new round for revisions and a distinct ID per viewport.

   ```sh
   python3 "$SKILL_DIR/scripts/save-design.py" hz compare-20261220T160000Z r1 A1-390 /path/to/capture.png < /path/to/description.txt
   ```

4. Include the full text directly in the thread alongside each frame's absolute
   PNG and TXT links. Embed the PNG using Markdown where supported. The files
   live under `~/.ship/designs/<repo>/<run>/<round>/` on the session host, outside
   worktree cleanup. A path is local, not a remote attachment. Keep the description
   readable even when Duet cannot open images. End with **Decisions needed**.

If capture or storage fails, retry the permitted capture path and identify any
missing frame explicitly. Give a provisional description from the design and
continue discussion. Never claim an unseen screen was captured or tested.
