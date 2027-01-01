# Effects — what a change hits

Before editing, open the cards named here. If you are changing something not listed, the blast radius is local to its own card.

## If you are changing…

### The `sessions` table or its rows

Open **[session-repository](../objects/api/session-repository.md)**. Hits the three session routes, the schema, and `test_ws_contract.py`. Does not hit the WebSocket stream.

### Token verification

Open **[jwt-verification](../objects/auth/jwt-verification.md)**. Hits every auth-guarded route, the WS handshake, and the two JWT test suites. The `alg` dispatch is the anti-forgery point — a wrong branch accepts tokens that should fail.

### The sign-in flow or the token key

Open **[sign-in-client](../objects/auth/sign-in-client.md)** and **[sign-in](../processes/sign-in.md).** The storage key `sb-access-token` is read by both the REST header helper and the WS hook. Change the key here and both break.

### The WebSocket protocol

Open **[feedback-stream](../objects/feedback/feedback-stream.md)** and **[submit-code-for-feedback](../processes/submit-code-for-feedback.md)**. Message types are read by the workspace page and asserted by the backend contract tests.

### A mentor JSON file

Open **[mentor-catalog](../objects/feedback/mentor-catalog.md)**. You must run `scripts/generate_mentor_data.py` to keep `src/data/mentors.ts` in step — the `--check` mode fails CI otherwise.

### The complexity score

Open **[code-analysis](../objects/feedback/code-analysis.md)**. Its shape feeds the `analysis_complete` frame and the frontend `CodeAnalysis` type. The property tests clamp the score.

## What points into this repo from outside

- **Deployment**: `fly.toml` / `fly.backend.toml` and `docker-compose.yml` set the runtime env. `NEXT_PUBLIC_*` must be build args, not runtime vars.
- **CI**: `.github/workflows/test.yml` runs five jobs. `scripts/check.sh` mirrors them locally.
- **Rules**: `CONTRIBUTING.md` and `docs/BRANCH_CLEANUP.md` describe process, not code.

## Not covered

`src/components/ui/*` (the visual shell), `src/lib/search-shortcut.ts`, and `src/app/privacy` are local to themselves — a change there does not reach the cards above.
