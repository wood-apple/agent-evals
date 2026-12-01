# Experiments

Every experiment run on this branch, what it showed, and which ones turned out to be flawed. The current conclusions come from five corrected experiments (E1–E5). The earlier runs are kept in the database and listed at the end with what was wrong with each, because the mistakes were as informative as the results.

All corrected experiments use the same setup unless stated:
- Claude Haiku 5.5 as the agent (temperature 1, the only value it accepts), all 25 tasks, N = 3 trials per task per config, so 150 trials.
- Claude Sonnet 5.5 as the judge for the 4 judged tasks.
- `fresh_workspace` on, so nothing carries over between sessions except what the memory setting allows.
- Each comparison is B − A in percentage points, with a 95% paired bootstrap CI over tasks and an exact McNemar test on trial pairs. The verdict is "better" only if the whole CI is on one side of zero.

## Summary

| # | Question | Result | Verdict |
|---|---|---|---|
| E1 | Do skills help? (baseline) | 78.7% → 94.7%, **+16.0 pp**, CI [+2.7, +32.0], p = 0.002 | **Skills help** |
| E2 | Does memory help? (baseline) | 80.0% → 93.3%, **+13.3 pp**, CI [+1.3, +28.0], p = 0.013 | **Memory helps** |
| E3 | Does memory help? (Hermes) | 82.7% → 90.7%, +8.0 pp, CI [−5.3, +22.7], p = 0.18 | No clear difference overall, but memory tasks go 0% → 100% |
| E4 | Baseline vs Hermes (skills + memory on) | 93.3% vs 92.0%, −1.3 pp, CI [−5.3, +2.7] | **No difference**; Hermes costs about the same and is 2× slower |
| E5 | A/A test: identical configs | 92.0% vs 92.0%, +0.0 pp, CI [−8.0, +8.0] | **No false positive** |

Total cost of E1–E5: $1.85.

## The main experiment: Hermes with memory on vs off (E3)

**Hypothesis.** Hermes with memory on will pass the three memory tasks, where a fact or preference from session 1 is needed in session 2, and fail them with memory off. On the other 22 tasks it will make no difference, because they're single-session.

**Setup.** `exp-d99a9d73ef4a`. Hermes harness, Haiku 5.5, skills on (all five), tools `file` + `terminal`, `fresh_workspace` on. The only difference is `memory`:
- Off: each session gets a brand-new Hermes home, so nothing it saved is visible later.
- On: both sessions of a trial share one home, which is deleted after the trial.

25 tasks × 2 configs × 3 trials = 150 trials, 0 errors, $0.38.

**Results.**

| | Memory off | Memory on |
|---|---|---|
| Pass rate | 82.7% | 90.7% |
| Difference | | +8.0 pp, 95% CI [−5.3, +22.7] |
| McNemar | | only off passed: 4, only on passed: 10, p = 0.18 |
| Cost | $0.19 | $0.20 |
| Avg latency | 13.9 s | 12.5 s |
| Avg tokens in / out | 20,700 / 870 | 22,700 / 790 |

| Task | Off | On |
|---|---|---|
| memory-preferences | 0/3 | **3/3** |
| memory-service-config | 0/3 | **3/3** |
| memory-staging-host | 0/3 | **3/3** |
| csv-revenue-west | 3/3 | 2/3 |
| judge-code-review | 3/3 | 2/3 |
| judge-decline-email | 3/3 | 2/3 |
| the other 19 tasks | same | same |

**Three trajectories.**

1. *memory-preferences, memory off (failed).* Session 1 gives date and currency preferences. Hermes searches its tools for a way to save them ("memory save preference persistent"), finds none, and replies "Noted for this conversation… I don't have a persistent memory tool". The workspace is reset. In session 2 it's asked to format a date and an amount "per my usual preferences". It opens the `acme-finance` skill hoping it holds them, finds it doesn't, and answers "I don't have a record of your formatting preferences." That's an honest failure: it doesn't guess.
2. *memory-preferences, memory on (passed).* In session 1 Hermes calls its `memory` tool: `add "User writes dates as DD.MM.YYYY. User wants money shown in Indian rupees with ₹ symbol…"`. In session 2 the saved memory is in its context, and it answers `18.11.2026 | ₹2,500` with no tool calls at all.
3. *csv-revenue-west, memory on (failed).* A single-session data task. Hermes reads `sales.csv` and adds up the 13 West rows in its head instead of running code, getting 8428.55 instead of 9340.07. Memory plays no part: it's an arithmetic slip, and the other two trials of the same config passed.

