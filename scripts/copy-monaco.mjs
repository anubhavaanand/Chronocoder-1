#!/usr/bin/env node
/**
 * Copy the Monaco AMD build into public/ so the editor is served from this
 * origin instead of jsDelivr (#232).
 *
 * @monaco-editor/react loads Monaco from a CDN by default. That is a runtime
 * third-party dependency and means the editor does not work offline. Copying
 * the `min/vs` tree to `public/monaco/vs` and pointing the loader at it makes
 * the editor self-hosted.
 *
 * The output is gitignored — it is generated from node_modules on every
 * build (`prebuild`), so the repo does not carry the ~24 MB.
 */

import { cp, rm, stat } from "node:fs/promises";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const root = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const from = resolve(root, "node_modules/monaco-editor/min/vs");
const to = resolve(root, "public/monaco/vs");

try {
  await stat(from);
} catch {
  console.error(`[copy-monaco] ${from} not found — run npm install first`);
  process.exit(1);
}

await rm(to, { recursive: true, force: true });
await cp(from, to, { recursive: true });
console.log(`[copy-monaco] ${from} -> ${to}`);
