# Paid-tier access: RuralSim accounts, payment-gated entitlements, tenant isolation (D-418)

Status: built and tested in test mode, **off** (`RURALSIM_PAID_ACCESS` unset). Not deployed.
No live payment and no customer account until Texas accepts the RuralSim company's filing
(D-409, D-411, envelope E2). Code: `services/paid_access/`. Tests: `tests/test_paid_access.py`.
Threat model: `docs/PAID_ACCESS_THREAT_MODEL.md`.

## 1. What is gated, and what never is

| Never gated (D-404, D-411, D-414) | Gated: only after payment |
|---|---|
| Every page of the site and every county viewer | A county's hosted workspace |
| Screens, briefs, resident views, fiscal ranges | The county's calibrated data (its own data, calibrated) |
| Validation record, proposal-card standard | Calibration uploads |
| Public API and exports | Study drafts and working data (finished studies on a pending decision are published in full, D-400) |
| Model abatement-guideline language (D-417) | Agreement tracking (Hosted, Plus) |
| | Deliverable hand-off (Second Read, Court Briefing) |

The paid service lives only under `/paid/api/`. No public page calls it, and a test fails the
build if a page in `site/` mentions it or a login. Paying never buys privacy, a better grade
or a place in the D-410 queue.

## 2. Accounts ("credentials unique to our platform")

- Every user gets a **RuralSim account id** (`rsa_` + 26 random characters) that RuralSim issues.
  It is not an email address, a Google id or a county id.
- Credentials are held by a standard OIDC identity provider (section 6), at RuralSim's own sign-in
  domain. Order of preference: **passkey** (WebAuthn, phishing-resistant), then **password plus a
  second factor**. A password alone is refused: the service rejects any token whose `amr`
  (RFC 8176) lacks `hwk`, `swk` or `mfa`.
- The service never sees a password, a passkey or a card. It verifies the provider's signed
  access token (asymmetric algorithms only, issuer and audience pinned, 15-minute maximum life)
  with PyJWT, then maps (issuer, subject) to the RuralSim account.
- Roles per tenant: `owner` (read, upload, manage members), `analyst` (read, upload), `viewer` (read).
  RuralSim operators have **no** default access to tenant data; they can record paid invoices,
  and only with a passkey sign-in.

## 3. Payment grants access; nothing else does

Two ways in, one rule: an entitlement exists only for money received.

1. **Card or ACH through Stripe.** Stripe sends `invoice.paid`; the service checks the
   `Stripe-Signature` with Stripe's library (HMAC-SHA256, 5-minute tolerance), refuses an event
   whose test/live mode does not match, skips a replayed event id, finds the tenant from the
   customer id **we** stored (never from metadata a buyer could set), maps each line's price id to
   a SKU, and grants the term. Refund revokes; dispute suspends; a won dispute restores; a lost one
   revokes. A cancelled subscription simply does not renew.
2. **Purchase order and check (most counties).** A PO is not payment and grants nothing. When the
   check, ACH or wire clears, an operator signed in with a passkey records the invoice (number, PO,
   method, date received, amount, source of funds). That records the invoice and grants the term.

Every grant checks, in code:
- **Payer** (D-409 pledge, D-411): county, county group, COG, state agency or other public body.
  Data center developers, electric utilities and their affiliates are refused, and
  so are electric co-ops until a co-op price is adopted (D-422), and
  so is any payer class not on the list. A software vendor may pay for integration support only (D-414).
- **Source of funds** (D-416): the order's statement must name public money (general fund, public
  grant, state appropriation, other public funds). Applicant, developer or utility money, including
  money passed through the county, opens nothing. On Stripe orders RuralSim writes this onto the
  invoice from the signed order form; only RuralSim's secret key can set it.
- **Single-county cap** (D-411): recording an invoice that would take one county past $50,000 in
  12 months is refused. (No sale is split to stay under it; this is a stop, not a target.)

