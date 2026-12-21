# The team

## Launch settings

In T3 use `delegate_task` and always pass the full `target`. A HomeZero review launched without
one ran on the wrong provider and had to be redone. Use `isolation: "worktree"` for a helper that writes code while you do.

| | `providerInstanceId` | `model` | `options` |
| --- | --- | --- | --- |
| Opus 5.6 | `claudeAgent` | `claude-opus-5-6` | `{"effort": "medium"}`, higher for the hardest work |
| Astra 6.3 | `codex` | `gpt-6.3-astra` | `{"reasoningEffort": "high"}` |
| Astra 6.3, persistent | `codex` | `gpt-6.3-astra` | `{"reasoningEffort": "persistent"}` |
| Neon | `antigravity` | `gemini-4-neon` | `{"thought_level": "high"}` |

A helper that will use a browser or device needs the URL or device, a test account and the
journey to walk. Each one works in its own tab or session.

Persistent is built to keep going until the goal is met, and it can go looking for more work.
Use it when the finish line can be checked, like a speed target or a list of failing tests. Put
that line in the brief, with a time limit, the files it may touch and “stop when you get there”.
Stop one early with `task_cancel`.

A speed brief also needs the command that measures it, a check that the
results haven't changed, and a ban on editing either one. Check the answer yourself on inputs the
helper never saw.

Quotas are weekly and separate. When one model has run out, tell Pete and say who is covering.

## Where the claims come from

Checked 2026-12-21. Weigh these, and trust what you see on the job over them. Most published
tests predate Opus 5.6 and used 5.5. Vendor numbers are marked.

**Opus 5.6**
- FrontierCode 2.0 coding: 56% at medium effort and 57.6% at xhigh, against 46.2% for Neon and
  44.1% for Astra. [Anthropic's numbers](https://www.anthropic.com/claude-opus-5-6-and-sonnet-5-6)
- As a reviewer, Opus 5.5 found 80 of 130 known bugs, the fewest of four models, in the least
  time and with the fewest comments. [Qodex, 35 real PRs](https://qodex.ai/blog/gpt-6-3-astra-review)
- First testers of 5.6 call it [“a better builder and a blander writer”](https://x.com/every/status/2135098543966928913)
  and the [most creative model one had used](https://x.com/mattshumer_/status/2135099064027140244),
  though he still builds with Astra. Another found it
  [better than Neon at performance fixes, and riskier](https://x.com/theo/status/2135111257858650139).
- Opus building and Astra rewriting the code plainer is Pete's idea. We haven't tested the pair, so
  compare before and after the first few times.

**Astra 6.3**
- Browser and computer use is Pete's call from experience. No head-to-head with the other two
  was found.
- 95 of the same 130 bugs, with 803 comments to read against Neon's 393.
- Best of the models tested at planning a fix, 88.5%, and well behind Opus 5.5 at writing it, 65%
  against 83%. [Bito, two long tasks](https://bito.ai/blog/gpt-6-3-astra-vs-claude-opus-5-5-fable-5-2-gemini-4-neon/)
- As a reviewer on 8 of our own ships, 41 real findings and no false ones.
- Persistent with a clear stop took about as long as high effort. Left open-ended it took twice as
  long and edited a test file nobody had mentioned.
  [One hands-on test](https://docs.kanaries.net/topics/AICoding/codex-persistent-mode)

**Neon**
- 97 of the 130 bugs, the most, and 47 of the 52 serious ones. A review takes about 10 minutes.
- Finding and fixing bugs nobody reported: 39% against 10% for Opus 5.5 in each vendor's own
  tools, 12.8% against 3.6% in shared ones.
  [Google's numbers](https://deepmind.google/models/model-cards/gemini-4-neon/)
- Following links through very long text: 95% against 67% for Opus 5.5. It takes about a million
  tokens, plus images, audio and video. Google's numbers.
- Multi-step office-style automation: 71% against 63% for Opus 5.6 and 45% for Astra.
  Anthropic's numbers.
- Speeding up code is Pete's experience, and one reviewer's. See the speed test below.
- Copy is mixed. In [a blind test](https://boringmarketing.com/eval/results) against Opus 5.5 and
  GPT-6.2 Sol it won search ads, 70%, and video ads, 75%, and lost headlines, 40%, rewrites, 31%,
  and cold emails, 6%. It wrote the longest and used the most em dashes, which Pete bans. App
  screens weren't tested.
- Behind Opus 5.5 at writing the change, 63% against 83%, and in very long sessions. Last of
  four on page design.

**Together**
- Neon and Astra found 104 of the 130 bugs between them.
- On a very small page, one model working alone took half as long as the same model leading two.

**Speed, then plainer**
- Our own test, one small task and one run each, all checked on hidden answers. The original was 28
  lines. Neon at high got about 590 times faster in 243 lines. Astra then cut that to 34 lines and it
  was still about 480 times faster. Astra persistent on its own got about 130 times in 54 lines.
- Size matters. On a list 12 times longer, Neon's long version was about 18 times faster than the
  short one, so test at the size it really runs before cutting.
- Bold targets pay off where a better method exists. In [a small test](https://tabishapps.com/blog/claude-code-prompts-100x-faster)
  asking for 100 times got 186 against 15. On code that was already decent it got 3.3 against 2.2,
  for 3.5 times the wait and 2 to 4 times the code.
