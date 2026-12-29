"use client";

import { useCallback, useEffect, useState } from "react";
import { getSupabaseClient, syncAccessToken } from "@/lib/supabase";

export type AuthStatus = "loading" | "ready";

export interface AuthState {
  /** Email of the signed-in user, or null when anonymous. */
  email: string | null;
  status: AuthStatus;
  /** True only while a sign-in/sign-up request is in flight. */
  busy: boolean;
  error: string | null;
  /** False when the deployment has no Supabase env — the UI hides the form. */
  configured: boolean;
  signIn: (email: string, password: string) => Promise<boolean>;
  signUp: (email: string, password: string) => Promise<boolean>;
  signOut: () => Promise<void>;
}

/**
 * Minimal Supabase auth state for the login page and header (#219).
 *
 * Anonymous-first: with no session this reports `email: null` and the rest of
 * the app behaves exactly as it did before auth existed. The token is mirrored
 * into the shared storage key on every change (see src/lib/supabase.ts) so
 * getAuthHeaders() and the WebSocket path pick it up unchanged.
 */
export function useAuth(): AuthState {
  const client = getSupabaseClient();
  const configured = client !== null;

  const [email, setEmail] = useState<string | null>(null);
  const [status, setStatus] = useState<AuthStatus>(configured ? "loading" : "ready");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!client) return;

    let active = true;

    const { data } = client.auth.onAuthStateChange((_event, session) => {
      if (!active) return;
      syncAccessToken(session?.access_token ?? null);
      setEmail(session?.user?.email ?? null);
      setStatus("ready");
    });

    // Initial read: onAuthStateChange may not fire for a session restored from
    // storage before the listener was attached.
    client.auth.getSession().then(({ data: got }) => {
      if (!active) return;
      syncAccessToken(got.session?.access_token ?? null);
      setEmail(got.session?.user?.email ?? null);
      setStatus("ready");
    });

    return () => {
      active = false;
      data.subscription.unsubscribe();
    };
  }, [client]);

  const run = useCallback(
    async (
      fn: (email: string, password: string) => Promise<{ error: { message: string } | null }>,
      address: string,
      password: string,
    ) => {
      setBusy(true);
      setError(null);
      try {
        const { error: err } = await fn(address, password);
        if (err) {
          setError(err.message);
          return false;
        }
        return true;
      } catch (e) {
        setError(e instanceof Error ? e.message : "Authentication failed");
        return false;
      } finally {
        setBusy(false);
      }
    },
    [],
  );

  const signIn = useCallback(
    async (address: string, password: string) => {
      if (!client) {
        setError("Sign-in is not configured for this deployment");
        return false;
      }
      return run(
        (e, p) => client.auth.signInWithPassword({ email: e, password: p }),
        address,
        password,
      );
    },
    [client, run],
  );

  const signUp = useCallback(
    async (address: string, password: string) => {
      if (!client) {
        setError("Sign-in is not configured for this deployment");
        return false;
      }
      return run(
        (e, p) => client.auth.signUp({ email: e, password: p }),
        address,
        password,
      );
    },
    [client, run],
  );

  const signOut = useCallback(async () => {
    if (!client) return;
    await client.auth.signOut();
    syncAccessToken(null);
    setEmail(null);
  }, [client]);

  return { email, status, busy, error, configured, signIn, signUp, signOut };
}