Expiry is computed on every request from the term end; no scheduled job has to run for access to
close. Annual SKUs get a **read-only grace period** (default 30 days, setting 0–60) so a county whose
renewal PO is late can still read and export its own data; one-time SKUs have none.

## 4. SKUs and features (`services/paid_access/catalog.py`)

| SKU | Kind | Term | Opens |
|---|---|---|---|
| scenario_study | one-time | 180 days | study workspace |
| county_hosted | annual | 365 days | workspace, calibrated data, agreement tracking, data export |
| county_plus | annual | 365 days | the above + study workspace, recalibration |
| regional_county | annual (per county) | 365 days | workspace, calibrated data, data export |
| state_agency | annual | 365 days | workspace, calibrated data, data export |
| calibration | one-time | 365 days | calibration upload |
| second_read, court_briefing | one-time | 90 days | deliverable hand-off only |
| integration_support | hourly | none | nothing (payment recorded only) |

Changing the product list means editing this one file; the tests check that no free output is a feature.

## 5. Tenant data

- One tenant per county; a regional deal is a parent tenant (COG or county group) with one child
  tenant per county.
- Tenant files live in a **private** bucket, separate from the public `data.ruralsim.io` bucket,
  under `tenants/<tenant_id>/`. Reads are 5-minute signed URLs issued after the check. Uploads pass
  through the service, which refuses residents' personal data (names, addresses, phones, emails,
  SSNs, meter or account ids, coordinates) by column and by value (D-111, D-413), then stores the file.
- A request for another tenant's data gets the same 404 as a tenant that does not exist.
- Every allow, deny, grant, revoke and refusal is written to an append-only audit log with a
  SHA-256 hash chain (database triggers block update and delete; `verify_audit_chain()` checks it).

## 6. Providers (approved by Khaalis 2026-12-19: WorkOS AuthKit + Stripe; set up after the filing, nothing bought now)

| Need | Proposed | Cost now (test mode) | Cost at launch | Checked |
|---|---|---|---|---|
| Identity (passkeys, MFA, OIDC) | WorkOS AuthKit | $0 (staging is free) | $0 up to 1M monthly users; custom sign-in domain $99/mo (recommended, so sign-in is on a RuralSim domain); per-county SSO $125/mo per connection, only if a county asks for its own Microsoft/Google sign-in | workos.com/pricing, 2026-12-19 |
| Payments | Stripe (test mode) | $0 | No monthly fee. Invoicing 0.4% per paid invoice, plus 2.9% + $0.30 by card or 0.8% capped at $5 by ACH debit. Checks recorded by hand cost nothing | stripe.com/pricing, stripe.com/invoicing/pricing, 2026-12-19 |
| Service host | Vercel Python function (same project as the site) | $0 | Within the current plan at county scale | |
| Database | Managed Postgres free tier (Neon or Supabase) | $0 | $0 at this scale | |
| Tenant files | New private R2 bucket in the existing Cloudflare account | $0 | Pennies per county a month | |

Alternatives to AuthKit: self-hosted Keycloak or Zitadel (no license fee, but RuralSim then patches
and runs its own credential store: more risk for a one-person company), or Auth0/Clerk free tiers.
The code is provider-neutral: any OIDC provider that returns `amr` works.

## 7. Turning it on (after E2)

1. Providers approved 2026-12-19 (WorkOS AuthKit, Stripe). 2. Texas accepts the filing. 3. Configure the identity
provider (passkeys on, MFA required, 15-minute access tokens), Stripe prices, the private bucket
and Postgres. 4. Deploy behind `RURALSIM_PAID_ACCESS=on` with `RURALSIM_STRIPE_MODE=test` and run
the test-mode checklist end to end. 5. Set `RURALSIM_ENTITY_ACCEPTED=yes` and live keys. The service
refuses live keys or live mode until step 5, by code (`config.check`).
