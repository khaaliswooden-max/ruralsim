# Hospital back-test v1 pre-registration: one-year forecasts for Critical Access Hospitals

Version 1.0 · registered 2026-12-22 · decision **D-212**
Status: **registered, not run.** Nothing below may run until Khaalis merges this pull request.

## 1. The question, and what a pass would mean

Can the engine forecast a Critical Access Hospital's next fiscal year better than "same as last year", and does
its 80% range contain the truth about 80% of the time?

- A pass grades that channel's **one-year forecast** PLAUSIBLE. Nothing else.
- **A pass says nothing about closing a service line.** That is a cause-and-effect claim, and this test never
  observes a cause (§7).
- **A margin pass would mean mostly this: hospitals drift back toward their own average.** Half last year plus half the
  hospital's own five-year mean, a rule with nothing fitted, does nearly as well as the engine in rehearsal (within about
  1%). Test 5 exists so that the engine gets no credit for what one line of arithmetic can do.
- A miss is published first and in full. No output is a finding.

## 2. Data

CMS hospital cost reports, Form 2552-10, one file per federal fiscal year in which the report period begins.
Source, size, last-modified date and sha256 for every file: `data/hospital/cost_reports_meta.json`. Mirror:
`tools/mirror_cost_reports.py`. Fields and formulas: `specs/hospital_engine_spec.yaml`.

| Known defect | What we do |
|---|---|
| **Form change.** Reports before May 2010 used Form 2552-96 | Not used. FY2010 holds a part-year of the new form, so data start in FY2011 |
| **Line change.** COVID relief got its own line (G-3 line 24.50) during the pandemic; some hospitals wrote it on free-text lines | Line 24.50 is removed from margin. Relief written elsewhere stays in: a keyword search finds it at about 100 development hospitals in FY2020, 77 in FY2021 and 57 in FY2022, at a median of 8%, 8% and 2% of patient revenue |
| **Partial years** | Only periods of 350 to 380 days count. 1.7% to 4.6% of development reports each year fall outside |
| **Restatements.** CMS overwrites a report when it is settled or reopened | The file as it stands on the run date is used for inputs and outcomes alike. Its sha256 is recorded, and whether it equals the one registered here |
| **Missing filings** | Counted, never imputed (§5) |
| **Self-reported and mostly unaudited** | 76% of development reports are settled without audit, 7% with. The "truth" is what the hospital filed |
| **Blank balance sheets, zero revenue** | The channel is missing for that hospital and year |
| **Narrow definitions** | Acute days are line 1 of worksheet S-3 only, so intensive-care days are left out. Margin counts other income but not other expense (G-3 line 28), which exceeds 1% of operating expense in 13% of reports. Cash is negative in 401 full-year reports; days cash is clipped at 0 |
| **Counts from 1 to 10** | Blanked in the published file, never in scoring: blanking them there would let the outcome choose who is scored |

## 3. What is held out

1. **Years:** every hospital's report beginning in federal fiscal year **2023 or 2024**. FY2025 and FY2026 are
   sealed too and are not scored in v1, because they are incomplete.
2. **Hospitals:** about 30%, chosen by a hash of the CMS number (`tools/hospital/seal.py`), at **every** year. The
   build has never read a value from them. In FY2022 that is 386 reports held out and 982 seen.

**The seal.** Sealed years were streamed through sha256 and discarded; they are not on disk. The mirror drops
held-out hospitals before writing. The loader raises an error on any sealed row, and CI tests that. Scoring needs
`UNSEAL.json`, which must name the merge commit of this pull request and the sha256 of all nine frozen files, this one included. This is a guard against accident and a public
trail. It is not proof against intent: the files are public, and anyone can download them.

## 4. The engine and the baseline

- **Engine:** `tools/hospital/engine.py` with `params.json`, fitted on development hospitals, target years 2015 to
  2022. Nothing is refitted at scoring. FY2023 is forecast from data to FY2022, and FY2024 from data to FY2023.
- **Naive baseline:** last year's reported value, carried forward. Its interval is built the same way as the engine's.
- **One-line rule:** half of last year plus half of the hospital's own mean over up to five years. Nothing fitted.
- **Not a real-time test.** The FY2022 report for a hospital arrives months after FY2023 has begun, and may be
  restated later. Both the engine and the baseline get the same later copy.

## 5. Who is scored

A hospital counts in target year *t* if it has a full-year report beginning in *t* **and** in *t* − 1, and the channel
can be computed in both. Only those two years decide; the current CMS hospital list is not used, because it would
select survivors.

