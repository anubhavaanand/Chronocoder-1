---
type: process
status: live
consumes: [sign-in-client]
produces: [jwt-verification]
---

# Sign in

A visitor signs in with email and password; the browser gets a token that every authenticated call then carries.

## Input → Movement → Output

`useAuth` calls Supabase `signInWithPassword`. The returned access token is mirrored into `sb-access-token`. `getAuthHeaders()` and the WebSocket `?token=` read that key.

## Why this shape

The token is stored once, in the key the rest of the app already reads. Nothing else needed to change — the WebSocket wiring and the REST header helper were written against that key before sign-in existed.

## Steps

1. `src/app/login/page.tsx:14` submits the form.
2. `useAuth.signIn` calls `client.auth.signInWithPassword` (`src/hooks/use-auth.ts:91`).
3. `onAuthStateChange` fires; `syncAccessToken` writes `sb-access-token` (`src/lib/supabase.ts:45`).
4. Any later request adds `Authorization: Bearer <token>` via `getAuthHeaders` (`src/lib/auth.ts:46`).

## If you change this

- **Hits:** the login page, the header, the WS handshake, every auth-guarded route
- **Does not hit:** the public mentor and health routes

## Surfaces

| Surface | Role |
|---|---|
| `src/app/login/page.tsx` | triggers it |
| `useMentorWebSocket` | reads the token |

## See

- Objects: [sign-in-client](../objects/auth/sign-in-client.md), [jwt-verification](../objects/auth/jwt-verification.md)
- Source: `src/hooks/use-auth.ts`