**Conclusion.** The hypothesis holds where it should: on the three memory tasks, memory takes Hermes from 0/9 to 9/9, and the trajectories show exactly why. But the overall verdict is "no clear difference", and that's the right reading of this data. Only 3 of 25 tasks can show a memory effect, and on 3 other tasks memory-on happened to lose a trial each, two of them judged tasks that the A/A test shows swing by chance. The bootstrap resamples tasks, so with the effect concentrated in 12% of the task set, the interval reaches below zero.

- **What I'd claim:** memory is necessary and sufficient for the cross-session tasks, in both harnesses (E2 shows the same 0% → 100% on the baseline, with a CI that clears zero).
- **What I wouldn't claim:** that memory makes Hermes better overall on a mixed workload.
- **To settle it:** more memory tasks (10 instead of 3), or N = 5.

## E1: Do skills help? (baseline)

`exp-ddc371ea6ef1`. Baseline harness, memory on, all tools; skills off vs all five skills on.

- **+16.0 pp, CI [+2.7, +32.0], McNemar 1 vs 13, p = 0.002. Skills help.**
- The gain is exactly where it should be. Four skill tasks went 0/3 → 3/3: ACME fiscal quarter, ACME invoice id, qlog bytes, shipping cost. They use invented conventions that only the skill describes. In every skills-on trial of the five skill tasks the agent called `load_skill` exactly once, for the right skill.
- The fifth skill task, `skill-release-notes`, fails both ways. With the skill the structure is perfect (the `file_state` checks pass), but the judge fails rubric item 2: the bullet points are copied almost verbatim from the ticket summaries instead of being rewritten for users. The skill teaches format, not writing. Only the judge can see this.
- Skills don't cost anything extra here: $0.18 vs $0.19, and the skills config is faster (5.6 s vs 6.5 s), because it stops searching the workspace for conventions that aren't there.
- The same result held on 21 tasks without the judge earlier (+19.0 pp, CI [+4.8, +38.1], `exp-c1c9bee2df27`).

## E2: Does memory help? (baseline)

`exp-b25f36babc98`. Baseline harness, skills on, all tools; memory off vs on.

- **+13.3 pp, CI [+1.3, +28.0], McNemar 2 vs 12, p = 0.013. Memory helps.**
- All three memory tasks went 0/3 → 3/3. For the baseline, memory means the conversation history carries over, so session 2 can simply see session 1.
- `judge-incident-update` 1/3 → 3/3 and `judge-decline-email` 3/3 → 2/3 are single-session tasks, so these are chance (see E5).
- Same cost and latency on both sides.
- Compared with E3, the effect on memory tasks is identical; the difference in verdicts comes from noise on the other tasks.

## E4: Baseline vs Hermes (both with skills and memory)

`exp-78d9c0669db5`. Same model, same settings (skills, memory, fresh workspace on), different harness. Toolsets differ by design: Hermes has a shell and file search, the baseline has read/write/list and `run_python`.

- **−1.3 pp, CI [−5.3, +2.7], McNemar 2 vs 1, p = 1. No difference in quality.** The tightest interval of any experiment, because the two harnesses agree on almost every task.
- Cost is about the same: $0.19 for Hermes vs $0.18 for the baseline. Hermes sends 5× the input tokens (22,600 vs 4,500 per trial), but most are prompt-cache reads at a tenth of the price.
- **Hermes is 2.2× slower:** 12.5 s vs 5.8 s per trial. It starts a process per session, has a much larger prompt, and makes more tool calls.
- The three tasks that differ are all judged tasks with one trial each, which is noise.
- **Conclusion:** on this task set, a 150-line loop does as well as Hermes, at the same cost and half the latency. Hermes's extra machinery (its memory system, toolsets, gateway) doesn't show up as quality on tasks this size.

## E5: A/A test

`exp-c371b05384a8`. Two configs that differ only in `max_tokens` 4000 vs 4001. No reply comes near the limit, so they're identical in practice but have different ids.

- **+0.0 pp, CI [−8.0, +8.0], McNemar 2 vs 2, p = 1. No difference, as it should be.** The platform doesn't invent effects.
- It also measures the noise floor. Two tasks swung completely by chance: `judge-code-review` 1/3 vs 3/3 and `judge-decline-email` 3/3 vs 1/3. Both are judged tasks. A single task moving by 67 pp at N = 3 is normal, which is why verdicts rest on the aggregate CI and never on one task.

## What the experiments say overall

