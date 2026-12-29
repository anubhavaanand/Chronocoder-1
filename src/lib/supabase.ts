import { createClient, type SupabaseClient } from "@supabase/supabase-js";

/**
 * Browser Supabase client for the sign-in flow (#219).
 *
 * Returns `null` when NEXT_PUBLIC_SUPABASE_URL / NEXT_PUBLIC_SUPABASE_ANON_KEY
 * are unset so the app keeps working anonymously — login is additive, and no
 * page may crash just because a deployment has no auth configured.
 *
 * The session is mirrored into `sb-access-token` after every auth change.
 * That is the first key in AUTH_TOKEN_KEYS (`src/lib/auth.ts`), which is what
 * `getAuthHeaders()` and the WebSocket token wiring (#431) both read, so the
 * REST and socket paths see the same token without either of them changing.
 */

const URL_ = process.env.NEXT_PUBLIC_SUPABASE_URL;
const KEY_ = process.env.NEXT_PUBLIC_SUPABASE_ANON_KEY;

/** Storage key the rest of the app already reads (AUTH_TOKEN_KEYS[0]). */
export const ACCESS_TOKEN_KEY = "sb-access-token";

export function isSupabaseConfigured(): boolean {
  return Boolean(URL_ && KEY_);
}

export function getSupabaseClient(): SupabaseClient | null {
  if (!URL_ || !KEY_) return null;
  // A module-level singleton: createClient keeps auth listeners in memory and
  // re-creating it on every render would drop the subscription.
  return clientSingleton ?? (clientSingleton = createClient(URL_, KEY_, {
    auth: {
      persistSession: true,
      autoRefreshToken: true,
      detectSessionInUrl: false,
    },
  }));
}

let clientSingleton: SupabaseClient | null = null;

/**
 * Copy the current access token into the shared key, or clear it.
 * Safe to call on every auth event; no-ops when the client is absent.
 */
export function syncAccessToken(token: string | null): void {
  try {
    if (token) localStorage.setItem(ACCESS_TOKEN_KEY, token);
    else localStorage.removeItem(ACCESS_TOKEN_KEY);
  } catch {
    // Storage unavailable (private mode, SSR) — callers still get the token
    // from the hook's own state; only the REST/WS header helpers lose it.
  }
}
