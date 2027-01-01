---
type: object
cluster: auth
universe: live
status: live
entity: backend/main.py:245
---

# JWT verification

One verifier, two callers: the HTTP dependency and the WebSocket handshake.

## Why this shape

`_verify_token_string` is shared so the two paths can never drift. Before the split, the socket accepted a connection with no token at all while REST enforced one (#190). Dispatch is on the token's `alg` header, which is also what blocks algorithm-confusion forgery (#218).

## Shape

- `_verify_token_string(token)` — `main.py:245`. Chooses per `alg`: HS256 → shared secret; RS*/ES* → JWKS; anything else rejected before key material is touched.
- `verify_jwt_token(authorization)` — `main.py:303`. Thin `Authorization: Bearer` wrapper over the above.
- `verify_ws_token(websocket)` — `main.py:310`. Reads the header first, falls back to the `token` query parameter (browsers cannot set handshake headers). Missing or invalid closes with **1008**.

Dev mode with neither `SUPABASE_JWT_SECRET` nor `SUPABASE_JWKS_URL` accepts any bearer string as the anonymous principal. Production raises 500 instead.

## Connected to

- **owns:** the user id every authenticated route sees
- **owned-by:** `backend/main.py` — both functions are module-level
- **joins:** `JwksCache` (`backend/utils/jwks.py`) for asymmetric keys

## If you change this

- **Hits:** every auth-guarded route, the WS handshake, `test_jwks_verification.py`, `test_ws_contract.py`
- **Does not hit:** the public mentor and health routes

## Surfaces

| Surface | Role |
|---|---|
| `verify_jwt_token` | REST routes |
| `verify_ws_token` | the WS handshake |

## See

- Source: `backend/main.py:245`
- Tests: `backend/tests/test_jwks_verification.py`
