"""RuralSim accounts on a standard OIDC provider.

Credentials (passkeys first, password + MFA as fallback) live with the identity provider
chosen under D-414; this service never sees a password or a passkey private key. It verifies
the provider's signed access token (OIDC / OAuth 2.1 bearer, RFC 9068 shape) with PyJWT, and
maps the provider's (issuer, subject) to a RuralSim account id it issues itself.
"""
from __future__ import annotations

from dataclasses import dataclass

import jwt

ALLOWED_ALGS = ["RS256", "ES256", "EdDSA"]   # asymmetric only; "none" and HS* never accepted
MAX_TOKEN_LIFETIME_S = 15 * 60
# RFC 8176 method references. A password alone ("pwd") is not enough for paid data.
PHISHING_RESISTANT = {"hwk", "swk"}          # passkey / security key
STRONG = PHISHING_RESISTANT | {"mfa"}


class AuthError(Exception):
    pass


@dataclass(frozen=True)
class Principal:
    issuer: str
    subject: str
    amr: frozenset
    phishing_resistant: bool


def verify_token(token: str, *, issuer: str, audience: str, key_for) -> Principal:
    """key_for(token) returns the verification key (a PyJWKClient's signing key in service)."""
    try:
        header = jwt.get_unverified_header(token)
        if header.get("alg") not in ALLOWED_ALGS:
            raise AuthError("token algorithm not allowed")
        claims = jwt.decode(token, key_for(token), algorithms=ALLOWED_ALGS, audience=audience,
                            issuer=issuer, leeway=30,
                            options={"require": ["exp", "iat", "iss", "aud", "sub"]})
    except jwt.PyJWTError as e:
        raise AuthError(f"invalid token: {type(e).__name__}") from None
    if claims["exp"] - claims["iat"] > MAX_TOKEN_LIFETIME_S:
        raise AuthError("token lifetime longer than 15 minutes")
    amr = frozenset(claims.get("amr") or [])
    if not amr & STRONG:
        raise AuthError("sign in with a passkey or with multi-factor authentication")
    return Principal(claims["iss"], claims["sub"], amr, bool(amr & PHISHING_RESISTANT))


def jwks_key_for(jwks_url: str):
    client = jwt.PyJWKClient(jwks_url, cache_keys=True, lifespan=300)
    return lambda token: client.get_signing_key_from_jwt(token).key
