---
type: object
cluster: feedback
universe: live
status: live
entity: backend/mentors/*.json
---

# Mentor catalog

One JSON file per mentor in `backend/mentors/`, loaded into `MentorConfig` and served over `/api/mentors`.

## Why this shape

The catalog is the JSON registry, not a database table. The `mentors` table was dead code and was removed (#113). A mentor JSON needs only its identity fields — the rest fall back to empty values (#253).

## Shape

- `MentorConfig` — `backend/services/ai_service.py:188`. `mentor_id`, `name`, `era`, `icon`, `accent_color`, `avatar_url`, polarity, `system_prompt`, `tone`, `focus_areas`, `feedback_schema`, `few_shot_examples`, `signature_*`.
- `AIGateway._load_mentor_registry()` — `ai_service.py:372`. Reads the JSON directory into a `dict[str, MentorConfig]`.
- Frontend copy: `src/data/mentors.ts`, AUTO-GENERATED from those JSON files by `scripts/generate_mentor_data.py`.

Eight mentors today: ada_lovelace, alan_turing, barbara_liskov, dennis_ritchie, grace_hopper, guido_van_rossum, linus_torvalds, margaret_hamilton.

## Connected to

- **owns:** the mentor identity every other noun references by `mentor_id`
- **owned-by:** `backend/mentors/`
- **joins:** `src/data/mentors.ts` (generated, one-way), `Session.mentor_id`, `feedback_schema` sections

## If you change this

- **Hits:** `GET /api/mentors`, `GET /api/mentors/{id}`, the workspace page, the mentor cards, and the generated `src/data/mentors.ts`
- **Does not hit:** the session table — `mentor_id` is a plain string, no FK

Regenerate after editing a JSON: `python3 scripts/generate_mentor_data.py`, then `python3 scripts/generate_mentor_data.py --check`.

## Surfaces

| Surface | Role |
|---|---|
| `GET /api/mentors` | reads |
| `src/data/mentors.ts` | generated copy, read by the UI |

## See

- Source: `backend/mentors/`
- Tests: `backend/tests/test_mentor_schema_contract.py`
