---
type: object
cluster: feedback
universe: live
status: live
entity: src/hooks/useMentorWebSocket.ts:143
---

# Feedback stream

The WebSocket that carries an answer: one code submission in, a stream of feedback chunks out.

## Why this shape

`useMentorWebSocket` owns the connection lifecycle. A generation counter is bumped on every request so a message from a superseded question is discarded rather than rendered over the current one (#319). A server `error` frame closes and forgets the socket so the next request opens a fresh one (#89).

## Shape

- `requestFeedback(userCode)` — `src/hooks/useMentorWebSocket.ts:321`. Sends `{mentor_id, user_code, session_id}`; opens the socket on first use.
- `resolveWebSocketUrl(baseUrl, token)` — `useMentorWebSocket.ts:63`. Derives the URL and appends `?token=` when a session token exists.
- Server loop: `backend/main.py:763`. `analysis_complete` → `feedback_chunk` … → `feedback_complete`, or an `error` frame.
- `ConnectionManager` — `backend/utils/websocket_manager.py:16`. Holds the live sockets, caps them at `MAX_WS_CONNECTIONS`, closes the excess with 1013.

## Connected to

- **owns:** the connection and its message protocol
- **owned-by:** `src/hooks/useMentorWebSocket.ts` (client), `backend/main.py:763` (server)
- **joins:** `AIGateway.get_feedback_streaming` for the chunk source, `getStoredAuthToken` for the token

## If you change this

- **Hits:** the workspace page's feedback state, `FeedbackRenderer`, `tests/hooks/useMentorWebSocket.test.ts`, `backend/tests/test_ws_contract.py`
- **Does not hit:** the REST session routes — they never stream

## Surfaces

| Surface | Role |
|---|---|
| `src/app/workspace/[mentorId]/page.tsx` | reads the stream |
| `FeedbackRenderer` | renders the chunks |

## See

- Source: `src/hooks/useMentorWebSocket.ts`
- Server: `backend/main.py:763`
- Tests: `backend/tests/test_ws_contract.py`
