# Paid-tier access: threat model (D-418)

Scope: `services/paid_access/` as built 2026-12-19, test mode, flag off. Method: STRIDE per
trust boundary, then what is left open. Reviewed again before the flag is turned on.

## Assets
1. A county's calibrated data and study drafts (customer data; confidential until D-400 publication).
2. Entitlements (who has paid for what).
3. Accounts and sessions (held by the identity provider; the service holds only ids).
4. The audit log.
5. Secrets: Stripe secret key, webhook secret, database and bucket credentials (never in the repo).
6. The free tier's openness: a public output must never become gated by mistake.

## Trust boundaries
B1 browser to service; B2 identity provider to service (signed tokens); B3 Stripe to service
(signed webhooks); B4 service to private bucket and database; B5 operator to service (invoice recording).

## STRIDE

| # | Threat | Boundary | Control in code | Test |
|---|---|---|---|---|
| S1 | Forged or stolen session token | B1/B2 | Asymmetric algorithms only (RS256/ES256/EdDSA); `none` and HS* refused; issuer and audience pinned; 15-min max life; passkey or MFA required in `amr` | `test_bad_tokens_refused`, `test_symmetric_and_none_algorithms_refused`, `test_password_only_token_refused` |
| S2 | Phished password | B1 | Password alone refused; passkeys preferred; operators must use a passkey | `test_invoice_recording_refused_without_passkey...` |
| S3 | Forged "payment received" webhook | B3 | Stripe's own signature check, 5-min tolerance, live/test mode must match config | `test_bad_signature_grants_nothing`, `test_stale_signature_refused`, `test_live_event_refused_in_test_mode` |
| S4 | Buyer steers a payment to another tenant | B3 | Tenant from our stored customer-id mapping, never from event metadata | `test_unknown_customer...` |
| T1 | Price tampering (pay $1 for County Plus) | B3 | Only allow-listed Stripe price ids map to SKUs; prices are created in our Stripe account | `test_unknown_customer_and_unknown_price_grant_nothing` |
| T2 | Editing or deleting the audit trail | B4 | Append-only triggers; SHA-256 hash chain verified end to end | `test_audit_log_is_chained_and_append_only` |
| T3 | Upload smuggles residents' personal data | B1 | Column and value screen; CSV only; refused uploads never stored | `test_upload_with_resident_personal_data...` |
| R1 | "I never granted that" / "we paid" disputes | all | Every grant, revoke, deny and refusal audited with actor and source reference | audit assertions throughout |
| I1 | Cross-tenant read | B1/B4 | Membership checked server-side per request; tenant prefix in every key; name allow-list blocks `../`; other tenant = 404 | `test_other_tenants_data_looks_like_it_does_not_exist`, `test_viewer_cannot_upload_and_path_traversal_refused` |
| I2 | Tenant enumeration | B1 | Unknown and not-yours give the same 404 | same |
| I3 | Card data exposure | B3 | No card fields read or stored; Stripe holds cards (PCI scope stays with Stripe Checkout/hosted invoice page) | `test_no_card_or_password_columns_anywhere` |
| I4 | Signed URL leaks | B4 | 5-minute expiry; private bucket separate from the public one | design; checked at deploy |
| D1 | Oversized body | B1/B3 | Size caps: webhooks 1 MB, uploads 50 MB, admin 64 KB | code |
| D2 | Webhook replay flood | B3 | Idempotency by event id | `test_webhook_replay_is_idempotent` |
| E1 | Viewer uploads or changes data | B1 | Role-action table; least privilege | `test_viewer_cannot_upload...` |
| E2 | Access after non-payment, refund or expiry | B3 | Refund revokes, dispute suspends, expiry computed per request; grace is read-only | `test_refund_revokes...`, `test_expiry_then_read_only_grace...` |
| E3 | Staff browsing county data | B5 | Operators have no tenant-data role by default; any grant is an audited membership | code |
| E4 | Live money before the filing | config | `config.check` refuses live mode or live keys until `RURALSIM_ENTITY_ACCEPTED=yes` | `test_live_payments_refused_before_filing_accepted` |
| G1 | Free output gated by mistake (D-404) | site | Paid service only under `/paid/api/`; no free output is a feature; no site page mentions it; not deployed from `api/` | `test_no_free_output_is_a_paid_feature`, `test_public_site_has_no_login_gate`, `test_service_is_not_deployed_by_the_site` |
| G2 | Pledge breach: utility, developer or pass-through money buys access | B3/B5 | Payer class allow-list per SKU; source-of-funds allow-list per order (D-416) | `test_refused_payers_never_get_access`, `test_order_without_public_source_of_funds...` |

## Open risks (accepted for now, recorded)
- **One operator.** Recording a check is a single-person act. Mitigation: passkey-only, audited,
  and the monthly bank reconciliation compares cleared deposits to recorded invoices. A second
  approver is added when a second staff member exists.
- **Personal-data screen is a heuristic.** It catches common columns and patterns, not every case.
  The calibration agreement still requires aggregate data only; a reviewer looks at the first upload
  from every county.
- **Identity provider compromise** would expose sign-in, not county data by itself (membership and
  payment are ours), but it is a single point. Mitigation: provider chosen for passkey support and
  audit logs; account recovery requires the tenant owner.
- **Partial refunds** are flagged for a person, not automated.
- **Audit log in the same database.** The hash chain shows tampering but does not stop a database
  admin from rewriting the whole chain. Before launch, the head hash is exported daily to a separate
  write-once location.
- **Not yet reviewed by an outside party.** Before live mode: a security review of the deployed
  service, and counsel review of the order-form wording (source of funds, export guarantee).
