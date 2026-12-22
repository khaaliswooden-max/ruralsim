# Seed cards rerun on observed and derived baselines, 2026-12-22 (D-133 to D-140)

The eight live seed cards were rerun at 20 seeds after assumed baseline values were replaced or withdrawn.
EXP-0004 and EXP-0009 are withdrawn (D-421) and were not rerun. Old records stay in the ledger, unedited.

Grade: **SPECULATIVE**. Simulated, screening-grade results with assumed parameters. Decision support, not a finding.

## One verdict changed, against the intervention

**EXP-0002 (telehealth, Wilcox County, Alabama) went from met to not met.** The old "met" needed most homes to
have 3 Mbps of upload, and upload was a random number. In the FCC data about 42% of Wilcox homes have no
land-based offer that fast, so the modelled cut in care travel is less than half what was reported.

The verdict column compares the primary metric's 5th to 95th percentile over seeds with the card's bar.

| Card | County | Verdict (old → new) | Old interval | New interval | Constraints not tested |
|---|---|---|---|---|---|
| EXP-0001 | McDowell WV | not met → not met | -24.4 to 12.5 (bar <= -15) | -28.0 to -3.9 (bar <= -15) | 3 of 6 |
| EXP-0002 | Wilcox AL | **met → not met** | -31.8 to -31.1 (bar <= -30) | -14.7 to -13.3 (bar <= -30) | 3 of 6 |
| EXP-0003 | Chautauqua KS | met → met | -100.0 to -99.8 (bar <= -50) | -100.0 to -99.8 (bar <= -50) | 5 of 6 |
| EXP-0005 | Chautauqua KS | not met → not met | 0.0 to 0.0 (bar >= 90) | 0.0 to 0.0 (bar >= 90) | 5 of 6 |
| EXP-0006 | McDowell WV | met → met | 88.3 to 90.3 (bar >= 80) | 93.5 to 95.3 (bar >= 80) | 5 of 6 |
| EXP-0007 | Wilcox AL | not met → not met | 16.7 to 16.7 (bar <= 2) | 32.1 to 32.1 (bar <= 2) | 4 of 6 |
| EXP-0008 | Teton ID | met → met | 100.0 to 100.0 (bar >= 95) | 100.0 to 100.0 (bar >= 95) | 5 of 6 |
| EXP-0010 | Chautauqua KS | conditional → conditional | — | — | 5 of 6 |

"Not tested" counts constraints the card has no model for. Before D-140 they were recorded as passed.

- **A "met" here is still not evidence.** EXP-0003 and EXP-0008 stay met because their assumed equipment is larger
  than the assumed load (LIMITS §7). None of these engines has been back-tested.
- **EXP-0007's figure was wrong before.** It scaled the county's homes from the number of synthetic households, so
  the answer moved with the sample size: +16.7% at 686 households, +5.7% at 2,000. It now uses the county's occupied
  homes. A same-day record made before that fix (`20261222T042619_20seeds.json`) also carries the error; it is kept
  and superseded.
- **EXP-0001 drew too few calls** for the same reason. It now draws calls from the county's population.

## Quality-of-life index

| Card | Baseline median (old → new) | Worst-off tenth (old → new) | Worst-off tenth with intervention | Domains scored |
|---|---|---|---|---|
| EXP-0001 | 0.130 → 0.063 | 0.0124 → 0.0019 | 0.0023 | 7 of 9 |
| EXP-0002 | 0.099 → 0.036 | 0.0069 → 0.0006 | 0.0006 | 6 of 9 |
| EXP-0003 | 0.695 → 0.366 | 0.0443 → 0.0040 | 0.0040 | 6 of 9 |
| EXP-0005 | 0.695 → 0.366 | 0.0443 → 0.0040 | 0.0040 | 6 of 9 |
| EXP-0006 | 0.130 → 0.063 | 0.0124 → 0.0019 | 0.0019 | 7 of 9 |
| EXP-0007 | 0.099 → 0.036 | 0.0069 → 0.0006 | 0.0006 | 6 of 9 |
| EXP-0008 | 0.854 → 0.927 | 0.1007 → 0.0302 | 0.0302 | 7 of 9 |
| EXP-0010 | 0.695 → 0.366 | 0.0443 → 0.0040 | 0.0040 | 6 of 9 |

The old and new indices are not the same measure: some domains are no longer scored, because their values had no
source. Households also moved (D-135, D-136). The change is in the measurement, not in the places, and it has not been split
by cause.
Do not compare counties that score different domains.

## Records

- EXP-0001: `20261121T224309_20seeds.json` → `20261222T043156_20seeds.json`
- EXP-0002: `20261121T225001_20seeds.json` → `20261222T042608_20seeds.json`
- EXP-0003: `20261121T224400_20seeds.json` → `20261222T042537_20seeds.json`
- EXP-0005: `20261121T224404_20seeds.json` → `20261222T042549_20seeds.json`
- EXP-0006: `20261121T224321_20seeds.json` → `20261222T042832_20seeds.json`
- EXP-0007: `20261121T225005_20seeds.json` → `20261222T042941_20seeds.json`
- EXP-0008: `20261121T221228_20seeds.json` → `20261222T042642_20seeds.json`
- EXP-0010: `20261121T224409_20seeds.json` → `20261222T042600_20seeds.json`

RuralSim is built by the team behind Get Rural America Done.
Simulated, screening-grade results with assumed parameters. Decision support, not a finding.
