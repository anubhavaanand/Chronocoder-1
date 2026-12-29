"""Property-based invariant tests for backend analysis helpers.

Complements the example-based suites in this directory: instead of asserting
hand-picked outputs, these assert rules that must hold for *any* input —
the class of bug example tests miss (integer drift, clamp violations,
crashes on pathological input). Uses hypothesis.
"""

import ast
import string

from hypothesis import given, settings
from hypothesis import strategies as st

from backend.main import analyze_code_locally, _parse_trusted_proxies, check_rate_limit

# ---------------------------------------------------------------------------
# analyze_code_locally
# ---------------------------------------------------------------------------

# Pathological but valid-in-principle inputs: control chars, null bytes,
# combining marks, RTL overrides, very long runs. The analyzer must never
# raise on any of them — a WebSocket frame is attacker-controlled input.
nasty_text = st.text(
    alphabet=st.sampled_from(
        list(string.printable) + ["\x00", "\x1b", "́", "‮", "​", "\r", "\f", "\v"]
    ),
    max_size=400,
)

any_text = st.text(max_size=600)

VALID_PY = st.sampled_from(
    [
        "import os\nimport sys\n",
        "def f():\n    pass\n",
        "class A:\n    def m(self):\n        return 1\n",
        "async def g():\n    await h()\n",
        "from os import path\nimport json as j\n",
        "x = 1\n" * 50,
        "",
        "# just a comment\n",
        '"""docstring"""\ndef outer():\n    """inner"""\n    return 1\n',
    ]
)


class TestAnalyzeCodeLocallyInvariants:
    @given(any_text)
    @settings(max_examples=150, deadline=None)
    def test_never_raises_and_shape_is_stable(self, code):
        """Any string input yields the full contract dict — no exceptions."""
        result = analyze_code_locally(code)
        assert set(result) == {
            "line_count",
            "functions",
            "classes",
            "imports",
            "complexity_score",
            "estimated_tokens",
        }
        for key in ("line_count", "functions", "classes", "imports", "estimated_tokens"):
            assert isinstance(result[key], int), key
            assert result[key] >= 0, f"{key} went negative on {code!r}"

    @given(nasty_text)
    @settings(max_examples=100, deadline=None)
    def test_survives_pathological_input(self, code):
        """Control chars / null bytes / combining marks must not crash it."""
        result = analyze_code_locally(code)
        assert result["line_count"] >= 0

    @given(any_text)
    @settings(max_examples=150, deadline=None)
    def test_syntax_error_fallback_uses_clamped_weighted_count(self, code):
        """Inputs that fail ast.parse take the regex fallback (#214): the old
        weighted count min(f*2 + c + i, 10), documented as a heuristic."""
        try:
            ast.parse(code)
            return  # valid input exercises the McCabe property below instead
        except SyntaxError:
            pass
        r = analyze_code_locally(code)
        expected = min(r["functions"] * 2 + r["classes"] + r["imports"], 10)
        assert r["complexity_score"] == expected
        assert 0 <= r["complexity_score"] <= 10

    @staticmethod
    def _mccabe(node) -> int:
        """Independent recount of McCabe complexity: decision points + 1."""
        decisions = 0
        for n in ast.walk(node):
            if isinstance(n, ast.BoolOp):
                decisions += len(n.values) - 1
            elif isinstance(
                n,
                (ast.If, ast.For, ast.While, ast.ExceptHandler, ast.With, ast.Assert, ast.IfExp),
            ):
                decisions += 1
            elif isinstance(n, ast.comprehension):
                decisions += len(n.ifs)
        return decisions + 1

    @given(VALID_PY)
    @settings(max_examples=50, deadline=None)
    def test_valid_python_complexity_is_mccabe(self, code):
        """Parseable code scores McCabe cyclomatic complexity (#214), never
        the old declaration weight, and is at least 1 (entry path)."""
        tree = ast.parse(code)
        funcs = [n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]
        expected = sum(self._mccabe(f) for f in funcs) or self._mccabe(tree)
        r = analyze_code_locally(code)
        assert r["complexity_score"] == expected
        assert r["complexity_score"] >= 1

    def test_import_only_file_scores_one_not_weighted_count(self):
        """#214 regression: a branchless file with imports scored its import
        count under the old weight; McCabe scores the single entry path."""
        r = analyze_code_locally("import os\nimport sys\nimport json\n")
        assert r["imports"] == 3
        assert r["complexity_score"] == 1

    def test_branchy_function_scores_decision_points_plus_one(self):
        """if + for inside one function = 2 decision points + 1 entry = 3."""
        code = "def f(x):\n    if x:\n        return 1\n    for i in range(x):\n        pass\n    return 2\n"
        assert analyze_code_locally(code)["complexity_score"] == 3

    @given(any_text)
    @settings(max_examples=150, deadline=None)
    def test_line_count_matches_splitlines_semantics(self, code):
        """line_count is len(splitlines()): trailing newline not counted (#288)."""
        assert analyze_code_locally(code)["line_count"] == len(code.splitlines())

    @given(any_text)
    @settings(max_examples=150, deadline=None)
    def test_estimated_tokens_contract(self, code):
        """Empty code -> 0 tokens; non-empty -> at least 1."""
        r = analyze_code_locally(code)
        if not code:
            assert r["estimated_tokens"] == 0
        else:
            assert r["estimated_tokens"] >= 1

    @given(VALID_PY)
    @settings(max_examples=50, deadline=None)
    def test_valid_python_matches_ast_exactly(self, code):
        """For parseable code the AST path counts exactly — no fallback drift."""
        r = analyze_code_locally(code)
        tree = ast.parse(code)
        funcs = sum(
            isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) for n in ast.walk(tree)
        )
        classes = sum(isinstance(n, ast.ClassDef) for n in ast.walk(tree))
        imports = sum(isinstance(n, (ast.Import, ast.ImportFrom)) for n in ast.walk(tree))
        assert (r["functions"], r["classes"], r["imports"]) == (funcs, classes, imports)

    @given(st.integers(min_value=1, max_value=30))
    @settings(max_examples=30, deadline=None)
    def test_import_count_grows_with_code(self, n):
        """Adding import lines to valid code increases the import count."""
        code = "".join(f"import mod{i}\n" for i in range(n))
        assert analyze_code_locally(code)["imports"] == n

    def test_string_hiding_def_does_not_count(self):
        """#289: a 'def' inside a string literal is not a definition."""
        code = 'msg = "def helper()"\nx = (\n'  # syntax error -> regex fallback
        r = analyze_code_locally(code)
        assert r["functions"] == 0

    def test_comment_hiding_class_does_not_count(self):
        """#289: a 'class' inside a trailing comment is not a definition."""
        code = "x = 1  # class Foo\ny = (\n"
        r = analyze_code_locally(code)
        assert r["classes"] == 0


