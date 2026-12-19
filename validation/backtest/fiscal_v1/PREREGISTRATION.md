# Fiscal back-test v1 pre-registration: fiscal_exact against certified appraisal rolls

Build step 8 · version 1.0 · registered 2026-12-19 · decision **D-130**
Status: **registered, not run. No observed value has been obtained (§3).** Nothing here changes the grade of any output. Every fiscal output stays SPECULATIVE until this test passes.

## 1. What this can and cannot do

- It tests one thing: whether `fiscal_exact`'s taxable-value interval V(t), built from a facility's MW and the assumption box in `params/fiscal_assumed.yaml`, contains the value a Texas appraisal district actually certified for that facility, before and after any abatement or limitation on record.
- A pass grades the fiscal value channel PLAUSIBLE for v1's sites only. Public screens and briefs stay SPECULATIVE.
- It does not test service costs, a net figure (D-406), jobs, or sales-tax exemptions. None of those is modelled.
- **Calculus removes sampling noise, not ignorance of the inputs** (LIMITS §8). A miss means the box is too narrow or the equations are wrong; both are worth knowing.

## 2. Where the sites come from

Khaalis's build prompt (2026-12-19) names the Baker Institute paper: Diamond, Beebe and Phillips, *How the Data Center Boom Affects the Texas Tax Base*, working paper, Rice University's Baker Institute, 2026-10-07 (https://doi.org/10.25613/VYB0-BT53). It was read for this registration on 2026-12-19.

**The paper has no county-level table.** It links appraisal-district accounts to facilities statewide (Table 6: market value $39.79B, taxable $32.18B, taxable 80.9% of market). It names five counties and gives no county figure for any of them:
- Taylor, Ellis and Milam, where the largest market-minus-taxable differences are "concentrated";
- Armstrong and Haskell, as locations of Google campuses announced in November 2025.

Under rule 3.1 only **Milam (48331, RUCC 6)** and **Haskell (48207, RUCC 8)** are eligible. Taylor, Ellis and Armstrong have metro RUCC 2023 codes (1–3) and are recorded here as excluded.

Two counties are not enough (§7 needs at least 3 facilities in at least 2 counties). The site amendment (§9) may add facilities in other rural Texas counties under the same rules. It must list every candidate examined, and why each was kept or dropped.

## 3. Site rules

1. **Rural at T0.** Nonmetro in RUCC 2023 (code 4–9): one of the 168 counties of the free screen (D-128).
2. **A built facility** with a certified appraisal-roll value for at least one tax year after construction began.
3. **A dated primary record for each input and each observed value.** Inputs: IT MW (operator, utility, ERCOT or PUC filing; the paper's Aterio records do not qualify because they are not public), construction start, in-service year. Observed values: the appraisal district's certified roll or the account's appraisal record (market and taxable value, by taxing unit, by year), obtained from the district's public records or by a Public Information Act request. Press coverage alone does not qualify.
4. **Any registered agreement** for the facility (Chapter 312, 313 or JETI) is taken from the Comptroller's registries (D-125) or the agreement itself.
5. **Picked before outputs are seen.** No `fiscal_exact` output at a candidate facility's MW may be computed before the site amendment is merged. (The public screen shows every county at a 100 MW example; that is not the facility's MW and is not an output for it. See §11.)
6. **Held out from fitting.** `fiscal_assumed.yaml` may not change between this registration and the run.

## 4. What the engine may know

The facility's IT MW interval and stated investment if disclosed (input order of D-124: stated investment first, else MW × the capex interval), the year construction began, the year in service, the county's 2025 LR-14 rates, and the registered agreement's schedule if any. It may not know any appraised or taxable value.

## 5. Outputs compared

One frozen engine commit, named in the run-plan amendment. The deterministic module draws nothing; there are no seeds.

- **F1 · value:** for each account-year t, `fiscal_exact` V(t) [low, high] with no abatement, against the certified **market** value.
- **F2 · taxable after agreements:** for each taxing unit and year, the bound with the registered schedule applied (`precedent_bounds` with the facility's own schedule; `jeti_bounds` for a JETI limitation), against the certified **taxable** value for that unit.
- **F3 · rate join (a data check, not a model test):** observed taxable value × the unit's adopted rate against the levy the unit reports, within $1 per $100,000. A failure means the LR-14 join is wrong, and it blocks scoring of that unit.

## 6. Pass bars

PASS, MISS or NOT SCORED. NOT SCORED is never a pass.

- **F1 PASS** for a facility: the certified market value lies inside [low, high] in at least 70% of its account-years, and no year misses by more than a factor of 2 on either side.
- **F2 PASS** for a facility: the same rule, per taxing unit-year, against certified taxable value.
- A year with construction partly complete on January 1 is scored only if the record states the share complete; otherwise it is NOT SCORED.
- Misses are reported first, each with its side (below or above) and its ratio to the nearer bound.

## 7. Grading

- **F1 PLAUSIBLE** requires at least 3 facilities in at least 2 counties scored, at least 3 passes and at most 1 miss.
- **F2 PLAUSIBLE** requires the same, counting only facilities with a registered agreement.
- If fewer facilities can be documented, the channel is "not gradable", and that is the result that gets published.
- A pass grades the value channel only. The screen's revenue figures are value × rate, so they would inherit the grade for v1's sites. The D-406 ban on a net figure is untouched.

## 8. Amendments and freeze

- **Before the first run**, amendments may only: name the sites (one amendment, §9); fill fields from dated primary records; correct facts; map field names; record the run plan and frozen commit.
- No bar, formula or grading rule may change.
- **After the first run**, v1 is frozen. A further change needs v2 on new held-out facilities.

## 9. Known weaknesses

1. **Observed values are hard to get from here.** Appraisal-district sites are not on the build environment's allowed hosts (2026-12-19), the Baker Institute site was refused by the proxy, and the paper's linked dataset is not public. A Public Information Act request to a district is an outside action: it is proposed to Khaalis first and never sent unasked.
2. **MW is often undisclosed.** Many facilities announce investment, not MW. Rule 4 then uses the stated investment, which narrows the box; that has to be stated in the amendment.
3. **Agreements may be off-registry** (a city Chapter 380 deal, for example). F2 then cannot be scored for that unit.
4. **Appraisal practice varies by district** (cost vs. income approach, equipment schedules). The box in `fiscal_assumed.yaml` brackets it by assumption; this test is how that assumption gets checked.

## 10. Requests

**To Khaalis:**
- Either allow the appraisal districts' public-record hosts for Milam and Haskell in the build environment, or approve Public Information Act requests to the Milam and Haskell appraisal districts for the certified 2024–2026 roll records of the data-center accounts. Nothing has been sent.
- Name any other rural Texas county with a built data center you know of. It joins as a candidate under §3.

**To the engine:** a small runner, `validation/backtest/fiscal_v1/run.py`, that reads the site amendment and writes per-year PASS/MISS rows. It will not be written until the sites are fixed, so that no output is seen early.

## 11. What the author knew when writing this

- The Baker paper as summarized in §2, read 2026-12-19.
- The screen data for all 168 counties (D-128), including Milam and Haskell at the 100 MW example: Milam's registry counts are 7 Chapter 312, 14 Chapter 313, 0 JETI; Haskell's are 0, 13, 0. Which of those agreements, if any, covers a data center was **not** examined.
- No facility MW, no appraised value and no facility-level output for any candidate.

## 12. Amendment and status log

**D-130 (2026-12-19), registered.** Not run.

---

*RuralSim is built by the team behind Get Rural America Done.*
*Simulated, screening-grade results with assumed parameters. Decision support, not a finding.*
