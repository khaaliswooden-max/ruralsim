"""D-414: paid-tier access. Paid features open only after payment; the flag is off by default;
live payments are refused before the Texas filing is accepted; public pages never need a login."""
import hashlib
import hmac
import io
import json
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import ec

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "services"))

from paid_access import catalog, entitlements, tenant_data  # noqa: E402
from paid_access.app import App  # noqa: E402
from paid_access.config import ConfigError, Settings, check, from_env  # noqa: E402
from paid_access.identity import AuthError, verify_token  # noqa: E402
from paid_access.store import Store  # noqa: E402

ISS, AUD, WHSEC = "https://auth.example.test", "ruralsim-paid", "whsec_test_secret"
KEY = ec.generate_private_key(ec.SECP256R1())
PRICES = {"price_hosted": "county_hosted", "price_cal": "calibration", "price_study": "scenario_study"}
UTC = timezone.utc


def token(sub="user-1", amr=("hwk",), life=600, alg="ES256", key=KEY, iss=ISS, aud=AUD):
    t = int(time.time())
    return jwt.encode({"iss": iss, "aud": aud, "sub": sub, "iat": t, "exp": t + life, "amr": list(amr)},
                      key, algorithm=alg)


def settings(**kw):
    base = dict(enabled=True, stripe_webhook_secret=WHSEC, stripe_prices=PRICES, oidc_issuer=ISS,
                oidc_audience=AUD)
    base.update(kw)
    return Settings(**base)


def sign(payload: bytes, secret=WHSEC, t=None):
    t = t or int(time.time())
    sig = hmac.new(secret.encode(), f"{t}.".encode() + payload, hashlib.sha256).hexdigest()
    return f"t={t},v1={sig}"


class World:
    def __init__(self, **kw):
        self.st = Store()
        self.s = settings(**kw)
        self.stored = {}
        self.app = App(self.s, self.st, key_for=lambda tok: KEY.public_key(),
                       signer=lambda k: f"https://signed.example.test/{k}",
                       writer=lambda k, b: self.stored.__setitem__(k, b))
        self.op = self.st.account_for(ISS, "operator", create=True)
        self.s = settings(operator_accounts=frozenset({self.op}), **kw)
        self.app.s = self.s
        self.tid = self.st.create_tenant(name="Hill County", kind="county", fips5="48217",
                                         payer_class="county", attested_by=self.op)
        self.st.x("UPDATE tenants SET stripe_customer_id='cus_hill' WHERE tenant_id=?", self.tid)
        self.user = self.st.account_for(ISS, "user-1", create=True)
        self.st.add_member(self.op, self.user, self.tid, "analyst")

    def call(self, method, path, tok=None, body=b"", headers=None):
        env = {"REQUEST_METHOD": method, "PATH_INFO": path, "CONTENT_LENGTH": str(len(body)),
               "wsgi.input": io.BytesIO(body)}
        if tok:
            env["HTTP_AUTHORIZATION"] = f"Bearer {tok}"
        env.update(headers or {})
        out = {}
        data = b"".join(self.app(env, lambda s, h: out.update(status=s)))
        return int(out["status"][:3]), json.loads(data)

    def webhook(self, etype, obj, eid=None, livemode=False, secret=WHSEC):
        ev = {"id": eid or f"evt_{time.time_ns()}", "object": "event", "type": etype,
              "livemode": livemode, "data": {"object": obj}}
        p = json.dumps(ev).encode()
        return self.call("POST", "/paid/api/webhooks/stripe", body=p,
                         headers={"HTTP_STRIPE_SIGNATURE": sign(p, secret)})

    def paid_invoice(self, inv="in_1", price="price_hosted", amount=600000, customer="cus_hill",
                     funds="general_fund"):
        return {"id": inv, "object": "invoice", "customer": customer, "status": "paid",
                "metadata": {"source_of_funds": funds},
                "created": int(time.time()), "payments": {"data": [{"payment": {"payment_intent": f"pi_{inv}"}}]},
                "lines": {"data": [{"amount": amount, "pricing": {"price_details": {"price": price}},
                                    "period": {"start": int(time.time()) - 60}}]}}


