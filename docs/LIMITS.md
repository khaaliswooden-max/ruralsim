# RuralSim — LIMITS

What this system is, what it is not, and where every shortcut lives.
Read this before trusting any number the world model produces.

## 1. What the world is

A **synthetic, physically grounded test environment** for stress-testing software,
hardware, robotics, and energy-compute infrastructure before real deployment. It is
built from observed public datasets wherever the network allowed, and every value
carries a provenance tag: `observed | derived | calibrated | assumed | hypothetical`.

It is **not** a digital twin of record. It is not updated in real time. It must never
be cited as authoritative about any real place, person, or parcel.

## 2. Hard limits (by design, non-negotiable)

- **No real people.** All persons, households, and agents are synthetic. No
  address-level records are collected, stored, or emitted. The finest resolution is
  the Census tract/block-group aggregate.
- **Election/party variables are read-only governance context.** They never enter the
  RQLI objective, any optimizer, or any agent targeting rule. Enforced in code
  (denylist `political_variables_excluded`, D-007), not by convention.
- **Tribal data sovereignty is a constraint, not a theme.** Tribal lands are marked as
  jurisdiction; no proxy modeling of tribal populations or assets without an explicit
  `assumed` label; tribal data is included only where the holding agency publishes it
  for public use.
- **Robotics-with-humans experiments are simulation-only**, with safety-incident
  logging; nothing here certifies a machine for operation near people.
- **No intervention relocates or removes residents.** Recommendations are decision
  support only: they require community consent, engineering review, and regulatory
  approval before any real-world action.
- **Nothing is invented and presented as real.** Where a source was unreachable, the
  layer is absent (D-013 flood), substituted with a documented stand-in (D-010
  climate, D-011 land cover), or flagged (D-015 water-system locations) — never
  silently fabricated.

## 3. Known data gaps and degradations (as of 2026-11-11)

| Layer | Limitation | Tag |
|---|---|---|
| Flood hazard | **Absent.** FEMA NFHL unreachable from the build network. Flood experiments are blocked, not approximated (D-013) | — |
| Schools | OSM `amenity=school` interim; NCES EDGE blocked; completeness unknown, likely partial in rural counties (D-014) | observed (partial) |
| Transmission | OSM `power=line`; EIA Atlas REST deferred. **Distribution feeders are not public anywhere** — synthesized at experiment time | observed / assumed |
| Water systems | EPA SDWIS has no coordinates; systems whose served town has no OSM place match are **listed but unplaced** (28/37 in 31173, 35/38 in 16081) (D-015) | observed attrs, derived position |
| Terrain | All five pilots refetched at full 1/3 arc-second (~10 m) after the D-024 window-crop repair; the 1″ PC fallback (D-021) remains in code for future builds | observed |
| Land cover | CDL (crop-focused) doubles as land cover; non-ag classes coarse (D-011). CropScape outage forced Planetary Computer CDL ≤2021 for later pilots (D-017) | observed |
| Greenery and lakes in the viewer | Terrain colour is CDL folded to ten classes at 60 m with a 3 × 3 majority filter: single fields and hedgerows under ~100 m disappear, and forest, shrub and wetland are CDL's less accurate classes. Lakes are NHD waterbodies of 2 ha or more; smaller ponds and marshes show only as land-cover colour. **Alaska and Hawaii have no CDL** and keep elevation colours. The Chautauqua KS pilot's 2021 CDL covers only the county's western half (Planetary Computer tile gap) until it is refetched from the 2025 R2 copy (D-068) | observed (classified) |
| Climate | NOAA nClimDiv county-average monthly normals 1991–2020 for counties built after D-029 (no snowfall or wind columns); the five pilots and Connecticut/DC keep Open-Meteo ERA5 at the county centroid (D-010). Context layer, not engineering design values | observed |
| Building heights | Inferred from footprint class per manifest rule, not measured | derived |
| Roads | OSM; TIGER cross-check deferred (Census www2 blocked) | observed |
| 2024 election context | Provisional vintage; fenced per §2 | observed, read-only |

## 4. Validation limits

- Validation compares **world vs source dataset** (counts, areas, terrain ranges,
  population series). It does not and cannot certify that the source dataset itself is
  correct, current, or complete.
- Validation must cover **spatial coverage**, not only value statistics: a DEM cropped
  at a tile boundary passed elevation min/max checks while missing half the county
  (D-024, caught by render review 2026-11-12). The validator now checks terrain
  coverage of the county polygon (≥99%); the same principle applies to any layer —
  a PASS on statistics alone is not evidence of complete spatial extent.
