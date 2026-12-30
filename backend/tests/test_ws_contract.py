"""
WebSocket feedback contract tests.

These pin the message contract between the FastAPI backend and the
frontend hook (src/hooks/useMentorWebSocket.ts):

    connect -> client sends {mentor_id, user_code, session_id}
    server  -> analysis_complete, feedback_chunk*, feedback_complete
    errors  -> {type: "error", payload: {code, message}}

If these tests fail, the frontend streaming UI breaks with them.
Run:  python -m pytest backend/tests -v
"""

import asyncio
import json
import logging

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

import backend.main as backend_main

VALID_CODE = "def fib(n):\n    if n <= 1: return n\n    return fib(n-1) + fib(n-2)\n"


class StubAIGateway:
    """Stands in for the Gemini gateway so tests never need an API key."""

    mentors = {"ada_lovelace": object()}

    def list_mentors(self):
        return [{"mentor_id": "ada_lovelace", "avatar_url": "/mentors/ada_lovelace.jpg"}]

    def get_mentor_config(self, mentor_id):
        return None

    async def get_feedback_streaming(self, mentor_id, user_code, code_analysis):
        yield {
            "type": "feedback_chunk",
            "payload": {
                "reading": "The Engine sees a recursive weave.",
                "sections": [
                    {"id": "harmonies", "label": "Harmonies", "icon": "✨", "content": "Base case present."}
                ],
                "challenge": "Memoize it.",
                "closing": "The Engine awaits your next instruction.",
            },
        }


@pytest.fixture()
def client(monkeypatch):
    monkeypatch.setattr(backend_main, "ai_gateway", StubAIGateway())
    with TestClient(backend_main.app) as test_client:
        yield test_client


