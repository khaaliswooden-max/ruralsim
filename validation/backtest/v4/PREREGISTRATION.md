# Back-test v4 pre-registration: cooling water at metro Meta campuses

Registered 2027-01-01 · decision **D-233** · status: **registered, not run.** It takes effect when it is merged. It runs once, after the merge.

No engine output has been computed for any site below.

## 1. The question

The engine forecasts how much water a data center draws from its electricity use, its cooling design and the local weather. Is that forecast right at real sites?

Back-test v2 asked this at two rural Meta sites and missed at both. In Crook County, Oregon the seeded engine was 4 to 15 times too low. Back-test v3 rebuilt the water output as an interval but has no sites, because a search on 2027-01-01 found no new rural site with a public water record. v4 tests the same interval at metro sites, where records exist.

## 2. What a pass would and would not show about rural counties

**A pass would show** that the interval held for large Meta campuses cooled by outside air and evaporation, in six states, given the electricity they actually used. The physics has no population input: the same building in the same weather draws the same water in a metro or a rural county. So a pass is evidence about that one step wherever the same design is built.

**A pass would not show:**
- **That a rural water system can supply it.** Share of county supply, wells, aquifers, stream low flow, pipe capacity and price are separate outputs. None is tested here.
- **That it works for other owners or designs.** Every site belongs to one company. Cooling towers, dry coolers and closed-loop liquid cooling are not tested.
- **That a forecast made before construction is right.** The test uses the electricity each site really used. A county deciding on a proposal has only the developer's number.
- **Peak-day demand,** which is often what strains a small system. Only annual totals are public.
- **That v2's rural misses are resolved.** They stand.

**The grade for rural counties does not change on a pass.** Water on every public or rural run stays SPECULATIVE. Changing that still needs three rural sites with water records.

**A miss does count against rural use.** If the interval fails where its inputs are best known, there is no reason to trust it where they are not.

## 3. Sites

All ten US Meta campuses that are not in v1 or v2 and have at least two years of water figures were considered. All ten are in metro counties (USDA rural-urban codes 1 and 2, 2023). Kansas City and Mesa have one partial year each and are left out. New Albany (Licking County, Ohio) was used in v1. Prineville and Forest City were used in v2.

### Scored: a dated source names the site and its cooling

| ID | Site | County (FIPS) | Source for the cooling design | Years |
|---|---|---|---|---|
| V4-01 | Fort Worth, TX | Tarrant (48439) | "outdoor and direct evaporative cooling systems" [C1, 2018] | 2020–2024 |
| V4-02 | Papillion, NE | Sarpy (31153) | "outdoor air and direct evaporative cooling systems" [C2, 2017, plan] | 2020–2024 |
| V4-03 | Eagle Mountain, UT | Utah (49049) | "a direct evaporative system" [C3, 2021] | 2021–2024 |
| V4-04 | Altoona, IA | Polk (19153) | "cooled by 100% outside air" [C4, 2014]; the same outdoor-air system as Meta's other sites [C5, 2013] | 2020–2024 |
| V4-05 | Los Lunas, NM | Valencia (35061) | Pilot site for a humidity change to Meta's "direct evaporative cooling design" [C6, 2022] | 2020–2024 |
| V4-06 | Stanton Springs, GA | Newton (13217) | "cooled using outdoor air" [C7, 2018, plan] | 2021–2024 |

V4-04, V4-05 and V4-06 rest on weaker wording: no source says "evaporative" about the building itself. They are scored because Meta describes its outside-air design as evaporative [C6, C8]. §6 requires a pass among the three sites with explicit wording, so the weaker three cannot carry the result.

### Not scored: no source found that names the cooling design

DeKalb, IL (17037), Gallatin, TN (47165), Henrico, VA (51087) and Huntsville, AL (01089). Meta says it uses an indirect system at some sites and has not said which, so the usual design cannot be assumed. A site moves to the scored list only if a dated source naming its design is added **before** the first run. Its years then count from the first year with an average load of at least 10 MW.

### Tribal land

Valencia County contains tribal land. Under D-420 the run covers the campus only, produces nothing about tribal land or people, and says so.

## 4. Observations

From Meta's 2025 Environmental Data Index [M1]: electricity (p. F) and water withdrawal (p. I) by site. Water is in megaliters, electricity in MWh.

| ID | | 2020 | 2021 | 2022 | 2023 | 2024 |
|---|---|---|---|---|---|---|
| V4-01 | Water | 300 | 254 | 346 | 404 | 311 |
| | Electricity | 941,000 | 1,014,447 | 959,419 | 1,029,570 | 1,109,004 |
| V4-02 | Water | 108 | 106 | 101 | 123 | 142 |
| | Electricity | 519,000 | 736,810 | 1,007,635 | 1,148,091 | 1,258,239 |
| V4-03 | Water | – | 58 | 89 | 87 | 133 |
| | Electricity | – | 229,946 | 504,049 | 787,740 | 1,115,619 |
| V4-04 | Water | 151 | 140 | 199 | 173 | 242 |
| | Electricity | 980,000 | 950,705 | 1,043,606 | 1,243,306 | 1,585,392 |
| V4-05 | Water | 140 | 153 | 161 | 283 | 252 |
| | Electricity | 571,000 | 717,932 | 929,488 | 1,110,100 | 1,143,067 |
| V4-06 | Water | – | 105 | 77 | 61 | 146 |
| | Electricity | – | 215,279 | 636,266 | 968,565 | 1,184,380 |

That is 28 site-years. The 2024 figures exclude 1,019 megaliters of construction water across Meta's sites [M1, footnote 6].

