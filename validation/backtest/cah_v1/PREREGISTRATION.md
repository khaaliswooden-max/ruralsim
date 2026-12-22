# Hospital back-test v1 pre-registration: one-year forecasts for Critical Access Hospitals

Version 1.0 · registered 2026-12-22 · decision **D-212**
Status: **registered, not run.** Nothing below may run until Khaalis merges this pull request.

## 1. The question, and what a pass would mean

Can the engine forecast a Critical Access Hospital's next fiscal year better than "same as last year", and does
its 80% range contain the truth about 80% of the time?

- A pass grades that channel's **one-year forecast** PLAUSIBLE. Nothing else.
- **A pass says nothing about closing a service line.** That is a cause-and-effect claim, and this test never
  observes a cause (§7).
- A miss is published first and in full. No output is a finding.

## 2. Data

CMS hospital cost reports, Form 2552-10, one file per federal fiscal year in which the report period begins.
Source, size, last-modified date and sha256 for every file: `data/hospital/cost_reports_meta.json`. Mirror:
`tools/mirror_cost_reports.py`. Fields and formulas: `specs/hospital_engine_spec.yaml`.

| Known defect | What we do |
|---|---|
| **Form change.** Reports before May 2010 used Form 2552-96 | Not used. FY2010 holds a part-year of the new form, so data start in FY2011 |
| **Line change.** COVID relief got its own line (G-3 line 24.50) during the pandemic; some hospitals wrote it on free-text lines | Line 24.50 is removed from margin. Relief written elsewhere is not found and stays in |
| **Partial years** | Only periods of 350 to 380 days count. 1.7% to 4.6% of development reports each year fall outside |
| **Restatements.** CMS overwrites a report when it is settled or reopened | The file as it stands on the run date is used for inputs and outcomes alike. Its sha256 is recorded, and whether it equals the one registered here |
| **Missing filings** | Counted, never imputed (§5) |
| **Self-reported and mostly unaudited** | 76% of development reports are settled without audit, 7% with. The "truth" is what the hospital filed |
| **Blank balance sheets, zero revenue** | The channel is missing for that hospital and year |

## 3. What is held out

1. **Years:** every hospital's report beginning in federal fiscal year **2023 or 2024**. FY2025 and FY2026 are
   sealed too and are not scored in v1, because they are incomplete.
2. **Hospitals:** about 30%, chosen by a hash of the CMS number (`tools/hospital/seal.py`), at **every** year. The
   build has never read a value from them. In FY2022 that is 386 reports held out and 982 seen.

**The seal.** Sealed years were streamed through sha256 and discarded; they are not on disk. The mirror drops
held-out hospitals before writing. The loader raises an error on any sealed row, and CI tests that. Scoring needs
`UNSEAL.json`, which must name the sha256 of all seven frozen files. This is a guard against accident and a public
trail. It is not proof against intent: the files are public, and anyone can download them.

## 4. The engine and the baseline

- **Engine:** `tools/hospital/engine.py` with `params.json`, fitted on development hospitals, target years 2015 to
  2022. Nothing is refitted at scoring. FY2023 is forecast from data to FY2022, and FY2024 from data to FY2023.
- **Naive baseline:** last year's reported value, carried forward. Its interval is built the same way as the engine's.
- **Not a real-time test.** The FY2022 report for a hospital arrives months after FY2023 has begun, and may be
  restated later. Both the engine and the baseline get the same later copy.

## 5. Who is scored

A hospital counts in target year *t* if it has a full-year report beginning in *t* **and** in *t* − 1, and the channel
can be computed in both. Only those two years decide; the current CMS hospital list is not used, because it would
select survivors.

- **Closures and conversions** (including to Rural Emergency Hospital, possible since January 2023): a hospital with no
  full-year report in *t* has no outcome and is not scored. The number, and its last known margin against that of the
  scored hospitals, are published beside the result. In development years 8 to 30 hospitals a year (1% to 3%) drop out
  this way, and in two of the last three years their margin was far lower. **So the test cannot see the failures that
  matter most.**
- **Pandemic years** are in the fitting data, not excluded: removing them would make the ranges too narrow. The federal
  emergency ended on 11 May 2023, inside FY2023, so each target year is also reported alone.
- A target year is scored only if at least 90% as many full-year reports exist as in the year before.
- Outcomes are clipped to −50..50 points (margin) and 0..730 days (cash) for engine, baseline and truth alike.