# ---- flag and mode ---------------------------------------------------------------------------
def test_flag_off_by_default_and_every_route_404s():
    assert from_env({}).enabled is False
    w = World(enabled=False)
    for m, p in [("GET", "/paid/api/me"), ("POST", "/paid/api/webhooks/stripe"),
                 ("GET", f"/paid/api/tenants/{w.tid}/calibrated_data/x.csv")]:
        assert w.call(m, p, token())[0] == 404


@pytest.mark.parametrize("env", [
    {"RURALSIM_STRIPE_MODE": "live"},
    {"STRIPE_SECRET_KEY": "sk_live_abc"},
    {"STRIPE_SECRET_KEY": "rk_live_abc", "RURALSIM_STRIPE_MODE": "live"},
])
def test_live_payments_refused_before_filing_accepted(env):
    with pytest.raises(ConfigError):
        from_env(env)


def test_live_allowed_only_after_filing_accepted():
    s = from_env({"RURALSIM_STRIPE_MODE": "live", "STRIPE_SECRET_KEY": "sk_live_x",
                  "RURALSIM_ENTITY_ACCEPTED": "yes"})
    assert s.stripe_mode == "live"


def test_unknown_sku_in_price_map_refused():
    with pytest.raises(ConfigError):
        check(Settings(stripe_prices={"price_x": "gold_plan"}))


def test_live_event_refused_in_test_mode():
    w = World()
    assert w.webhook("invoice.paid", w.paid_invoice(), livemode=True)[0] == 400
    assert w.st.q("SELECT * FROM entitlements") == []


# ---- identity --------------------------------------------------------------------------------
def test_password_only_token_refused():
    with pytest.raises(AuthError):
        verify_token(token(amr=("pwd",)), issuer=ISS, audience=AUD, key_for=lambda t: KEY.public_key())


def test_mfa_or_passkey_accepted_and_passkey_marked_phishing_resistant():
    k = lambda t: KEY.public_key()
    assert verify_token(token(amr=("pwd", "mfa")), issuer=ISS, audience=AUD, key_for=k).phishing_resistant is False
    assert verify_token(token(amr=("hwk",)), issuer=ISS, audience=AUD, key_for=k).phishing_resistant is True


@pytest.mark.parametrize("kw", [dict(life=3600), dict(iss="https://evil.test"), dict(aud="other"),
                                dict(life=-120)])
def test_bad_tokens_refused(kw):
    with pytest.raises(AuthError):
        verify_token(token(**kw), issuer=ISS, audience=AUD, key_for=lambda t: KEY.public_key())


def test_symmetric_and_none_algorithms_refused():
    hs = jwt.encode({"iss": ISS, "aud": AUD, "sub": "x", "iat": int(time.time()),
                     "exp": int(time.time()) + 60, "amr": ["hwk"]}, "s" * 40, algorithm="HS256")
    with pytest.raises(AuthError):
        verify_token(hs, issuer=ISS, audience=AUD, key_for=lambda t: "s" * 40)
    none = jwt.encode({"sub": "x"}, None, algorithm="none")
    with pytest.raises(AuthError):
        verify_token(none, issuer=ISS, audience=AUD, key_for=lambda t: KEY.public_key())


def test_accounts_are_ruralsim_ids_not_provider_ids():
    w = World()
    assert w.user.startswith("rsa_") and len(w.user) == 30 and "user-1" not in w.user


# ---- payment gates access --------------------------------------------------------------------
def test_no_payment_no_access_then_paid_invoice_opens_it():
    w = World()
    path = f"/paid/api/tenants/{w.tid}/calibrated_data/rates.csv"
    assert w.call("GET", path, token())[0] == 402
    assert w.webhook("invoice.paid", w.paid_invoice())[0] == 200
    code, body = w.call("GET", path, token())
    assert code == 200 and body["url"].endswith(f"tenants/{w.tid}/rates.csv")


