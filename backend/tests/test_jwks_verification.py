"""Tests for asymmetric (JWKS) Supabase JWT verification (#218).

Covers the algorithm-dispatch in verify_jwt_token: HS256 keeps the secret
path, RS*/ES* verify against JWKS keys, everything else is rejected, and the
algorithm families can never be mixed (confusion-forgery guard).
"""

import asyncio
import base64
import json

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec, rsa
from fastapi import HTTPException
from jose import jwt

import backend.main as backend_main
from backend.utils.jwks import JwksCache, jwks_url_from_supabase


def _b64u(value: int) -> str:
    length = (value.bit_length() + 7) // 8
    return base64.urlsafe_b64encode(value.to_bytes(length, "big")).rstrip(b"=").decode()


def _handcrafted_hs256_token(hmac_secret: bytes, payload: dict) -> str:
    """Craft an HS256 token manually, bypassing jose's asymmetric-key guard.

    Simulates an attacker who produced a confusion token with a different
    library: the HMAC secret is the server's PEM *public* key.
    """
    import hashlib
    import hmac

    def b64url(data: bytes) -> str:
        return base64.urlsafe_b64encode(data).rstrip(b"=").decode()

    header = b64url(json.dumps({"alg": "HS256", "typ": "JWT"}).encode())
    claims = b64url(json.dumps(payload).encode())
    signing_input = f"{header}.{claims}".encode()
    signature = hmac.new(hmac_secret, signing_input, hashlib.sha256).digest()
    return f"{header}.{claims}.{b64url(signature)}"


@pytest.fixture
def rsa_pair():
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    priv_pem = key.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
    )
    pub_pem = key.public_key().public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
    )
    nums = key.public_key().public_numbers()
    jwk_entry = {
        "kty": "RSA",
        "use": "sig",
        "alg": "RS256",
        "kid": "rsa-key-1",
        "n": _b64u(nums.n),
        "e": _b64u(nums.e),
    }
    return priv_pem, pub_pem, jwk_entry


@pytest.fixture
def ec_pair():
    key = ec.generate_private_key(ec.SECP256R1())
    priv_pem = key.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
    )
    pub_pem = key.public_key().public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
    )
    nums = key.public_key().public_numbers()
    jwk_entry = {
        "kty": "EC",
        "use": "sig",
        "alg": "ES256",
        "kid": "ec-key-1",
        "crv": "P-256",
        "x": _b64u(nums.x),
        "y": _b64u(nums.y),
    }
    return priv_pem, pub_pem, jwk_entry


def _cache_with(*jwk_entries) -> JwksCache:
    """A cache whose fetcher serves the given JWK entries without network."""

    async def fetcher():
        return {"keys": list(jwk_entries)}

    return JwksCache("https://project.supabase.co/auth/v1/.well-known/jwks.json", fetcher=fetcher)


def _verify(token: str) -> str:
    return asyncio.run(backend_main.verify_jwt_token(authorization=f"Bearer {token}"))


def _expect_401(token: str):
    with pytest.raises(HTTPException) as exc:
        _verify(token)
    assert exc.value.status_code == 401


# ---------------------------------------------------------------------------
# URL derivation
# ---------------------------------------------------------------------------


class TestJwksUrlDerivation:
    def test_derives_from_supabase_url(self):
        assert (
            jwks_url_from_supabase("https://abc123.supabase.co")
            == "https://abc123.supabase.co/auth/v1/.well-known/jwks.json"
        )

    def test_handles_trailing_whitespace_and_path(self):
        assert (
            jwks_url_from_supabase("  https://abc.supabase.co/  ")
            == "https://abc.supabase.co/auth/v1/.well-known/jwks.json"
        )

    @pytest.mark.parametrize("bad", [None, "", "   ", "not-a-url", "ftp://x.supabase.co"])
    def test_malformed_inputs_return_none(self, bad):
        assert jwks_url_from_supabase(bad) is None


# ---------------------------------------------------------------------------
# Asymmetric verification
# ---------------------------------------------------------------------------