## 6. The rule

Four channels, judged separately. There is no overall pass. Errors are clustered by hospital.
A channel **PASSES only if all seven hold**, over both target years together:

| # | Test | Bar |
|---|---|---|
| 1 | Mean absolute error against naive | ratio ≤ 0.97 |
| 2 | The gain is beyond chance | upper end of the 90% interval of the ratio < 1 |
| 3 | It holds in each target year | ratio < 1 in both |
| 4 | It holds for hospitals the build never saw | ratio < 1 |
| 5 | The 80% range is honest | contains the truth 75% to 85% of the time |
| 6 | The range is useful, not just wide | 80% interval score below naive's |
| 7 | No group is failed | see below |

**Groups:** state, size (operating expense under $20M, $20M to $40M, over $40M), ownership (nonprofit, government,
for-profit) and held-out against seen hospitals, all fixed from the origin year. A group **fails** if the engine is worse
than naive there, or covers less than 70%, beyond chance at a 5% error rate shared across all groups. One failing group
fails the channel. Groups under 30 hospitals are published as CANNOT TELL. The full table is published either way.

**NOT SCORED** if fewer than 300 hospitals qualify. NOT SCORED is never a pass.

## 7. What is not tested, and why

| Claim | Why there is no test |
|---|---|
| **Minutes added when a service line closes** | No public file records where residents went. The nearest substitute is births rising at the predicted next hospital. About 7 development hospitals a year stop delivering babies, so about 21 are expected nationwide in two sealed years. The test only informs where the nearest hospital by road differs from the nearest by straight line, which is a fraction of those |
| **Margin change when a service line closes** | With about 21 closures and a year-to-year margin spread of 10 to 12 points, only an effect of about 6 points or more would show |

Both are specified in `specs/hospital_engine_spec.yaml` and stay SPECULATIVE whatever this back-test says. Writing a test
here that cannot fail, or cannot tell, would be worse than none.

## 8. Can this test fail?

**Synthetic hospitals, 200 trials each** (`python3 tools/hospital/score.py --synthetic`):

| Synthetic engine | Passes | Tests that caught it every time |
|---|---|---|
| Knows the true pull and spread | 100% | — |
| Finds under half of the true pull | 100% | — |
| Good, but every hospital shifts 6 points in one year | 0% | 5, 7 |
| Copies last year | 0% | 1, 2, 3, 4, 6 |
| Sees a pull that does not exist | 0% | 1, 2, 3, 4, 7 |
| 5 points too high everywhere | 0% | 1, 2, 3, 4, 5, 6, 7 |
| Ranges half as wide as they should be | 0% | 5, 6, 7 |
| Ranges four times too wide | 0% | 5, 6 |
| Good, except 9 points off in one state | 0% | 7 |
| Good, except wrong way for small government hospitals | 0% | 6, 7 |
| Good only for hospitals it was built on | 0% | 4, 7 |

**Rehearsal on development years**, each forecast with that year left out of the fit
(`python3 tools/hospital/score.py --development`). The builder has seen these years, so this is not evidence. It shows how
often the same rule, without test 4, would have passed over the seven overlapping pairs of years:

| Channel | Pairs that would pass | Error ratio, single years | Coverage, single years |
|---|---|---|---|
| Operating margin | 3 of 7 | 0.85 to 0.95 | 67% to 89% |
| Days cash on hand | 1 of 7 | 0.92 to 1.02 | 58% to 88% |
| Acute days | 2 of 7 | 0.92 to 1.16 | 55% to 90% |
| Swing-bed days | 0 of 7 | 0.99 to 1.01 | 75% to 84% |

**Registered expectation.** Margin could go either way, and the likeliest failure is coverage. Days cash on hand and swing
days will probably miss, because last year's value is already close to the best forecast. Acute days depends on whether
2023 and 2024 were calm.

## 9. Running it

1. Khaalis merges this pull request.
2. `UNSEAL.json` is committed with the merge commit and the sha256 of the seven frozen files.
3. `python3 tools/hospital/run_backtest.py --cache DIR` runs **once**. It refuses if a frozen file changed or a result exists.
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
- **Model choice used all development years,** so §8's rehearsal flatters the engine.

## 11. Amendments

None.

---

*RuralSim is built by the team behind Get Rural America Done.*
*Simulated, screening-grade results with assumed parameters. Decision support, not a finding.*
