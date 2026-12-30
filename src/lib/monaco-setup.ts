/**
 * Point @monaco-editor/react's loader at the self-hosted AMD build (#232).
 *
 * By default the loader fetches Monaco from jsDelivr at runtime, which makes
 * the editor a third-party dependency and breaks offline use. `scripts/
 * copy-monaco.mjs` copies `monaco-editor/min/vs` to `public/monaco/vs` on
 * prebuild, so the same files are served from this origin.
 *
 * Called from the dynamic import in CodeEditor — never at module scope, since
 * the loader touches `window`.
 */

type LoaderLike = { config: (options: { paths: { vs: string } }) => void };

export const MONACO_VS_PATH = "/monaco/vs";

export function configureMonacoLoader(loader: LoaderLike | undefined): void {
  // The test suite mocks @monaco-editor/react with only a default export, so
  // the loader can be absent there. Nothing to configure in that case.
  if (!loader) return;
  loader.config({ paths: { vs: MONACO_VS_PATH } });
}
