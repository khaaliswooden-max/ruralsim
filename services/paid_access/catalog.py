"""What each paid SKU unlocks. The one file to change when the product list changes.

SKUs follow D-411 (2026-12-15) and D-414 (2026-12-19). Features gate only private, paid work: a tenant's hosted
workspace, its calibrated county data and its study workspace. Nothing built from public data
is a feature here (D-404). A study bearing on a pending public decision is published in full
under D-400, so `study_workspace` covers drafts and working data, never the right to keep the
finished study private.
"""
from __future__ import annotations

# kind: "annual" (access for term_days from the paid period start) or "one_time"
SKUS = {
    "scenario_study": {"kind": "one_time", "term_days": 180, "features": {"study_workspace"}},
    "county_hosted": {"kind": "annual", "term_days": 365,
                      "features": {"workspace", "calibrated_data", "agreement_tracking", "data_export"}},
    "county_plus": {"kind": "annual", "term_days": 365,
                    "features": {"workspace", "calibrated_data", "agreement_tracking", "data_export",
                                 "study_workspace", "recalibration"}},
    "regional_county": {"kind": "annual", "term_days": 365,
                        "features": {"workspace", "calibrated_data", "data_export"}},
    "state_agency": {"kind": "annual", "term_days": 365,
                     "features": {"workspace", "calibrated_data", "data_export"}},
    # D-414: deliverable-only lines. The finished file is handed over; no workspace opens.
    "second_read": {"kind": "one_time", "term_days": 90, "features": {"deliverables"}},
    "court_briefing": {"kind": "one_time", "term_days": 90, "features": {"deliverables"}},
    # D-414: labor billed hourly. Payment is recorded; it opens nothing.
    "integration_support": {"kind": "one_time", "term_days": 1, "features": set()},
    # One-time calibration fee: lets RuralSim run calibration on the tenant's uploaded data.
    "calibration": {"kind": "one_time", "term_days": 365, "features": {"calibration_upload"}},
}

FEATURES = set().union(*(v["features"] for v in SKUS.values()))

# Who may pay for which SKU. A software vendor may pay for integration support only (D-414).

# D-409 pledge, D-411 "never the payer": a developer, an electric utility (co-ops included)
# or an affiliate of either can never pay. Grants to any other payer class are refused too,
# so a new class has to be added here on purpose.
ALLOWED_PAYERS = {"county", "county_group", "cog", "state_agency", "other_public"}
SKU_EXTRA_PAYERS = {"integration_support": {"software_vendor"}}

# D-416: each order states its source of funds. Applicant, developer or utility money is
# refused even when it passes through the county.
ALLOWED_FUNDS = {"general_fund", "public_grant", "state_appropriation", "other_public_funds"}
REFUSED_PAYERS = {"data_center_developer", "electric_utility", "electric_cooperative", "affiliate"}

SINGLE_COUNTY_CAP_CENTS = 50_000_00   # D-411: single-county contracts stay under $50,000 in total

ROLE_ACTIONS = {
    "owner": {"read", "upload", "manage_members"},
    "analyst": {"read", "upload"},
    "viewer": {"read"},
}
# Which feature an action on which resource needs.
RESOURCE_FEATURE = {
    "workspace": "workspace",
    "calibrated_data": "calibrated_data",
    "study": "study_workspace",
    "calibration_upload": "calibration_upload",
    "agreements": "agreement_tracking",
    "export": "data_export",
    "deliverables": "deliverables",
}
