# Back-test v3 pre-registration: the deterministic physics mode

Build step 4 · version 3.0 · registered 2026-12-19 · decision **D-126**
Status: **registered, not run. No site is named yet (§2).** Sites are fixed in a dated amendment (§8) before any run. Nothing here changes a v1 or v2 grade; both stay frozen.

v2 (D-211) left three findings this test is built around:
1. **G1 could not fail.** The seeded engine adds a customer substation to every computed seed, so it answers "yes" at every site. v2's three G1 passes are not evidence.
2. **W1 missed low at both Meta sites** (Crook 0.07–0.27× observed; Rutherford 0.41–0.46× in its misses), with the `adiabatic_hybrid` mapping.
3. **R1 had one large-share site** (Morrow), and missed it.

v3 tests the deterministic mode (`tools/engines/ai_infra/physics_exact.py`, run with `run_proposal.py --deterministic`), which answers G1 three ways (yes, no, depends) and gives water as an interval. The seeded engine stays the cross-check and is not re-graded here.

## 1. What this can and cannot do

As v1 §1 and v2 §1:
- Every deterministic output is SPECULATIVE unless its channel passes this method.
- A pass grades one channel PLAUSIBLE for v3's sites only. Public runs stay SPECULATIVE.
- No output is a finding, "validated" or "decision-grade". Misses are reported first.
- **Calculus removes sampling noise, not ignorance of the inputs** (LIMITS §8). A bound holds only for its input box. v3 tests whether the boxes are wide enough and the equations right, at real sites.

## 2. Sites

**None named.** The selection rule (§3) is fixed now; the sites are fixed later, in one dated amendment, before any engine run on any of them. That amendment lists every candidate examined and why each was kept or dropped, so the choice can be audited.

Targets (the minimum for a channel to be gradable, §7):

| Channel | Observed "yes" sites | Observed "no" sites | Other |
|---|---|---|---|
| G1-D (grid build) | ≥ 3 | ≥ 3 | — |
| W1-D (water) | — | — | ≥ 3 sites with a site-scope annual withdrawal record, at least one per cooling design run |
| R1-L (large-share rate) | — | — | ≥ 3 sites at ≥ 25% of the rate utility's sales |

A "no" site is one where the record shows the facility connected to an existing substation or feeder with no new or expanded substation built for it. These are the sites v2 lacked. They are likely to be small (under about 15 MW), because a larger load usually connects at transmission voltage.

## 3. Site rules

1. **Rural at the decision.** Nonmetro in the RUCC vintage in force at T0 (v2 rule 1).
2. **Held out.** No county used in v1 or v2.
3. **Not tribal land** (D-420).
4. **A dated primary record** for each observed value: a utility, PUC or county filing; an operator disclosure; a permit. Press coverage alone does not qualify.
5. **Every input exists**: a published world for the county, EIA tables for T0−1, the cooling design (for W1-D), the load (v2 §5.3 order).
6. **Any state.** Texas sites are welcome but not required; the beachhead is not a selection criterion.
7. **Picked before outputs are seen.** No deterministic output may be computed for a candidate county before the site amendment is merged.

## 4. What the engine may know

As v2 §4: the load that arrived (v2 §5.3 order), the cooling design (§5.3 below), and the site point. Nothing about grid builds, rates or water volumes is an input. The mask is run at both bounds (v2 §4.2), radius 2,000 m and 0 m.

## 5. Outputs compared

### 5.1 Frozen engine
One engine commit, named in the run-plan amendment before the first run. No parameter fitted on any v1, v2 or v3 site. The deterministic mode draws nothing, so there are no seeds; the seeded engine is run beside it at 20 seeds for the record only.

### 5.2 G1-D · grid build
Engine output: `physics_exact.grid(...).new_substation.answer` at the site's full load interval (IT MW × the PUE interval), on each mask bound.

The answer has two sources, and v3 grades them separately:
- **Network-decided:** the load is in the distribution class at every corner of the class thresholds, so the answer comes from mapped transformer headroom.
- **Class-decided:** the load is above the distribution class at some corner, so "yes" follows from the assumed practice that a transmission-voltage load takes its own substation. This tests the class thresholds, not the network.

### 5.3 Cooling mapping (fixed now, before any v3 site is known)
- Cooling towers or "evaporative cooling towers" → `evaporative`.
- Evaporative air coolers, misters, "direct/indirect evaporative" or "adiabatic" air handling → `adiabatic_hybrid`.
- Air-cooled chillers, dry coolers, closed-loop with no evaporation → `dry`.
- A site describing more than one design is run under each, and W1-D must pass under each to pass.
The mapping is applied from the design description alone. The site amendment states whether the author had seen the site's water figures when reading the description.

