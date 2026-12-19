"""Flags and settings. Every default is the safe one: off, test mode, no live keys."""
from __future__ import annotations

import json
import os
from dataclasses import dataclass, field


class ConfigError(RuntimeError):
    pass


@dataclass(frozen=True)
class Settings:
    enabled: bool = False                 # RURALSIM_PAID_ACCESS=on
    entity_accepted: bool = False         # RURALSIM_ENTITY_ACCEPTED=yes, set only after Texas accepts the filing (E2)
    stripe_mode: str = "test"             # "test" | "live"; live refused until entity_accepted
    stripe_secret_key: str = ""
    stripe_webhook_secret: str = ""
    stripe_prices: dict = field(default_factory=dict)   # Stripe price id -> SKU (catalog.SKUS)
    oidc_issuer: str = ""
    oidc_audience: str = ""
    oidc_jwks_url: str = ""
    operator_accounts: frozenset = frozenset()          # RuralSim account ids allowed to record invoices
    grace_days: int = 30                  # read-only access after an annual term ends
    db_path: str = ":memory:"


def from_env(env: dict | None = None) -> Settings:
    e = os.environ if env is None else env
    s = Settings(
        enabled=e.get("RURALSIM_PAID_ACCESS", "off") == "on",
        entity_accepted=e.get("RURALSIM_ENTITY_ACCEPTED", "no") == "yes",
        stripe_mode=e.get("RURALSIM_STRIPE_MODE", "test"),
        stripe_secret_key=e.get("STRIPE_SECRET_KEY", ""),
        stripe_webhook_secret=e.get("STRIPE_WEBHOOK_SECRET", ""),
        stripe_prices=json.loads(e.get("RURALSIM_STRIPE_PRICES", "{}")),
        oidc_issuer=e.get("RURALSIM_OIDC_ISSUER", ""),
        oidc_audience=e.get("RURALSIM_OIDC_AUDIENCE", ""),
        oidc_jwks_url=e.get("RURALSIM_OIDC_JWKS_URL", ""),
        operator_accounts=frozenset(x for x in e.get("RURALSIM_OPERATORS", "").split(",") if x),
        grace_days=int(e.get("RURALSIM_GRACE_DAYS", "30")),
        db_path=e.get("RURALSIM_PAID_DB", ":memory:"),
    )
    check(s)
    return s


def check(s: Settings) -> None:
    """Refuse any setting that could take live money or open live accounts before E2."""
    if s.stripe_mode not in ("test", "live"):
        raise ConfigError("RURALSIM_STRIPE_MODE must be test or live")
    live_key = s.stripe_secret_key.startswith(("sk_live_", "rk_live_"))
    if (s.stripe_mode == "live" or live_key) and not s.entity_accepted:
        raise ConfigError("live payments are refused until the Texas filing is accepted (D-411, E2)")
    if s.stripe_mode == "test" and live_key:
        raise ConfigError("a live Stripe key was given in test mode")
    if s.grace_days < 0 or s.grace_days > 60:
        raise ConfigError("grace_days must be 0-60")
    from .catalog import SKUS
    bad = sorted(set(s.stripe_prices.values()) - set(SKUS))
    if bad:
        raise ConfigError(f"Stripe prices map to unknown SKUs: {bad}")
