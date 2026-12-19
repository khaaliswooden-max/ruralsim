-- RuralSim paid-tier access (D-414). Portable SQL (SQLite for tests, Postgres in service).
-- No card data, no passwords, no resident personal data. Credentials live with the
-- identity provider; payments live with Stripe; we keep ids, terms and an audit trail.

CREATE TABLE IF NOT EXISTS accounts (
  account_id   TEXT PRIMARY KEY,          -- RuralSim's own id: "rsa_" + 26 random chars
  idp_issuer   TEXT NOT NULL,
  idp_subject  TEXT NOT NULL,
  created_at   TEXT NOT NULL,
  disabled_at  TEXT,
  UNIQUE (idp_issuer, idp_subject)
);

CREATE TABLE IF NOT EXISTS tenants (
  tenant_id        TEXT PRIMARY KEY,      -- "rst_" + 26 random chars
  name             TEXT NOT NULL,
  kind             TEXT NOT NULL CHECK (kind IN ('county','county_group','cog','state_agency','other_public')),
  fips5            TEXT,                  -- zero-padded, county tenants only
  parent_tenant_id TEXT REFERENCES tenants(tenant_id),
  payer_class      TEXT NOT NULL,
  payer_attested_by TEXT NOT NULL,         -- operator account that checked the payer (D-411)
  stripe_customer_id TEXT UNIQUE,         -- set by us when the customer is created; never read from metadata
  created_at       TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS memberships (
  account_id TEXT NOT NULL REFERENCES accounts(account_id),
  tenant_id  TEXT NOT NULL REFERENCES tenants(tenant_id),
  role       TEXT NOT NULL CHECK (role IN ('owner','analyst','viewer')),
  PRIMARY KEY (account_id, tenant_id)
);

CREATE TABLE IF NOT EXISTS entitlements (
  entitlement_id TEXT PRIMARY KEY,
  tenant_id   TEXT NOT NULL REFERENCES tenants(tenant_id),
  sku         TEXT NOT NULL,
  source      TEXT NOT NULL CHECK (source IN ('stripe','invoice')),
  source_ref  TEXT NOT NULL,              -- Stripe invoice/payment_intent id, or our invoice number
  amount_cents INTEGER NOT NULL,
  starts_at   TEXT NOT NULL,
  ends_at     TEXT NOT NULL,
  status      TEXT NOT NULL CHECK (status IN ('active','suspended','revoked')),
  status_reason TEXT,
  UNIQUE (source, source_ref, sku, tenant_id)
);

CREATE TABLE IF NOT EXISTS payment_events (     -- webhook idempotency
  event_id    TEXT PRIMARY KEY,
  type        TEXT NOT NULL,
  received_at TEXT NOT NULL,
  outcome     TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS invoices (           -- government buyers: PO, check, ACH
  invoice_no  TEXT PRIMARY KEY,
  tenant_id   TEXT NOT NULL REFERENCES tenants(tenant_id),
  sku         TEXT NOT NULL,
  amount_cents INTEGER NOT NULL,
  po_number   TEXT,
  method      TEXT NOT NULL CHECK (method IN ('check','ach','wire','card_via_stripe_invoice')),
  paid_on     TEXT NOT NULL,                  -- date the money was received, not the PO date
  source_of_funds TEXT NOT NULL,              -- the county's statement on the order form (D-416)
  recorded_by TEXT NOT NULL,
  recorded_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS audit_log (          -- append-only, SHA-256 hash chain
  seq        INTEGER PRIMARY KEY AUTOINCREMENT,
  at         TEXT NOT NULL,
  actor      TEXT NOT NULL,                     -- account id, "stripe", or "system"
  tenant_id  TEXT,
  action     TEXT NOT NULL,
  outcome    TEXT NOT NULL,                     -- allow | deny | grant | revoke | refuse | alert ...
  detail     TEXT NOT NULL,                     -- JSON, no personal data
  prev_hash  TEXT NOT NULL,
  hash       TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS stripe_links (       -- payment intent -> invoice, for refunds and disputes
  payment_intent TEXT PRIMARY KEY,
  invoice_id     TEXT NOT NULL
);