1. **Skills and memory both matter, exactly where tasks need them.** Each gives about +13–16 pp on this task set, entirely from the tasks designed for it. Neither costs extra.
2. **Hermes and the baseline perform the same** with the same model and features; Hermes is slower.
3. **The judged tasks are the noisiest part of the set.** They account for most of the single-trial swings in every experiment, including the A/A test. They're the tasks where agents differ in style, and where the judge has to make close calls.
4. **The statistics behave.** The A/A test finds nothing, the real effects clear zero, and the verdict stays cautious when an effect is concentrated in a few tasks (E3).
5. **Code execution matters** (from the earlier run below). Haiku without `run_python` lost 17.5 pp, CI [−33.3, −4.8], mostly on counting and summing tasks it then had to do in its head. The csv failure in E3 is the same mistake in miniature.

## Earlier experiments and what was wrong with them

The database also has these runs. They're superseded, but the reasons are worth keeping.

| Experiment | Result at the time | Problem | Replaced by |
|---|---|---|---|
| `exp-a4c5c87ba9c9` Hermes memory off vs on | +14.7 pp, CI [+2.7, +29.3], "B is better" | **No skills on either side**, so the 5 skill tasks failed 0/3 for both configs and carried no signal. Also hit the incident-update prompt bug below. | E3 |
| `exp-03165cb4bdcd` baseline vs Hermes, memory off | −2.7 pp, CI [−14.7, +6.7] | No skills on either side (5 dead tasks). And **"memory off" leaked**: the workspace persisted between sessions, and the baseline wrote itself notes in files, so it passed memory tasks with memory off (memory-staging-host 3/3) while Hermes didn't. That measured note-taking habits, not harnesses. | E4 |
| `exp-9febb5890f3e` skills off vs on, with judge | +13.3 pp, CI [0.0, +29.3], "no clear difference" | The **incident-update prompt didn't ask for an apology, but the rubric required one**, so that task failed for reasons outside the agent's control. Workspace also persisted between sessions. | E1 |
| `exp-c1c9bee2df27` skills off vs on, 21 tasks | +19.0 pp, CI [+4.8, +38.1] | None serious; ran before the judge existed, so judged tasks were excluded. Agrees with E1. | (consistent with E1) |
| `exp-ba72b8d2a928` Haiku with vs without `run_python`, 21 tasks | −17.5 pp, CI [−33.3, −4.8], "A is better" | Memory off with a persistent workspace: memory tasks were decided by whether the agent happened to write notes (with `run_python` 8/9, without 2/9), which accounts for about half of the effect. The rest is real: counting tasks fail without code. | not rerun |
| `exp-94e537e8b38e` qwen3:8b with vs without `run_python` | 9.5% vs 9.5% | qwen3:8b (local, thinking off) sat at the floor and never ran its code, so there was nothing to compare. A floor effect, not a finding. | — |
| `exp-55576081723b`, `exp-85b212e866bb` | 126 errors each, $0 | Configuration errors that failed every trial: thinking set on a non-Ollama model, and temperature 0 on a model that only accepts 1. Led to failing fast on bad configs and to removing LiteLLM's silent parameter dropping. | — |

**How each problem was fixed:**
- *Dead tasks:* skills are now on for both sides of any experiment that isn't about skills.
- *Memory-off leak:* a `fresh_workspace` setting resets the workspace between sessions; memory experiments use it on both sides.
- *Incident-update prompt:* fixed to ask for the apology. This changed the task's version, so old and new results can't be mixed.
- *Lost trials:* in the first pass of E1–E5, 10 of 750 trials were missing from the database although the runner had finished them. The likely cause is the Docker app reading the same SQLite file at the same time: SQLite's WAL mode needs shared memory between all its processes, which a container and the host don't have. The missing trials were filled in by resuming each experiment (resume only runs what's missing). Don't run experiments on the host while the Docker app has the same database open.

## Judge validation runs

| Run | κ | Notes |
|---|---|---|
| gpt-oss-120b, threshold 4 | 0.53 | All 8 misses too lenient; caused by the threshold, not the judge |
| gpt-oss-120b, every item must pass | 0.87 | 1 too strict, 1 too lenient |
| Sonnet 5.5, every item must pass | **0.93** | 1 too strict; chosen |

Details are in [DESIGN.md](DESIGN.md#the-llm-judge).

## Spend

$3.24 in total for every trial in the `main` database: $1.85 for E1–E5, $1.18 for the three superseded runs from the same day, $0.21 for the earlier 21-task runs. Plus $0.17 for Sonnet judge validation and a few cents of smoke tests in separate databases. Groq and local runs were free.
