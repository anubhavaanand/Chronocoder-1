import { describe, it, expect, afterEach } from 'vitest';
import * as fc from 'fast-check';
import {
  resolveWebSocketUrl,
  generateSecureSessionId,
  isTerminalWebSocketCloseCode,
} from '@/hooks/useMentorWebSocket';

/**
 * Property-based invariant tests (fast-check) for the WebSocket URL builder
 * and session helpers. These assert rules over *arbitrary* inputs rather than
 * hand-picked examples.
 *
 * Note: the token round-trip property lives with the #431 branch, which is
 * where the token parameter exists. This file covers master's contract:
 * origin normalisation, the /ws/feedback route, and the session helpers.
 */

const originalLocation = window.location;

function setLocation(protocol: string, host = 'chronocoder.com') {
  Object.defineProperty(window, 'location', {
    value: { protocol, host },
    writable: true,
    configurable: true,
  });
}

afterEach(() => {
  Object.defineProperty(window, 'location', {
    value: originalLocation,
    writable: true,
    configurable: true,
  });
});

// Bases that are valid WebSocket origins, with optional paths and trailing
// slashes — all combinations the resolver must handle. Query-string bases are
// excluded: appending a path after `?` is ill-formed and the resolver does not
// promise to repair it.
const baseArb = fc
  .constantFrom('ws://api.dev', 'wss://api.dev', 'ws://api.dev:8000', 'http://api.dev', 'https://api.dev')
  .chain((origin) =>
    fc
      .constantFrom('', '/', '/prefix', '/prefix/', '/a/b/c')
      .map((suffix) => origin + suffix),
  );

describe('resolveWebSocketUrl properties', () => {
  it('always produces a parseable URL ending in the /ws/feedback route', () => {
    fc.assert(
      fc.property(baseArb, (base) => {
        setLocation('https:');
        const url = resolveWebSocketUrl(base);
        const parsed = new URL(url); // throws on malformed URLs
        expect(parsed.pathname.endsWith('/ws/feedback')).toBe(true);
      }),
      { numRuns: 200 },
    );
  });

  it('upgrades ws:// and http:// to wss:// on an https page', () => {
    fc.assert(
      fc.property(
        fc.constantFrom('ws://api.dev', 'ws://api.dev:8000', 'http://api.dev', 'http://api.dev:8000'),
        (base) => {
          setLocation('https:');
          expect(resolveWebSocketUrl(base)).toMatch(/^wss:\/\//);
        },
      ),
      { numRuns: 50 },
    );
  });

  it('keeps ws:// on a plain http page', () => {
    fc.assert(
      fc.property(fc.constantFrom('ws://api.dev', 'ws://api.dev:8000', 'http://api.dev'), (base) => {
        setLocation('http:');
        expect(resolveWebSocketUrl(base)).toMatch(/^ws:\/\//);
      }),
      { numRuns: 50 },
    );
  });

  it('never yields a scheme other than ws/wss', () => {
    fc.assert(
      fc.property(baseArb, fc.constantFrom('http:', 'https:'), (base, proto) => {
        setLocation(proto);
        expect(resolveWebSocketUrl(base)).toMatch(/^wss?:\/\//);
      }),
      { numRuns: 100 },
    );
  });

  it('trailing slashes never produce a double slash before the route', () => {
    fc.assert(
      fc.property(fc.constantFrom('/', '///', '/prefix/', '/prefix///'), (suffix) => {
        setLocation('https:');
        const url = resolveWebSocketUrl(`wss://api.dev${suffix}`);
        expect(url).not.toMatch('//ws/feedback');
        expect(new URL(url).pathname.endsWith('/ws/feedback')).toBe(true);
      }),
      { numRuns: 50 },
    );
  });

  it('uses the page origin when no base is configured (#121)', () => {
    fc.assert(
      fc.property(
        fc.constantFrom('https:', 'http:'),
        fc.domain(),
        (proto, domain) => {
          setLocation(proto, `${domain}:3000`);
          const url = resolveWebSocketUrl();
          const parsed = new URL(url);
          expect(parsed.pathname.endsWith('/ws/feedback')).toBe(true);
          // Origin must come from the page, never the localhost fallback.
          expect(parsed.host).toBe(`${domain}:3000`);
        },
      ),
      { numRuns: 50 },
    );
  });
});

describe('generateSecureSessionId properties', () => {
  it('always carries the session_ prefix and a UUID-grade body', () => {
    fc.assert(
      fc.property(fc.integer({ min: 1, max: 20 }), () => {
        const id = generateSecureSessionId();
        expect(id.startsWith('session_')).toBe(true);
        // crypto.randomUUID() body = 36 chars; hex fallback = 32; timestamp
        // fallback (no crypto) = 13. Total is always >= 21.
        expect(id.length).toBeGreaterThanOrEqual(21);
      }),
      { numRuns: 50 },
    );
  });

  it('never repeats across a burst of calls', () => {
    const seen = new Set<string>();
    for (let i = 0; i < 500; i++) {
      seen.add(generateSecureSessionId());
    }
    expect(seen.size).toBe(500);
  });
});

describe('isTerminalWebSocketCloseCode properties', () => {
  const TERMINAL = new Set([1008, 4001, 4003, 4401, 4403]);

  it('is true exactly for the documented terminal set', () => {
    fc.assert(
      fc.property(fc.integer({ min: 1000, max: 4999 }), (code) => {
        expect(isTerminalWebSocketCloseCode(code)).toBe(TERMINAL.has(code));
      }),
      { numRuns: 300 },
    );
  });

  it('never treats normal closure or transient codes as terminal', () => {
    for (const code of [1000, 1001, 1002, 1003, 1005, 1006, 1011, 1012, 1013, 1014, 1015]) {
      expect(isTerminalWebSocketCloseCode(code)).toBe(false);
    }
  });
});