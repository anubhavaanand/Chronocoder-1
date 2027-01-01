---
type: object
cluster: api
universe: live
status: live
entity: backend/main.py:630
---

# API routes

Every HTTP endpoint in the app, all defined in `backend/main.py`.

## Why this shape

One FastAPI app, one module. The session endpoints are the only auth-guarded routes; the mentor and health routes are public so the page can render before a user signs in.

## Shape

| Route | Line | Auth |
|---|---|---|
| `GET /` | `main.py:559` | none |
| `GET /api/health` | `main.py:571` | none |
| `GET /api/mentors` | `main.py:600` | none |
| `GET /api/mentors/{id}` | `main.py:611` | none |
| `POST /api/sessions` | `main.py:630` | `verify_jwt_token` |
| `GET /api/sessions` | `main.py:707` | `verify_jwt_token` |
| `GET /api/sessions/{id}` | `main.py:726` | `verify_jwt_token` |
| `WS /ws/feedback` | `main.py:763` | `verify_ws_token` |

The session endpoints take `Depends(get_session_repo)`; the route is a thin wrapper over that repository.

## Connected to

- **owns:** the request/response shapes of each route
- **owned-by:** `backend/main.py` mounts them on one `app`
- **joins:** `verify_jwt_token` (auth) and `get_session_repo` (storage)

## If you change this

- **Hits:** the frontend proxy at `src/app/api/sessions/route.ts`, the workspace page's `persistSession`, and `tests/backend/test_ws_contract.py`
- **Does not hit:** the WebSocket stream — it is not an HTTP route

## Surfaces

| Surface | Role |
|---|---|
| Next.js browser pages | reads |
| `src/app/api/sessions/route.ts` | proxies `POST /api/sessions` |

## See

- Source: `backend/main.py:559`
- Tests: `backend/tests/test_ws_contract.py`