def test_bad_signature_grants_nothing():
    w = World()
    assert w.webhook("invoice.paid", w.paid_invoice(), secret="whsec_wrong")[0] == 400
    assert w.st.q("SELECT * FROM entitlements") == []


def test_stale_signature_refused():
    w = World()
    p = json.dumps({"id": "evt_old", "type": "invoice.paid", "livemode": False,
                    "data": {"object": w.paid_invoice()}}).encode()
    code, _ = w.call("POST", "/paid/api/webhooks/stripe", body=p,
                     headers={"HTTP_STRIPE_SIGNATURE": sign(p, t=int(time.time()) - 3600)})
    assert code == 400


def test_webhook_replay_is_idempotent():
    w = World()
    w.webhook("invoice.paid", w.paid_invoice(), eid="evt_same")
    assert w.webhook("invoice.paid", w.paid_invoice(), eid="evt_same")[1]["outcome"] == "duplicate"
    assert len(w.st.q("SELECT * FROM entitlements")) == 1


def test_unknown_customer_and_unknown_price_grant_nothing():
    w = World()
    assert w.webhook("invoice.paid", w.paid_invoice(customer="cus_other"))[1]["outcome"] == "unmatched"
    assert w.webhook("invoice.paid", w.paid_invoice(inv="in_2", price="price_x"))[1]["outcome"] == "granted:0"
    assert w.st.q("SELECT * FROM entitlements") == []


def test_refund_revokes_and_dispute_suspends_then_restores():
    w = World()
    path = f"/paid/api/tenants/{w.tid}/calibrated_data/rates.csv"
    w.webhook("invoice.paid", w.paid_invoice())
    w.webhook("charge.dispute.created", {"id": "dp_1", "payment_intent": "pi_in_1"})
    assert w.call("GET", path, token())[0] == 402
    w.webhook("charge.dispute.closed", {"id": "dp_1", "payment_intent": "pi_in_1", "status": "won"})
    assert w.call("GET", path, token())[0] == 200
    w.webhook("charge.refunded", {"id": "ch_1", "payment_intent": "pi_in_1", "amount": 600000,
                                  "amount_refunded": 600000})
    assert w.call("GET", path, token())[0] == 402


def test_expiry_then_read_only_grace_then_closed():
    w = World()
    start = datetime.now(UTC) - timedelta(days=365 + 10)
    entitlements.grant(w.st, actor="t", tenant_id=w.tid, sku="county_hosted", source="invoice",
                       source_ref="INV-1", amount_cents=1, period_start=start,
                       source_of_funds="general_fund")
    assert entitlements.features(w.st, w.tid, 30)["calibrated_data"] == "read_only"
    assert entitlements.features(w.st, w.tid, 5) == {}


def test_one_time_sku_has_no_grace():
    w = World()
    start = datetime.now(UTC) - timedelta(days=181)
    entitlements.grant(w.st, actor="t", tenant_id=w.tid, sku="scenario_study", source="invoice",
                       source_ref="INV-2", amount_cents=1, period_start=start,
                       source_of_funds="general_fund")
    assert entitlements.features(w.st, w.tid, 30) == {}


# ---- government buyers: PO and check ---------------------------------------------------------
def invoice_body(w, **kw):
    b = {"invoice_no": "RS-2027-0001", "tenant_id": w.tid, "sku": "county_hosted",
         "amount_cents": 600000, "method": "check", "paid_on": "2026-12-01T00:00:00",
         "po_number": "PO-123", "source_of_funds": "general_fund"}
    b.update(kw)
    return json.dumps(b).encode()


def test_operator_with_passkey_records_a_paid_check():
    w = World()
    op_tok = token(sub="operator", amr=("hwk",))
    code, body = w.call("POST", "/paid/api/admin/invoices", op_tok, invoice_body(w))
    assert code == 201
    assert "calibrated_data" in entitlements.features(w.st, w.tid, 30)


