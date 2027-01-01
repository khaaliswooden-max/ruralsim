# Back-test v4 results: cooling water at metro Meta campuses

Run once on 2027-01-01 from registration commit `1c476d6` (D-233). Results decision: D-234. Frozen, never rerun.

**Verdict: PASS.** 6 of 6 sites and 27 of 28 site-years. The one-line rule got 22 of 28.

## The miss

**Stanton Springs, Georgia, 2023: the engine was too high.** Reported withdrawal was 61,000 m³. The engine's low end was 94,728 m³, 55% above it. Reported water there fell from 2021 to 2023 while electricity rose 4.5 times. The engine has no mechanism for that.

## How much this is worth

- **The intervals are wide.** The high end is 4.8 to 9.6 times the low end. The engine got the range right, not the number.
- **The lead over the one-line rule is five site-years, all at two sites:** three at Papillion and two at Stanton Springs. At the other four sites the rule was right every year too. Years at one site are not independent, so this is thin evidence that the weather physics adds skill.
- **The one-line rule was built from v2's two sites,** which used more water per unit of electricity than most of these. That made it easier to beat.
- **The author had seen the water figures before writing the test,** and every site belongs to one company.

## What it does not show

The grade is PLAUSIBLE for one statement: *annual water withdrawal at large Meta campuses cooled by outside air and evaporation, given their actual electricity use.* It says nothing about whether a rural water system can supply a data center, about cooling towers, dry or closed-loop cooling, about other owners, about peak days, or about a forecast made before the electricity use is known. v2's two rural misses stand. **Water on every public and rural run stays SPECULATIVE.**

Four campuses were not scored, because no source was found that names their cooling design: DeKalb IL, Gallatin TN, Henrico VA and Huntsville AL.

## Every site-year

Cubic meters per year.

| Site | Year | Reported | Engine low | Engine high | Engine | One-line rule |
|---|---|---|---|---|---|---|
| Fort Worth | 2020 | 300,000 | 115,486 | 554,110 | right | right |
| Fort Worth | 2021 | 254,000 | 124,500 | 597,359 | right | right |
| Fort Worth | 2022 | 346,000 | 117,747 | 564,956 | right | right |
| Fort Worth | 2023 | 404,000 | 126,356 | 606,265 | right | right |
| Fort Worth | 2024 | 311,000 | 136,105 | 653,040 | right | right |
| Papillion | 2020 | 108,000 | 27,792 | 197,431 | right | right |
| Papillion | 2021 | 106,000 | 39,455 | 280,288 | right | right |
| Papillion | 2022 | 101,000 | 53,957 | 383,312 | right | wrong |
| Papillion | 2023 | 123,000 | 61,479 | 436,742 | right | wrong |
| Papillion | 2024 | 142,000 | 67,377 | 478,643 | right | wrong |
| Eagle Mountain | 2021 | 58,000 | 7,218 | 69,308 | right | right |
| Eagle Mountain | 2022 | 89,000 | 15,822 | 151,926 | right | right |
| Eagle Mountain | 2023 | 87,000 | 24,727 | 237,434 | right | right |
| Eagle Mountain | 2024 | 133,000 | 35,019 | 336,260 | right | right |
| Altoona | 2020 | 151,000 | 40,721 | 354,479 | right | right |
| Altoona | 2021 | 140,000 | 39,504 | 343,883 | right | right |
| Altoona | 2022 | 199,000 | 43,364 | 377,486 | right | right |
| Altoona | 2023 | 173,000 | 51,662 | 449,721 | right | right |
| Altoona | 2024 | 242,000 | 65,877 | 573,458 | right | right |
| Los Lunas | 2020 | 140,000 | 41,503 | 252,621 | right | right |
| Los Lunas | 2021 | 153,000 | 52,182 | 317,626 | right | right |
| Los Lunas | 2022 | 161,000 | 67,559 | 411,222 | right | right |
| Los Lunas | 2023 | 283,000 | 80,687 | 491,128 | right | right |
| Los Lunas | 2024 | 252,000 | 83,083 | 505,714 | right | right |
| Stanton Springs | 2021 | 105,000 | 21,055 | 114,911 | right | right |
| Stanton Springs | 2022 | 77,000 | 62,228 | 339,624 | right | wrong |
| Stanton Springs | 2023 | 61,000 | 94,728 | 516,997 | **too high** | wrong |
| Stanton Springs | 2024 | 146,000 | 115,835 | 632,194 | right | wrong |

---

*RuralSim is a free, open-source county simulation.*
*Simulated, screening-grade results with assumed parameters. Decision support, not a finding.*
