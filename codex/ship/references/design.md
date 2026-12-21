# Design with Pete

Find the real entry point and follow the journey through success and recovery.
Check prior decisions, the product's styles, existing components and data before
inventing an alternative. For `design of record: transplant <path>`, use the
specified reference markup and behavior for the surfaces it owns. Run its parity
check. Keep the workshop focused on the choices that remain.

Use the linked templates for layout and slots. Their comments about Claude tools,
hooks and opening Chrome belong to the other host. In T3 Code show the finished
page with `html_preview` then `html_render`. Keep it self-contained where relative
assets would break in the viewer. Elsewhere link the rendered HTML file. Check
that the frames render, assets resolve and no sample text or placeholders remain.
Follow [design output](design-output.md) for every option and round. Give each
frame a spoken name alongside its ID so Pete can say “move the map above the list”.

## Storyboard

Start from [storyboard.html](../assets/storyboard.html) in the repo's design docs
(usual path `specs/designs/YYYY-MM-DD-<slug>.html`). Draw the whole flow as separate
true-size HTML frames in product styles, from the existing way in to the end
state. Include loading, empty, error and return paths where relevant. Match each
`data-mount` to its `template[data-frame]`. A tiny change can use one frame.
A nonvisual decision can use a single comparison of outcomes.

Keep controls, text and layout in HTML. Place artwork from `$agy-imagegen` inside
the frames at its intended size and crop. For revisions, edit the approved image
and keep the original so Pete can compare the two.

Draw alternatives side by side for at most three consequential questions. Say
what each choice changes and recommend one. Fold research and routine decisions
away. Save the page, mark `gate:1`, show it (in T3 Code via `html_preview` then
`html_render`), then post the descriptions and choices in the thread. A multiple-choice
picker can mirror the final decision list. When Duet is steering, take feedback in
the thread without requiring clicks, visual inspection or a return to a screen.
Wait for “build it” before implementation.

Revise in place on feedback. Keep surviving frame IDs stable, retire deleted IDs,
advance the round and show the page again. An answer about one option settles
only that option. “Build it” approves all surviving frames. If Pete only
asked for design, finish with the approved artifact.

## After “build it”

Mark `plan`. If the remaining decisions are technical, say what will be built and
continue. If the plan still changes the product or requires setup only Pete can do,
show [go-card.html](../assets/go-card.html) with the choice, recommendation, approved
storyboard, scope and risk (inline via `html_preview` then `html_render` in T3 Code),
mark `gate:2`, and list the remaining decision in the reply. Return to
`plan` and carry the settled choices and frame IDs into the execution plan.