# ---------------------------------------------------------------------------
# _parse_trusted_proxies
# ---------------------------------------------------------------------------


class TestParseTrustedProxies:
    def test_empty_inputs_yield_empty_tuple(self):
        assert _parse_trusted_proxies(None) == ()
        assert _parse_trusted_proxies("") == ()
        assert _parse_trusted_proxies(" , , ") == ()

    @given(
        st.lists(
            st.from_regex(r"\b(?:\d{1,3}\.){3}\d{1,3}\b", fullmatch=True),
            min_size=1,
            max_size=5,
        )
    )
    @settings(max_examples=50, deadline=None)
    def test_valid_ipv4_strings_are_parsed(self, ips):
        """Well-formed dotted-quad entries survive parsing (may warn, never drop)."""
        result = _parse_trusted_proxies(", ".join(ips))
        assert len(result) >= 1

    @given(st.text(max_size=80))
    @settings(max_examples=80, deadline=None)
    def test_arbitrary_input_never_raises(self, raw):
        """Garbage env values must not crash startup."""
        _parse_trusted_proxies(raw)


# ---------------------------------------------------------------------------
# check_rate_limit (sliding window)
# ---------------------------------------------------------------------------


class TestRateLimiterInvariants:
    def teardown_method(self):
        from backend.main import request_counts

        request_counts.clear()

    @given(st.integers(min_value=1, max_value=8))
    @settings(max_examples=20, deadline=None)
    def test_exactly_limit_requests_pass_then_blocked(self, limit):
        """The first `limit` calls in a window pass; the next is denied."""
        from backend.main import request_counts

        request_counts.clear()
        key = f"test:{limit}"
        results = [check_rate_limit(key, limit=limit, window_seconds=60) for _ in range(limit + 3)]
        assert results[:limit] == [True] * limit
        assert all(r is False for r in results[limit:])

    @given(st.integers(min_value=1, max_value=5))
    @settings(max_examples=10, deadline=None)
    def test_distinct_keys_do_not_share_budget(self, limit):
        """Per-key isolation: one caller's traffic cannot exhaust another's."""
        from backend.main import request_counts

        request_counts.clear()
        for i in range(limit):
            assert check_rate_limit(f"userA:{i}", limit=limit, window_seconds=60)
            assert check_rate_limit(f"userB:{i}", limit=limit, window_seconds=60)

    def test_bounded_storage_under_many_keys(self):
        """MAX_RATE_LIMIT_KEYS caps memory: flooding keys cannot grow it unbounded (#70)."""
        from backend import main as backend_main

        flooded = 0
        for i in range(backend_main.MAX_RATE_LIMIT_KEYS + 500):
            backend_main.check_rate_limit(f"flood:{i}", limit=1, window_seconds=60)
            flooded += 1
        assert len(backend_main.request_counts) <= backend_main.MAX_RATE_LIMIT_KEYS