### 5.4 W1-D · water
Engine output per year: `model_box.annual_withdrawal_m3` [low, high] and `physical_envelope.annual_withdrawal_m3` [low, high], at that year's load.

### 5.5 R1-L · large-share rate
Engine output: the seeded `rate_impact.large_load` (unchanged by the deterministic mode), as v2 §5.5(b), with `valid_for_site_share: true`. Included because v2 could score it at one site only.

### 5.6 Not tested
The overload threshold MW has no observed counterpart (no utility publishes the load at which its network would overload), so it is reported, never scored.

## 6. Comparisons and pass bars

PASS, MISS or NOT SCORED. NOT SCORED is never a pass.

### 6.1 G1-D
- **PASS:** "yes" or "no" equal to the observed answer, on both mask bounds.
- **MISS:** the opposite answer on both bounds.
- **NOT SCORED:** the bounds disagree, or either bound answers "depends" or is indeterminate.
- A "depends" is counted and published. It is an honest answer, but an engine that says "depends" everywhere is useless, so §7 caps it.

### 6.2 W1-D
- **W-box PASS** for a year: the observed withdrawal lies inside the model box [low, high]. The site passes if at least 70% of its years pass (v2's share).
- **W-envelope** is reported per year (inside or outside) with its width as high ÷ low (or "from 0"). The envelope is wide by construction; passing it alone cannot promote the channel.
- A MISS is a year outside the box; misses are reported first with the side (below or above).

### 6.3 R1-L
v2 §6.2 unchanged, applied to the large-load output.

## 7. Grading

Per channel:
- **G1-D PLAUSIBLE** requires: at least 3 observed-"yes" and 3 observed-"no" sites **scored and network-decided**; at most 1 miss among them; and "depends" or NOT SCORED at no more than half of all v3 G1 sites. Class-decided passes are published but do not count toward PLAUSIBLE.
- **W1-D PLAUSIBLE** requires at least 3 sites scored, at least 3 W-box passes and at most 1 miss.
- **R1-L PLAUSIBLE** requires at least 3 sites scored, at least 3 passes and at most 1 miss.

## 8. Amendments and freeze

As v2 §8, with one addition:
- **Before the first run**, amendments may only: name the sites (one amendment, §2); fill fields from dated primary sources; correct facts; map engine field names; record the run plan and frozen commit.
- No bar, formula, mapping (§5.3) or grading rule may change.
- **After the first run**, v3 is frozen. A further change needs v4 on new held-out sites.

## 9. Known weaknesses

1. **"No" sites are hard to document.** A utility rarely files anything when a load connects without a build. If fewer than 3 can be found, G1-D cannot reach PLAUSIBLE, and that will be reported as the result.
2. **The class rule is an assumption** (a transmission-voltage load takes its own substation), so class-decided answers test the thresholds, not the network (§5.2).
3. **OSM under-maps distribution substations.** When none is mapped within 15 km (assumed reach), the engine answers "depends" rather than "yes" (D-126). That raises the depends share and is the honest cost.
4. **Voltage-support parameters** are held at adverse or favourable ends on an assumed monotonicity that is not proven (`physics_exact` docstring).
5. **The water envelope's upper end** (about 3.3 L per IT kWh at PUE 1.5 and 3 cycles) is wide; a W-envelope "inside" says little.

## 10. Requests

**To the engine:**
- A back-test runner for the deterministic mode on both mask bounds (the v2 runner reads the seeded fields only).
- `--deterministic` output written to the run record (done in D-126 for proposal cards).

**To Khaalis:** none until a site amendment is drafted. Finding documented "no" sites may need records requests to utilities or PUCs; any such request is proposed first, never sent unasked.

## 11. What the author knew when writing this

- **All of v1 and v2**, including v2's water misses, which prompted the physical envelope in D-126. The envelope's upper end is derived from thermodynamics (latent heat 0.681 kWh/kg, highest PUE, lowest cycles of concentration) and was not fitted to Crook or Rutherford. Their observed intensities (about 0.1–0.7 L/kWh) lie inside the `adiabatic_hybrid` envelope, which starts at 0. That says little, which is why the envelope cannot promote W1-D (§6.2).
- **One deterministic run**, on proposal card PC-2026-0001 (Hill County, Texas). Hill is not a back-test site and is not eligible as one (rule 7 applies to candidates, and Hill has no built facility).
- **No v3 site.** None was examined.

## 12. Amendment and status log

**D-126 (2026-12-19), registered.** Not run.

---

*RuralSim is built by the team behind Get Rural America Done.*
*Simulated, screening-grade results with assumed parameters. Decision support, not a finding.*