- OSM completeness varies by region and theme; a PASS against an OSM baseline inherits
  OSM's own gaps. Where a manifest floor exists (buildings ≥80% of housing units) it is
  checked; where none exists, counts are reported INFO with no threshold.
- A mismatch >5% is a FLAG, not a silent fix. Flags ship in the validation sheet with
  the same prominence as passes. Negative results (e.g., zero rail, zero water towers)
  are reported, not suppressed.
- RQLI is reported as a distribution (p10/p50/p90/mean + worst-off decile), never as a
  mean alone. Any run that collapses it to a single number is invalid.

## 5. Compute and reproducibility limits

- The sandbox `/mnt` mount intermittently drops freshly written files (observed
  2026-11-11, D-019). Builds verify expected outputs per step and retry; a green build
  means outputs verified at build time, not a guarantee about later mount state.
- Remote APIs used by the fetchers (TNM, Geofabrik downloads, CropScape, Envirofacts,
  Open-Meteo, Planetary Computer, ArcGIS REST) are outside our control. Outages are
  handled by documented fallback, absence, or retry — never by silent substitution.
- One-command rebuild reproduces the *pipeline*; exact bytes can differ when upstream
  data changes between runs. Vintages are recorded per layer in `_meta.json`.

## 6. What would invalidate a result

Each assumption carries an "invalidated by" clause in DECISIONS.md. The big ones:
access to NOAA/NCEI (climate), mrlc.gov NLCD (land cover), FEMA NFHL (flood),
NCES EDGE (schools), a tribal-data-sharing agreement (tribal layers beyond public
agency publications), and paid utility interconnection data (feeders).

## 7. Experiment harness limits (v1, 2026-11-12)

- **All ten seed cards have an engine and have run at 20 seeds** (since D-026, 2026-11-12; this section
  said "two of ten" until D-131). Two of them, EXP-0004 and EXP-0009, are withdrawn (D-421) and are never
  rerun. EXP-0011 to EXP-0014 run on the separate AI-infrastructure engine (`tools/engines/ai_infra`).
- **Having an engine is not having evidence.** The seed-card engines are reduced-order and none has been
  back-tested. Two of the three "met" verdicts (EXP-0003, EXP-0008) could not have come out otherwise, given
  their assumed parameters, and are not evidence for the hypothesis:
  - EXP-0002 (telehealth): the cut in travel minutes is the assumed eligible-visit share (35%) times the
    share of households above 3 Mbps upload. That share was a random draw until D-138; with FCC offers the
    verdict turned from met to not met (D-140). The 35% is still assumed.
  - EXP-0003 (battery): 8 MWh over an assumed 0.2 MW critical load is 40 hours of ride-through, against
    assumed outages with a 2-hour median.
  - EXP-0008 (microgrid): the assumed 0.5 MW generator is larger than the assumed 0.3 MW critical load, so
    no weather can make it fail.
- Not modelled in the seed-card engines: feeder voltage (EXP-0007 reports it as indeterminate), robot
  dynamics (EXP-0005 is a mission-time count), and any household outage process.
- **No baseline indicator is assumed since D-139; the cost is coverage.** Eight or nine of 21 indicators are
  missing per pilot and 6 or 7 of 9 domains are scored (`docs/RQLI_PROVENANCE.md`). *Derived* is not
  *observed*: bandwidth is advertised, bills are modelled by DOE, travel speeds are assumed.
- **Intervention parameters are still assumed** (eligible-visit share, battery and generator size, critical
  load). Replacing the baseline did not touch them.
- **Three to five of six constraints are not tested on each live card** (D-140). Before 2026-12-22 they were
  recorded as passed.
- Road travel times use assumed class speeds and the observed OSM graph; disconnected
  OSM subgraphs make some households honestly unreachable (reported as a share).
- Screening runs (<20 seeds) are never findings; promotion-eligible runs (20 seeds)
  still require full-physics confirmation per the promotion rule, and all v1 engines
  are reduced-order — treat every 20-seed result in the first batch as indicative, not
  as a finding. Large runs are gated at G3 (owner approval, granted 2026-11-12 with
  "no preference" for the Tier A build and the full experiment batch).
- Tier A is statistical only: no geometry, no households, no simulation. County-level
  broadband availability, grid reliability (SAIDI), and water-violation series are not
  in the national bundle; Tier A cannot speak to them.
- **Synthetic households are placed by Census neighbourhood, then evenly along its streets**
  (D-136). Towns still get too few: 41% of households against 54% of residents in Chautauqua KS,
  28% against 35% in McDowell WV, 24% against 28% in Wilcox AL, 35% against 39% in Teton ID.
  Travel times therefore run slightly long, and every "share of households" inherits this.
