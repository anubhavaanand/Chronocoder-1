---
type: object
cluster: auth
universe: live
status: live
entity: src/lib/supabase.ts:26
---

# Sign-in client

The only thing in the browser that can produce a Supabase session. Product word: sign-in. Code: `useAuth` + `getSupabaseClient`.

## Why this shape

Anonymous-first. With no Supabase env the client returns `null` and the app runs as it always did — login is additive, never a gate. The token is mirrored into `sb-access-token` because that is the first key `AUTH_TOKEN_KEYS` reads (`src/lib/auth.ts:9`), so `getAuthHeaders()` and the WebSocket token path both see it with no change on their side.

## Shape

- `getSupabaseClient()` — `src/lib/supabase.ts:26`. Module singleton, `null` when the two `NEXT_PUBLIC_SUPABASE_*` vars are unset.
- `syncAccessToken(token)` — `src/lib/supabase.ts:45`. Writes or clears the shared storage key.
- `useAuth()` — `src/hooks/use-auth.ts:30`. `signIn` / `signUp` / `signOut` plus the `onAuthStateChange` subscription and initial `getSession()` read.
- Page: `src/app/login/page.tsx:14`. Email + password with a sign-in / sign-up toggle.

The token is also read by the WS hook as the `?token=` query parameter (browsers cannot set handshake headers).

## Connected to

- **owns:** the session token the browser holds
- **owned-by:** `src/lib/supabase.ts` and `src/hooks/use-auth.ts`
- **joins:** `getStoredAuthToken` (`src/lib/auth.ts:16`), which reads the same key

## If you change this

- **Hits:** the login page, the header's Sign in link, `useMentorWebSocket` (it reads the token), and `syncAccessToken`'s consumers
- **Does not hit:** the backend — it only verifies the token

## Surfaces

| Surface | Role |
|---|---|
| `src/app/login/page.tsx` | writes |
| `useMentorWebSocket` | reads the token |
| `src/lib/auth.ts` | reads the token |

## See

- Source: `src/lib/supabase.ts`, `src/hooks/use-auth.ts`
- Tests: `tests/hooks/use-auth.test.tsx`, `tests/lib/supabase-auth.test.ts`
