# Competitive parity: the free Texas county screen (D-128)

What a rural Texas county can get today, against the free screen at `/screen`. Every row cites its
source. Pages were read 2026-12-19 unless stated. Where a fact could not be checked, the cell says
so. No price on this page is RuralSim's; no RuralSim price changes here (D-404, D-411).

## The question each tool answers

| Tool | Answers | Who pays, what it costs | Source |
|---|---|---|---|
| **RuralSim screen** | What does a proposed data center of N MW mean for each taxing unit in this county, under the agreements this county has already granted, and what do its wires companies' tariffs say about grid cost exposure? | Free, no account. Code Apache-2.0, results CC BY 4.0. | This repo: `site/screen.html`, D-123 to D-128 |
| **Dimetrics** data-center tax impact | What a data center would pay a county per year | Not stated on the page (a "Pricing" link shows no price) | https://www.dimetrics.ai/datacenter-tax-impact · https://www.dimetrics.ai/datacenter-tax-impact/hamilton-county-ks |
| **Impact DataSource** | Economic and fiscal impact of a specific project, usually filed by or for the applicant | Subscription "tied to population size and complexity of the region covered"; "Contact us for a quote"; no price published | https://impactdatasource.com/pricing |
| **IMPLAN** | Input-output multipliers (jobs, output, tax) for construction and operation | "Request pricing"; no price published | https://implan.com/solutions/use-cases/data-centers/ |
| **ClearGov** | The county's own budget book, capital plan and transparency pages | Santa Fe County NM: $30,720 a year plus $7,200 setup, via BuyBoard #692-23. Sedgwick County KS, capital planning module: $19,950 a year | https://www.santafecountynm.gov/documents/sunshine_contracts/SF_Agreement_2023-0261-FIN_-_ClearGov.pdf · https://www.sedgwickcounty.org/media/61166/21-0070bt.pdf |
| **OpenGov** | Budgeting and planning, permitting, procurement | Not found. OpenGov is a Texas DIR vendor, but the contract list did not render and no price was read | https://dir.texas.gov/contracts/vendors/opengov-inc |
| **Tyler Priority Based Budgeting** (ResourceX, bought by Tyler in 2023) | Which county programs the budget funds, ranked by priority | Not found | https://www.businesswire.com/news/home/20231030164735/en/Tyler-Technologies-Acquires-ResourceX |
| **Scotty Gov** | Analysis of government budget data | Individual Enterprise $1,000/mo; Enterprise Unlimited $5,000/mo for up to 10 users. That is $12,000–$60,000 a year. Lower credit tiers $0–$250/mo | https://myscottygov.com/ |

The budget platforms (ClearGov, OpenGov, Tyler PBB, Scotty Gov) model the county's budget, not a
proposed project. They are compared here because a county pays for them out of the same budget.
RuralSim does not build a budget workflow; it aims to plug into the ones counties already use.

## Feature by feature, for a project decision

"—" means the source shows no such feature. "Not checked" means the source was not read closely enough to say.

| Capability | RuralSim screen | Dimetrics | Developer study (Impact DataSource, IMPLAN-based) | Budget SaaS |
|---|---|---|---|---|
| Covers all 168 rural Texas counties (RUCC 4–9) | Yes | Not checked. Stated coverage: "every county with an active datacenter moratorium, plus the largest county areas by local revenue" | One project at a time | Only the subscribing county |
| Output form | Exact lower and upper bounds over a stated assumption box; never one figure (D-431) | One headline per county (Hamilton Co. KS: "≈ $9.5M a year"), described as an "observed floor" | Point estimates, typically | — |
| Assumptions shown | Every interval, with its source file and hash (`fiscal_assumed.yaml`) | Yes: $11M/MW facility, $30M/MW GPUs and IT, 0% abatement default | Not checked | — |
| Revenue per taxing unit (county, school, city, each special district) | Yes: 1,972 units with a 2025 rate | Not shown per unit; compared against "school, police, fire, and parks budgets" | Not checked | — |
| Agreements this county already granted (Ch. 312, 313, 380/381, JETI) | Yes: counts, and each Ch. 312 schedule applied as a precedent bound | Not stated as an input | Not checked | — |
| Abatement as a live input | Yes: share and years | Default 0% | Varies by study | — |
| Electric utilities and wires tariffs | Yes: every utility from EIA-861 2024; TDU tariffs and dockets; bill effect per $100M of grid capital | Electricity is modeled as MW × 8,760 h × PUE 1.25 × the state's EIA industrial price. "Local utility franchise fees are out of scope" | Not checked | — |
| Side-by-side compare | Up to 3 counties, same inputs | Not checked | — | — |
| State in the URL, shareable | Yes | Not checked | — | Not checked |
| Exports | CSV, print/PDF | Not checked | PDF report | Varies |
| Method and code public | Yes; JS port tested against Python to the cent in CI | Not checked | Proprietary model | Proprietary |
| Publishes its own misses | Physics back-test v3 registered before any run (D-126); the fiscal back-test is next (step 8) | — | — | — |

## Where the screen is weaker, plainly

- **No net fiscal figure.** It gives revenue bounds only. Service costs are not modeled (D-406). A developer study usually gives a net figure. Some officials want one number. The screen gives none by design.
- **No jobs or multiplier figures.** IMPLAN-based studies give them. RuralSim will not build an input-output model; the plan is to export its assumptions as inputs for the county's own economist.
- **No parcel.** Which taxing units cover a site is not public without parcel data, so the site rate is an interval from the county plus the lowest school district to every unit that could apply.
- **SPECULATIVE until the fiscal back-test passes** (step 8, Baker Institute counties).
- **The budget platforms' job is not done at all**, and the screen does not try.

## Not verified

Dimetrics's price, and whether it covers small rural Texas counties. OpenGov's and Tyler PBB's prices. Whether the
Santa Fe ClearGov contract was renewed after May 2026. What a county pays a consultant for an independent fiscal
study (no published price found).

Measure this page is meant to move: counties served by the free screen (168 rural Texas counties, from 0), at a
county's cost of $0 against $12,000–$60,000 a year for budget SaaS that does not answer the project question.