def test_invoice_recording_refused_without_passkey_or_for_non_operator():
    w = World()
    assert w.call("POST", "/paid/api/admin/invoices", token(sub="operator", amr=("mfa",)),
                  invoice_body(w))[0] == 404
    assert w.call("POST", "/paid/api/admin/invoices", token(), invoice_body(w))[0] == 404
    assert w.st.q("SELECT * FROM invoices") == []


def test_future_paid_date_refused():
    w = World()
    future = (datetime.now(UTC) + timedelta(days=3)).replace(tzinfo=None).isoformat()
    assert w.call("POST", "/paid/api/admin/invoices", token(sub="operator"),
                  invoice_body(w, paid_on=future))[0] == 409


def test_single_county_cap_enforced():
    w = World()
    w.call("POST", "/paid/api/admin/invoices", token(sub="operator"), invoice_body(w, amount_cents=4_000_000))
    code, body = w.call("POST", "/paid/api/admin/invoices", token(sub="operator"),
                        invoice_body(w, invoice_no="RS-2027-0002", amount_cents=1_000_000))
    assert code == 409 and "50,000" in body["error"]


@pytest.mark.parametrize("payer", ["electric_utility", "electric_cooperative", "data_center_developer",
                                   "affiliate", "something_new"])
def test_refused_payers_never_get_access(payer):
    w = World()
    bad = w.st.create_tenant(name="X", kind="county", fips5="48001", payer_class=payer, attested_by=w.op)
    with pytest.raises(entitlements.Refused):
        entitlements.grant(w.st, actor="t", tenant_id=bad, sku="county_hosted", source="invoice",
                           source_ref="INV-9", amount_cents=1, period_start=datetime.now(UTC),
                           source_of_funds="general_fund")
    assert w.st.one("SELECT outcome FROM audit_log ORDER BY seq DESC LIMIT 1")["outcome"] == "refuse"


@pytest.mark.parametrize("funds", [None, "applicant_fee", "developer_reimbursement", "utility_grant"])
def test_order_without_public_source_of_funds_opens_nothing(funds):
    w = World()
    w.webhook("invoice.paid", w.paid_invoice(funds=funds))
    assert w.st.q("SELECT * FROM entitlements") == []
    assert w.call("POST", "/paid/api/admin/invoices", token(sub="operator"),
                  invoice_body(w, source_of_funds=funds or ""))[0] == 409


def test_software_vendor_may_pay_for_integration_support_only_and_it_opens_nothing():
    w = World()
    v = w.st.create_tenant(name="Vendor", kind="other_public", payer_class="software_vendor",
                           attested_by=w.op)
    entitlements.grant(w.st, actor="t", tenant_id=v, sku="integration_support", source="invoice",
                       source_ref="INV-V", amount_cents=15500, period_start=datetime.now(UTC),
                       source_of_funds="other_public_funds")
    assert entitlements.features(w.st, v, 30) == {}
    with pytest.raises(entitlements.Refused):
        entitlements.grant(w.st, actor="t", tenant_id=v, sku="county_hosted", source="invoice",
                           source_ref="INV-V2", amount_cents=1, period_start=datetime.now(UTC),
                           source_of_funds="other_public_funds")


def test_hosted_tenant_can_export_its_data_through_the_grace_period():
    w = World()
    start = datetime.now(UTC) - timedelta(days=370)
    entitlements.grant(w.st, actor="t", tenant_id=w.tid, sku="county_hosted", source="invoice",
                       source_ref="INV-E", amount_cents=1, period_start=start,
                       source_of_funds="general_fund")
    assert w.call("GET", f"/paid/api/tenants/{w.tid}/export/all.zip", token())[0] == 200
    assert w.call("GET", f"/paid/api/tenants/{w.tid}/agreements/list.json", token())[0] == 200


