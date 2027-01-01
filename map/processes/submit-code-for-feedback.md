---
type: process
status: live
consumes: [mentor-catalog, jwt-verification]
produces: [feedback-stream, code-analysis]
---

# Submit code for feedback

A user types code and asks a mentor for a review. The answer streams back over one WebSocket.

## Input → Movement → Output

The workspace page calls `requestFeedback(userCode)`. The hook opens a socket (or reuses one), sends the request, and streams chunks into `FeedbackRenderer`. An `error` frame closes the socket and the user sees the message.

## Why this shape

One socket, one request in flight. A generation counter discards a superseded stream rather than letting it render over a newer question (#319). The socket is authenticated at handshake so the rate limit keys on the user, not on a client-supplied session id (#216).

## Steps

1. `requestFeedback` bumps the generation and sends `{mentor_id, user_code, session_id}` (`src/hooks/useMentorWebSocket.ts:321`).
2. Server verifies the token (`main.py:763`), then `analyze_code_locally` runs (`main.py:987`).
3. `analysis_complete` is sent first — the UI shows something before the model answers.
4. `AIGateway.get_feedback_streaming` yields chunks; each is forwarded as `feedback_chunk` (`ai_service.py:475`).
5. `feedback_complete` ends the stream; the workspace page may then call `POST /api/sessions`.

## If you change this

- **Hits:** the workspace page, `FeedbackRenderer`, the WS contract tests
- **Does not hit:** the REST session routes — they read `SessionRepository`, not the stream

## Surfaces

| Surface | Role |
|---|---|
| `src/app/workspace/[mentorId]/page.tsx` | calls it |
| `FeedbackRenderer` | renders the output |

## See

- Objects: [feedback-stream](../objects/feedback/feedback-stream.md), [mentor-catalog](../objects/feedback/mentor-catalog.md), [code-analysis](../objects/feedback/code-analysis.md)
- Source: `src/hooks/useMentorWebSocket.ts`