class TestAsymmetricVerification:
    def test_rs256_token_verifies_against_jwks(self, rsa_pair, monkeypatch):
        priv, _, jwk_entry = rsa_pair
        monkeypatch.setattr(backend_main, "SUPABASE_JWKS_URL", "https://p.co/auth/v1/.well-known/jwks.json")
        monkeypatch.setattr(backend_main, "_jwks_cache", _cache_with(jwk_entry))
        token = jwt.encode(
            {"sub": "user-rsa", "aud": "authenticated"}, priv, algorithm="RS256",
            headers={"kid": "rsa-key-1"},
        )
        assert _verify(token) == "user-rsa"

    def test_es256_token_verifies_against_jwks(self, ec_pair, monkeypatch):
        priv, _, jwk_entry = ec_pair
        monkeypatch.setattr(backend_main, "SUPABASE_JWKS_URL", "https://p.co/auth/v1/.well-known/jwks.json")
        monkeypatch.setattr(backend_main, "_jwks_cache", _cache_with(jwk_entry))
        token = jwt.encode(
            {"sub": "user-ec", "aud": "authenticated"}, priv, algorithm="ES256",
            headers={"kid": "ec-key-1"},
        )
        assert _verify(token) == "user-ec"

    def test_token_signed_by_wrong_key_is_rejected(self, rsa_pair, monkeypatch):
        _, _, jwk_entry = rsa_pair
        rogue = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        rogue_pem = rogue.private_bytes(
            serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
        )
        monkeypatch.setattr(backend_main, "SUPABASE_JWKS_URL", "https://p.co/auth/v1/.well-known/jwks.json")
        monkeypatch.setattr(backend_main, "_jwks_cache", _cache_with(jwk_entry))
        token = jwt.encode(
            {"sub": "forged", "aud": "authenticated"}, rogue_pem, algorithm="RS256",
            headers={"kid": "rsa-key-1"},
        )
        _expect_401(token)

    def test_unknown_kid_is_rejected(self, rsa_pair, monkeypatch):
        priv, _, jwk_entry = rsa_pair
        monkeypatch.setattr(backend_main, "SUPABASE_JWKS_URL", "https://p.co/auth/v1/.well-known/jwks.json")
        monkeypatch.setattr(backend_main, "_jwks_cache", _cache_with(jwk_entry))
        token = jwt.encode(
            {"sub": "user", "aud": "authenticated"}, priv, algorithm="RS256",
            headers={"kid": "some-other-key"},
        )
        _expect_401(token)

    def test_key_rotation_refreshes_on_unknown_kid(self, rsa_pair, monkeypatch):
        priv, _, old_entry = rsa_pair
        new_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        new_pem = new_key.private_bytes(
            serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
        )
        nums = new_key.public_key().public_numbers()
        new_entry = {
            "kty": "RSA", "use": "sig", "alg": "RS256", "kid": "rsa-key-2",
            "n": _b64u(nums.n), "e": _b64u(nums.e),
        }

        calls = {"n": 0}

        async def fetcher():
            calls["n"] += 1
            # First fetch serves only the old key; rotation happens after.
            return {"keys": [old_entry] if calls["n"] == 1 else [old_entry, new_entry]}

        monkeypatch.setattr(backend_main, "SUPABASE_JWKS_URL", "https://p.co/auth/v1/.well-known/jwks.json")
        monkeypatch.setattr(
            backend_main, "_jwks_cache",
            JwksCache("https://p.co/auth/v1/.well-known/jwks.json", fetcher=fetcher, ttl_seconds=0),
        )
        token = jwt.encode(
            {"sub": "rotated", "aud": "authenticated"}, new_pem, algorithm="RS256",
            headers={"kid": "rsa-key-2"},
        )
        assert _verify(token) == "rotated"
        assert calls["n"] >= 2

    def test_family_mismatch_ec_key_with_rs_alg_is_rejected(self, rsa_pair, monkeypatch):
        """An RSA key must never verify an ES256 alg, even if the header claims it."""
        _, pub, jwk_entry = rsa_pair
        ec_key = ec.generate_private_key(ec.SECP256R1())
        # Sign with the EC key but claim kid of the RSA entry -> family guard fires.
        ec_pem = ec_key.private_bytes(
            serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
        )
        # jose refuses ES256 with an RSA key object; build the token with the EC
        # key and serve the RSA jwk under the same kid — the family check denies.
        token = jwt.encode(
            {"sub": "mismatch", "aud": "authenticated"}, ec_pem, algorithm="ES256",
            headers={"kid": "rsa-key-1"},
        )
        monkeypatch.setattr(backend_main, "SUPABASE_JWKS_URL", "https://p.co/auth/v1/.well-known/jwks.json")
        monkeypatch.setattr(backend_main, "_jwks_cache", _cache_with(jwk_entry))
        _expect_401(token)

    def test_alg_none_is_rejected_without_touching_keys(self, monkeypatch):
        def b64url(obj: dict) -> str:
            return base64.urlsafe_b64encode(json.dumps(obj).encode()).rstrip(b"=").decode()

        token = f"{b64url({'alg': 'none', 'typ': 'JWT'})}.{b64url({'sub': 'hacker', 'aud': 'authenticated'})}."
        monkeypatch.setattr(backend_main, "SUPABASE_JWKS_URL", "https://p.co/auth/v1/.well-known/jwks.json")
        monkeypatch.setattr(backend_main, "_jwks_cache", _cache_with())
        _expect_401(token)

    def test_hs384_is_rejected(self, monkeypatch):
        secret = "test-secret-key-for-jwt-verification-12345"
        token = jwt.encode({"sub": "u", "aud": "authenticated"}, secret, algorithm="HS384")
        monkeypatch.setattr(backend_main, "SUPABASE_JWT_SECRET", secret)
        _expect_401(token)

    def test_algorithm_confusion_token_cannot_be_forged_with_jose(
        self, rsa_pair, monkeypatch
    ):
        """The classic confusion attack: HS256 'signed' with the PEM public key.

        Defense in depth, tested at both layers:
        1. python-jose refuses to sign an HMAC token with an asymmetric key,
           so the forgery cannot even be produced with this library.
        2. Server-side, the HS256 path verifies *only* against
           SUPABASE_JWT_SECRET — a JWKS public key is never usable as an
           HMAC secret here (see TestHs256Regression for the routing).
        """
        from jose.exceptions import JWSError

        _, pub_pem, _ = rsa_pair
        with pytest.raises(JWSError):
            jwt.encode({"sub": "confused", "aud": "authenticated"}, pub_pem, algorithm="HS256")

        # And a hand-rolled confusion token (bypassing jose's guard) still
        # fails server-side: HS256 dispatch goes to the secret path, where
        # the public key is not the secret.
        monkeypatch.setattr(backend_main, "SUPABASE_JWT_SECRET", "the-real-shared-secret")
        forged = _handcrafted_hs256_token(pub_pem, {"sub": "confused", "aud": "authenticated"})
        _expect_401(forged)


