"""Storage. Every read of tenant data takes a tenant id that the caller has already authorized."""
from __future__ import annotations

import hashlib
import json
import secrets
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

SCHEMA = (Path(__file__).parent / "schema.sql").read_text()
_ALPHABET = "0123456789abcdefghjkmnpqrstvwxyz"   # Crockford base32, lower case


def new_id(prefix: str) -> str:
    return prefix + "".join(secrets.choice(_ALPHABET) for _ in range(26))


def now() -> datetime:
    return datetime.now(timezone.utc)


def iso(d: datetime) -> str:
    return d.astimezone(timezone.utc).isoformat(timespec="seconds")


class Store:
    def __init__(self, path: str = ":memory:"):
        self.db = sqlite3.connect(path, isolation_level=None)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA foreign_keys = ON")
        self.db.executescript(SCHEMA)
        # Audit rows can be added, never changed or removed.
        self.db.executescript("""
          CREATE TRIGGER IF NOT EXISTS audit_no_update BEFORE UPDATE ON audit_log
            BEGIN SELECT RAISE(ABORT, 'audit log is append-only'); END;
          CREATE TRIGGER IF NOT EXISTS audit_no_delete BEFORE DELETE ON audit_log
            BEGIN SELECT RAISE(ABORT, 'audit log is append-only'); END;
        """)

    def q(self, sql: str, *args):
        return self.db.execute(sql, args).fetchall()

    def one(self, sql: str, *args):
        return self.db.execute(sql, args).fetchone()

    def x(self, sql: str, *args):
        return self.db.execute(sql, args)

    # ---- audit ------------------------------------------------------------------------------
    def audit(self, actor: str, action: str, outcome: str, tenant_id: str | None = None,
              **detail) -> None:
        last = self.one("SELECT hash FROM audit_log ORDER BY seq DESC LIMIT 1")
        prev = last["hash"] if last else "0" * 64
        at = iso(now())
        body = json.dumps(detail, sort_keys=True, default=str)
        h = hashlib.sha256("\x1f".join([prev, at, actor, tenant_id or "", action, outcome, body])
                           .encode()).hexdigest()
        self.x("INSERT INTO audit_log (at, actor, tenant_id, action, outcome, detail, prev_hash, hash)"
               " VALUES (?,?,?,?,?,?,?,?)", at, actor, tenant_id, action, outcome, body, prev, h)

    def verify_audit_chain(self) -> bool:
        prev = "0" * 64
        for r in self.q("SELECT * FROM audit_log ORDER BY seq"):
            h = hashlib.sha256("\x1f".join([prev, r["at"], r["actor"], r["tenant_id"] or "",
                                            r["action"], r["outcome"], r["detail"]]).encode()).hexdigest()
            if r["prev_hash"] != prev or r["hash"] != h:
                return False
            prev = h
        return True

    # ---- accounts and tenants ---------------------------------------------------------------
    def account_for(self, issuer: str, subject: str, create: bool = False) -> str | None:
        r = self.one("SELECT account_id, disabled_at FROM accounts WHERE idp_issuer=? AND idp_subject=?",
                     issuer, subject)
        if r:
            return None if r["disabled_at"] else r["account_id"]
        if not create:
            return None
        aid = new_id("rsa_")
        self.x("INSERT INTO accounts VALUES (?,?,?,?,NULL)", aid, issuer, subject, iso(now()))
        self.audit("system", "account.create", "grant", account=aid)
        return aid

    def create_tenant(self, *, name: str, kind: str, payer_class: str, attested_by: str,
                      fips5: str | None = None, parent: str | None = None) -> str:
        tid = new_id("rst_")
        if fips5 is not None and (len(fips5) != 5 or not fips5.isdigit()):
            raise ValueError("fips5 must be a zero-padded 5-character string")
        self.x("INSERT INTO tenants (tenant_id,name,kind,fips5,parent_tenant_id,payer_class,"
               "payer_attested_by,created_at) VALUES (?,?,?,?,?,?,?,?)",
               tid, name, kind, fips5, parent, payer_class, attested_by, iso(now()))
        self.audit(attested_by, "tenant.create", "grant", tid, kind=kind, payer_class=payer_class)
        return tid

    def add_member(self, actor: str, account_id: str, tenant_id: str, role: str) -> None:
        self.x("INSERT OR REPLACE INTO memberships VALUES (?,?,?)", account_id, tenant_id, role)
        self.audit(actor, "member.set", "grant", tenant_id, account=account_id, role=role)

    def role_in(self, account_id: str, tenant_id: str) -> str | None:
        r = self.one("SELECT role FROM memberships WHERE account_id=? AND tenant_id=?",
                     account_id, tenant_id)
        return r["role"] if r else None