- **Every seed-card record dated before 2026-12-22 placed 8% to 61% of its households outside the
  county** (D-135). Do not quote those records without this line.

## 8. Deterministic layer limits (D-124, 2026-12-19)

- **Calculus removes sampling noise, not ignorance of the inputs.** `fiscal_exact` (and the
  deterministic physics that follows it) replaces sampled percentiles with closed-form equations
  and exact bounds over a box of input intervals. The bounds are guaranteed only *for the box*.
  If an input's true value lies outside its interval (an appraisal practice, a depreciation
  schedule or an investment no one has published), the true answer can lie outside the bounds.
  Every interval names its source or is tagged `assumed`.
- **Deterministic is not certain, and not validated.** Every deterministic output keeps the
  SPECULATIVE grade until its channel passes a pre-registered back-test. A tight bound is not a
  validated bound.
- **Never one figure (D-431).** A midpoint is computed only to rank inputs, and is printed only
  beside the bounds it lies in.
- **Derivatives are local.** The partial derivative at the box midpoint can be zero for an input
  that matters near a corner (the equipment value floor, for example). Each ranked input therefore
  also carries `width_removed_if_known_usd`, an exact global measure.
- **Break-even thresholds hold whatever the uncertainty only for the stated bar.** Property tax
  alone cannot go negative, so with no bar the break-even abatement is always 100%. The bar (a
  revenue need, a service cost) is the county's own number, labelled `stated`; RuralSim does not
  estimate service costs (D-430, D-406).
- **Which taxing units cover a site is not observed** (no parcel data, D-111). Per-unit figures
  are correct for that unit; the all-units figure is an interval over which units could cover it.
- **The deterministic physics mode (D-126) bounds the box, not the grid.** Its overload
  threshold holds for the corners of the assumed rating, background and impedance intervals on
  the OSM network as mapped. Unmapped lines, protection limits, N-1 contingencies and the
  utility's own planning criteria are not modelled, so a real threshold can be lower than the
  interval's low end. The "yes" answer for transmission-class loads is an assumed practice, not
  a network result. The water envelope is a physical ceiling, not a forecast.
- **ERCOT wires exposure (D-127) is gross and proxied.** It leaves out the large load's own
  transmission payments, so the residential share of a cost is an upper bound in that respect.
  It uses each TDU's share of ERCOT energy as a stand-in for its 12CP share. It applies the
  Project 58000 rule (effective 2027-01-06) without reading 16 TAC 25.194, which decides which
  loads it covers.
- **County screen (D-128).** The screen's site rate runs from the county plus the lowest school district to every unit that could cover a site, because which units cover a parcel is not public without parcel data. Agreement counts are what the Comptroller's registries list; a county's own unregistered agreements are not seen. The screen shows revenue bounds only: no service costs, no net figure, no jobs.

## 9. Hospital engine limits (D-212, D-213, 2026-12-22)

- **Back-tested once: three misses, one thin pass (D-213).** Margin, days cash and swing-bed days missed on FY2023 and FY2024 and
  stay SPECULATIVE. Acute days passed and is PLAUSIBLE, but a fixed 4% yearly decline does as well as the engine.
- **It forecasts; it does not explain.** A good forecast of next year's margin is not evidence about what closing a service
  line would do. That scenario is specified and has no test.
- **Survivors only.** A hospital that closes or converts files no full-year report, so the worst outcomes never enter an error score.
- **Mostly a return to average.** The margin forecast is not better, beyond chance, than taking half of last year and half of the
  hospital's own five-year mean. The ranges have been too narrow in unusual years.
- **The data are what hospitals filed.** Most reports are settled without audit, and definitions of cash and investments vary by hospital.

- **v2 is registered, not run (D-219).** Its two claims stay as v1 left them until fiscal 2025 and 2026 are complete. No unseen hospitals are left, so v2 can only test new years.

## 10. Evidence and hospital scenario views (D-214, 2026-12-22)
- **The scenario has no back-test and cannot have one from public data today.** Its interval covers driving speed and the draw of homes only, so the true uncertainty is wider.
- It sends everyone to the nearest hospital offering the line. Bypass, insurance, beds, weather and ambulance transport are not modelled.
- Service lines are what each hospital reported to CMS at its last survey, which for the four pilots runs from 2019 to 2026. A line that opened or closed since is wrong here.
- The evidence table and the scenario use different road networks (OpenStreetMap inside the county; TIGER across county lines), so "drive to the county hospital" differs by a few minutes between them.
- "Across homes" in the evidence table is how homes differ, not an error bar. The error of each indicator is unknown.
- Both views cover the four scored pilots only.