# ---------------------------------------------------------------------------
# Dev / production fallbacks
# ---------------------------------------------------------------------------


class TestAsymmetricFallbacks:
    def test_dev_mode_without_jwks_allows_anonymous(self, monkeypatch):
        monkeypatch.setenv("FASTAPI_ENV", "development")
        monkeypatch.setattr(backend_main, "SUPABASE_JWKS_URL", None)
        token = jwt.encode({"sub": "u", "aud": "authenticated"}, "whatever", algorithm="HS256")
        # HS256 without a secret in dev -> anonymous (pre-existing behaviour).
        monkeypatch.setattr(backend_main, "SUPABASE_JWT_SECRET", None)
        assert _verify(token) == "anonymous"

    def test_production_without_jwks_config_is_misconfigured(self, rsa_pair, monkeypatch):
        priv, _, _ = rsa_pair
        monkeypatch.setenv("FASTAPI_ENV", "production")
        # Secret set, JWKS missing: an asymmetric token arrives and there is no
        # key material to verify it against.
        monkeypatch.setattr(backend_main, "SUPABASE_JWT_SECRET", "some-secret")
        monkeypatch.setattr(backend_main, "SUPABASE_JWKS_URL", None)
        token = jwt.encode(
            {"sub": "u", "aud": "authenticated"}, priv, algorithm="RS256", headers={"kid": "k"}
        )
        with pytest.raises(HTTPException) as exc:
            _verify(token)
        assert exc.value.status_code == 500
        assert "SUPABASE_JWKS_URL" in exc.value.detail

    def test_production_without_any_config_is_misconfigured(self, monkeypatch):
        """No secret AND no JWKS in production: 500 before the token is parsed."""
        monkeypatch.setenv("FASTAPI_ENV", "production")
        monkeypatch.setattr(backend_main, "SUPABASE_JWT_SECRET", None)
        monkeypatch.setattr(backend_main, "SUPABASE_JWKS_URL", None)
        with pytest.raises(HTTPException) as exc:
            _verify("Bearer anything-not-even-a-jwt")
        assert exc.value.status_code == 500
        assert "SUPABASE_JWT_SECRET" in exc.value.detail

    def test_dev_mode_asymmetric_without_jwks_allows_anonymous(self, monkeypatch):
        """RS/ES tokens in dev with no JWKS configured mirror the HS256 fallback."""
        monkeypatch.setenv("FASTAPI_ENV", "development")
        monkeypatch.setattr(backend_main, "SUPABASE_JWKS_URL", None)
        priv = rsa.generate_private_key(public_exponent=65537, key_size=2048).private_bytes(
            serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
        )
        token = jwt.encode({"sub": "u", "aud": "authenticated"}, priv, algorithm="RS256")
        assert _verify(token) == "anonymous"


# ---------------------------------------------------------------------------
# HS256 regression: the pre-#218 path must be untouched
# ---------------------------------------------------------------------------


class TestHs256Regression:
    def test_valid_hs256_still_verifies(self, monkeypatch):
        secret = "test-secret-key-for-jwt-verification-12345"
        monkeypatch.setattr(backend_main, "SUPABASE_JWT_SECRET", secret)
        token = jwt.encode({"sub": "legacy-user", "aud": "authenticated"}, secret, algorithm="HS256")
        assert _verify(token) == "legacy-user"

    def test_bad_signature_still_rejected(self, monkeypatch):
        monkeypatch.setattr(backend_main, "SUPABASE_JWT_SECRET", "secret-one")
        token = jwt.encode({"sub": "u", "aud": "authenticated"}, "secret-two", algorithm="HS256")
        _expect_401(token)

    def test_missing_sub_still_rejected(self, monkeypatch):
        secret = "test-secret-key-for-jwt-verification-12345"
        monkeypatch.setattr(backend_main, "SUPABASE_JWT_SECRET", secret)
        token = jwt.encode({"aud": "authenticated"}, secret, algorithm="HS256")
        with pytest.raises(HTTPException) as exc:
            _verify(token)
        assert exc.value.status_code == 401