"""JWKS fetching and asymmetric JWT verification for Supabase (#218).

Supabase projects signed with ES256/RS256 expose their public keys at
``/auth/v1/.well-known/jwks.json``. Before this module the backend only
verified HS256 tokens against ``SUPABASE_JWT_SECRET``, so any project using
the (now default) asymmetric signing algorithm failed verification with a
confusing "signature mismatch".

Security invariants enforced here:

* Algorithm families never mix. An HS256 token is verified *only* against the
  shared secret; an RS*/ES*/PS* token is verified *only* against JWKS keys,
  and only with algorithms matching the key's type (``kty``). This blocks the
  classic algorithm-confusion attack where a token is re-signed as HS256 using
  a server's *public* key as the HMAC secret.
* ``alg: none`` and anything outside the allowlist is rejected before any
  network or key material is touched.
* Fail closed: an unreachable JWKS endpoint or an unknown ``kid`` denies the
  token rather than skipping verification.
"""

from __future__ import annotations

import asyncio
import logging
import time
from typing import Awaitable, Callable, Optional
from urllib.parse import urlparse

from jose import jwk
from jose.jwk import Key

logger = logging.getLogger(__name__)

# Algorithms whose verification key comes from a JWKS endpoint, grouped by the
# key type that may verify them.
_RSA_ALGORITHMS = frozenset({"RS256", "RS384", "RS512", "PS256", "PS384", "PS512"})
_EC_ALGORITHMS = frozenset({"ES256", "ES384", "ES512"})
ASYMMETRIC_ALGORITHMS = _RSA_ALGORITHMS | _EC_ALGORITHMS

# Algorithms the HS256 path owns. Everything not in ASYMMETRIC_ALGORITHMS and
# not here (none, HS384, HS512, unknown) is rejected outright.
SUPPORTED_SYMMETRIC = frozenset({"HS256"})

DEFAULT_JWKS_TTL_SECONDS = 300


def jwks_url_from_supabase(supabase_url: Optional[str]) -> Optional[str]:
    """Derive the JWKS endpoint from a Supabase project URL.

    ``https://abc123.supabase.co`` ->
    ``https://abc123.supabase.co/auth/v1/.well-known/jwks.json``

    Returns ``None`` when the URL is missing or malformed.
    """
    if not supabase_url:
        return None
    parsed = urlparse(supabase_url.strip())
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        return None
    return f"{parsed.scheme}://{parsed.netloc}/auth/v1/.well-known/jwks.json"


def algorithms_for_key(key: Key) -> frozenset:
    """The algorithm families a constructed JWK may verify.

    Uses isinstance against the jose key classes — constructed cryptography
    keys (``CryptographyRSAKey``/``CryptographyECKey``) expose no ``kty``
    attribute, but register cleanly with these bases.
    """
    if isinstance(key, jwk.RSAKey):
        return _RSA_ALGORITHMS
    if isinstance(key, jwk.ECKey):
        return _EC_ALGORITHMS
    return frozenset()


class JwksCache:
    """TTL-cached JWKS key lookup with refresh-on-miss for key rotation.

    ``fetcher`` is an async callable returning the parsed JWKS document
    (``{"keys": [...]}``); it defaults to an httpx GET and is injectable so
    tests never touch the network.
    """

    def __init__(
        self,
        url: Optional[str],
        ttl_seconds: int = DEFAULT_JWKS_TTL_SECONDS,
        fetcher: Optional[Callable[[], Awaitable[dict]]] = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.url = url
        self.ttl_seconds = ttl_seconds
        self._fetcher = fetcher
        self._clock = clock
        self._keys: dict = {}
        self._fetched_at: float = 0.0
        self._lock = asyncio.Lock()

    async def _default_fetcher(self) -> dict:
        import httpx

        async with httpx.AsyncClient(timeout=5.0) as client:
            response = await client.get(self.url)
            response.raise_for_status()
            return response.json()

    async def _refresh(self) -> None:
        fetcher = self._fetcher or self._default_fetcher
        try:
            document = await fetcher()
            keys = document.get("keys", []) if isinstance(document, dict) else []
        except Exception:
            # Fail closed: keep the previous key set (if any) but never treat a
            # fetch error as "no keys" — the caller denies on unknown kid anyway.
            logger.warning("JWKS fetch failed for %s", self.url, exc_info=True)
            return
        parsed: dict = {}
        for entry in keys:
            if not isinstance(entry, dict):
                continue
            try:
                key = jwk.construct(entry)
            except Exception:
                logger.warning("Skipping malformed JWKS entry: %r", entry.get("kid"))
                continue
            kid = entry.get("kid")
            if kid:
                parsed[kid] = key
        self._keys = parsed
        self._fetched_at = self._clock()
        logger.info("JWKS refreshed: %d key(s)", len(parsed))

    async def get_key(self, kid: Optional[str]) -> Optional[Key]:
        """Return the JWK for ``kid``, refreshing when stale or missing.

        A miss triggers exactly one forced re-fetch: a key can be rotated
        moments after a cached fetch, and denying on the first miss would
        log users out mid-rotation. A genuinely unknown kid still denies
        after the retry.
        """
        if not self.url:
            return None
        async with self._lock:
            stale = (self._clock() - self._fetched_at) > self.ttl_seconds
            if not self._keys or stale:
                await self._refresh()
            if kid is None:
                # No kid in the token header: only safe when exactly one key is
                # published; otherwise the key is ambiguous and we deny.
                if len(self._keys) == 1:
                    return next(iter(self._keys.values()))
                return None
            key = self._keys.get(kid)
            if key is None:
                await self._refresh()  # rotation retry, bounded to one
                key = self._keys.get(kid)
            return key