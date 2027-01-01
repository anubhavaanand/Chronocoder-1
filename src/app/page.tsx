import { MentorCard } from "@/components/mentor/MentorCard";
import { MentorJourney } from "@/components/mentor/MentorJourney";
import { HeroGLTarget, ScrollIndicator } from "@/components/mentor/HeroDistortion";
import WebGLBackgroundWrapper from "@/components/ui/WebGLBackgroundWrapper";
import { HeaderNav } from "@/components/ui/HeaderNav";
import { HeroSearch } from "@/components/ui/HeroSearch";
import { ScrollProgressTracker } from "@/components/ui/ScrollProgressTracker";
import { MENTORS } from "@/data/mentors";

export default function Home() {
  return (
    <>
      {/*
        WebGL canvas: position fixed, z-index:0, pointer-events:none.
        It discovers all [data-gl-src] elements in the DOM and creates
        Three.js planes at their positions — scroll-velocity bend,
        simplex-noise cursor ripple, and film grain applied.
      */}
      <WebGLBackgroundWrapper />

      {/* Scroll progress fill (updates #trackFill on scroll) */}
      <ScrollProgressTracker />

      {/* ── Scroll progress track (from gallery) ───────────────────── */}
      <div
        className="hidden lg:block"
        data-od-id="scroll-track"
        aria-hidden="true"
        style={{
          position: "fixed",
          right: "2rem",
          top: "50%",
          transform: "translateY(-50%)",
          zIndex: 10,
          display: "flex",
          flexDirection: "column",
          alignItems: "center",
          gap: "6px",
        }}
      >
        <div
          className="relative overflow-hidden"
          style={{
            width: "1px",
            height: "120px",
            background: "var(--border-hi)",
            borderRadius: "1px",
          }}
        >
          <div
            id="trackFill"
            style={{
              position: "absolute",
              top: 0,
              left: 0,
              width: "100%",
              height: "0%",
              background: "var(--accent)",
              transition: "height 60ms linear",
              borderRadius: "1px",
            }}
          />
        </div>
        <span
          style={{
            fontFamily: "var(--font-mono)",
            fontSize: "9px",
            letterSpacing: "0.2em",
            textTransform: "uppercase",
            color: "var(--muted)",
            writingMode: "vertical-lr",
            transform: "rotate(180deg)",
            marginTop: "8px",
          }}
        >
          Scroll
        </span>
      </div>

      <main
        id="main"
        tabIndex={-1}
        className="relative min-h-screen flex flex-col"
        style={{ isolation: "isolate" }}
      >

        {/* ── Header ──────────────────────────────────────────────── */}
        <header
          data-od-id="site-header"
          className="glass-header sticky top-0 z-50 px-6 py-4"
        >
          <div className="container mx-auto flex items-center justify-between max-w-7xl">
            <div className="flex items-center gap-3">
              {/* Live indicator */}
              <span
                className="inline-block w-1.5 h-1.5 rounded-full bg-[oklch(72%_0.18_165)] animate-pulse-glow"
                aria-hidden="true"
              />
              <span
                className="font-mono text-sm tracking-widest uppercase"
                style={{ color: "var(--fg-mid)", letterSpacing: "0.1em" }}
              >
                ChronoCoder
              </span>
            </div>
            <div className="relative">
              <HeaderNav />
            </div>
          </div>
        </header>

        {/* ── Hero Section ────────────────────────────────────────── */}
        <section
          data-od-id="hero"
          className="relative min-h-[80vh] flex items-center justify-center px-6 py-24 overflow-hidden"
          style={{ zIndex: 1 }}
        >
          {/* WebGL distortion target for hero background */}
          <HeroGLTarget />

          {/* Content — a plate from a folio: eyebrow rule, ledger, title. */}
          <div className="relative z-10 max-w-5xl mx-auto w-full">

            {/* Eyebrow: the two dates are the fact of this page. */}
            <div className="flex items-baseline justify-between gap-4 mb-12 font-mono text-[10px] uppercase tracking-[0.28em]" style={{ color: "var(--muted)" }}>
              <span>Eight mentors</span>
              <span className="hidden sm:inline" aria-hidden="true">·</span>
              <span>1843 → 1991</span>
            </div>

            {/* Title — set as a ruled ledger entry, not a neon gradient. */}
            <h1
              data-od-id="hero-title"
              className="mb-10 leading-[0.92]"
              style={{ fontFamily: "var(--font-display)", letterSpacing: "-0.055em", fontSize: "clamp(2.75rem, 8vw, 6.5rem)" }}
            >
              Eight minds,
              <br />
              <span style={{ color: "var(--fg-mid)" }}>one <em style={{ fontStyle: "normal", color: "var(--fg)" }}>lens</em> on your Python.</span>
            </h1>

            {/* Sub-heading — one sentence, sitting under a hairline. */}
            <div
              className="border-t pt-6 mb-10 grid gap-4 md:grid-cols-[1fr_auto] md:items-start"
              style={{ borderColor: "var(--border-hi)" }}
            >
              <p className="max-w-2xl text-lg leading-relaxed" style={{ color: "var(--fg-mid)" }}>
                Pick a legend the way you would pick a model. Each reads your
                code through its own era — Ada&apos;s mathematical vision, Linus&apos;s
                show-me-the-code temper — and answers in its own voice.
              </p>
              <span className="font-mono text-xs uppercase tracking-[0.18em] whitespace-nowrap" style={{ color: "var(--muted)" }}>
                8 mentors · Python only
              </span>
            </div>

            {/* CTAs — one primary, one secondary */}
            <div className="flex flex-col sm:flex-row items-stretch sm:items-center gap-3">
              <a
                data-od-id="cta-primary"
                href="#mentors"
                className="px-7 py-4 text-center font-medium text-sm tracking-wide transition-transform duration-200 hover:-translate-y-0.5 active:translate-y-0"
                style={{
                  background: "var(--fg)",
                  color: "var(--bg)",
                  borderRadius: "2px",
                }}
              >
                Meet your mentors
              </a>
              <a
                href="#features"
                className="px-7 py-4 text-center font-medium text-sm tracking-wide transition-colors duration-200 hover:border-white/40"
                style={{
                  border: "1px solid var(--border-hi)",
                  color: "var(--fg)",
                  borderRadius: "2px",
                }}
              >
                How It Works
              </a>
            </div>

            {/* Search bar */}
            <HeroSearch />
          </div>

          {/* Scroll indicator (from gallery) */}
          <ScrollIndicator />
        </section>

        {/* ── Section Divider (from gallery) ───────────────────────── */}
        <div
          className="flex items-center gap-4 mx-auto max-w-7xl mb-16"
          style={{
            fontFamily: "var(--font-mono)",
            fontSize: "10px",
            letterSpacing: "0.2em",
            textTransform: "uppercase",
            color: "var(--muted)",
          }}
        >
          <span>Works</span>
          <span style={{ flex: 1, height: "1px", background: "var(--border)" }} />
        </div>

        {/* ── Mentors Gallery Journey ─────────────────────────────── */}
        <section
          id="mentors"
          data-od-id="mentors-section"
          className="relative py-10 px-6"
          style={{ zIndex: 1 }}
        >
          <div className="container mx-auto max-w-7xl">

            {/* Section header — the folio's plate list */}
            <div className="mb-14">
              <p
                className="font-mono text-[10px] tracking-[0.28em] uppercase mb-3"
                style={{ color: "var(--accent)" }}
              >
                Select a mentor
              </p>
              <h2
                className="text-4xl md:text-5xl mb-4"
                style={{ fontFamily: "var(--font-display)", letterSpacing: "-0.035em" }}
              >
                A century of minds
              </h2>
              <p
                className="max-w-2xl leading-relaxed"
                style={{ color: "var(--fg-mid)" }}
              >
                Walk from 1843 to 1991 — eight portraits, eight ways of
                thinking. Stop at any of them and make their lens yours.
              </p>
            </div>

            {/* Quick-select grid (original gallery cards) */}
            <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-5">
              {MENTORS.map((mentor, index) => (
                <MentorCard
                  key={mentor.id}
                  id={mentor.id}
                  name={mentor.name}
                  era={mentor.era}
                  icon={mentor.icon}
                  greeting={mentor.greeting}
                  accentColor={mentor.accentColor}
                  expertise={mentor.expertise}
                  index={index}
                />
              ))}
            </div>

            {/* Divider into the journey */}
            <div
              className="flex items-center gap-4 mt-20 mb-4"
              style={{
                fontFamily: "var(--font-mono)",
                fontSize: "10px",
                letterSpacing: "0.2em",
                textTransform: "uppercase",
                color: "var(--muted)",
              }}
            >
              <span>Their Stories</span>
              <span style={{ flex: 1, height: "1px", background: "var(--border)" }} />
              <span>1843 — 1991</span>
            </div>
          </div>

          {/* The journey */}
          <MentorJourney />
        </section>

        {/* ── Section Divider (from gallery) ───────────────────────── */}
        <div
          className="flex items-center gap-4 mx-auto max-w-7xl mb-16"
          style={{
            fontFamily: "var(--font-mono)",
            fontSize: "10px",
            letterSpacing: "0.2em",
            textTransform: "uppercase",
            color: "var(--muted)",
          }}
        >
          <span>Features</span>
          <span style={{ flex: 1, height: "1px", background: "var(--border)" }} />
        </div>

        {/* ── Features Section ─────────────────────────────────────── */}
        <section
          id="features"
          data-od-id="features-section"
          className="relative py-24 px-6"
          style={{
            zIndex: 1,
            borderTop: "1px solid oklch(100% 0 0 / 0.06)",
          }}
        >
          <div className="container mx-auto max-w-7xl">

            <div className="mb-14">
              <h2
                className="text-4xl md:text-5xl mb-4"
                style={{ fontFamily: "var(--font-display)", letterSpacing: "-0.03em" }}
              >
                What happens to your code
              </h2>
              <p style={{ color: "var(--fg-mid)" }}>
                Six steps, each one visible in the workspace while it runs.
              </p>
            </div>

            <div className="grid grid-cols-1 md:grid-cols-3 gap-px max-w-6xl mx-auto" style={{ background: "var(--border)" }}>
              {[
                {
                  label: "01",
                  title: "Personas as Models",
                  description:
                    "Pick a legend the way you'd pick an AI model. Each persona has its own voice, values, and feedback structure — from Ada's poetical science to Linus's show-me-the-code.",
                },
                {
                  label: "02",
                  title: "Real-Time Analysis",
                  description:
                    "Instant code parsing and AI-generated feedback streamed directly to your screen with typewriter-style rendering.",
                },
                {
                  label: "03",
                  title: "AST-Based Insights",
                  description:
                    "Static analysis extracts functions, classes, variables, and complexity metrics to provide structural understanding.",
                },
                {
                  label: "04",
                  title: "Session Recording",
                  description:
                    "Sessions are recorded through Supabase when the backend is configured with database credentials. Without them the API acknowledges the request but stores nothing.",
                },
                {
                  label: "05",
                  title: "Responsive Layout",
                  description:
                    "Runs as a single container in one region. The interface adapts from desktop down to tablet and mobile widths.",
                },
                {
                  label: "06",
                  title: "Privacy First",
                  description:
                    "Your code goes only to the configured AI provider. Sessions export to Markdown for your own records, and no third-party analytics are loaded.",
                },
              ].map((feature) => (
                <div
                  key={feature.label}
                  data-od-id={`feature-card-${feature.label}`}
                  className="p-7"
                  style={{ background: "var(--bg)" }}
                >
                  <p
                    className="font-mono text-[11px] mb-5 tracking-[0.18em]"
                    style={{ color: "var(--accent)" }}
                  >
                    {feature.label}
                  </p>
                  <h3
                    className="text-lg font-semibold mb-2"
                    style={{ color: "var(--fg)" }}
                  >
                    {feature.title}
                  </h3>
                  <p className="text-sm leading-relaxed" style={{ color: "var(--fg-mid)" }}>
                    {feature.description}
                  </p>
                </div>
              ))}
            </div>
          </div>
        </section>

        {/* ── Footer ───────────────────────────────────────────────── */}
        <footer
          data-od-id="site-footer"
          className="relative py-12 px-6"
          style={{
            zIndex: 1,
            borderTop: "1px solid oklch(100% 0 0 / 0.06)",
          }}
        >
          <div className="container mx-auto max-w-7xl text-center">
            <p
              className="text-sm mb-4"
              style={{ color: "var(--muted)" }}
            >
              Built by Anubhav · Next.js 16 + FastAPI + Google Gemini
            </p>
            <div className="flex items-center justify-center gap-6 text-sm">
              <a
                href="https://github.com/anubhavaanand/Chronocoder-1#readme"
                target="_blank"
                rel="noopener noreferrer"
                className="transition-colors duration-150 hover:text-[oklch(72%_0.18_165)]"
                style={{ color: "var(--muted)" }}
              >
                Documentation
              </a>
              <a
                href="https://github.com/anubhavaanand/Chronocoder-1"
                target="_blank"
                rel="noopener noreferrer"
                className="transition-colors duration-150 hover:text-[oklch(72%_0.18_165)]"
                style={{ color: "var(--muted)" }}
              >
                GitHub
              </a>
              <a
                href="/privacy"
                className="transition-colors duration-150 hover:text-[oklch(72%_0.18_165)]"
                style={{ color: "var(--muted)" }}
              >
                Privacy Policy
              </a>
            </div>
          </div>
        </footer>
      </main>
    </>
  );
}