- **Closures and conversions** (including to Rural Emergency Hospital, possible since January 2023): a hospital with no
  full-year report in *t* has no outcome and is not scored. In development years up to 30 hospitals a year (at most 3%)
  drop out. Nearly all of them did file, but for a short or odd period, which is what a change of owner or a closure looks
  like. In two of the last three years their margin a year earlier was 9 to 12 points below the others'. The number, and
  that margin where more than ten drop out, are published beside the result. **So the test cannot see the failures that
  matter most.**
- **Pandemic years** are in the fitting data, not excluded: removing them would make the ranges too narrow. The federal
  emergency ended on 11 May 2023, inside FY2023, so each target year is also reported alone.
- A target year is complete only if at least 90% as many full-year reports exist as in the year before. **If either year is
  incomplete, nothing is scored:** one year alone cannot pass. A file that will not download or unzip stops the run.
- Outcomes are clipped to −50..50 points (margin) and 0..730 days (cash) for engine, baseline and truth alike.

## 6. The rule

Four channels, judged separately. There is no overall pass. Errors are clustered by hospital.
A channel **PASSES only if all ten hold**, over both target years together:

| # | Test | Bar |
|---|---|---|
| 1 | Mean absolute error against naive | ratio ≤ 0.97 |
| 2 | The gain is beyond chance | upper end of the 90% interval of the ratio < 1 |
| 3 | It holds in each target year | ratio < 1 in both |
| 4 | It holds for hospitals the build never saw | ratio < 1 |
| 5 | It beats the one-line rule beyond chance | upper end of the 90% interval of that ratio < 1 |
| 6 | The 80% range is honest | contains the truth 75% to 85% of the time |
| 7 | Honest in each year, so two bad years cannot cancel | 70% to 90% in both |
| 8 | Honest for steady and for volatile hospitals | 70% to 90% in each half, split by past swings |
| 9 | The range is useful, not just wide | 80% interval score below naive's |
| 10 | No group is failed | see below |

"Beyond chance" here covers which hospitals happen to be in the sample. **It does not cover which years are.** In
rehearsal, the ratio moves between years about 2 times (margin), 4 times (cash) and 6 times (acute days) more than that
interval allows for. Two years cannot fix this, and the result will say so.

**Groups:** state, size (operating expense under $20M, $20M to $40M, over $40M), ownership (nonprofit, government,
for-profit), held-out against seen hospitals, and steady against volatile hospitals, all fixed from the origin year.
A group **fails** if the engine is worse than naive there, or covers less than 70%, beyond chance at a 5% error rate
shared across all groups. One failing group fails the channel. Groups under 30 hospitals are published as CANNOT TELL. The full table is published either way.

**NOT SCORED** if fewer than 300 hospitals qualify or either year is incomplete. NOT SCORED is never a pass.

## 7. What is not tested, and why

| Claim | Why there is no test |
|---|---|
| **Minutes added when a service line closes** | No public file records where residents went. The nearest substitute is births rising at the predicted next hospital. Fewer than ten development hospitals a year stop delivering babies, so about 21 are expected nationwide in two sealed years. The test only informs where the nearest hospital by road differs from the nearest by straight line, which is a fraction of those |
| **Margin change when a service line closes** | With about 21 closures and a year-to-year margin spread of 9 to 14 points, only an effect of about 6 to 9 points or more would show |

Both are specified in `specs/hospital_engine_spec.yaml` and stay SPECULATIVE whatever this back-test says. Writing a test
here that cannot fail, or cannot tell, would be worse than none.

## 8. Can this test fail?

**Synthetic hospitals, 200 trials each** (`python3 tools/hospital/score.py --synthetic`):

| Synthetic engine | Passes | Tests that caught it every time |
|---|---|---|
| Knows the true pull and spread | 100% | — |
| Finds under half of the true pull | 0% | 5 |
| Good, but every hospital shifts 6 points in one year | 0% | 6, 7, 8, 10 |
| Copies last year | 0% | 1, 2, 3, 4, 5, 9 |
| Copies the one-line rule | 0% | 5 |
| Sees a pull that does not exist | 0% | 1, 2, 3, 4, 9, 10 |
| 5 points too high everywhere | 0% | 1, 2, 3, 4, 5, 6, 7, 8, 9, 10 |
| Ranges half as wide as they should be | 0% | 6, 7, 8, 9, 10 |
| Ranges four times too wide | 0% | 6, 7, 8, 9 |
| Ranges 24% too narrow one year, 45% too wide the next | 6% | — |
| Ranges 28% too narrow for volatile hospitals, 45% too wide for steady ones | 0% | 8 |
| Good, except 9 points off in one state | 0% | 5, 10 |
| Good, except wrong way for small government hospitals | 0% | 5, 9, 10 |
| Good only for hospitals it was built on | 0% | 4, 5, 10 |

