---
type: object
cluster: feedback
universe: live
status: live
entity: backend/main.py:987
---

# Code analysis

The local, no-API pass over the submitted code: line count, functions, classes, imports, complexity.

## Why this shape

It runs on every request before the model is called, so the workspace shows something instantly and the model gets a small summary instead of the raw code. Complexity is McCabe cyclomatic (decision points + 1, summed across functions), not a weighted count of declarations (#214).

## Shape

- `analyze_code_locally(code)` — `backend/main.py:987`. AST walk; the `SyntaxError` path falls back to regex and loses the cyclomatic count (documented in the code).
- `_cyclomatic_complexity(tree)` — `backend/main.py:965`. Decision points: If, For, While, ExceptHandler, With, Assert, IfExp, BoolOp, comprehension ifs.
- Wire shape: `{"line_count", "functions", "classes", "imports", "complexity_score", "estimated_tokens"}`.

## Connected to

- **owns:** the analysis block sent as the first WS frame
- **owned-by:** `backend/main.py`
- **joins:** `AIGateway._build_prompt` (it passes the analysis into the prompt)

## If you change this

- **Hits:** the `analysis_complete` WS frame, `CodeAnalysis` in `src/hooks/useMentorWebSocket.ts:20`, the workspace analysis panel, and `test_property_invariants.py`
- **Does not hit:** the done — it is a pure function of the code string

## Surfaces

| Surface | Role |
|---|---|
| `analysis_complete` WS frame | emits |
| `CodeAnalysis` (frontend type) | reads |

## See

- Source: `backend/main.py:987`
- Tests: `backend/tests/test_property_invariants.py`
