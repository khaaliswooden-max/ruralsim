"""Stripe webhooks: the only way card payments grant access. Signature-verified with Stripe's
own library; idempotent by event id; card data is never read or stored (Stripe holds it)."""
from __future__ import annotations

import json
from datetime import datetime, timezone

import stripe

from . import entitlements
from .config import Settings
from .store import Store, iso, now

HANDLED = {"invoice.paid", "checkout.session.completed", "charge.refunded",
           "charge.dispute.created", "charge.dispute.closed", "customer.subscription.deleted"}


class WebhookRejected(Exception):
    pass


def handle(st: Store, s: Settings, payload: bytes, sig_header: str) -> str:
    try:
        stripe.WebhookSignature.verify_header(payload.decode("utf-8"), sig_header,
                                              s.stripe_webhook_secret, tolerance=300)
        event = json.loads(payload)                  # parsed only after the signature holds
    except (ValueError, UnicodeDecodeError, stripe.SignatureVerificationError):
        st.audit("stripe", "webhook.verify", "deny", reason="bad signature or payload")
        raise WebhookRejected("signature check failed") from None
    if bool(event.get("livemode")) != (s.stripe_mode == "live"):
        st.audit("stripe", "webhook.mode", "deny", event_id=event["id"])
        raise WebhookRejected("event mode does not match the configured mode")
    if st.one("SELECT 1 FROM payment_events WHERE event_id=?", event["id"]):
        return "duplicate"
    outcome = _apply(st, s, event["type"], event["data"]["object"]) if event["type"] in HANDLED \
        else "ignored"
    st.x("INSERT INTO payment_events VALUES (?,?,?,?)", event["id"], event["type"], iso(now()), outcome)
    return outcome


def _tenant(st: Store, customer_id: str | None) -> str | None:
    # Tenant comes from our own stored mapping, never from event metadata someone could set.
    r = st.one("SELECT tenant_id FROM tenants WHERE stripe_customer_id=?", customer_id) \
        if customer_id else None
    return r["tenant_id"] if r else None


def _payment_intents(inv: dict) -> list[str]:
    """Older API versions put payment_intent on the invoice; 2025-03-31 and later list payments."""
    out = [inv["payment_intent"]] if isinstance(inv.get("payment_intent"), str) else []
    for p in (inv.get("payments") or {}).get("data", []):
        pi = (p.get("payment") or {}).get("payment_intent")
        if isinstance(pi, str):
            out.append(pi)
    return out


def _invoice_for(st: Store, obj: dict) -> str | None:
    """Charges and disputes carry the payment intent; our link table gives the invoice."""
    pi = obj.get("payment_intent")
    r = st.one("SELECT invoice_id FROM stripe_links WHERE payment_intent=?", pi) if pi else None
    return r["invoice_id"] if r else obj.get("invoice")


def _change(st: Store, obj: dict, status: str, reason: str) -> str:
    inv = _invoice_for(st, obj)
    if not inv:
        st.audit("stripe", f"entitlement.{status}", "alert", object=obj.get("id"),
                 reason=f"{reason}: no invoice linked, review by hand")
        return "unmatched"
    n = entitlements.set_status(st, actor="stripe", source="stripe", source_ref=inv,
                                status=status, reason=reason)
    return f"{status}:{n}"


def _ts(x: int) -> datetime:
    return datetime.fromtimestamp(int(x), tz=timezone.utc)


def _apply(st: Store, s: Settings, etype: str, obj: dict) -> str:
    if etype == "invoice.paid":
        tid = _tenant(st, obj.get("customer"))
        if not tid:
            st.audit("stripe", "webhook.invoice.paid", "alert", invoice=obj.get("id"),
                     reason="no tenant for customer: payment received, no access granted")
            return "unmatched"
        if obj.get("status") != "paid":
            return "not_paid"
        # D-416: we set this on the invoice from the signed order form; only our secret key can.
        funds = (obj.get("metadata") or {}).get("source_of_funds")
        for pi in _payment_intents(obj):
            st.x("INSERT OR IGNORE INTO stripe_links VALUES (?,?)", pi, obj["id"])
        granted = 0
        for line in obj.get("lines", {}).get("data", []):
            price = ((line.get("pricing") or {}).get("price_details") or {}).get("price") \
                or (line.get("price") or {}).get("id")
            sku = s.stripe_prices.get(price)
            if not sku:
                st.audit("stripe", "webhook.invoice.paid", "alert", tid, invoice=obj["id"],
                         price=price, reason="price not in the catalog map")
                continue
            start = _ts(line.get("period", {}).get("start") or obj["created"])
            try:
                entitlements.grant(st, actor="stripe", tenant_id=tid, sku=sku, source="stripe",
                                   source_ref=obj["id"], amount_cents=int(line.get("amount", 0)),
                                   period_start=start, source_of_funds=funds)
                granted += 1
            except entitlements.Refused:
                pass                                   # audited inside grant
        return f"granted:{granted}"
    if etype == "checkout.session.completed":
        if obj.get("payment_status") != "paid":
            return "not_paid"                          # async methods settle later via invoice.paid
        return "via_invoice"                           # we require invoice_creation on Checkout
    if etype == "charge.refunded":
        if obj.get("amount_refunded", 0) < obj.get("amount", 0):
            st.audit("stripe", "charge.refunded", "alert", charge=obj.get("id"),
                     reason="partial refund: review by hand")
            return "partial_refund"
        return _change(st, obj, "revoked", "refunded")
    if etype == "charge.dispute.created":
        return _change(st, obj, "suspended", "payment disputed")
    if etype == "charge.dispute.closed":
        if obj.get("status") == "won":
            return _change(st, obj, "active", "dispute won")
        return _change(st, obj, "revoked", "dispute lost")
    if etype == "customer.subscription.deleted":
        # The paid term already granted runs to its end; nothing renews. Expiry does the rest.
        st.audit("stripe", "subscription.deleted", "allow", _tenant(st, obj.get("customer")),
                 subscription=obj.get("id"))
        return "no_renewal"
    return "ignored"
