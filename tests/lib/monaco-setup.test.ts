/**
 * Monaco loader configuration tests (#232).
 *
 * @monaco-editor/react fetches Monaco from jsDelivr unless the loader is given
 * a `paths.vs`. configureMonacoLoader points it at the self-hosted AMD build
 * copied into public/monaco/vs by scripts/copy-monaco.mjs.
 */

import { describe, it, expect, vi } from 'vitest';
import { configureMonacoLoader, MONACO_VS_PATH } from '@/lib/monaco-setup';

describe('configureMonacoLoader (#232)', () => {
  it('points the loader at the self-hosted build, not a CDN', () => {
    const loader = { config: vi.fn() };
    configureMonacoLoader(loader);
    expect(loader.config).toHaveBeenCalledWith({ paths: { vs: '/monaco/vs' } });
    expect(MONACO_VS_PATH).toBe('/monaco/vs');
  });

  it('does not throw when the loader is absent (test mocks export none)', () => {
    expect(() => configureMonacoLoader(undefined)).not.toThrow();
  });
});