Two wrong years that cancel are caught 94% of the time, by test 7. Errors that small sit at the edge of what two years can show.

**Rehearsal on development years**, each forecast with that year left out of the fit
(`python3 tools/hospital/score.py --development`). The builder has seen these years, so this is not evidence. It shows how
often the same rule, without test 4, would have passed over the seven overlapping pairs of years:

| Channel | Pairs that would pass | Error against naive, single years | Against the one-line rule | Coverage, single years |
|---|---|---|---|---|
| Operating margin | 1 of 7 | 0.85 to 0.95 | 0.98 to 1.01 | 67% to 89% |
| Days cash on hand | 0 of 7 | 0.92 to 1.02 | 0.87 to 1.00 | 58% to 88% |
| Acute days | 2 of 7 | 0.92 to 1.16 | 0.74 to 1.21 | 55% to 90% |
| Swing-bed days | 0 of 7 | 0.98 to 1.01 | 0.85 to 0.94 | 74% to 84% |

**What the rule can and cannot see** (`python3 tools/hospital/score.py --sensitivity`, 200 synthetic trials each). An
otherwise perfect engine is made wrong by a fixed number of points:

| Off by, points | 1 | 2 | 3 | 4 | 5 | 6 |
|---|---|---|---|---|---|---|
| Every hospital, one year: still passes | 100% | 100% | 3% | 0% | 0% | 0% |
| One state, both years: still passes | 100% | 99% | 90% | 39% | 2% | 0% |

- A shared surprise of 3 points in one year is enough to fail a perfect engine, through coverage. A coverage miss is not proof
  that the point forecast is bad, and the report will say which test failed.
- The group test is blunt. An engine 3 points off in one state usually passes. Only 9 states reach 30 development hospitals.
  HOLDS means "no large failure seen", not "fair".

**A harder rehearsal,** fitted only on the years before each target: 2 of 16 channel-and-pair cases would pass (operating margin 2018 and 2019, acute days 2018 and 2019).

**Registered expectation: most likely all four miss.** Margin beats last year's value reliably, but beats the one-line rule only
barely, and its ranges have been too narrow in unusual years. Days cash on hand and swing days are already forecast well by
last year's value. Acute days is the best chance, and only if 2023 and 2024 were calm.

## 9. Running it

1. Khaalis merges this pull request.
2. `UNSEAL.json` is committed with the merge commit and the sha256 of the nine frozen files.
3. `python3 tools/hospital/run_backtest.py --cache DIR` runs **once**. It refuses if a frozen file changed,
   if the unseal record is not committed on top of the merge it names, or if a result exists. Every start is written to
   `RUN_STARTS.jsonl` before any sealed file is fetched. A fresh copy of the repository could still be used to run it twice;
   git history is the only guard against that.
4. Results are published misses first, graded only by §6, with the group table, attrition and both disclosure lines.

If the code crashes before any score is printed, the bug may be fixed, and the fix is logged in §11. After a score exists
nothing changes: a new idea is v2, on data not yet held here (FY2025 when complete).

## 10. What the author knew

The author is an AI model whose training runs to October 2026. It may have absorbed reports about hospital finances in 2023
and 2024. Specifically:

- **Not opened:** any cost report beginning in FY2023 or later. Sizes and hashes only. An early request fetched 1,000 bytes of a
  CMS *reports* archive to test the connection; it was discarded unread.
- **Read:** published ranges for 2022 and 2023 margins at Critical Access Hospitals in a reference file, including that
  independent hospitals ran near 2.6% and system hospitals near 7.0%. No parameter was set from it.
- **Read:** the CMS provider file for the third quarter of 2026, for the care-destination work (D-137). It shows which hospitals
  are open and which staff obstetrics today. It is not an input here.
- **Generally known:** relief money ran down and labor costs rose after 2021. This may have shaped the choice to include
  `covid_burn`.
- **An independent reviewer** (another instance of the same kind of model, which had not written this) attacked an earlier draft on
  development and synthetic data only. Its findings and what was done are in `REVIEW.md`. Tests 5, 7 and 8 come from it.
- **Model choice used all development years,** so §8's rehearsal flatters the engine.

## 11. Amendments

None.

---

*RuralSim is built by the team behind Get Rural America Done.*
*Simulated, screening-grade results with assumed parameters. Decision support, not a finding.*
