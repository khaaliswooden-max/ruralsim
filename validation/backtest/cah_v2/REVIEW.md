# Independent review of hospital back-test v2, before registration

2026-12-23. A fresh agent that had not written the pre-registration was asked to break it, using open years and synthetic data only. It ran both looks
end to end on fiscal 2023 and 2024 in a copy. It is the same kind of AI model as the author, so shared blind spots are likely.
**The fixes were checked by the author, who reran both looks and each attack below that touches the runner. The reviewer has not attacked the final version.**

| # | What it found | What was done |
|---|---|---|
| 1 | The unseal record vouched for itself: change the rule after the merge, write new hashes, and the run went ahead | The runner compares every frozen file with the merge commit |
| 2 | v1 files that define margin and days, and the data panel, were not frozen | Fourteen files frozen, up from eight |
| 3 | The second look crashed if only its own year was unsealed | Every year needed is checked first. §8 says to name both |
| 4 | The 2026 forecasts and the first result could be edited between looks | Refused if either file was touched by more than one commit |
| 5 | "Runs once" and the deadlines were not enforced, and "check" let someone choose the day | A start blocks another. Deadlines are in the code. Counting and scoring are one command |
| 6 | The engine could not be told apart from 90% one-line rule plus 10% state median, outside 2021 | That state rule is now a bar. The engine was given payer, volume and staffing inputs |
| 7 | A one-line rule plus 0.25 to 2 points passed on 2023 and 2024, because every hospital rose | New test 8 removes shared yearly error. What still slips through is in §5 |
| 8 | The synthetic table hid effect sizes, and the small-edge engine failed on its ranges, not its edge | Sizes stated, ranges corrected, a lucky-drift engine added |
| 9 | Falls of 2% to 5% in acute days would all pass | §1 says so |
| 10 | The margin trend rule equals last year's value | Dropped as a separate bar, and said so |
| 11 | Hospitals that file late get no 2026 forecast and were not counted | Counted and published |
| 12 | Three wrong or loose numbers in the text | Corrected |

Held up: no future data in any forecast or rehearsal; the first look cannot make a pass easier; the scores match an independent calculation.
