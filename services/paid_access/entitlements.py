"""Grant, revoke and check access. Access exists only while a paid, active entitlement covers now."""
from __future__ import annotations

from datetime import datetime, timedelta

from . import catalog
from .store import Store, iso, new_id, now


class Refused(Exception):
    """A grant the rules forbid. The reason is audited; nothing is granted."""


def grant(st: Store, *, actor: str, tenant_id: str, sku: str, source: str, source_ref: str,
          amount_cents: int, period_start: datetime, source_of_funds: str | None) -> str:
    if sku not in catalog.SKUS:
        raise Refused(f"unknown SKU {sku!r}")
    t = st.one("SELECT * FROM tenants WHERE tenant_id=?", tenant_id)
    if t is None:
        raise Refused("unknown tenant")
    if source_of_funds not in catalog.ALLOWED_FUNDS:
        st.audit(actor, "entitlement.grant", "refuse", tenant_id, sku=sku, source=source,
                 source_ref=source_ref, source_of_funds=source_of_funds,
                 reason="source of funds missing or not public money (D-416)")
        raise Refused("each order needs a source-of-funds statement naming public money (D-416)")
    payers = catalog.ALLOWED_PAYERS | catalog.SKU_EXTRA_PAYERS.get(sku, set())
    if t["payer_class"] not in payers:
        st.audit(actor, "entitlement.grant", "refuse", tenant_id, sku=sku, source=source,
                 source_ref=source_ref, reason="payer class not allowed (D-409 pledge, D-411)",
                 payer_class=t["payer_class"])
        raise Refused(f"payer class {t['payer_class']!r} can never pay (D-409, D-411)")
    if amount_cents <= 0:
        raise Refused("no payment, no access")
    existing = st.one("SELECT entitlement_id FROM entitlements WHERE source=? AND source_ref=? "
                      "AND sku=? AND tenant_id=?", source, source_ref, sku, tenant_id)
    if existing:
        return existing["entitlement_id"]            # replayed event or re-recorded invoice
    term = timedelta(days=catalog.SKUS[sku]["term_days"])
    eid = new_id("ent_")
    st.x("INSERT INTO entitlements VALUES (?,?,?,?,?,?,?,?,'active',NULL)", eid, tenant_id, sku,
         source, source_ref, amount_cents, iso(period_start), iso(period_start + term))
    st.audit(actor, "entitlement.grant", "grant", tenant_id, entitlement=eid, sku=sku,
             source=source, source_ref=source_ref, amount_cents=amount_cents,
             source_of_funds=source_of_funds)
    return eid


def set_status(st: Store, *, actor: str, source: str, source_ref: str, status: str,
               reason: str) -> int:
    rows = st.q("SELECT entitlement_id, tenant_id FROM entitlements WHERE source=? AND source_ref=?",
                source, source_ref)
    for r in rows:
        st.x("UPDATE entitlements SET status=?, status_reason=? WHERE entitlement_id=?",
             status, reason, r["entitlement_id"])
        st.audit(actor, f"entitlement.{status}", "revoke" if status != "active" else "grant",
                 r["tenant_id"], entitlement=r["entitlement_id"], reason=reason)
    return len(rows)


def features(st: Store, tenant_id: str, grace_days: int, at: datetime | None = None) -> dict:
    """Feature -> 'full' or 'read_only'. Expiry is computed here at every check, so a missed
    job can never leave access open past the term."""
    at = at or now()
    out: dict[str, str] = {}
    for e in st.q("SELECT sku, ends_at FROM entitlements WHERE tenant_id=? AND status='active' "
                  "AND starts_at<=?", tenant_id, iso(at)):
        ends = datetime.fromisoformat(e["ends_at"])
        sku = catalog.SKUS[e["sku"]]
        if at < ends:
            level = "full"
        elif sku["kind"] == "annual" and at < ends + timedelta(days=grace_days):
            level = "read_only"
        else:
            continue
        for f in sku["features"]:
            if out.get(f) != "full":
                out[f] = level
    return out


def record_invoice(st: Store, *, operator: str, invoice_no: str, tenant_id: str, sku: str,
                   amount_cents: int, method: str, paid_on: datetime, source_of_funds: str,
                   po_number: str | None = None) -> str:
    """A government buyer's payment by check, ACH or wire, recorded once the money is in the
    bank. A purchase order alone is not payment and grants nothing."""
    t = st.one("SELECT kind, fips5, parent_tenant_id FROM tenants WHERE tenant_id=?", tenant_id)
    if t is None:
        raise Refused("unknown tenant")
    if paid_on > now():
        raise Refused("paid_on is in the future: record the payment when it is received")
    if source_of_funds not in catalog.ALLOWED_FUNDS:
        st.audit(operator, "invoice.record", "refuse", tenant_id, invoice_no=invoice_no,
                 source_of_funds=source_of_funds, reason="D-416")
        raise Refused("each order needs a source-of-funds statement naming public money (D-416)")
    if t["kind"] == "county" and t["parent_tenant_id"] is None:
        since = iso(paid_on - timedelta(days=365))
        prior = st.one("SELECT COALESCE(SUM(amount_cents),0) s FROM invoices WHERE tenant_id=? "
                       "AND paid_on>=?", tenant_id, since)["s"]
        if prior + amount_cents >= catalog.SINGLE_COUNTY_CAP_CENTS:
            st.audit(operator, "invoice.record", "refuse", tenant_id, invoice_no=invoice_no,
                     reason="single-county total would reach the $50,000 cap (D-411)")
            raise Refused("single-county contracts stay under $50,000 in total (D-411)")
    st.x("INSERT INTO invoices VALUES (?,?,?,?,?,?,?,?,?,?)", invoice_no, tenant_id, sku,
         amount_cents, po_number, method, iso(paid_on), source_of_funds, operator, iso(now()))
    st.audit(operator, "invoice.record", "allow", tenant_id, invoice_no=invoice_no, sku=sku,
             amount_cents=amount_cents, method=method)
    return grant(st, actor=operator, tenant_id=tenant_id, sku=sku, source="invoice",
                 source_ref=invoice_no, amount_cents=amount_cents, period_start=paid_on,
                 source_of_funds=source_of_funds)
