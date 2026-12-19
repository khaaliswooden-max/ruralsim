"""WSGI app for the paid tier. Every route lives under /paid/api/. With the flag off, every
request gets 404 and nothing is read. No public page, screen, brief, API or export is served
here, so none of them can ever require a login (D-404, D-411)."""
from __future__ import annotations

import json
from datetime import datetime, timezone

from . import catalog, entitlements, payments_stripe, tenant_data
from .config import Settings
from .identity import AuthError, verify_token
from .store import Store

PREFIX = "/paid/api/"


class App:
    def __init__(self, settings: Settings, store: Store, key_for, signer, writer):
        """signer(key) -> a signed GET URL that expires in 300 s; writer(key, body) stores an
        upload that passed the checks. Both talk to the private tenant bucket only."""
        self.s, self.st, self.key_for = settings, store, key_for
        self.signer, self.writer = signer, writer

    def __call__(self, environ, start_response):
        status, body = self.route(environ)
        data = json.dumps(body).encode()
        start_response(status, [("Content-Type", "application/json"),
                                ("Cache-Control", "no-store"),
                                ("Content-Length", str(len(data)))])
        return [data]

    # -----------------------------------------------------------------------------------------
    def route(self, env):
        path, method = env.get("PATH_INFO", ""), env.get("REQUEST_METHOD", "GET")
        if not self.s.enabled or not path.startswith(PREFIX):
            return "404 Not Found", {"error": "not found"}
        parts = path[len(PREFIX):].strip("/").split("/")
        if parts == ["webhooks", "stripe"] and method == "POST":
            return self.stripe(env)
        try:
            who = self.principal(env)
        except AuthError as e:
            self.st.audit("anonymous", "auth", "deny", path=path, reason=str(e))
            return "401 Unauthorized", {"error": str(e)}
        account = self.st.account_for(who.issuer, who.subject, create=parts == ["me"])
        if account is None:
            self.st.audit("anonymous", "auth", "deny", path=path, reason="no RuralSim account")
            return "403 Forbidden", {"error": "no RuralSim account"}
        if parts == ["me"] and method == "GET":
            return "200 OK", self.me(account)
        if parts[:1] == ["tenants"] and len(parts) >= 3:
            return self.tenant_route(account, parts[1], parts[2:], method, env)
        if parts == ["admin", "invoices"] and method == "POST":
            return self.record_invoice(account, who, env)
        return "404 Not Found", {"error": "not found"}

    def principal(self, env):
        h = env.get("HTTP_AUTHORIZATION", "")
        if not h.startswith("Bearer "):
            raise AuthError("sign in required")
        return verify_token(h[7:], issuer=self.s.oidc_issuer, audience=self.s.oidc_audience,
                            key_for=self.key_for)

    def me(self, account):
        out = []
        for m in self.st.q("SELECT m.tenant_id, m.role, t.name FROM memberships m JOIN tenants t "
                           "USING (tenant_id) WHERE m.account_id=?", account):
            out.append({"tenant_id": m["tenant_id"], "name": m["name"], "role": m["role"],
                        "features": entitlements.features(self.st, m["tenant_id"], self.s.grace_days)})
        return {"account_id": account, "tenants": out}

    # -----------------------------------------------------------------------------------------
    def authorize(self, account, tenant_id, resource, action):
        """Membership, role and a paid feature, all checked on the server for this tenant."""
        role = self.st.role_in(account, tenant_id)
        feature = catalog.RESOURCE_FEATURE.get(resource)
        level = entitlements.features(self.st, tenant_id, self.s.grace_days).get(feature) \
            if role and feature else None
        ok = bool(role and feature and action in catalog.ROLE_ACTIONS[role] and level
                  and (level == "full" or action == "read"))
        why = ("not a member" if not role else "unknown resource" if not feature else
               "role does not allow this" if action not in catalog.ROLE_ACTIONS[role] else
               "not paid or expired" if not level else
               "term ended: read-only grace" if not ok else "ok")
        self.st.audit(account, f"{resource}.{action}", "allow" if ok else "deny", tenant_id,
                      reason=why)
        return ok, why

    def tenant_route(self, account, tenant_id, rest, method, env):
        resource = rest[0]
        action = {"GET": "read", "PUT": "upload"}.get(method)
        if action is None or len(rest) != 2:
            return "404 Not Found", {"error": "not found"}
        ok, why = self.authorize(account, tenant_id, resource, action)
        if not ok:
            # Same answer for "no such tenant" and "not yours", so tenant ids cannot be probed.
            return ("402 Payment Required", {"error": why}) if why.startswith(("not paid", "term")) \
                else ("404 Not Found", {"error": "not found"})
        try:
            key = tenant_data.object_key(tenant_id, rest[1])
        except ValueError:
            return "400 Bad Request", {"error": "bad object name"}
        if action == "upload":
            try:
                body = _body(env, limit=50 * 1024 * 1024)
                tenant_data.check_upload(rest[1], body)
            except (tenant_data.PersonalData, UnicodeDecodeError, ValueError) as e:
                self.st.audit(account, "upload.check", "refuse", tenant_id, reason=str(e)[:200])
                return "422 Unprocessable Entity", {"error": str(e)}
            self.writer(key, body)
            self.st.audit(account, "upload.store", "allow", tenant_id, key=key, bytes=len(body))
            return "201 Created", {"key": key}
        return "200 OK", {"url": self.signer(key), "expires_in_s": 300}

    # -----------------------------------------------------------------------------------------
    def record_invoice(self, account, who, env):
        if account not in self.s.operator_accounts or not who.phishing_resistant:
            self.st.audit(account, "invoice.record", "deny", reason="operator with passkey only")
            return "404 Not Found", {"error": "not found"}
        b = json.loads(_body(env, limit=64 * 1024) or b"{}")
        try:
            eid = entitlements.record_invoice(
                self.st, operator=account, invoice_no=b["invoice_no"], tenant_id=b["tenant_id"],
                sku=b["sku"], amount_cents=int(b["amount_cents"]), method=b["method"],
                paid_on=datetime.fromisoformat(b["paid_on"]).replace(tzinfo=timezone.utc),
                source_of_funds=b["source_of_funds"], po_number=b.get("po_number"))
        except (KeyError, ValueError) as e:
            return "400 Bad Request", {"error": f"bad request: {e}"}
        except entitlements.Refused as e:
            return "409 Conflict", {"error": str(e)}
        return "201 Created", {"entitlement_id": eid}

    def stripe(self, env):
        try:
            out = payments_stripe.handle(self.st, self.s, _body(env, limit=1024 * 1024),
                                         env.get("HTTP_STRIPE_SIGNATURE", ""))
        except payments_stripe.WebhookRejected as e:
            return "400 Bad Request", {"error": str(e)}
        return "200 OK", {"outcome": out}


def _body(env, limit):
    n = int(env.get("CONTENT_LENGTH") or 0)
    if n > limit:
        raise ValueError("body too large")
    return env["wsgi.input"].read(n) if n else b""
