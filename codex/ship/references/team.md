# The team

## Launch settings

In T3 use `delegate_task` and always pass the full `target`, or it runs on the wrong
provider. Use `isolation: "worktree"` for a helper that writes code while you do.

| | `providerInstanceId` | `model` | `options` |
| --- | --- | --- | --- |
| Opus 5.6 | `claudeAgent` | `claude-opus-5-6` | `{"effort": "medium"}`, higher for the hardest work |
| Astra 6.3 | `codex` | `gpt-6.3-astra` | `{"reasoningEffort": "high"}` |
| Neon | `antigravity` | `gemini-4-neon` | `{"thought_level": "high"}` |

Until Pete's weekly Codex allowance resets, 2026-12-26 14:26 Pacific, run Astra in fast mode: add
`"serviceTier": "priority"` to its options. After that, leave it out.

A helper that will use a browser or device needs the URL or device, a test account and the
journey to walk. Each one works in its own tab or session.

Quotas are weekly and separate. When one model has run out, tell Pete and say who is covering.

## Where the claims come from

Checked 2026-12-21. Trust what you see on the job over them. Most published tests used Opus 5.5.

- **Reviewing**, 130 known bugs in 35 real PRs: Neon found 97 (47 of the 52 serious ones, in about
  10 minutes), Astra 95 with twice the comments to read, Opus 5.5 80, the fewest. Neon and Astra
  together found 104. [Qodex](https://qodex.ai/blog/gpt-6-3-astra-review). On 8 of our own ships
  Astra had 41 real findings and no false ones.
- **Coding**, FrontierCode 2.0: Opus 5.6 56%, Neon 46.2%, Astra 44.1%.
  [Anthropic's numbers](https://www.anthropic.com/claude-opus-5-6-and-sonnet-5-6)
- **Planning a fix, then writing it**: Astra 88.5% and 65%. Opus 5.5 wrote 83%, Neon 63%.
  [Bito, two long tasks](https://bito.ai/blog/gpt-6-3-astra-vs-claude-opus-5-5-fable-5-2-gemini-4-neon/)
- **Finding and fixing unreported bugs, and very long text**: Neon, by a wide margin.
  [Google's numbers](https://deepmind.google/models/model-cards/gemini-4-neon/)
- Astra in a browser and Neon on slow code are Pete's experience, with no benchmark.
