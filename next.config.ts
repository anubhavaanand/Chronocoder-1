import type { NextConfig } from "next";

/**
 * Content-Security-Policy for ChronoCoder.
 *
 * The app loads:
 *  - fonts from fonts.cdnfonts.com (Mona Sans) — see src/app/layout.tsx
 *  - the Monaco editor, self-hosted from /monaco/vs (scripts/copy-monaco.mjs,
 *    #232). It needs blob: workers and eval for its language services, but no
 *    remote origin.
 *  - the feedback WebSocket to NEXT_PUBLIC_WS_URL (ws:/wss:)
 *  - the Supabase auth/REST endpoints the browser client calls (#219), at the
 *    origin of NEXT_PUBLIC_SUPABASE_URL — allowlisted at build time below.
 *
 * `unsafe-eval` and `blob:` are required by Monaco; `unsafe-inline` is
 * required for Next.js's inline runtime + inline styles used across the UI.
 * This is still a meaningful baseline (blocks arbitrary remote scripts).
 */

/**
 * Origin of NEXT_PUBLIC_SUPABASE_URL, or null when it is unset.
 *
 * The browser Supabase client (#219) POSTs to /auth/v1/* and /rest/v1/* on this
 * origin. Without it in connect-src every sign-in request is blocked by the CSP
 * — the failure looks like "Failed to fetch" in the form with no hint why.
 */
function supabaseOrigin(): string | null {
  const raw = process.env.NEXT_PUBLIC_SUPABASE_URL;
  if (!raw) return null;
  try {
    return new URL(raw).origin;
  } catch {
    return null;
  }
}

const supabase = supabaseOrigin();

const csp = [
  "default-src 'self'",
  // Next.js injects inline bootstrap scripts; Monaco needs eval for its workers.
  // Monaco is self-hosted from /monaco/vs (scripts/copy-monaco.mjs, #232), so
  // no CDN origin is needed here.
  "script-src 'self' 'unsafe-inline' 'unsafe-eval'",
  // Inline styles are used extensively via the style prop.
  "style-src 'self' 'unsafe-inline' https://fonts.cdnfonts.com",
  "font-src 'self' https://fonts.cdnfonts.com data:",
  "img-src 'self' data: blob:",
  "media-src 'self' blob:",
  // Monaco web workers.
  "worker-src 'self' blob:",
  "child-src 'self' blob:",
  ["connect-src 'self' ws: wss:", supabase].filter(Boolean).join(" "),
  "object-src 'none'",
  "base-uri 'self'",
  "form-action 'self'",
  "frame-ancestors 'none'",
].join("; ");

const securityHeaders = [
  {
    key: "Content-Security-Policy",
    value: csp,
  },
  {
    key: "Strict-Transport-Security",
    value: "max-age=63072000; includeSubDomains; preload",
  },
  {
    key: "X-Frame-Options",
    value: "DENY",
  },
  {
    key: "X-Content-Type-Options",
    value: "nosniff",
  },
  {
    key: "Referrer-Policy",
    value: "strict-origin-when-cross-origin",
  },
  {
    key: "Permissions-Policy",
    value: "camera=(), microphone=(), geolocation=()",
  },
  {
    key: "X-DNS-Prefetch-Control",
    value: "on",
  },
];

const nextConfig: NextConfig = {
  output: "standalone",
  images: {
    // The only optimized images are the mentor portraits under
    // /public/mentors (see workspace/[mentorId]/page.tsx). Prefer AVIF and
    // fall back to WebP so those thumbnails ship materially smaller than
    // the JPEG originals.
    formats: ["image/avif", "image/webp"],
    // Portraits are static build-time assets, so an optimized variant can
    // be cached far longer than the 4h default.
    minimumCacheTTL: 86400,
  },
  async headers() {
    return [
      {
        // Apply to all routes.
        source: "/:path*",
        headers: securityHeaders,
      },
    ];
  },
};

export default nextConfig;