def test_health_endpoint(client):
    response = client.get("/api/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "ok"
    assert data["service"] == "chronocoder-backend"
    # Ensure timezone-aware ISO string is returned without deprecation warnings (#CC-014)
    assert "timestamp" in data
    # Per-dependency readiness is reported (and the stubbed gateway is ready) (#215)
    assert data["checks"]["ai"] is True
    assert "database" in data["checks"]
    from datetime import datetime
    ts = datetime.fromisoformat(data["timestamp"])
    assert ts.tzinfo is not None


def test_feedback_message_sequence(client):
    """The exact event order the frontend hook depends on."""
    with client.websocket_connect("/ws/feedback?token=test-dev-token") as ws:
        ws.send_json({"mentor_id": "ada_lovelace", "user_code": VALID_CODE, "session_id": "t1"})
        messages = [ws.receive_json() for _ in range(3)]

    assert [m["type"] for m in messages] == [
        "analysis_complete",
        "feedback_chunk",
        "feedback_complete",
    ]

    analysis = messages[0]["payload"]
    # splitlines() counts real lines — a trailing newline is not an extra line
    assert analysis["line_count"] == len(VALID_CODE.splitlines())
    assert analysis["functions"] == 1

    chunk = messages[1]["payload"]
    assert chunk["reading"] and chunk["sections"] and chunk["challenge"] and chunk["closing"]

    assert messages[2]["payload"]["mentor_id"] == "ada_lovelace"
    assert messages[2]["payload"]["session_id"] == "t1"


def test_line_count_ignores_trailing_newline_and_handles_crlf():
    """#288: a trailing newline is not an extra line, and CRLF leaves no stray \\r."""
    assert backend_main.analyze_code_locally("x = 1\n")["line_count"] == 1
    assert backend_main.analyze_code_locally("x = 1\r\ny = 2\r\n")["line_count"] == 2
    assert backend_main.analyze_code_locally("x = 1\ny = 2")["line_count"] == 2


def test_invalid_input_is_rejected(client):
    with client.websocket_connect("/ws/feedback?token=test-dev-token") as ws:
        ws.send_json({"mentor_id": "", "user_code": ""})
        message = ws.receive_json()

    assert message["type"] == "error"
    assert message["payload"]["code"] == "INVALID_INPUT"


def test_malformed_json_keeps_connection_open(client):
    """A malformed frame returns INVALID_JSON and does not drop the socket (#312)."""
    with client.websocket_connect("/ws/feedback?token=test-dev-token") as ws:
        ws.send_text("this is not json")
        message = ws.receive_json()
        assert message["type"] == "error"
        assert message["payload"]["code"] == "INVALID_JSON"

        # Connection must still be usable for a valid follow-up message.
        ws.send_json({"mentor_id": "ada_lovelace", "user_code": VALID_CODE, "session_id": "t2"})
        kinds = [ws.receive_json()["type"] for _ in range(3)]
        assert kinds == ["analysis_complete", "feedback_chunk", "feedback_complete"]


def test_ai_error_does_not_leak_internal_text(client, monkeypatch, caplog):
    """A gateway failure returns a generic message, not the raw exception (#315)."""
    secret = "GEMINI_INTERNAL_SECRET_upstream_payload"

    class ExplodingGateway(StubAIGateway):
        async def get_feedback_streaming(self, mentor_id, user_code, code_analysis):
            raise RuntimeError(secret)
            yield  # pragma: no cover — make this an async generator

    monkeypatch.setattr(backend_main, "ai_gateway", ExplodingGateway())

    with caplog.at_level(logging.ERROR, logger="backend.main"):
        with client.websocket_connect("/ws/feedback?token=test-dev-token") as ws:
            ws.send_json({"mentor_id": "ada_lovelace", "user_code": VALID_CODE, "session_id": "t3"})
            # analysis_complete is emitted before streaming fails
            first = ws.receive_json()
            assert first["type"] == "analysis_complete"
            error = ws.receive_json()

    assert error["type"] == "error"
    assert error["payload"]["code"] == "AI_ERROR"
    assert error["payload"]["message"] == backend_main.AI_CLIENT_ERROR_MESSAGE
    # The sentinel must not appear anywhere in the outbound frame.
    assert secret not in json.dumps(error)
    assert secret in caplog.text
    assert "correlation_id=" in caplog.text


def test_oversized_user_code_is_rejected(client, monkeypatch):
    """user_code above MAX_CODE_LENGTH must be rejected before analysis (#211).

    The editor's characterLimit is advisory, so the server has to enforce it.
    """
    monkeypatch.setattr(backend_main, "MAX_CODE_LENGTH", 10)

    with client.websocket_connect("/ws/feedback?token=test-dev-token") as ws:
        ws.send_json({"mentor_id": "ada_lovelace", "user_code": "x" * 11})
        message = ws.receive_json()

        assert message["type"] == "error"
        assert message["payload"]["code"] == "PAYLOAD_TOO_LARGE"

        # The socket must stay usable after the rejection.
        ws.send_json({"mentor_id": "", "user_code": ""})
        follow_up = ws.receive_json()
        assert follow_up["payload"]["code"] == "INVALID_INPUT"


def test_non_string_user_code_is_rejected_without_disconnect(client):
    """Non-string user_code must yield an INVALID_INPUT error, not a silent close (#311).

    Previously `user_code=123` passed the truthiness check and then crashed
    `analyze_code_locally()` with AttributeError, which the outer handler
    swallowed and turned into a disconnect with no error event.
    """
    with client.websocket_connect("/ws/feedback?token=test-dev-token") as ws:
        ws.send_json({"mentor_id": "ada_lovelace", "user_code": 123})
        message = ws.receive_json()

        assert message["type"] == "error"
        assert message["payload"]["code"] == "INVALID_INPUT"
        assert "string" in message["payload"]["message"].lower()

        # The socket must still be usable afterwards (no disconnect).
        ws.send_json({"mentor_id": "", "user_code": ""})
        follow_up = ws.receive_json()
        assert follow_up["type"] == "error"
        assert follow_up["payload"]["code"] == "INVALID_INPUT"


def test_non_string_mentor_id_is_rejected(client):
    """A non-string mentor_id must yield INVALID_INPUT instead of a TypeError crash (#311)."""
    with client.websocket_connect("/ws/feedback?token=test-dev-token") as ws:
        ws.send_json({"mentor_id": ["ada_lovelace"], "user_code": VALID_CODE})
        message = ws.receive_json()

    assert message["type"] == "error"
    assert message["payload"]["code"] == "INVALID_INPUT"


def test_non_string_user_code_list_is_rejected(client):
    """A list/dict user_code is truthy but must still be rejected as INVALID_INPUT (#311)."""
    for bad in ([], {}, ["print(1)"]):
        with client.websocket_connect("/ws/feedback?token=test-dev-token") as ws:
            ws.send_json({"mentor_id": "ada_lovelace", "user_code": bad})
            message = ws.receive_json()

        assert message["type"] == "error"
        assert message["payload"]["code"] == "INVALID_INPUT"


def test_unknown_mentor_is_rejected_before_analysis(client):
    with client.websocket_connect("/ws/feedback?token=test-dev-token") as ws:
        ws.send_json({"mentor_id": "ghost_mentor", "user_code": VALID_CODE})
        message = ws.receive_json()

    assert message["type"] == "error"
    assert message["payload"]["code"] == "UNKNOWN_MENTOR"


def test_mentor_registry_loads_all_personas():
    """The generator (scripts/generate_mentor_data.py) and the API both
    depend on every mentor JSON parsing into a valid MentorConfig."""
    from backend.services.ai_service import AIGateway

    gateway = AIGateway(api_key="test-key-not-used")
    assert len(gateway.mentors) == 8
    for mentor_id in (
        "ada_lovelace",
        "alan_turing",
        "grace_hopper",
        "margaret_hamilton",
        "dennis_ritchie",
        "barbara_liskov",
        "guido_van_rossum",
        "linus_torvalds",
    ):
        assert mentor_id in gateway.mentors, f"missing persona: {mentor_id}"
        config = gateway.mentors[mentor_id]
        assert config.avatar_url is not None
        assert config.avatar_url.startswith("/mentors/")


def test_mentor_config_and_api_includes_avatar_url():
    """Verify avatar_url is present in MentorConfig, list_mentors, and /api/mentors endpoints (#CC-007)."""
    from backend.services.ai_service import AIGateway

    gateway = AIGateway(api_key="test-key-not-used")
    mentors_list = gateway.list_mentors()
    assert len(mentors_list) == 8
    for m in mentors_list:
        assert "avatar_url" in m
        assert m["avatar_url"].startswith("/mentors/")

    # Test via FastAPI endpoints
    import backend.main as backend_main
    monkeypatch_gateway = gateway
    old_gateway = backend_main.ai_gateway
    backend_main.ai_gateway = monkeypatch_gateway
    try:
        with TestClient(backend_main.app) as test_client:
            auth_headers = {"Authorization": "Bearer dev-test-token"}
            res = test_client.get("/api/mentors", headers=auth_headers)
            assert res.status_code == 200
            for mentor in res.json()["mentors"]:
                assert "avatar_url" in mentor
                assert mentor["avatar_url"].startswith("/mentors/")

            single_res = test_client.get("/api/mentors/ada_lovelace", headers=auth_headers)
            assert single_res.status_code == 200
            data = single_res.json()
            assert data["avatar_url"] == "/mentors/ada_lovelace.jpg"
    finally:
        backend_main.ai_gateway = old_gateway


def test_verify_jwt_token_production_requires_secret(client, monkeypatch):
    """Ensure unauthenticated bypass is rejected with HTTP 500 in production if secret missing (#CC-008)."""
    monkeypatch.setenv("FASTAPI_ENV", "production")
    monkeypatch.setattr(backend_main, "SUPABASE_JWT_SECRET", None)

    res = client.post(
        "/api/sessions",
        json={"mentor_id": "ada_lovelace", "user_code": "x = 1"},
        headers={"Authorization": "Bearer any-token"},
    )
    assert res.status_code == 500
    assert "SUPABASE_JWT_SECRET required in production" in res.json()["detail"]


def test_verify_jwt_token_production_validates_token(client, monkeypatch):
    """Ensure valid tokens are decoded and invalid tokens rejected with HTTP 401 in production (#CC-008)."""
    from jose import jwt

    secret = "test-secret-key-for-jwt-verification-12345"
    monkeypatch.setenv("FASTAPI_ENV", "production")
    monkeypatch.setattr(backend_main, "SUPABASE_JWT_SECRET", secret)
    backend_main.app.dependency_overrides[backend_main.get_session_repo] = lambda: None

    try:
        valid_token = jwt.encode({"sub": "user_123", "aud": "authenticated"}, secret, algorithm="HS256")
        invalid_token = jwt.encode({"sub": "user_123", "aud": "wrong_audience"}, "wrong_secret", algorithm="HS256")

        # Valid token succeeds — but only if persistence is configured. When
        # the session repo is unavailable the endpoint must refuse rather than
        # mint a fake id, so the caller never persists garbage (#277).
        res_valid = client.post(
            "/api/sessions",
            json={"mentor_id": "ada_lovelace", "user_code": "x = 1"},
            headers={"Authorization": f"Bearer {valid_token}"},
        )
        assert res_valid.status_code == 503
        assert "persistence is unavailable" in res_valid.json()["detail"]

        # Invalid token fails with 401
        res_invalid = client.post(
            "/api/sessions",
            json={"mentor_id": "ada_lovelace", "user_code": "x = 1"},
            headers={"Authorization": f"Bearer {invalid_token}"},
        )
        assert res_invalid.status_code == 401
        assert "Invalid token" in res_invalid.json()["detail"]
    finally:
        backend_main.app.dependency_overrides.pop(backend_main.get_session_repo, None)


def test_create_session_returns_503_not_fake_id_when_persistence_off(client, monkeypatch):
    """When no session repo is configured, refuse instead of returning a 201
    with a minted uuid4() that callers would treat as a real session id (#277)."""
    from jose import jwt

    secret = "test-secret-key-for-jwt-verification-12345"
    monkeypatch.setenv("FASTAPI_ENV", "production")
    monkeypatch.setattr(backend_main, "SUPABASE_JWT_SECRET", secret)
    backend_main.app.dependency_overrides[backend_main.get_session_repo] = lambda: None

    try:
        token = jwt.encode({"sub": "user_123", "aud": "authenticated"}, secret, algorithm="HS256")
        res = client.post(
            "/api/sessions",
            json={"mentor_id": "ada_lovelace", "user_code": "x = 1"},
            headers={"Authorization": f"Bearer {token}"},
        )
        assert res.status_code == 503
        assert "persistence is unavailable" in res.json()["detail"]

        # The response must never carry a fabricated session id.
        assert "session_id" not in res.json()
    finally:
        backend_main.app.dependency_overrides.pop(backend_main.get_session_repo, None)


def test_mentor_catalog_endpoints_are_public_without_auth(client):
    """Ensure GET /api/mentors and GET /api/mentors/{mentor_id} are publicly accessible without authentication (#CC-018)."""
    from backend.services.ai_service import AIGateway
    gateway = AIGateway(api_key="test-key-not-used")
    old_gateway = backend_main.ai_gateway
    backend_main.ai_gateway = gateway
    try:
        # 1. GET /api/mentors without any Authorization header
        res = client.get("/api/mentors")
        assert res.status_code == 200
        data = res.json()
        assert "mentors" in data
        assert any(m["mentor_id"] == "ada_lovelace" for m in data["mentors"])

        # 2. GET /api/mentors/{mentor_id} without any Authorization header
        single_res = client.get("/api/mentors/ada_lovelace")
        assert single_res.status_code == 200
        mentor_data = single_res.json()
        assert mentor_data["id"] == "ada_lovelace"
        assert mentor_data["name"] == "Ada Lovelace"
        assert mentor_data["avatar_url"] == "/mentors/ada_lovelace.jpg"
    finally:
        backend_main.ai_gateway = old_gateway


def test_cors_allowed_origin_returns_credentials_and_origin(client):
    """Ensure allowed origin receives exact origin and credentials headers (#CC-009)."""
    response = client.options(
        "/api/health",
        headers={
            "Origin": "http://localhost:3000",
            "Access-Control-Request-Method": "GET",
        },
    )
    assert response.status_code == 200
    assert response.headers.get("access-control-allow-origin") == "http://localhost:3000"
    assert response.headers.get("access-control-allow-credentials") == "true"
    # Origin must not be wildcard '*' when credentials=True
    assert response.headers.get("access-control-allow-origin") != "*"


def test_cors_disallowed_origin_rejected(client):
    """Ensure unknown/malicious origin does not receive access-control-allow-origin (#CC-009)."""
    response = client.options(
        "/api/health",
        headers={
            "Origin": "https://malicious-domain.evil.com",
            "Access-Control-Request-Method": "GET",
        },
    )
    assert "access-control-allow-origin" not in response.headers


def test_get_allowed_origins_env_override(monkeypatch):
    """Ensure ALLOWED_ORIGINS env var configures custom comma-separated origins (#CC-009)."""
    monkeypatch.setenv("ALLOWED_ORIGINS", "https://app.chronocoder.io, https://staging.chronocoder.io")
    origins = backend_main.get_allowed_origins()
    assert origins == ["https://app.chronocoder.io", "https://staging.chronocoder.io"]


def test_get_allowed_origins_ignores_blank_entries(monkeypatch):
    """Blank/whitespace entries in ALLOWED_ORIGINS must not become origins (#108)."""
    monkeypatch.setenv("ALLOWED_ORIGINS", " https://a.example , ,https://b.example ,")
    assert backend_main.get_allowed_origins() == ["https://a.example", "https://b.example"]


def test_get_allowed_origins_defaults_when_unset(monkeypatch):
    """With no env override the module default list is used (#108)."""
    monkeypatch.delenv("ALLOWED_ORIGINS", raising=False)
    monkeypatch.delenv("CORS_ORIGINS", raising=False)
    assert backend_main.get_allowed_origins() == backend_main.DEFAULT_ALLOWED_ORIGINS


def _bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture()
def jwt_secret(monkeypatch):
    """Run verify_jwt_token in production mode with a known HS256 secret."""
    secret = "test-secret-key-for-jwt-verification-12345"
    monkeypatch.setenv("FASTAPI_ENV", "production")
    monkeypatch.setattr(backend_main, "SUPABASE_JWT_SECRET", secret)
    return secret


def test_sessions_endpoint_rejects_missing_authorization_header(client):
    """/api/sessions is auth-guarded: no Authorization header -> 401 (#108, #68)."""
    backend_main.app.dependency_overrides[backend_main.get_session_repo] = lambda: None
    try:
        res = client.post(
            "/api/sessions",
            json={"mentor_id": "ada_lovelace", "user_code": "x = 1"},
        )
        assert res.status_code == 401
        assert "Missing or invalid Authorization header" in res.json()["detail"]
    finally:
        backend_main.app.dependency_overrides.pop(backend_main.get_session_repo, None)


@pytest.mark.parametrize(
    "header",
    ["Token abc", "Bearer", "Basic dXNlcjpwYXNz", "", "bearer lower-case"],
)
def test_sessions_endpoint_rejects_malformed_authorization_header(client, header):
    """Only a literal ``Bearer <token>`` scheme is accepted (#108)."""
    backend_main.app.dependency_overrides[backend_main.get_session_repo] = lambda: None
    try:
        res = client.post(
            "/api/sessions",
            json={"mentor_id": "ada_lovelace", "user_code": "x = 1"},
            headers={"Authorization": header},
        )
        assert res.status_code == 401
    finally:
        backend_main.app.dependency_overrides.pop(backend_main.get_session_repo, None)


def test_verify_jwt_token_accepts_valid_hs256_and_rejects_bad_signature(client, jwt_secret):
    """A valid HS256 token is accepted; one signed with another secret is rejected (#108)."""
    from jose import jwt

    backend_main.app.dependency_overrides[backend_main.get_session_repo] = lambda: None
    try:
        valid = jwt.encode({"sub": "user_123", "aud": "authenticated"}, jwt_secret, algorithm="HS256")
        bad_sig = jwt.encode({"sub": "user_123", "aud": "authenticated"}, "not-the-secret", algorithm="HS256")

        ok = client.post(
            "/api/sessions",
            json={"mentor_id": "ada_lovelace", "user_code": "x = 1"},
            headers=_bearer(valid),
        )
        # A valid token authenticates the request; the *persistence* layer is
        # what decides the status. With no repo configured the endpoint refuses
        # rather than minting a fake id (#277), so the auth assertion lives in
        # test_create_session_returns_503_not_fake_id_when_persistence_off.
        assert ok.status_code == 503

        rejected = client.post(
            "/api/sessions",
            json={"mentor_id": "ada_lovelace", "user_code": "x = 1"},
            headers=_bearer(bad_sig),
        )
        assert rejected.status_code == 401
        assert "Invalid token" in rejected.json()["detail"]
    finally:
        backend_main.app.dependency_overrides.pop(backend_main.get_session_repo, None)


def test_verify_jwt_token_rejects_expired_token(client, jwt_secret):
    """An expired token must not authenticate (#108)."""
    from datetime import datetime, timedelta, timezone

    from jose import jwt

    backend_main.app.dependency_overrides[backend_main.get_session_repo] = lambda: None
    try:
        expired = jwt.encode(
            {
                "sub": "user_123",
                "aud": "authenticated",
                "exp": datetime.now(timezone.utc) - timedelta(hours=1),
            },
            jwt_secret,
            algorithm="HS256",
        )
        res = client.post(
            "/api/sessions",
            json={"mentor_id": "ada_lovelace", "user_code": "x = 1"},
            headers=_bearer(expired),
        )
        assert res.status_code == 401
        assert "Invalid token" in res.json()["detail"]
    finally:
        backend_main.app.dependency_overrides.pop(backend_main.get_session_repo, None)


def test_verify_jwt_token_rejects_token_without_sub(client, jwt_secret):
    """A signature-valid token with no ``sub`` claim must be rejected (#108)."""
    from jose import jwt

    backend_main.app.dependency_overrides[backend_main.get_session_repo] = lambda: None
    try:
        no_sub = jwt.encode({"aud": "authenticated"}, jwt_secret, algorithm="HS256")
        res = client.post(
            "/api/sessions",
            json={"mentor_id": "ada_lovelace", "user_code": "x = 1"},
            headers=_bearer(no_sub),
        )
        assert res.status_code == 401
        assert "Invalid token" in res.json()["detail"]
    finally:
        backend_main.app.dependency_overrides.pop(backend_main.get_session_repo, None)


def test_verify_jwt_token_dev_mode_without_secret_allows_anonymous(monkeypatch):
    """Outside production a missing secret degrades to the anonymous principal (#108)."""
    monkeypatch.setenv("FASTAPI_ENV", "development")
    monkeypatch.setattr(backend_main, "SUPABASE_JWT_SECRET", None)

    user_id = asyncio.run(backend_main.verify_jwt_token(authorization="Bearer anything"))
    assert user_id == "anonymous"

    with pytest.raises(HTTPException) as missing:
        asyncio.run(backend_main.verify_jwt_token(authorization=None))
    assert missing.value.status_code == 401


def test_rate_limit_sliding_window_and_limit():
    """Ensure check_rate_limit enforces rate limit and sliding window (#CC-010)."""
    backend_main.request_counts.clear()
    user = "test_user_rate"

    # Make 5 requests with limit=5
    for _ in range(5):
        assert backend_main.check_rate_limit(user, limit=5, window_seconds=60) is True

    # 6th request must be rejected
    assert backend_main.check_rate_limit(user, limit=5, window_seconds=60) is False
    backend_main.request_counts.clear()


def test_rate_limit_prunes_expired_keys():
    """Ensure expired timestamps and idle keys are purged to prevent memory leaks (#CC-010)."""
    from datetime import datetime, timedelta

    backend_main.request_counts.clear()
    old_time = datetime.now() - timedelta(seconds=120)

    # Insert old timestamps for user_idle
    backend_main.request_counts["user_idle"] = [old_time, old_time]
    backend_main.request_counts["user_active"] = [datetime.now()]

    removed = backend_main.prune_expired_rate_limit_keys(cutoff_seconds=60)
    assert removed == 1
    assert "user_idle" not in backend_main.request_counts
    assert "user_active" in backend_main.request_counts

    backend_main.request_counts.clear()


def test_rate_limit_lru_capacity_eviction(monkeypatch):
    """Ensure MAX_RATE_LIMIT_KEYS strictly bounds dictionary size using LRU eviction (#CC-010)."""
    backend_main.request_counts.clear()
    monkeypatch.setattr(backend_main, "MAX_RATE_LIMIT_KEYS", 3)

    # Add 3 users
    assert backend_main.check_rate_limit("u1", limit=10) is True
    assert backend_main.check_rate_limit("u2", limit=10) is True
    assert backend_main.check_rate_limit("u3", limit=10) is True
    assert len(backend_main.request_counts) == 3

    # Touch u1 so order is u2 (oldest), u3, u1 (newest)
    assert backend_main.check_rate_limit("u1", limit=10) is True

    # Add u4 -> u2 must be evicted as LRU
    assert backend_main.check_rate_limit("u4", limit=10) is True
    assert len(backend_main.request_counts) == 3
    assert "u2" not in backend_main.request_counts
    assert "u1" in backend_main.request_counts
    assert "u3" in backend_main.request_counts
    assert "u4" in backend_main.request_counts

    backend_main.request_counts.clear()


def test_rate_limit_window_expiry_frees_capacity():
    """Once the window passes, a previously blocked key is served again (#108)."""
    backend_main.request_counts.clear()
    user = "test_user_window_expiry"

    # Exhaust the window.
    for _ in range(3):
        assert backend_main.check_rate_limit(user, limit=3, window_seconds=60) is True
    assert backend_main.check_rate_limit(user, limit=3, window_seconds=60) is False

    # Age every recorded hit past the window, then retry.
    from datetime import datetime, timedelta

    stale = datetime.now() - timedelta(seconds=120)
    backend_main.request_counts[user] = [stale, stale, stale]
    assert backend_main.check_rate_limit(user, limit=3, window_seconds=60) is True

    backend_main.request_counts.clear()


def test_get_client_ip_extraction(monkeypatch):
    """Ensure get_client_ip trusts forwarded headers only from configured proxies (#CC-011, #191)."""
    from starlette.datastructures import Headers

    class DummyClient:
        host = "192.168.1.50"

    class DummyWS:
        def __init__(self, headers=None, client=None):
            self.headers = Headers(headers or {})
            self.client = client

    # No TRUSTED_PROXIES configured: forwarded headers are ignored, the peer
    # address is authoritative (#191).
    monkeypatch.setattr(backend_main, "TRUSTED_PROXIES", ())

    ws1 = DummyWS(client=DummyClient())
    assert backend_main.get_client_ip(ws1) == "192.168.1.50"

    # Spoofed X-Forwarded-For from an untrusted peer is ignored.
    ws2 = DummyWS(headers={"x-forwarded-for": "203.0.113.195, 70.41.3.18"}, client=DummyClient())
    assert backend_main.get_client_ip(ws2) == "192.168.1.50"

    # Spoofed CF-Connecting-IP from an untrusted peer is ignored.
    ws3 = DummyWS(headers={"cf-connecting-ip": "198.51.100.8"}, client=DummyClient())
    assert backend_main.get_client_ip(ws3) == "192.168.1.50"

    # Missing client falls back to loopback.
    ws4 = DummyWS()
    assert backend_main.get_client_ip(ws4) == "127.0.0.1"

    # When the peer IS a trusted proxy, forwarded headers are honored.
    monkeypatch.setattr(backend_main, "TRUSTED_PROXIES", ("192.168.1.50",))
    ws5 = DummyWS(headers={"x-forwarded-for": "203.0.113.195, 70.41.3.18"}, client=DummyClient())
    assert backend_main.get_client_ip(ws5) == "203.0.113.195"

    ws6 = DummyWS(headers={"cf-connecting-ip": "198.51.100.8"}, client=DummyClient())
    assert backend_main.get_client_ip(ws6) == "198.51.100.8"


def test_websocket_anonymous_rate_limiting_isolated_per_ip(client, monkeypatch):
    """Ensure anonymous WebSocket users are rate-limited per IP rather than a shared bucket (#CC-011, #191)."""
    backend_main.request_counts.clear()
    monkeypatch.setattr(backend_main, "RATE_LIMIT", 2)
    # Starlette's TestClient reports the peer host as the literal "testclient"
    # (not an IP). Trust it so X-Forwarded-For headers — which simulate
    # distinct client IPs — are honored in this test.
    monkeypatch.setattr(backend_main, "TRUSTED_PROXIES", ("testclient",))


    # Client A from IP 198.51.100.1 sends 2 requests without session_id (rate limit = 2)
    with client.websocket_connect("/ws/feedback?token=test-dev-token", headers={"x-forwarded-for": "198.51.100.1"}) as ws_a:
        ws_a.send_json({"mentor_id": "ada_lovelace", "user_code": VALID_CODE})
        m1 = ws_a.receive_json()
        assert m1["type"] == "analysis_complete"

        # Drain rest of feedback messages
        ws_a.receive_json()  # feedback_chunk
        ws_a.receive_json()  # feedback_complete

        # 2nd request
        ws_a.send_json({"mentor_id": "ada_lovelace", "user_code": VALID_CODE})
        m2 = ws_a.receive_json()
        assert m2["type"] == "analysis_complete"
        ws_a.receive_json()
        ws_a.receive_json()

        # 3rd request from Client A exceeds limit
        ws_a.send_json({"mentor_id": "ada_lovelace", "user_code": VALID_CODE})
        err = ws_a.receive_json()
        assert err["type"] == "error"
        assert err["payload"]["code"] == "RATE_LIMIT_EXCEEDED"

    # Client B from IP 203.0.113.2 connects without session_id
    # Client B must NOT be blocked by Client A's exhaustion of their quota
    with client.websocket_connect("/ws/feedback?token=test-dev-token", headers={"x-forwarded-for": "203.0.113.2"}) as ws_b:
        ws_b.send_json({"mentor_id": "ada_lovelace", "user_code": VALID_CODE})
        m_b = ws_b.receive_json()
        assert m_b["type"] == "analysis_complete"

    backend_main.request_counts.clear()


def test_websocket_rate_limit_ignores_client_session_id(client, monkeypatch):
    """Rotating the client-supplied session_id must not reset the per-IP limit (#216)."""
    backend_main.request_counts.clear()
    monkeypatch.setattr(backend_main, "RATE_LIMIT", 2)
    monkeypatch.setattr(backend_main, "TRUSTED_PROXIES", ("testclient",))

    with client.websocket_connect(
        "/ws/feedback?token=test-dev-token", headers={"x-forwarded-for": "198.51.100.20"}
    ) as ws:
        for session_id in ("s1", "s2"):
            ws.send_json({
                "mentor_id": "ada_lovelace",
                "user_code": VALID_CODE,
                "session_id": session_id,
            })
            msg = ws.receive_json()
            assert msg["type"] == "analysis_complete"
            ws.receive_json()
            ws.receive_json()

        ws.send_json({
            "mentor_id": "ada_lovelace",
            "user_code": VALID_CODE,
            "session_id": "s3",
        })
        err = ws.receive_json()
        assert err["type"] == "error"
        assert err["payload"]["code"] == "RATE_LIMIT_EXCEEDED"

    backend_main.request_counts.clear()


def test_create_session_endpoint_wires_to_repository(client):
    """Ensure POST /api/sessions persists session via SessionRepository (#CC-012)."""
    import uuid
    from datetime import datetime
    from backend.db.session_repo import Session

    created_id = uuid.uuid4()
    user_uuid = uuid.uuid4()
    mock_session = Session(
        id=created_id,
        user_id=user_uuid,
        mentor_id="ada_lovelace",
        user_code="print('persisted')",
        language="python",
        complexity_score=2,
        status="active",
        created_at=datetime.now(),
        updated_at=datetime.now(),
    )

    class MockSessionRepo:
        def __init__(self):
            self.calls = []

        async def create_session(self, u_id, data):
            self.calls.append((u_id, data))
            return mock_session

    mock_repo = MockSessionRepo()
    backend_main.app.dependency_overrides[backend_main.get_session_repo] = lambda: mock_repo

    try:
        response = client.post(
            "/api/sessions",
            json={
                "mentor_id": "ada_lovelace",
                "user_code": "print('persisted')",
                "complexity_score": 2,
            },
            headers={"Authorization": "Bearer test-dev-token"},
        )
        assert response.status_code == 201
        data = response.json()
        assert data["status"] == "active"
        assert data["session_id"] == str(created_id)
        assert data["mentor_id"] == "ada_lovelace"

        # Verify repo was called
        assert len(mock_repo.calls) == 1
        call_user_id, call_data = mock_repo.calls[0]
        assert call_data.mentor_id == "ada_lovelace"
        assert call_data.user_code == "print('persisted')"
    finally:
        backend_main.app.dependency_overrides.pop(backend_main.get_session_repo, None)


def test_create_session_dev_fallback_without_repo(client):
    """When no session repo is configured the endpoint refuses instead of
    echoing a client-supplied session id back as real (#CC-012, #277)."""
    backend_main.app.dependency_overrides[backend_main.get_session_repo] = lambda: None

    try:
        response = client.post(
            "/api/sessions",
            json={
                "mentorId": "alan_turing",
                "userCode": "x = 42",
                "sessionId": "custom-sess-777",
            },
            headers={"Authorization": "Bearer test-dev-token"},
        )
        assert response.status_code == 503
        assert "persistence is unavailable" in response.json()["detail"]
        # The client-supplied id must never be echoed back as a real session.
        assert response.json().get("session_id") is None
    finally:
        backend_main.app.dependency_overrides.pop(backend_main.get_session_repo, None)


def test_create_session_rejects_oversized_user_code(client, monkeypatch):
    """POST /api/sessions rejects user_code above MAX_CODE_LENGTH (#212)."""
    monkeypatch.setattr(backend_main, "MAX_CODE_LENGTH", 10)
    backend_main.app.dependency_overrides[backend_main.get_session_repo] = lambda: None
    try:
        response = client.post(
            "/api/sessions",
            json={"mentor_id": "ada_lovelace", "user_code": "x" * 11},
            headers={"Authorization": "Bearer test-dev-token"},
        )
        assert response.status_code == 413
    finally:
        backend_main.app.dependency_overrides.pop(backend_main.get_session_repo, None)


def test_get_session_repo_production_requires_supabase(monkeypatch):
    """Ensure get_session_repo raises HTTP 500 when Supabase is missing in production (#CC-012)."""
    from backend.db import session_repo as session_repo_module

    monkeypatch.setenv("FASTAPI_ENV", "production")
    monkeypatch.setenv("SUPABASE_URL", "")
    monkeypatch.setenv("SUPABASE_ANON_KEY", "")
    monkeypatch.setenv("SUPABASE_SERVICE_ROLE_KEY", "")
    # The repo cache now lives in session_repo (#284); clear it so the
    # missing-credentials path is actually exercised.
    monkeypatch.setattr(session_repo_module, "_session_repo", None)

    with pytest.raises(backend_main.HTTPException) as exc_info:
        backend_main.get_session_repo()
    assert exc_info.value.status_code == 500
    assert "Database service misconfigured" in exc_info.value.detail


def test_analyze_code_locally_ignores_comments_and_strings():
    """Ensure analyze_code_locally does not falsely count comments or string literals as functions/classes (#CC-013)."""
    code = (
        "# def commented_func(): pass\n"
        "# class CommentedClass: pass\n"
        "s = 'def string_func(): pass'\n"
        "class_name = 'btn class something'\n"
        "msg = 'import fake_module'\n"
    )
    result = backend_main.analyze_code_locally(code)
    assert result["functions"] == 0
    assert result["classes"] == 0
    assert result["imports"] == 0


def test_analyze_code_locally_counts_ast_constructs():
    """Ensure analyze_code_locally accurately counts functions, classes, and imports (#CC-013)."""
    code = (
        "import math\n"
        "from typing import List, Optional\n"
        "\n"
        "async def async_fetch():\n"
        "    pass\n"
        "\n"
        "class DataModel:\n"
        "    def sync_method(self):\n"
        "        pass\n"
    )
    result = backend_main.analyze_code_locally(code)
    assert result["functions"] == 2  # async_fetch + sync_method
    assert result["classes"] == 1    # DataModel
    assert result["imports"] == 2    # import math + from typing
    # #214: complexity_score is McCabe cyclomatic complexity, not a weighted
    # count of declarations. Two branchless functions -> 1 + 1 = 2.
    assert result["complexity_score"] == 2


def test_analyze_code_locally_fallback_on_syntax_error():
    """Ensure analyze_code_locally handles incomplete Python code during live typing (#CC-013)."""
    code = (
        "# def commented_out(): pass\n"
        "def unfinished_func(\n"
    )
    result = backend_main.analyze_code_locally(code)
    assert result["functions"] == 1
    assert result["classes"] == 0
    assert result["imports"] == 0


def test_regex_fallback_ignores_defs_inside_strings_and_inline_comments():
    """#289: the syntax-error fallback must not count def/class inside strings or trailing comments."""
    code = (
        'def broken(:'
        '    msg = "def fake(): pass"\n'
        '    x = 1  # class Fake: pass\n'
        "    other = 'import fake_module'\n"
    )
    result = backend_main.analyze_code_locally(code)
    assert result["functions"] == 1  # only the real, unfinished def
    assert result["classes"] == 0
    assert result["imports"] == 0


def test_regex_fallback_ignores_defs_inside_triple_quoted_strings():
    """#289: a triple-quoted block must be skipped wholesale by the fallback."""
    code = (
        'def broken(:'
        '    """\n'
        '    def fake(): pass\n'
        '    class Fake: pass\n'
        '    """\n'
    )
    result = backend_main.analyze_code_locally(code)
    assert result["functions"] == 1
    assert result["classes"] == 0


def test_regex_fallback_ignores_imports_inside_comments():
    """#289: a commented-out import must not be counted by the fallback."""
    code = 'def broken(:\n    x = 1  # import os\n'
    result = backend_main.analyze_code_locally(code)
    assert result["imports"] == 0
    assert result["functions"] == 1


def test_analyze_code_locally_complexity_is_cyclomatic():
    """#214: complexity_score is McCabe cyclomatic complexity, not a weighted count of declarations."""
    # Branchless function: 0 decisions + 1 = 1
    simple = (
        "import math\n"
        "def add(a, b):\n"
        "    return a + b\n"
    )
    assert backend_main.analyze_code_locally(simple)["complexity_score"] == 1

    # if + elif + else inside a function -> 2 If nodes + 1 = 3
    branchy = (
        "def grade(x):\n"
        "    if x > 90:\n"
        "        return 'A'\n"
        "    elif x > 80:\n"
        "        return 'B'\n"
        "    else:\n"
        "        return 'C'\n"
    )
    assert backend_main.analyze_code_locally(branchy)["complexity_score"] == 3

    # for + if + `a and b or c` (2 BoolOp decision points) -> 4 decisions + 1 = 5
    booly = (
        "def check(items):\n"
        "    for item in items:\n"
        "        if item and item > 0 or item == -1:\n"
        "            return True\n"
        "    return False\n"
    )
    assert backend_main.analyze_code_locally(booly)["complexity_score"] == 5

    # Imports alone do not inflate the score (the old weighted count did)
    imports_only = "import os\nimport sys\nfrom typing import List\n"
    assert backend_main.analyze_code_locally(imports_only)["complexity_score"] == 1

    # No functions at all: module-level complexity is 1
    assert backend_main.analyze_code_locally("x = 1\ny = 2\n")["complexity_score"] == 1


@pytest.mark.asyncio
async def test_connection_manager_concurrency_and_safe_broadcast():
    """Ensure ConnectionManager broadcast handles concurrent mutations without Set size error (#CC-015)."""
    from backend.utils.websocket_manager import ConnectionManager

    cm = ConnectionManager()

    class MockWS:
        def __init__(self, name, on_send=None):
            self.name = name
            self.on_send = on_send
            self.sent = []

        async def accept(self):
            pass

        async def send_json(self, msg):
            self.sent.append(msg)
            if self.on_send:
                await self.on_send()

    async def mutate_during_broadcast():
        # Concurrently add and remove connections while broadcast is awaiting send_json
        ws_new = MockWS("mutant")
        await cm.connect(ws_new)
        await cm.disconnect(ws1)

    ws1 = MockWS("ws1", on_send=mutate_during_broadcast)
    ws2 = MockWS("ws2")

    await cm.connect(ws1)
    await cm.connect(ws2)
    assert cm.client_count == 2

    # Broadcast to all connections; must NOT raise RuntimeError
    await cm.broadcast({"type": "ping"})

    assert len(ws1.sent) == 1
    assert len(ws2.sent) == 1


@pytest.mark.asyncio
async def test_connection_manager_purges_disconnected():
    """Ensure ConnectionManager removes failing connections during broadcast (#CC-015)."""
    from backend.utils.websocket_manager import ConnectionManager

    cm = ConnectionManager()

    class FailingWS:
        async def accept(self):
            pass

        async def send_json(self, msg):
            raise ConnectionResetError("Client dropped connection")

    class HealthyWS:
        def __init__(self):
            self.sent = []

        async def accept(self):
            pass

        async def send_json(self, msg):
            self.sent.append(msg)

    failing = FailingWS()
    healthy = HealthyWS()

    await cm.connect(failing)
    await cm.connect(healthy)
    assert cm.client_count == 2

    await cm.broadcast({"test": "data"})
    assert cm.client_count == 1
    assert failing not in cm.active_connections
    assert healthy in cm.active_connections


def test_websocket_ping_pong_keepalive(client):
    """Ensure WebSocket endpoint responds to heartbeat ping messages with pong (#CC-016)."""
    with client.websocket_connect("/ws/feedback?token=test-dev-token") as ws:
        # Send heartbeat ping
        ws.send_json({"type": "ping"})
        pong = ws.receive_json()
        assert pong["type"] == "pong"
        assert "timestamp" in pong

        # Connection remains functional for subsequent requests
        ws.send_json({"mentor_id": "ada_lovelace", "user_code": VALID_CODE, "session_id": "test_pong"})
        m = ws.receive_json()
        assert m["type"] == "analysis_complete"


@pytest.mark.asyncio
async def test_connection_manager_heartbeat_helpers():
    """Ensure ConnectionManager send_heartbeat and broadcast_heartbeat send pings and prune dead sockets (#CC-016)."""
    from backend.utils.websocket_manager import ConnectionManager

    cm = ConnectionManager()

    class MockWS:
        def __init__(self, succeeds=True):
            self.succeeds = succeeds
            self.sent = []

        async def accept(self):
            pass

        async def send_json(self, msg):
            if not self.succeeds:
                raise ConnectionError("Dropped socket")
            self.sent.append(msg)

    alive_ws = MockWS(succeeds=True)
    dead_ws = MockWS(succeeds=False)

    await cm.connect(alive_ws)
    await cm.connect(dead_ws)
    assert cm.client_count == 2

    # send_heartbeat to healthy socket
    assert await cm.send_heartbeat(alive_ws) is True
    assert alive_ws.sent[-1] == {"type": "ping"}

    # broadcast_heartbeat should prune dead_ws
    remaining = await cm.broadcast_heartbeat()
    assert remaining == 1
    assert dead_ws not in cm.active_connections


@pytest.mark.asyncio
async def test_connection_manager_caps_active_connections():
    """Ensure ConnectionManager enforces max_connections and closes excess sockets with 1013 (#CC-017)."""
    from backend.utils.websocket_manager import ConnectionManager

    cm = ConnectionManager(max_connections=2)

    class MockSocket:
        def __init__(self):
            self.accepted = False
            self.closed_code = None
            self.closed_reason = None

        async def accept(self):
            self.accepted = True

        async def close(self, code=1000, reason=""):
            self.closed_code = code
            self.closed_reason = reason

    ws1 = MockSocket()
    ws2 = MockSocket()
    ws3 = MockSocket()

    assert await cm.connect(ws1) is True
    assert ws1.accepted is True
    assert await cm.connect(ws2) is True
    assert ws2.accepted is True
    assert cm.client_count == 2

    # ws3 exceeds max_connections limit of 2
    assert await cm.connect(ws3) is False
    assert ws3.accepted is False
    assert ws3.closed_code == 1013
    assert "Server busy" in ws3.closed_reason
    assert cm.client_count == 2


def test_websocket_endpoint_rejects_at_capacity(client, monkeypatch):
    """Ensure WebSocket endpoint terminates connection with 1013 when server is at capacity (#CC-017)."""
    from starlette.websockets import WebSocketDisconnect

    backend_main.manager.active_connections.clear()
    monkeypatch.setattr(backend_main.manager, "max_connections", 1)

    # First client occupies the only slot
    with client.websocket_connect("/ws/feedback?token=test-dev-token"):
        # Second concurrent client should be closed with code 1013
        with pytest.raises(WebSocketDisconnect) as exc_info:
            with client.websocket_connect("/ws/feedback?token=test-dev-token"):
                pass
        assert exc_info.value.code == 1013

    backend_main.manager.active_connections.clear()


def test_uvicorn_config_reload_and_environment(monkeypatch):
    """Ensure get_uvicorn_config respects FASTAPI_RELOAD, UVICORN_RELOAD, FASTAPI_ENV, PORT, and HOST (#CC-019)."""
    # 1. Default development environment enables reload
    monkeypatch.delenv("FASTAPI_RELOAD", raising=False)
    monkeypatch.delenv("UVICORN_RELOAD", raising=False)
    monkeypatch.setenv("FASTAPI_ENV", "development")
    monkeypatch.setenv("PORT", "9000")
    monkeypatch.setenv("HOST", "127.0.0.1")

    cfg = backend_main.get_uvicorn_config()
    assert cfg["app"] == "backend.main:app"
    assert cfg["host"] == "127.0.0.1"
    assert cfg["port"] == 9000
    assert cfg["reload"] is True

    # 2. Production disables reload by default
    monkeypatch.setenv("FASTAPI_ENV", "production")
    cfg_prod = backend_main.get_uvicorn_config()
    assert cfg_prod["reload"] is False

    # 3. Explicit FASTAPI_RELOAD="true" overrides production mode
    monkeypatch.setenv("FASTAPI_RELOAD", "true")
    cfg_override = backend_main.get_uvicorn_config()
    assert cfg_override["reload"] is True

    # 4. Explicit UVICORN_RELOAD="false" disables reload even in development
    monkeypatch.delenv("FASTAPI_RELOAD", raising=False)
    monkeypatch.setenv("UVICORN_RELOAD", "false")
    monkeypatch.setenv("FASTAPI_ENV", "development")
    cfg_dev_disabled = backend_main.get_uvicorn_config()
    assert cfg_dev_disabled["reload"] is False


def test_stream_pace_delay_configuration(monkeypatch):
    """Ensure get_stream_pace_delay returns 0 by default and parses WS_STREAM_PACE_MS safely (#CC-021)."""
    # 1. Unset returns 0.0
    monkeypatch.delenv("WS_STREAM_PACE_MS", raising=False)
    assert backend_main.get_stream_pace_delay() == 0.0

    # 2. Configured positive milliseconds
    monkeypatch.setenv("WS_STREAM_PACE_MS", "50")
    assert backend_main.get_stream_pace_delay() == 0.05

    # 3. Invalid or negative values clamp to 0.0
    monkeypatch.setenv("WS_STREAM_PACE_MS", "-10")
    assert backend_main.get_stream_pace_delay() == 0.0
    monkeypatch.setenv("WS_STREAM_PACE_MS", "invalid_number")
    assert backend_main.get_stream_pace_delay() == 0.0


def test_websocket_streaming_without_artificial_delay(client, monkeypatch):
    """Ensure feedback streaming works without forced sleep and reaches feedback_complete (#CC-021)."""
    monkeypatch.delenv("WS_STREAM_PACE_MS", raising=False)
    backend_main.request_counts.clear()

    with client.websocket_connect("/ws/feedback?token=test-dev-token") as ws:
        ws.send_json({"mentor_id": "ada_lovelace", "user_code": VALID_CODE})
        m_analysis = ws.receive_json()
        assert m_analysis["type"] == "analysis_complete"

        m_chunk = ws.receive_json()
        assert m_chunk["type"] == "feedback_chunk"

        m_complete = ws.receive_json()
        assert m_complete["type"] == "feedback_complete"


def test_database_schema_no_mentors_table():
    """Ensure schema.sql dropped the dead mentors table entirely (#113)."""
    from pathlib import Path
    import json

    schema_path = Path(__file__).resolve().parent.parent / "db" / "schema.sql"
    assert schema_path.is_file(), f"Missing schema at {schema_path}"
    schema_sql = schema_path.read_text(encoding="utf-8")

    # 1. The mentors table was removed as dead code: the canonical catalog is
    # the JSON registry served in-process, and the table's RLS policy + seed
    # script were never exercised by any runtime path (#113).
    assert "CREATE TABLE IF NOT EXISTS mentors" not in schema_sql
    assert "ALTER TABLE mentors" not in schema_sql

    # 2. sessions.mentor_id is a plain TEXT column: the canonical catalog is
    # JSON, and a FK to the unseeded mentors table broke inserts on a fresh
    # database (#285).
    assert "mentor_id TEXT NOT NULL," in schema_sql
    assert "REFERENCES mentors" not in schema_sql

    # 3. All JSON personas must provide mentor_id matching the file stem
    mentors_dir = Path(__file__).resolve().parent.parent / "mentors"
    json_files = list(mentors_dir.glob("*.json"))
    assert len(json_files) == 8
    for f in json_files:
        data = json.loads(f.read_text(encoding="utf-8"))
        assert "mentor_id" in data
        assert isinstance(data["mentor_id"], str)
        assert data["mentor_id"] == f.stem





@pytest.mark.asyncio
async def test_session_repo_async_threadpool_execution():
    """Ensure SessionRepository operations offload blocking execution to threadpool (#CC-025)."""
    import threading
    from uuid import uuid4
    from datetime import datetime, timezone
    from backend.db.session_repo import SessionRepository, SessionCreate

    execution_threads = set()
    main_thread = threading.current_thread()

    class ThreadTrackingQuery:
        def __init__(self, data):
            self.data = data

        def execute(self):
            execution_threads.add(threading.current_thread())
            return self

    class MockTable:
        def __init__(self, table_name):
            self.table_name = table_name

        def insert(self, payload):
            now = datetime.now(timezone.utc)
            item = dict(payload)
            item["id"] = str(uuid4())
            item["created_at"] = now.isoformat()
            item["updated_at"] = now.isoformat()
            return ThreadTrackingQuery([item])

        def select(self, *args, **kwargs):
            return self

        def eq(self, *args, **kwargs):
            return self

        def order(self, *args, **kwargs):
            return self

        def range(self, *args, **kwargs):
            now = datetime.now(timezone.utc)
            item = {
                "id": str(uuid4()),
                "user_id": str(uuid4()),
                "mentor_id": "ada_lovelace",
                "user_code": "def foo(): pass",
                "language": "python",
                "complexity_score": 1,
                "status": "active",
                "created_at": now.isoformat(),
                "updated_at": now.isoformat(),
            }
            return ThreadTrackingQuery([item])

        def limit(self, *args, **kwargs):
            return self.range(0, 0)

        def single(self):
            now = datetime.now(timezone.utc)
            item = {
                "id": str(uuid4()),
                "user_id": str(uuid4()),
                "mentor_id": "ada_lovelace",
                "user_code": "def foo(): pass",
                "language": "python",
                "complexity_score": 1,
                "status": "active",
                "created_at": now.isoformat(),
                "updated_at": now.isoformat(),
            }
            return ThreadTrackingQuery(item)

        def update(self, payload):
            return self

    class MockClient:
        def table(self, table_name):
            return MockTable(table_name)

    repo = SessionRepository(client=MockClient())
    user_id = uuid4()

    # 1. create_session offloads to worker thread
    session = await repo.create_session(
        user_id=user_id,
        data=SessionCreate(mentor_id="ada_lovelace", user_code="print('hello')")
    )
    assert session.mentor_id == "ada_lovelace"

    # 2. get_session offloads to worker thread
    found_session = await repo.get_session(session_id=session.id, user_id=user_id)
    assert found_session is not None

    # 3. list_sessions offloads to worker thread
    sessions = await repo.list_sessions(user_id=user_id)
    assert len(sessions) == 1

    # Verify that query execution occurred in separate worker thread(s), not in main asyncio thread
    assert len(execution_threads) > 0
    for t in execution_threads:
        assert t != main_thread, "Query execute() was called synchronously on the event loop thread"


def test_coerce_uuid_and_session_model_anonymous_safety():
    """Ensure coerce_uuid and Session model handle anonymous strings and non-UUID inputs safely (#CC-026)."""
    import uuid
    from datetime import datetime, timezone
    from backend.db.session_repo import coerce_uuid, Session, ANONYMOUS_NAMESPACE

    anon_uuid = uuid.uuid5(ANONYMOUS_NAMESPACE, "anonymous")

    # 1. Anonymous string identifiers map to deterministic anon_uuid
    assert coerce_uuid("anonymous") == anon_uuid
    assert coerce_uuid("anon") == anon_uuid
    assert coerce_uuid("") == anon_uuid
    assert coerce_uuid(None) == anon_uuid

    # 2. Valid UUID passthrough
    random_uuid = uuid.uuid4()
    assert coerce_uuid(random_uuid) == random_uuid
    assert coerce_uuid(str(random_uuid)) == random_uuid

    # 3. Arbitrary non-UUID strings map deterministically without error
    custom_uuid = coerce_uuid("github_oauth_user_98765")
    assert isinstance(custom_uuid, uuid.UUID)
    assert custom_uuid == uuid.uuid5(ANONYMOUS_NAMESPACE, "github_oauth_user_98765")  # hashed as-is (#249)

    # 4. Session model validates and coerces string user_id and id without crash
    now = datetime.now(timezone.utc)
    session = Session(
        id="session-string-id",
        user_id="anonymous",
        mentor_id="ada_lovelace",
        user_code="print('hi')",
        language="python",
        created_at=now,
        updated_at=now,
    )
    assert isinstance(session.user_id, uuid.UUID)
    assert session.user_id == anon_uuid
    assert isinstance(session.id, uuid.UUID)


@pytest.mark.asyncio
async def test_session_repo_handles_anonymous_string_user_id():
    """Ensure SessionRepository methods accept string 'anonymous' user_id without ValueError (#CC-026)."""
    from datetime import datetime, timezone
    from backend.db.session_repo import SessionRepository, SessionCreate

    passed_queries = []

    class MockQuery:
        def __init__(self, data):
            self.data = data

        def execute(self):
            return self

    class MockTable:
        def __init__(self, table_name):
            self.table_name = table_name

        def insert(self, payload):
            passed_queries.append(("insert", payload))
            now = datetime.now(timezone.utc)
            item = dict(payload)
            item["id"] = "generated-uuid"
            item["created_at"] = now.isoformat()
            item["updated_at"] = now.isoformat()
            return MockQuery([item])

        def select(self, *args, **kwargs):
            return self

        def eq(self, col, val):
            passed_queries.append(("eq", col, val))
            return self

        def order(self, *args, **kwargs):
            return self

        def range(self, *args, **kwargs):
            now = datetime.now(timezone.utc)
            item = {
                "id": "item-id",
                "user_id": "anonymous",
                "mentor_id": "ada_lovelace",
                "user_code": "x = 1",
                "language": "python",
                "created_at": now.isoformat(),
                "updated_at": now.isoformat(),
            }
            return MockQuery([item])

        def limit(self, *args, **kwargs):
            return self.range(0, 0)

        def single(self):
            now = datetime.now(timezone.utc)
            item = {
                "id": "item-id",
                "user_id": "anonymous",
                "mentor_id": "ada_lovelace",
                "user_code": "x = 1",
                "language": "python",
                "created_at": now.isoformat(),
                "updated_at": now.isoformat(),
            }
            return MockQuery(item)

    class MockClient:
        def table(self, table_name):
            return MockTable(table_name)

    repo = SessionRepository(client=MockClient())

    # Passing "anonymous" string directly to create_session and list_sessions
    session = await repo.create_session("anonymous", SessionCreate(mentor_id="ada_lovelace", user_code="print('ok')"))
    assert session.mentor_id == "ada_lovelace"

    sessions = await repo.list_sessions("anonymous")
    assert len(sessions) == 1

    found = await repo.get_session("custom-session-id", "anonymous")
    assert found is not None


@pytest.mark.asyncio
async def test_session_repo_get_session_returns_none_on_404_and_pgrst116():
    """Ensure get_session returns None instead of raising on empty rows or PGRST116 (#CC-027)."""
    import pytest
    from backend.db.session_repo import SessionRepository

    # Case 1: Empty rows list [] returned from query
    class MockEmptyQuery:
        def __init__(self):
            self.data = []

        def execute(self):
            return self

    class MockEmptyTable:
        def select(self, *args, **kwargs):
            return self

        def eq(self, *args, **kwargs):
            return self

        def limit(self, *args, **kwargs):
            return MockEmptyQuery()

    class MockEmptyClient:
        def table(self, table_name):
            return MockEmptyTable()

    empty_repo = SessionRepository(client=MockEmptyClient())
    empty_result = await empty_repo.get_session("session-123", "user-456")
    assert empty_result is None

    # Case 2: PostgREST APIError / PGRST116 ("The result contains 0 rows") raised
    class MockPGRST116Query:
        def execute(self):
            raise RuntimeError("APIError: {'code': 'PGRST116', 'details': 'The result contains 0 rows', 'message': 'JSON object requested'}")

    class MockPGRST116Table:
        def select(self, *args, **kwargs):
            return self

        def eq(self, *args, **kwargs):
            return self

        def limit(self, *args, **kwargs):
            return MockPGRST116Query()

    class MockPGRST116Client:
        def table(self, table_name):
            return MockPGRST116Table()

    pgrst_repo = SessionRepository(client=MockPGRST116Client())
    pgrst_result = await pgrst_repo.get_session("session-123", "user-456")
    assert pgrst_result is None

    # Case 3: Unexpected error (e.g. connection refused) is properly re-raised
    class MockFailingQuery:
        def execute(self):
            raise ConnectionError("Database cluster unreachable")

    class MockFailingTable:
        def select(self, *args, **kwargs):
            return self

        def eq(self, *args, **kwargs):
            return self

        def limit(self, *args, **kwargs):
            return MockFailingQuery()

    class MockFailingClient:
        def table(self, table_name):
            return MockFailingTable()

    failing_repo = SessionRepository(client=MockFailingClient())
    with pytest.raises(ConnectionError, match="Database cluster unreachable"):
        await failing_repo.get_session("session-123", "user-456")


@pytest.mark.asyncio
async def test_session_repo_timezone_aware_utc_timestamps():
    """Ensure update_session and complete_session produce timezone-aware UTC timestamps (#CC-028)."""
    from datetime import datetime, timezone
    from backend.db.session_repo import SessionRepository, SessionUpdate

    captured_payloads = []

    class MockUpdateQuery:
        def __init__(self, payload):
            self.payload = payload

        def execute(self):
            now = datetime.now(timezone.utc)
            item = {
                "id": "11111111-1111-1111-1111-111111111111",
                "user_id": "22222222-2222-2222-2222-222222222222",
                "mentor_id": "ada_lovelace",
                "user_code": "def test(): pass",
                "language": "python",
                "status": self.payload.get("status", "active"),
                "created_at": now.isoformat(),
                "updated_at": self.payload.get("updated_at", now.isoformat()),
                "completed_at": self.payload.get("completed_at"),
            }
            return MockUpdateQuery([item])

        @property
        def data(self):
            now = datetime.now(timezone.utc)
            return [{
                "id": "11111111-1111-1111-1111-111111111111",
                "user_id": "22222222-2222-2222-2222-222222222222",
                "mentor_id": "ada_lovelace",
                "user_code": "def test(): pass",
                "language": "python",
                "status": self.payload.get("status", "active"),
                "created_at": now.isoformat(),
                "updated_at": self.payload.get("updated_at", now.isoformat()),
                "completed_at": self.payload.get("completed_at"),
            }]

    class MockTable:
        def update(self, payload):
            captured_payloads.append(payload)
            return self

        def eq(self, col, val):
            return self

        def execute(self):
            return MockUpdateQuery(captured_payloads[-1] if captured_payloads else {})

    class MockClient:
        def table(self, table_name):
            return MockTable()

    repo = SessionRepository(client=MockClient())

    # 1. Test update_session sets updated_at with timezone-aware ISO string or datetime
    updated = await repo.update_session("11111111-1111-1111-1111-111111111111", "22222222-2222-2222-2222-222222222222", SessionUpdate(status="active"))
    assert updated is not None
    assert len(captured_payloads) == 1
    updated_at_val = captured_payloads[0]["updated_at"]
    if isinstance(updated_at_val, str):
        parsed_updated_at = datetime.fromisoformat(updated_at_val)
        assert parsed_updated_at.tzinfo is not None, "updated_at must be timezone-aware"
    else:
        assert isinstance(updated_at_val, datetime)
        assert updated_at_val.tzinfo is not None, "updated_at must be timezone-aware"

    # 2. Test complete_session sets completed_at with timezone-aware datetime
    completed = await repo.complete_session("11111111-1111-1111-1111-111111111111", "22222222-2222-2222-2222-222222222222")
    assert completed is not None
    assert len(captured_payloads) == 2
    completed_at_val = captured_payloads[1]["completed_at"]
    assert isinstance(completed_at_val, datetime)
    assert completed_at_val.tzinfo is not None, "completed_at must be timezone-aware"


@pytest.mark.asyncio
async def test_session_repo_update_session_consistent_datetime_model():
    """Ensure SessionUpdate models updated_at as datetime matching Session model schema (#CC-034)."""
    from datetime import datetime, timezone
    from backend.db.session_repo import SessionRepository, SessionUpdate

    captured = []

    class MockTable:
        def update(self, payload):
            captured.append(payload)
            return self

        def eq(self, *args):
            return self

        def execute(self):
            now = datetime.now(timezone.utc)
            item = {
                "id": "11111111-1111-1111-1111-111111111111",
                "user_id": "22222222-2222-2222-2222-222222222222",
                "mentor_id": "grace_hopper",
                "user_code": "code",
                "language": "python",
                "created_at": now.isoformat(),
                "updated_at": now.isoformat(),
            }

            class Result:
                data = [item]

            return Result()

    class MockClient:
        def table(self, _):
            return MockTable()

    repo = SessionRepository(client=MockClient())
    custom_dt = datetime(2026, 11, 16, 12, 0, tzinfo=timezone.utc)
    update = SessionUpdate(status="active", updated_at=custom_dt)
    assert update.updated_at == custom_dt

    await repo.update_session("11111111-1111-1111-1111-111111111111", "22222222-2222-2222-2222-222222222222", update)
    assert len(captured) == 1
    assert captured[0]["updated_at"] == custom_dt


def test_schema_user_profile_sync_trigger_contract():
    """Ensure schema.sql declares public.handle_new_user and on_auth_user_created trigger (#CC-029)."""
    from pathlib import Path

    schema_path = Path(__file__).resolve().parent.parent / "db" / "schema.sql"
    assert schema_path.is_file(), f"Missing schema at {schema_path}"
    schema_sql = schema_path.read_text(encoding="utf-8")

    # 1. Trigger function declaration and security definer
    assert "CREATE OR REPLACE FUNCTION public.handle_new_user()" in schema_sql
    assert "SECURITY DEFINER" in schema_sql

    # 2. Trigger on auth.users table
    assert "CREATE TRIGGER on_auth_user_created" in schema_sql
    assert "ON auth.users" in schema_sql
    assert "EXECUTE FUNCTION public.handle_new_user()" in schema_sql

    # 3. Synchronized columns into public.users
    assert "INSERT INTO public.users (id, email, display_name, avatar_url)" in schema_sql
    assert "ON CONFLICT (id) DO UPDATE" in schema_sql


def test_schema_composite_index_and_delete_policies_contract():
    """Ensure schema.sql defines composite index idx_sessions_id_user and delete RLS policies (#CC-030)."""
    from pathlib import Path

    schema_path = Path(__file__).resolve().parent.parent / "db" / "schema.sql"
    assert schema_path.is_file(), f"Missing schema at {schema_path}"
    schema_sql = schema_path.read_text(encoding="utf-8")

    # 1. Composite index to optimize messages RLS subqueries
    assert "CREATE INDEX IF NOT EXISTS idx_sessions_id_user ON sessions(id, user_id);" in schema_sql

    # 2. DELETE policies for sessions and messages
    assert 'CREATE POLICY "Users can delete own sessions" ON sessions' in schema_sql
    assert "FOR DELETE USING (auth.uid() = user_id);" in schema_sql

    assert 'CREATE POLICY "Users can delete messages in own sessions" ON messages' in schema_sql
    assert "FOR DELETE USING (" in schema_sql
    assert "sessions.id = messages.session_id" in schema_sql
    assert "sessions.user_id = auth.uid()" in schema_sql


def test_session_repo_auth_keys_and_roles_contract(monkeypatch, caplog):
    """Ensure SessionRepository distinguishes admin role, anon fallback, and user scoped tokens (#CC-031)."""
    import logging
    from backend.db.session_repo import SessionRepository, get_session_repo

    class MockPostgrest:
        def __init__(self):
            self.authed_token = None

        def auth(self, token: str):
            self.authed_token = token
            return self

    class MockSupabaseClient:
        def __init__(self):
            self.postgrest = MockPostgrest()

    mock_client = MockSupabaseClient()

    # 1. Direct injection with jwt_token calls set_auth
    repo = SessionRepository(client=mock_client, jwt_token="custom-jwt-token")
    assert repo.jwt_token == "custom-jwt-token"
    assert mock_client.postgrest.authed_token == "custom-jwt-token"

    # 2. Test create_admin factory vs create_for_user factory
    admin_repo = SessionRepository(client=mock_client, use_service_role=True)
    assert admin_repo.is_service_role is True

    user_repo = SessionRepository(client=mock_client, use_service_role=False, jwt_token="token-abc")
    assert user_repo.is_service_role is False
    assert user_repo.jwt_token == "token-abc"

    # 3. Test env key resolution: service role key configured
    captured_creates = []

    def mock_create_client(url, key):
        captured_creates.append((url, key))
        return MockSupabaseClient()

    monkeypatch.setattr("backend.db.session_repo.create_client", mock_create_client)
    monkeypatch.setenv("SUPABASE_URL", "https://test.supabase.co")
    monkeypatch.setenv("SUPABASE_SERVICE_ROLE_KEY", "service-key-123")
    monkeypatch.setenv("SUPABASE_ANON_KEY", "anon-key-456")

    admin = SessionRepository.create_admin()
    assert admin.is_service_role is True
    assert captured_creates[-1] == ("https://test.supabase.co", "service-key-123")

    # 4. Service role missing, falls back to anon key with warning
    monkeypatch.delenv("SUPABASE_SERVICE_ROLE_KEY", raising=False)
    with caplog.at_level(logging.WARNING):
        fallback_admin = SessionRepository.create_admin()
        assert fallback_admin.is_service_role is False
        assert captured_creates[-1] == ("https://test.supabase.co", "anon-key-456")
        assert any("SUPABASE_SERVICE_ROLE_KEY not configured" in record.message for record in caplog.records)

    # 5. create_for_user uses anon key and sets auth token
    user_inst = SessionRepository.create_for_user("jwt-xyz")
    assert user_inst.is_service_role is False
    assert user_inst.jwt_token == "jwt-xyz"
    assert user_inst.client.postgrest.authed_token == "jwt-xyz"

    # 6. get_session_repo with jwt returns scoped repo
    scoped = get_session_repo(jwt_token="user-jwt")
    assert scoped.jwt_token == "user-jwt"


def test_schema_sessions_user_created_index_contract():
    """Ensure schema.sql defines composite index idx_sessions_user_created on sessions(user_id, created_at DESC) (#CC-032)."""
    from pathlib import Path

    schema_path = Path(__file__).resolve().parent.parent / "db" / "schema.sql"
    assert schema_path.is_file(), f"Missing schema at {schema_path}"
    schema_sql = schema_path.read_text(encoding="utf-8")

    assert "CREATE INDEX IF NOT EXISTS idx_sessions_user_created ON sessions(user_id, created_at DESC);" in schema_sql


@pytest.mark.asyncio
async def test_session_repo_get_messages_sequential_order_contract():
    """Ensure get_messages applies order('sequence', desc=False) and checks ownership (#CC-035)."""
    from datetime import datetime, timezone
    from backend.db.session_repo import SessionRepository

    calls = []

    class MockMessagesQuery:
        def __init__(self, table_name):
            self.table_name = table_name

        def select(self, *args):
            calls.append(("select", args))
            return self

        def eq(self, col, val):
            calls.append(("eq", col, val))
            return self

        def order(self, col, desc=False):
            calls.append(("order", col, desc))
            return self

        def limit(self, val):
            calls.append(("limit", val))
            return self

        def execute(self):
            now = datetime.now(timezone.utc).isoformat()
            if calls and calls[-1] == ("limit", 1):
                return type("Result", (), {"data": [{"sequence": 42}]})()
            return type(
                "Result",
                (),
                {
                    "data": [
                        {
                            "id": "33333333-3333-3333-3333-333333333333",
                            "session_id": "11111111-1111-1111-1111-111111111111",
                            "role": "user",
                            "content": {"text": "hello"},
                            "sequence": 1,
                            "created_at": now,
                        },
                        {
                            "id": "44444444-4444-4444-4444-444444444444",
                            "session_id": "11111111-1111-1111-1111-111111111111",
                            "role": "assistant",
                            "content": {"text": "welcome"},
                            "sequence": 2,
                            "created_at": now,
                        },
                    ]
                },
            )()

    class MockSessionsQuery:
        def select(self, *args):
            return self

        def eq(self, *args):
            return self

        def limit(self, *args):
            return self

        def execute(self):
            now = datetime.now(timezone.utc).isoformat()
            return type(
                "Result",
                (),
                {
                    "data": [
                        {
                            "id": "11111111-1111-1111-1111-111111111111",
                            "user_id": "22222222-2222-2222-2222-222222222222",
                            "mentor_id": "ada_lovelace",
                            "user_code": "x = 1",
                            "language": "python",
                            "status": "active",
                            "created_at": now,
                            "updated_at": now,
                        }
                    ]
                },
            )()

    class MockClient:
        def table(self, table_name):
            if table_name == "messages":
                return MockMessagesQuery("messages")
            return MockSessionsQuery()

    repo = SessionRepository(client=MockClient())

    # 1. Test get_messages returns ordered messages
    msgs = await repo.get_messages(
        "11111111-1111-1111-1111-111111111111",
        "22222222-2222-2222-2222-222222222222",
    )
    assert len(msgs) == 2
    assert msgs[0].sequence == 1
    assert msgs[1].sequence == 2
    assert ("order", "sequence", False) in calls

    # 2. Test get_last_sequence
    last_seq = await repo.get_last_sequence("11111111-1111-1111-1111-111111111111")
    assert last_seq == 42
    assert ("order", "sequence", True) in calls
    assert ("limit", 1) in calls


























def test_jwt_error_response_does_not_leak_library_detail():
    """A forged token must not be told *why* it was rejected (#187).

    PyJWT's error text differs per failure mode (bad signature, expired, wrong
    audience), so echoing it confirms or denies a forger's guesses about how the
    token is signed. The detail has to be a fixed string.
    """
    import os
    from fastapi import HTTPException
    import backend.main as backend_main

    original_secret = os.environ.get("SUPABASE_JWT_SECRET")
    os.environ["SUPABASE_JWT_SECRET"] = "test-secret-value"
    try:
        import asyncio

        backend_main.SUPABASE_JWT_SECRET = "test-secret-value"

        forged = "not.a.valid.jwt"
        with pytest.raises(HTTPException) as excinfo:
            asyncio.run(backend_main.verify_jwt_token(authorization=f"Bearer {forged}"))

        assert excinfo.value.status_code == 401
        detail = excinfo.value.detail
        assert detail == "Invalid token", detail
        # Nothing from the library's message, and no fragment of the token.
        assert "signature" not in detail.lower()
        assert "expired" not in detail.lower()
        assert "audience" not in detail.lower()
        assert forged not in detail
    finally:
        backend_main.SUPABASE_JWT_SECRET = original_secret


def test_coerce_uuid_keeps_distinct_non_uuid_ids_apart():
    """Distinct non-UUID ids must not collapse into one shared user (#249).

    The old implementation mapped every non-UUID string to
    ``uuid5(NS, "anonymous." + val)`` *and* collapsed all anonymous aliases to a
    single sentinel. The alias collapse is intentional; the risk was that two
    different real ids could collide, and that a caller passing a non-UUID id
    could not tell. This pins the distinctness property.
    """
    import uuid as _uuid
    from backend.db.session_repo import coerce_uuid, ANONYMOUS_NAMESPACE

    a = coerce_uuid("github_user_1")
    b = coerce_uuid("github_user_2")
    assert a != b, "distinct non-UUID ids must not map to the same UUID"
    assert a == _uuid.uuid5(ANONYMOUS_NAMESPACE, "github_user_1")

    # Anonymous aliases still share one sentinel (unchanged behaviour).
    sentinel = _uuid.uuid5(ANONYMOUS_NAMESPACE, "anonymous")
    for alias in ("", "anonymous", "anon", "guest", None):
        assert coerce_uuid(alias) == sentinel

    # Case/whitespace-only differences still collapse, as before.
    assert coerce_uuid("  Anonymous ") == sentinel


def _shared_repo():
    """A SessionRepository fake that remembers created rows for read-back (#72)."""
    import uuid
    from datetime import datetime, timezone
    from backend.db.session_repo import Session

    class Repo:
        def __init__(self):
            self.rows = []
            self.listed = []

        async def create_session(self, user_id, data):
            row = Session(
                id=uuid.uuid4(),
                user_id=user_id,
                mentor_id=data.mentor_id,
                user_code=data.user_code,
                language=data.language,
                complexity_score=data.complexity_score,
                status="active",
                created_at=datetime.now(timezone.utc),
                updated_at=datetime.now(timezone.utc),
            )
            self.rows.append(row)
            return row

        async def list_sessions(self, user_id, limit=20, offset=0):
            self.listed.append((str(user_id), limit, offset))
            return self.rows[offset:offset + limit]

        async def get_session(self, session_id, user_id):
            return next((r for r in self.rows if str(r.id) == str(session_id)), None)

    return Repo()


def test_session_read_endpoints_round_trip(client):
    """A session created via POST must be listable and fetchable (#72).

    Before this, POST persisted a row nobody could ever read back.
    """
    mock_repo = _shared_repo()
    backend_main.app.dependency_overrides[backend_main.get_session_repo] = lambda: mock_repo
    headers = {"Authorization": "Bearer test-dev-token"}

    try:
        created = client.post(
            "/api/sessions",
            json={"mentor_id": "ada_lovelace", "user_code": "x = 1"},
            headers=headers,
        )
        assert created.status_code == 201
        session_id = created.json()["session_id"]

        listed = client.get("/api/sessions", headers=headers)
        assert listed.status_code == 200
        body = listed.json()
        assert len(body["sessions"]) == 1
        assert body["sessions"][0]["id"] == session_id
        assert body["sessions"][0]["mentor_id"] == "ada_lovelace"

        fetched = client.get(f"/api/sessions/{session_id}", headers=headers)
        assert fetched.status_code == 200
        assert fetched.json()["id"] == session_id
    finally:
        backend_main.app.dependency_overrides.pop(backend_main.get_session_repo, None)


def test_session_read_endpoints_require_auth(client):
    """Listing and fetching sessions must be auth-guarded like POST (#72)."""
    assert client.get("/api/sessions").status_code == 401
    assert client.get("/api/sessions/some-id").status_code == 401


def test_session_read_endpoints_503_when_persistence_off(client):
    """With no repo configured the reads refuse rather than return empty (#72)."""
    backend_main.app.dependency_overrides[backend_main.get_session_repo] = lambda: None
    headers = {"Authorization": "Bearer test-dev-token"}
    try:
        assert client.get("/api/sessions", headers=headers).status_code == 503
        assert client.get("/api/sessions/any-id", headers=headers).status_code == 503
    finally:
        backend_main.app.dependency_overrides.pop(backend_main.get_session_repo, None)


def test_list_sessions_clamps_pagination(client):
    """limit is clamped so a caller cannot ask for an unbounded page (#72)."""
    mock_repo = _shared_repo()
    backend_main.app.dependency_overrides[backend_main.get_session_repo] = lambda: mock_repo
    headers = {"Authorization": "Bearer test-dev-token"}
    try:
        res = client.get("/api/sessions?limit=9999&offset=-5", headers=headers)
        assert res.status_code == 200
        assert res.json()["limit"] == 100
        assert res.json()["offset"] == 0
    finally:
        backend_main.app.dependency_overrides.pop(backend_main.get_session_repo, None)


def test_get_unknown_session_is_404(client):
    """A session that does not exist (or is not yours) is a plain 404 (#72)."""
    mock_repo = _shared_repo()
    backend_main.app.dependency_overrides[backend_main.get_session_repo] = lambda: mock_repo
    try:
        res = client.get(
            "/api/sessions/00000000-0000-0000-0000-000000000000",
            headers={"Authorization": "Bearer test-dev-token"},
        )
        assert res.status_code == 404
    finally:
        backend_main.app.dependency_overrides.pop(backend_main.get_session_repo, None)


def test_worker_guard_warns_when_uvicorn_workers_above_one(monkeypatch, caplog):
    """UVICORN_WORKERS>1 warns about per-process state (#73)."""
    import asyncio
    import logging

    async def run():
        monkeypatch.setenv("UVICORN_WORKERS", "4")
        with caplog.at_level(logging.WARNING):
            async with backend_main.lifespan(backend_main.app):
                pass

    asyncio.run(run())
    assert any("UVICORN_WORKERS=4" in r.getMessage() for r in caplog.records)
