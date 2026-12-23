# Hospital back-test v2 pre-registration: does anything beat one line of arithmetic?

Version 1.0 · registered 2026-12-23 · decision **D-217**
Status: **registered, not run.** Nothing below may run until Khaalis merges this pull request. The first look cannot happen before the
fiscal 2025 reports are in, about spring 2027. The final verdict needs fiscal 2026, about spring 2028.

## 1. Two claims, and what a pass would mean

| Channel | Claim | Why it is worth testing |
|---|---|---|
| **Operating margin** | A model that reads a hospital's money flows, balance sheet, payers and volume forecasts next year's margin better than any simple rule we could write from past margins | v1 tied the best simple rule. Nothing yet shows the engine knows more than arithmetic |
| **Acute days** | Acute days fall about 4% a year | This one sentence is what v1's only pass came down to. It was noticed after the run, so it has never been tested |

- A pass grades that one-year forecast PLAUSIBLE. Nothing else.
- **A margin pass would be small.** In rehearsal the engine's error ran from level with the best simple rule's to 4% below it, about 1.5% below in 2023 and 2024: a tenth of a point of margin.
  A pass would say a hospital's books hold a little more than its past margins and its state's. It would not make a forecast for one hospital precise: the average miss is about 6.5 points.
- **An acute-days pass would support "a fall of roughly 2% to 5%", not 4.0%.** On past calm years each of those rates would pass.
- **Days cash and swing-bed days are not in v2.** On fourteen years of now-open data nothing beat last year's value reliably. RuralSim keeps showing last year's value.
- A pass says nothing about closing a service line. No output is a finding. A miss is published first and in full.

## 2. Data and seal

CMS hospital cost reports, Form 2552-10, all Critical Access Hospitals. Definitions, exclusions and known defects are those of v1
(`../cah_v1/PREREGISTRATION.md` §2), unchanged.

- **Open:** report periods beginning in fiscal 2011 to 2024, every hospital. v1 spent fiscal 2023, 2024 and its held-out hospitals, so v2 builds on them.
  Each file is the one v1 scored, checked by sha256. `data/hospital/cah_panel_v2.csv` publishes the fields used; counts of 1 to 10 are blanked.
- **Held out:** fiscal **2025 and 2026**, every hospital. **There are no unseen hospitals left.** v2 tests new years only.
- **A new seal.** v1's seal opened when v1 ran, and its files are frozen, so v1's own reader no longer refuses fiscal 2025. `tools/hospital/v2/seal.py` does. CI
  checks that no other tool calls v1's reader. As before, this guards against accident, not intent: the files are public.

**The fiscal 2025 forecasts are already written.** `FORECASTS_FY2025.csv` holds 2,662 forecasts, each with every rule it must beat and every range. The first look
scores that file. It does not recompute it. The fiscal 2026 forecasts are written by the first look with the same frozen parameters, and must be committed before the second.

## 3. The forecasts

- **Operating margin:** half the state rule below, half a linear model of next year's change on 45 inputs known at the end of the origin year: own history, the state's and
  nation's median, revenue, cost, charges, discounts, labor share, relief money, cash, receivables, liquidity, equity, payer shares, volume, staff and ownership. Fitted by least absolute error, with a light ridge, on target years 2013 to 2024.
- **Acute days:** last year times 0.96. Nothing fitted. A hospital whose last count was 1 to 10 is left out, decided before any outcome.
- **80% ranges** come from errors in five ordinary target years (2017 to 2019, 2023, 2024), scaled by how much the hospital has moved before. **Pandemic years are left out on purpose:** with
  them in, acute-day ranges held the truth 82% to 89% of the time in the five ordinary years, and close to or over the 85% limit in most. The price is stated: another shock that hits every hospital will break these ranges, and the test will say MISS.

**What each must beat**

| Rule | Margin | Acute days |
|---|---|---|
| Last year's value | yes | yes |
| One-line rule: half last year, half own mean of up to five years | yes | yes |
| State rule: 90% one-line rule, 10% the median hospital in the same state | yes | — |
| Trend rule, which v1 lacked: last year plus the usual yearly change | Same as last year's value: the usual yearly change in margin is zero | The claim itself |

The state rule came from the reviewer (`REVIEW.md`). An earlier draft of the engine could not be told apart from it outside 2021.

v1's fitted margin engine is reported beside v2 and decides nothing. In the two years clean for both, v2's error was 2.0% lower in 2023 and 1.3% lower in 2024. In the four earlier years outside 2021 they were within 2% either way.

