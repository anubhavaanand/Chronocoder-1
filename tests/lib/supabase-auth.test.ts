/**
 * Auto-mocked supabase-js auth tests (#219).
 *
 * Covers the browser client + auth hook contract without a real Supabase
 * project: the token must land in the shared storage key (AUTH_TOKEN_KEYS[0])
 * so getAuthHeaders() and the WebSocket path pick it up unchanged.
 */

import { describe, it, expect, vi, beforeEach } from 'vitest';

interface MockSession {
  access_token: string;
  user: { email: string };
}

const listeners: Array<(event: string, session: MockSession | null) => void> = [];
let currentSession: MockSession | null = null;

const signInWithPassword = vi.fn();
const signUp = vi.fn();
const signOut = vi.fn();

const onAuthStateChange = vi.fn((cb: (event: string, session: MockSession | null) => void) => {
  listeners.push(cb);
  return { data: { subscription: { unsubscribe: vi.fn() } } };
});

const getSession = vi.fn(async () => ({ data: { session: currentSession } }));

vi.mock('@supabase/supabase-js', () => ({
  createClient: vi.fn(() => ({
    auth: { signInWithPassword, signUp, signOut, onAuthStateChange, getSession },
  })),
}));

// Configure the module before it is imported below.
process.env.NEXT_PUBLIC_SUPABASE_URL = 'https://test.supabase.co';
process.env.NEXT_PUBLIC_SUPABASE_ANON_KEY = 'test-anon-key';

await import('@/lib/supabase');

function emit(event: string, session: MockSession | null) {
  currentSession = session;
  listeners.forEach((cb) => cb(event, session));
}

describe('supabase auth client (#219)', () => {
  beforeEach(() => {
    localStorage.clear();
    listeners.length = 0;
    currentSession = null;
    signInWithPassword.mockReset();
    signUp.mockReset();
    signOut.mockReset();
  });

  it('reports configured when URL and anon key are set', async () => {
    const { isSupabaseConfigured } = await import('@/lib/supabase');
    expect(isSupabaseConfigured()).toBe(true);
  });

  it('writes the access token into the shared storage key', async () => {
    const { syncAccessToken, ACCESS_TOKEN_KEY } = await import('@/lib/supabase');
    syncAccessToken('jwt-abc');
    expect(localStorage.getItem(ACCESS_TOKEN_KEY)).toBe('jwt-abc');
    expect(ACCESS_TOKEN_KEY).toBe('sb-access-token');
  });

  it('clears the stored token on sign-out', async () => {
    const { syncAccessToken, ACCESS_TOKEN_KEY } = await import('@/lib/supabase');
    syncAccessToken('jwt-abc');
    syncAccessToken(null);
    expect(localStorage.getItem(ACCESS_TOKEN_KEY)).toBeNull();
  });

  it('survives a storage failure without throwing', async () => {
    const { syncAccessToken } = await import('@/lib/supabase');
    const orig = localStorage.setItem;
    localStorage.setItem = () => {
      throw new Error('quota');
    };
    expect(() => syncAccessToken('x')).not.toThrow();
    localStorage.setItem = orig;
  });
});