## 5. The run

1. **Engine.** Frozen at the commit that registers v4. `sites.yaml` lists the SHA-256 of each file the water output uses, and the runner stops if any differs.
2. **Output.** `physics_exact.water(...).model_box.annual_withdrawal_m3`, low and high.
3. **Cooling.** `adiabatic_hybrid`, by v3 §5.3's mapping, unchanged.
4. **Load.** The site's heat is fixed to its reported electricity for the year: IT load is the reported MWh divided by 8,766 hours, with PUE and load factor both held at 1. Meta reports whole-facility electricity, so the engine's assumed ranges for those two would only widen the interval and make a pass easier.
5. **Weather.** The engine's own 1991–2020 daily record for the county, not the weather of the scored year. This is what a real forecast would use.
6. **Also reported, never scored:** the physical envelope, and the county supply and low-flow shares.

## 6. Pass bar

- **Year:** passes if reported withdrawal is inside [low, high].
- **Site:** passes if at least 70% of its years pass (v3's bar). That is 4 of 5, or 3 of 4.
- **Test:** passes if **all three** hold:
  1. At least 5 of the 6 scored sites pass. If sites are added before the run, at most one may miss.
  2. At least 2 of V4-01, V4-02 and V4-03 pass.
  3. The engine beats a one-line rule (§7).

A pass earns PLAUSIBLE for this statement only: *annual water withdrawal at large Meta campuses cooled by outside air and evaporation, given their actual electricity use.* A miss leaves the grade SPECULATIVE. Misses are published first, with the direction and size.

## 7. The one-line rule it must beat

A wide interval can pass without knowing anything. With the load fixed, the engine's high end is at least 3.1 times its low end, from two assumed ranges alone: the share of heat evaporated (0.2 to 0.5) and the cycles of concentration (3 to 6). The hospital back-test showed the same risk, where a simple trend did as well as the model.

The simple rule uses no weather and no physics. Take total withdrawal divided by total electricity at the two v2 sites, 2014–2020. Multiply by each v4 site-year's electricity. Put an interval around it with the same high-to-low ratio as the engine's for that site-year, centered on the geometric mean.

The engine must get **more site-years right** than this rule, over the scored sites. A tie is a miss. If the engine's low end is zero, the ratio has no limit and the rule is counted right for that year: an interval that starts at zero earns no credit over the rule.

## 8. Changes and freeze

Before the first run, changes may only add a dated cooling source, or correct a fact. No bar, formula, mapping or year rule may change. After the first run v4 is frozen and is never rerun or tuned. Any later engine change needs new sites.

## 9. Known weaknesses

1. **The author has seen every water figure above** and v2's results. The sites could not be picked blind. The protections are that the cooling mapping and the 70% bar predate v4, the engine is unchanged, and all ten sites are listed whether scored or not.
2. **One owner.** The sites share engineers, controls and a reporting method, so six sites are fewer than six independent tests.
3. **Years at one site are not independent.**
4. **Reported withdrawal is for the whole site.** It can include offices, irrigation and humidification. The engine models cooling only, and humidification in dry winter air is missing from it.
5. **The water figures are the company's own.** They have not been checked against utility bills.
6. **Campuses changed while they were measured.** New buildings opened during 2020–2024, and a design named in 2014 or 2017 may not describe every building on the campus in 2024.
7. **Newton County was a candidate in the original v1 brief.** It was never run.

## 10. How it runs

`tools/run_v4.py` runs and scores in one step. It was merged with this registration, so the scoring was fixed before any output existed.

    python -m validation.backtest.v4.tools.run_v4

It refuses to run if the registration is not on `main`, if a frozen engine file has changed, if the data host is not `https://data.ruralsim.io`, or if a result already exists. It writes `RESULTS.json`, whatever the result. The engine's back-test gate now refuses ordinary runs on all ten counties.

## Sources

- **M1** Meta, 2025 Environmental Data Index: https://sustainability.atmeta.com/asset/2025-environmental-data-index
- **C1** Dallas Innovates, 2018-10-19: https://dallasinnovates.com/efficiency-sustainability-drive-massive-facebook-fort-worth-data-center/
- **C2** Data Center Knowledge, 2017-04-04, quoting Meta's Tom Furlong: https://www.datacenterknowledge.com/hyperscalers/facebook-to-build-data-center-in-clean-energy-friendly-nebraska
- **C3** Meta, 2021-08-19: https://tech.facebook.com/engineering/2021/8/eagle-mountain-data-center
- **C4** Meta, 2014-11-14: https://about.fb.com/news/2014/11/facebooks-altoona-data-center-is-now-online/
- **C5** Meta, 2013-04-23: https://about.fb.com/news/2013/04/a-new-data-center-for-iowa/
- **C6** Meta, "Expanding the Operating Envelope" (undated; posted 2022-02): https://sustainability.atmeta.com/wp-content/uploads/2022/02/Public-Water-Reporting_Expanding-the-Operating-Envelope.pdf
- **C7** Office of Georgia Governor Nathan Deal, 2018-03-07: https://nathandeal.georgia.gov/press-releases/2018-03-07/deal-facebook-invest-750-million-stanton-springs-data-center
- **C8** Meta Engineering, 2024-09-10: https://engineering.fb.com/2024/09/10/data-center-engineering/simulator-based-reinforcement-learning-for-data-center-cooling-optimization/

---

*RuralSim is a free, open-source county simulation.*
*Simulated, screening-grade results with assumed parameters. Decision support, not a finding.*