## 4. Two looks

| | First look: fiscal 2025 | Second look: fiscal 2025 and 2026 |
|---|---|---|
| When | the first check that finds the year complete | the same, a year later |
| Can say | **MISS**, which is final, or OPEN | PASS or MISS |
| Can never say | PASS | |

The first look uses only tests 3 and 5 below for its own year, and failing either already fails the full rule. So looking early cannot make a pass easier.

- **Complete** means at least 95% as many hospitals have a full-year report as the year before. The count reads who filed and for which dates, and no figure.
  Counting and scoring are one command: if the year is complete it is scored at once, so no one can see "complete" and then pick the day. v1 used 90%. Late filers may be the troubled ones, so v2 waits longer.
- If a year is not complete by 30 June 2028 (fiscal 2025) or 30 June 2029 (fiscal 2026), the verdict is NOT SCORED. That is never a pass.
- The second look downloads both files again. If CMS has restated fiscal 2025, the later copy is scored and both hashes are published. A MISS from the first look stands.

## 5. The rule

Each channel is judged alone. It **PASSES only if every test holds**: nine for margin, eight for acute days. Errors are clustered by hospital.

| # | Test | Bar |
|---|---|---|
| 1 | Mean absolute error against last year's value | ratio ≤ 0.97 |
| 2 | Beats **every** rule beyond chance | upper end of the 90% interval of each ratio < 1 |
| 3 | Beats every rule in each year | each ratio < 1, both years |
| 4 | The 80% range is honest | holds the truth 75% to 85% of the time |
| 5 | Honest in each year | 70% to 90%, both years |
| 6 | Honest for steady and for volatile hospitals | 70% to 90% in each half |
| 7 | The range is useful | 80% interval score below that of every rule's own range |
| 8 | Margin only: test 2 again, with the shared error of each year removed from every forecaster | same bar. A lucky guess at the national drift earns nothing |
| 9 | No group is failed | by state, size, ownership and past swings: worse than last year's value, or under 70% held, beyond chance at 5% shared across groups |

Groups under 30 hospitals are published as CANNOT TELL. The full table is published either way. Fewer than 300 hospitals in a year is NOT SCORED.
"Beyond chance" covers which hospitals are in the sample. **It does not cover which years are.**

**What still slips through.** Outcomes in 2023 and 2024 ran about 1.5 points above the one-line rule. An engine that is a few points too optimistic everywhere can still pass if every hospital happens
to rise that much. Each forecaster's median error is published for each year so that this shows.

**Who is scored:** a hospital with a full-year report in both the origin and the target year. Those that drop out are counted, with their margin the year before when more than ten do.
In v1 they were 3 to 11 points worse off. The test cannot see how they fared.
A hospital that files fiscal 2025 after the first look has no fiscal 2026 forecast. Those are counted and published.

## 6. Can this test fail?

**Synthetic hospitals, 200 trials each** (`python3 tools/hospital/v2/score.py --synthetic`):

| Synthetic engine | Passes | Already MISS at the first look | Tests that caught it every time |
|---|---|---|---|
| Knows a lot that history does not show | 100% | 0% | — |
| Knows a little that history does not show | 99.5% | 0% | — |
| One-line rule plus 1.5 points, in years when every hospital rises 1.5 | 2% | 0% | — |
| Copies last year | 0% | 100% | 1, 2, 3, 7, 8 |
| Copies the one-line rule | 0% | 100% | 2, 3, 7, 8 |
| 5 points too high everywhere | 0% | 100% | 1, 2, 3, 4, 5, 6, 7, 9 |
| Ranges half as wide as they should be | 0% | 100% | 4, 5, 6, 7, 9 |
| Ranges four times too wide | 0% | 100% | 4, 5, 6, 7 |
| Ranges too narrow one year, too wide the next | 0% | 100% | 5 |
| Ranges too narrow for volatile hospitals, too wide for steady ones | 0% | 0% | 6 |
| Good, except 9 points off in one state | 0% | 0% | 9 |
| Good, except wrong way for small government hospitals | 0% | 17% | 7 |
| Good in the first year only | 0% | 0% | 3, 4, 5, 6, 7 |
| Good, but every hospital shifts 6 points in one year | 0% | 100% | 4, 5, 6, 9 |

