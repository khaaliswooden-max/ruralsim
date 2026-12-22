# Independent review of the hospital back-test, before registration

2026-12-22. A fresh agent that had not written the pre-registration was asked to break it, using development and synthetic data only.
It reviewed an earlier draft with seven tests (commit `6f9722c`). It is the same kind of AI model as the author, so shared blind
spots are likely. **The fixes below were checked by the author, not attacked again by the reviewer.**

| # | What it found | What was done |
|---|---|---|
| 1 | A margin pass was mostly return to the hospital's own average. A one-line rule came within about 1% of the engine | New test 5: beat that rule beyond chance. §1 says what a margin pass would mean |
| 2 | A failed download could leave one year, and one year could pass | A bad file stops the run. Both years are required |
| 3 | Two years with opposite coverage errors could average to a pass | New tests 7 and 8: coverage by year, and for steady and volatile hospitals |
| 4 | Blanking counts of 1 to 10 before scoring let the outcome choose who is scored | Blanked only in the published file |
| 5 | The decision record, the pre-registration and the mirror were not frozen; the run left no start record | Nine files frozen. The unseal record names the merge commit. Every start is logged |
| 6 | "Beyond chance" ignores shocks that hit all hospitals in a year | Not fixable with two years. Disclosed under §6 |
| 7 | A shared 3-point surprise fails a perfect engine | Kept, because the range is part of the claim. Disclosed in §8 |
| 8 | The group test misses an engine 3 points off in one state | Kept. Disclosed in §8 |
| 9 | COVID relief sits on other lines at up to 100 development hospitals a year | Disclosed in §2 |
| 10 | Intensive-care days and other expense are outside the definitions; some cash is negative | Disclosed in §2 and the spec |
| 11 | The service-line formula gave dollars but was called margin | Spec corrected |
| 12 | Two numbers in the draft were wrong: the yearly margin spread, and what dropped-out hospitals had filed | Corrected in §5 and §7 |

It tried and failed to break: reproduction of the fit, leakage of later years into a forecast, the clipping, engines with no
skill, and the scoring run end to end on development years.
