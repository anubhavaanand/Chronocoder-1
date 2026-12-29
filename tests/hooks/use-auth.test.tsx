/**
 * use-auth hook tests (#219).
 *
 * Drives the hook against a fake Supabase client injected through the
 * `@/lib/supabase` wrapper: initial session read, sign-in, sign-up, sign-out,
 * and the error path. No real Supabase project is contacted.
 */

import { describe, it, expect, vi, beforeEach } from 'vitest';
import { renderHook, act, waitFor } from '@testing-library/react';

type Session = { access_token: string; user: { email: string } } | null;

type AuthListener = (event: string, session: Session) => void;

const fake = vi.hoisted(() => {
  const listeners: AuthListener[] = [];
  const state = { current: null as Session, token: null as string | null };
  const signInWithPassword = vi.fn(async () => ({ error: null as { message: string } | null }));
  const signUp = vi.fn(async () => ({ error: null as { message: string } | null }));
  const signOut = vi.fn(async () => ({}));
  const getSession = vi.fn(async () => ({ data: { session: state.current } }));
  const onAuthStateChange = vi.fn((cb: AuthListener) => {
    listeners.push(cb);
    return { data: { subscription: { unsubscribe: vi.fn() } } };
  });
  const client = {
    auth: {
      signInWithPassword,
      signUp,
      signOut,
      getSession,
      onAuthStateChange,
    },
  };
  return {
    listeners,
    state,
    client,
    signInWithPassword,
    signUp,
    signOut,
    getSession,
    onAuthStateChange,
    syncAccessToken: (t: string | null) => {
      state.token = t;
    },
    getSupabaseClient: () => client,
  };
});

vi.mock('@/lib/supabase', () => ({
  ACCESS_TOKEN_KEY: 'sb-access-token',
  isSupabaseConfigured: () => true,
  getSupabaseClient: fake.getSupabaseClient,
  syncAccessToken: fake.syncAccessToken,
}));

const { useAuth } = await import('@/hooks/use-auth');

function emit(event: string, session: Session) {
  fake.state.current = session;
  fake.listeners.forEach((cb) => cb(event, session));
}

async function mount() {
  const r = renderHook(() => useAuth());
  await waitFor(() => expect(r.result.current.status).toBe('ready'));
  return r;
}

describe.sequential('useAuth (#219)', () => {
  beforeEach(() => {
    fake.listeners.length = 0;
    fake.state.current = null;
    fake.state.token = null;
    fake.signInWithPassword.mockReset().mockResolvedValue({ error: null });
    fake.signUp.mockReset().mockResolvedValue({ error: null });
    fake.signOut.mockReset().mockResolvedValue({});
    fake.getSession
      .mockReset()
      .mockImplementation(async () => ({ data: { session: fake.state.current } }));
  });

  it('starts anonymous when there is no session', async () => {
    const { result } = await mount();
    expect(result.current.email).toBeNull();
    expect(result.current.configured).toBe(true);
  });

  it('restores an existing session and mirrors its token', async () => {
    fake.state.current = { access_token: 'jwt-1', user: { email: 'a@b.test' } };
    const { result } = await mount();
    expect(result.current.email).toBe('a@b.test');
    expect(fake.state.token).toBe('jwt-1');
  });

  it('tracks a sign-in event and stores the token', async () => {
    const { result } = await mount();
    await act(async () => {
      emit('SIGNED_IN', { access_token: 'jwt-2', user: { email: 'a@b.test' } });
    });
    expect(result.current.email).toBe('a@b.test');
    expect(fake.state.token).toBe('jwt-2');
  });

  it('signIn returns true and clears the error on success', async () => {
    const { result } = await mount();
    let ok = false;
    await act(async () => {
      ok = await result.current.signIn('a@b.test', 'hunter2');
    });
    expect(ok).toBe(true);
    expect(result.current.error).toBeNull();
    expect(fake.signInWithPassword).toHaveBeenCalledWith({
      email: 'a@b.test',
      password: 'hunter2',
    });
  });

  it('surfaces the supabase error message on a failed sign-in', async () => {
    fake.signInWithPassword.mockResolvedValue({ error: { message: 'Invalid login credentials' } });
    const { result } = await mount();
    await act(async () => {
      await result.current.signIn('a@b.test', 'wrong');
    });
    expect(result.current.error).toBe('Invalid login credentials');
  });

  it('signUp returns false on error and reports it', async () => {
    fake.signUp.mockResolvedValue({ error: { message: 'User already registered' } });
    const { result } = await mount();
    let ok = true;
    await act(async () => {
      ok = await result.current.signUp('a@b.test', 'hunter2');
    });
    expect(ok).toBe(false);
    expect(result.current.error).toBe('User already registered');
  });

  it('signOut clears the email and the stored token', async () => {
    fake.state.current = { access_token: 'jwt-3', user: { email: 'a@b.test' } };
    const { result } = await mount();
    expect(result.current.email).toBe('a@b.test');
    await act(async () => {
      await result.current.signOut();
    });
    expect(result.current.email).toBeNull();
    expect(fake.state.token).toBeNull();
  });
});
