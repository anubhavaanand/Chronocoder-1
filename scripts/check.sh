#!/usr/bin/env bash
# scripts/check.sh — pre-change check that mirrors what CI enforces.
#
# Why this exists: CI runs ruff, the mentor-data drift check, pytest,
# frontend lint, build, Vitest, coverage thresholds, and test typechecking
# on every PR. Running those piecemeal — or in a stale venv / missing
# node_modules — produces failures that look like code bugs but are
# environment bugs. This script validates the environment first, then runs
# the same checks, labelling every failure [ENV] (fix your setup) or
# [CODE] (fix your changes).
#
# Usage:
#   ./scripts/check.sh           # full parity with CI (minus Docker)
#   ./scripts/check.sh --quick   # skip the slow ones (build, coverage)
#
# Environment setup it expects (or tells you how to get):
#   ./venv  (or any python3 with requirements.txt installed) + ruff
#   npm ci            (root)
#   npm ci --prefix tests

set -uo pipefail
cd "$(dirname "$0")/.."

QUICK=0
[[ "${1:-}" == "--quick" ]] && QUICK=1

ENV_ISSUES=0
CODE_FAILS=()
SKIPPED=()

step()      { printf '\n\033[1m==> %s\033[0m\n' "$1"; }
env_fail()  { printf '\033[33m[ENV]\033[0m %s\n' "$1"; ENV_ISSUES=1; }
code_fail() { printf '\033[31m[CODE]\033[0m %s\n' "$1"; CODE_FAILS+=("$1"); }
ok()        { printf '\033[32m[ ok ]\033[0m %s\n' "$1"; }
warn()      { printf '\033[33m[warn]\033[0m %s\n' "$1"; }

# Prefer the repo venv (what CONTRIBUTING documents); fall back to python3.
if [[ -x ./venv/bin/python ]]; then PY=./venv/bin/python; else PY=python3; fi

# ---------------------------------------------------------------------------
# 1. Environment validation — fail fast, before any confusing test output
# ---------------------------------------------------------------------------
step "Environment"

# Node version vs .nvmrc (CI pins it; a mismatch can change behaviour).
if command -v node >/dev/null 2>&1; then
    NODE_MAJOR="$(node --version | sed 's/^v//' | cut -d. -f1)"
    WANT_MAJOR="$(grep -Eo '[0-9]+' .nvmrc | head -1)"
    if [[ -n "$WANT_MAJOR" && "$NODE_MAJOR" != "$WANT_MAJOR" ]]; then
        warn "node v$NODE_MAJOR but .nvmrc pins $WANT_MAJOR (CI uses the .nvmrc version)"
    else
        ok "node $(node --version)"
    fi
else
    env_fail "node not found — install Node $(cat .nvmrc 2>/dev/null || echo 20) (see .nvmrc)"
fi

# Python version note (CI runs 3.12).
PY_VER="$("$PY" --version 2>&1 | awk '{print $2}')"
case "$PY_VER" in
    3.12*) ok "python $PY_VER (matches CI)" ;;
    3.*)   warn "python $PY_VER — CI runs 3.12; results may differ on other versions" ;;
    *)     env_fail "python3 not usable ($PY_VER)" ;;
esac

# Backend packages CI's test job installs from requirements.txt.
MISSING_PY="$("$PY" - <<'EOF' 2>/dev/null
import importlib.util, sys
needed = ["fastapi", "jose", "pytest", "pytest_asyncio", "httpx", "aiohttp", "supabase", "pydantic"]
missing = [m for m in needed if importlib.util.find_spec(m) is None]
print(" ".join(missing))
EOF
)"
if [[ -n "$MISSING_PY" ]]; then
    env_fail "python packages missing in $PY: $MISSING_PY — run: $PY -m pip install -r requirements.txt"
else
    ok "python packages present ($PY)"
fi

if command -v ruff >/dev/null 2>&1 || [[ -x ./venv/bin/ruff ]]; then
    ok "ruff available"
else
    env_fail "ruff not found — run: pip install ruff"
fi

# Node modules (root app + tests workspace).
[[ -d node_modules ]]        || env_fail "node_modules missing — run: npm ci"
[[ -d tests/node_modules ]]  || env_fail "tests/node_modules missing — run: npm ci --prefix tests"
[[ $ENV_ISSUES -eq 0 ]] && ok "node_modules present (root + tests)"

if [[ $ENV_ISSUES -ne 0 ]]; then
    printf '\n\033[33mEnvironment incomplete — fix the [ENV] items above, then re-run.\033[0m\n'
    printf 'Refusing to run checks that would fail for setup reasons and look like code bugs.\n'
    exit 1
fi

# ---------------------------------------------------------------------------
# 2. Backend checks (mirror the backend-lint + backend-tests CI jobs)
# ---------------------------------------------------------------------------
step "Backend lint (ruff)"
RUFF=ruff
[[ -x ./venv/bin/ruff ]] && RUFF=./venv/bin/ruff
if "$RUFF" check backend/; then ok "ruff"; else code_fail "ruff check backend/"; fi

step "Mentor data drift (#132)"
if "$PY" scripts/generate_mentor_data.py --check >/dev/null 2>&1; then
    ok "generated mentor data up to date"
else
    code_fail "src/data/mentors.ts drifted — run: python3 scripts/generate_mentor_data.py"
fi

step "Backend tests (pytest)"
if "$PY" -m pytest backend/tests -q; then ok "pytest"; else code_fail "pytest backend/tests"; fi

# ---------------------------------------------------------------------------
# 3. Frontend checks (mirror frontend-lint-build + frontend-tests CI jobs)
# ---------------------------------------------------------------------------
step "Frontend lint"
if npm run lint --silent; then ok "eslint"; else code_fail "npm run lint"; fi

step "Frontend typecheck (tests)"
if npm --prefix tests run test:types --silent; then ok "tsc (tests)"; else code_fail "npm --prefix tests run test:types"; fi

step "Frontend tests (Vitest)"
if npm --prefix tests run test --silent; then ok "vitest"; else code_fail "vitest"; fi

if [[ $QUICK -eq 0 ]]; then
    step "Frontend coverage thresholds"
    if npm --prefix tests run test:coverage --silent >/dev/null 2>&1; then
        ok "coverage"
    else
        code_fail "coverage thresholds (lines 80 / functions 85 / branches 75 / statements 80)"
    fi

    step "Frontend build"
    if npm run build --silent >/dev/null 2>&1; then ok "next build"; else code_fail "npm run build"; fi
else
    SKIPPED+=("coverage" "build")
fi

# ---------------------------------------------------------------------------
# 4. Summary
# ---------------------------------------------------------------------------
printf '\n\033[1m==> Summary\033[0m\n'
if [[ ${#SKIPPED[@]} -gt 0 ]]; then
    printf '    skipped (--quick): %s\n' "${SKIPPED[*]}"
fi
printf '    not covered locally: Docker Build Validation (CI-only)\n'

if [[ ${#CODE_FAILS[@]} -eq 0 ]]; then
    printf '\n\033[32mAll checks passed — safe to push.\033[0m\n'
    exit 0
else
    printf '\n\033[31m%d check(s) failed:\033[0m\n' "${#CODE_FAILS[@]}"
    for f in "${CODE_FAILS[@]}"; do printf '  - %s\n' "$f"; done
    exit 1
fi