Read the first two rows with their size. The first engine is 14% better than the one-line rule, far more than anything seen in real data. The second is 1.5% better than the one-line rule and 2.5% better than the state rule.
**So a pass can rest on an edge that small.** The real engine's edge over the state rule was smaller still, 1.4% in 2023 and 2024, so a truly better engine of that size could be missed. The lucky-drift engine is caught 98% of the time, by test 8 alone.

**Rehearsal on spent years,** each fitted only on earlier years (`--rehearsal`). The builder chose the model after seeing these years, so this is not evidence:

| Pair of years | Margin | Error against last year / one-line / state rule | Range held | Acute days | Error against last year / one-line rule | Range held |
|---|---|---|---|---|---|---|
| 2018, 2019 | MISS (2, 7, 8) | 0.917 / 0.988 / 0.996 | 77% | PASS | 0.928 / 0.756 | 79% |
| 2019, 2020 | MISS (4, 5, 6, 7, 9) | 0.934 / 0.993 / 0.996 | 69% | MISS (4, 5) | 0.940 / 0.785 | 73% |
| 2020, 2021 | MISS (4, 5, 6, 9) | 0.875 / 0.972 / 0.980 | 68% | MISS (1, 2, 3, 4, 5, 6, 7, 9) | 1.055 / 1.013 | 59% |
| 2021, 2022 | MISS (3, 4, 5) | 0.842 / 0.970 / 0.980 | 73% | MISS (1, 2, 3, 4, 5, 6, 7, 9) | 1.019 / 1.074 | 57% |
| 2022, 2023 | MISS (3) | 0.883 / 0.989 / 0.994 | 76% | MISS (4, 5, 6, 7, 9) | 0.910 / 0.917 | 69% |
| 2023, 2024 | PASS | 0.915 / 0.977 / 0.986 | 78% | PASS | 0.941 / 0.833 | 77% |

Numbers after MISS are the tests missed.

**Registered expectation: margin will most likely miss; acute days is close to even.** Margin would pass one of six past pairs, and that pair, 2023 with 2024, is among the years used to choose the model.
Acute days would pass two of six, both outside the pandemic, and 2023 with 2024 is where the 4% was first noticed. Either could be ended by the first look.

## 7. What the author knew

The author is an AI model whose training runs to October 2026. It may have absorbed reports about hospital finances in 2025 and 2026.

- **Not opened:** any cost report beginning in fiscal 2025 or later. Size and hash only. The October 2026 file for fiscal 2025 is 62% the size of the one for 2024, so part of the outcome was already public, unread here, when these forecasts were written.
- **Read:** all of fiscal 2023 and 2024, and v1's results. The 4% and the calm-year ranges were chosen with those in view.
- **Tried and dropped:** about 30 margin models, from three inputs to boosted trees with about 50, and five or more kinds for each other channel. The best blend with trees was about 0.5% better than the one registered. Trees were left out because they cannot be read. **Picking one of 30 on these years flatters the rehearsal.**
- **Dropped as a bar:** beating v1's engine. An early draft required it, and that draft's engine failed it in four of seven years. It was dropped because the claim is about arithmetic, not versions, and because v1 was fitted on most of those years. A reader should know that bar moved.

- **An independent reviewer** (another instance of the same kind of model, which had not written this) attacked a complete draft on open and synthetic data. It returned twelve findings, five of them holes in the freeze or the runner.
  After it, the state rule and test 8 were added and the engine was given payer, volume and staffing inputs, all on open data. Findings and answers: `REVIEW.md`. The final version has not had a second review.

## 8. Running it

1. Khaalis merges this pull request.
2. `UNSEAL.json` is committed with the merge commit, the years being opened and the sha256 of the fourteen frozen files. The runner compares every one of them with the merge itself, so a later edit cannot be vouched for by a later record.
3. `run_backtest.py --look 2025` counts filings and, if the year is complete, scores it **once**. Every start and every "incomplete" is logged before a figure is read. A second start needs a stated crash.
4. The result and the fiscal 2026 forecasts are committed. The unseal record is then rewritten to name **both** years, and `--look 2026` runs. It refuses if either committed file was touched by more than one commit.
5. Results are published misses first, graded only by §5, with the group table, drop-outs and both disclosure lines.

If the code crashes before any score is printed, the bug may be fixed and is logged in §9. After a score exists nothing changes.

## 9. Amendments

None.

---

*RuralSim is built by the team behind Get Rural America Done.*
*Simulated, screening-grade results with assumed parameters. Decision support, not a finding.*
