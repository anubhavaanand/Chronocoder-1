"use client";

import Link from "next/link";
import { useState } from "react";
import { useAuth } from "@/hooks/use-auth";

/**
 * Email + password sign-in / sign-up (#219).
 *
 * Email+password is the one Supabase method that needs no extra project
 * configuration, so it works on a fresh project. Nothing here gates the rest
 * of the app — a visitor who never signs in keeps the anonymous experience.
 */
export default function LoginPage() {
  const { email, status, busy, error, configured, signIn, signUp, signOut } = useAuth();
  const [mode, setMode] = useState<"sign-in" | "sign-up">("sign-in");
  const [address, setAddress] = useState("");
  const [password, setPassword] = useState("");
  const [notice, setNotice] = useState<string | null>(null);

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setNotice(null);
    const ok = mode === "sign-in" ? await signIn(address, password) : await signUp(address, password);
    if (ok && mode === "sign-up") {
      setNotice("Account created — check your email if confirmation is enabled.");
    }
    if (ok) setPassword("");
  };

  if (!configured) {
    return (
      <main id="main" tabIndex={-1} className="mx-auto max-w-md px-6 py-24">
        <h1 className="text-2xl font-semibold mb-3">Sign in</h1>
        <p style={{ color: "var(--fg-mid)" }}>
          This deployment has no authentication configured. Set{" "}
          <code>NEXT_PUBLIC_SUPABASE_URL</code> and{" "}
          <code>NEXT_PUBLIC_SUPABASE_ANON_KEY</code> to enable it.
        </p>
        <Link href="/" className="mt-6 inline-block underline">
          Back to home
        </Link>
      </main>
    );
  }

  if (status === "ready" && email) {
    return (
      <main id="main" tabIndex={-1} className="mx-auto max-w-md px-6 py-24">
        <h1 className="text-2xl font-semibold mb-3">Signed in</h1>
        <p style={{ color: "var(--fg-mid)" }} className="mb-6">
          You are signed in as <strong>{email}</strong>.
        </p>
        <button
          type="button"
          onClick={() => void signOut()}
          className="rounded-md border px-4 py-2 text-sm"
          style={{ borderColor: "var(--fg-mid)" }}
        >
          Sign out
        </button>
        <Link href="/" className="mt-6 block underline">
          Back to home
        </Link>
      </main>
    );
  }

  return (
    <main id="main" tabIndex={-1} className="mx-auto max-w-md px-6 py-24">
      <h1 className="text-2xl font-semibold mb-6">
        {mode === "sign-in" ? "Sign in" : "Create account"}
      </h1>

      <form onSubmit={submit} className="flex flex-col gap-4">
        <label className="flex flex-col gap-1 text-sm">
          Email
          <input
            type="email"
            required
            autoComplete="email"
            value={address}
            onChange={(e) => setAddress(e.target.value)}
            className="rounded-md border px-3 py-2"
            style={{ borderColor: "var(--fg-mid)", background: "var(--bg-mid)" }}
          />
        </label>

        <label className="flex flex-col gap-1 text-sm">
          Password
          <input
            type="password"
            required
            minLength={6}
            autoComplete={mode === "sign-in" ? "current-password" : "new-password"}
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            className="rounded-md border px-3 py-2"
            style={{ borderColor: "var(--fg-mid)", background: "var(--bg-mid)" }}
          />
        </label>

        {error && (
          <p role="alert" style={{ color: "var(--accent-rose)" }} className="text-sm">
            {error}
          </p>
        )}
        {notice && (
          <p role="status" style={{ color: "var(--accent)" }} className="text-sm">
            {notice}
          </p>
        )}

        <button
          type="submit"
          disabled={busy}
          className="rounded-md px-4 py-2 font-semibold disabled:opacity-50"
          style={{ background: "var(--accent)", color: "var(--bg)" }}
        >
          {busy ? "Working…" : mode === "sign-in" ? "Sign in" : "Create account"}
        </button>
      </form>

      <button
        type="button"
        onClick={() => {
          setMode(mode === "sign-in" ? "sign-up" : "sign-in");
          setNotice(null);
        }}
        className="mt-6 block underline text-sm"
      >
        {mode === "sign-in" ? "Need an account? Sign up" : "Have an account? Sign in"}
      </button>

      <Link href="/" className="mt-6 block underline text-sm">
        Back to home
      </Link>
    </main>
  );
}