# ---- tenant isolation and least privilege ----------------------------------------------------
def test_other_tenants_data_looks_like_it_does_not_exist():
    w = World()
    other = w.st.create_tenant(name="Bell", kind="county", fips5="48027", payer_class="county",
                               attested_by=w.op)
    entitlements.grant(w.st, actor="t", tenant_id=other, sku="county_hosted", source="invoice",
                       source_ref="INV-B", amount_cents=1, period_start=datetime.now(UTC),
                       source_of_funds="general_fund")
    assert w.call("GET", f"/paid/api/tenants/{other}/calibrated_data/rates.csv", token())[0] == 404
    assert w.call("GET", "/paid/api/tenants/rst_nonexistent/calibrated_data/x.csv", token())[0] == 404


def test_viewer_cannot_upload_and_path_traversal_refused():
    w = World()
    w.call("POST", "/paid/api/admin/invoices", token(sub="operator"), invoice_body(w, sku="calibration",
                                                                                   amount_cents=450000))
    v = w.st.account_for(ISS, "viewer-1", create=True)
    w.st.add_member(w.op, v, w.tid, "viewer")
    assert w.call("PUT", f"/paid/api/tenants/{w.tid}/calibration_upload/a.csv", token(sub="viewer-1"),
                  b"x\n1\n")[0] == 404
    with pytest.raises(ValueError):
        tenant_data.object_key(w.tid, "../rst_other/a.csv")


def test_upload_with_resident_personal_data_refused_and_clean_upload_stored():
    w = World()
    w.call("POST", "/paid/api/admin/invoices", token(sub="operator"), invoice_body(w, sku="calibration",
                                                                                   amount_cents=450000))
    p = f"/paid/api/tenants/{w.tid}/calibration_upload/rates.csv"
    assert w.call("PUT", p, token(), b"owner_name,value\nJane Roe,1\n")[0] == 422
    assert w.call("PUT", p, token(), b"tract,note\n1,call 555-123-4567\n")[0] == 422
    assert w.call("PUT", p, token(), b"meter_id,kwh\n9,100\n")[0] == 422
    code, _ = w.call("PUT", p, token(), b"taxing_unit,rate_per_100\nHill County,0.452647\n")
    assert code == 201 and w.stored == {f"tenants/{w.tid}/rates.csv": b"taxing_unit,rate_per_100\nHill County,0.452647\n"}


def test_audit_log_is_chained_and_append_only():
    w = World()
    w.call("GET", f"/paid/api/tenants/{w.tid}/calibrated_data/x.csv", token())
    assert w.st.verify_audit_chain()
    import sqlite3
    with pytest.raises(sqlite3.DatabaseError):
        w.st.x("UPDATE audit_log SET outcome='allow'")
    with pytest.raises(sqlite3.DatabaseError):
        w.st.x("DELETE FROM audit_log")


def test_no_card_or_password_columns_anywhere():
    cols = (ROOT / "services" / "paid_access" / "schema.sql").read_text().lower()
    for bad in ("card_number", "pan", "cvc", "cvv", "exp_month", "password", "secret", "ssn"):
        assert f" {bad} " not in cols and f"\n  {bad} " not in cols


# ---- free tier stays free --------------------------------------------------------------------
def test_no_free_output_is_a_paid_feature():
    banned = {"screen", "brief", "resident_view", "fiscal_range", "validation", "api", "export"}
    assert not (catalog.FEATURES & banned)


def test_public_site_has_no_login_gate():
    for f in (ROOT / "site").glob("*.html"):
        t = f.read_text(errors="ignore").lower()
        for needle in ("/paid/api", "authorization: bearer", "sign in to view", "login required"):
            assert needle not in t, f"{f.name} mentions {needle}"


def test_service_is_not_deployed_by_the_site():
    # Vercel deploys functions from api/; the paid service lives in services/ until D-414 step 2.
    assert not (ROOT / "api").exists()
    assert "paid" not in (ROOT / "vercel.json").read_text()
