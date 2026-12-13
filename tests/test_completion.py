"""Contract tests for the completion model (plain Python, zero Qt, zero SymPy).

Run from the repository root:

    uv run python -m tests.test_completion

The model decides three things that are easy to get subtly wrong: which token
the caret is in, which range a candidate replaces, and which names are legal
expression input. The popup's keys are QML; this file keeps the data honest.
"""

import json
import os
import subprocess
import sys

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO_ROOT)

from python.completion import FUNCTION, VARIABLE, CompletionItem, completion_at  # noqa: E402
from python.names import (  # noqa: E402
    EXPRESSION_CALLABLES,
    SYMPY_CALLABLES,
    UNSAFE_CALLS,
)
from python.parse_options import default_options, policy_from_options  # noqa: E402


def _labels(rows):
    return [row.label for row in rows]


def test_variables_are_offered_and_shadow_static_names():
    rows = completion_at("si", 2, {"sin": "Integer"})
    assert rows
    assert rows[0] == CompletionItem(
        label="sin",
        insert_text="sin",
        kind=VARIABLE,
        detail="Integer",
        replace_start=0,
        replace_end=2,
        caret_offset=3,
        documentation="Stored variable of type Integer.",
    )
    assert _labels(rows).count("sin") == 1


def test_static_candidates_carry_docs_and_signatures():
    rows = completion_at("sin", 3)
    first = next(row for row in rows if row.label == "sin")
    assert first.signature == "sin(arg)"
    assert "sine function" in first.documentation

    pi = next(row for row in completion_at("pi", 2) if row.label == "pi")
    assert pi.signature == ""
    assert "ratio" in pi.documentation or "constant" in pi.documentation


def test_functions_insert_the_bare_name():
    """``sin^2 x`` is legal input, so a completion must not force ``sin()``."""
    rows = completion_at("si", 2)
    first = next(row for row in rows if row.label == "sin")
    assert first.kind == FUNCTION
    assert first.insert_text == "sin"
    assert first.caret_offset == 3
    assert (first.replace_start, first.replace_end) == (0, 2)


def test_no_parentheses_are_added_before_an_existing_call():
    rows = completion_at("si(", 2)
    first = next(row for row in rows if row.label == "sin")
    assert first.insert_text == "sin"
    assert first.caret_offset == 3


def test_the_whole_token_is_replaced_even_mid_token():
    """A caret inside ``sin`` must not leave the old suffix behind."""
    rows = completion_at("1+sin(x)", 4)
    first = next(row for row in rows if row.label == "sin")
    assert (first.replace_start, first.replace_end) == (2, 5)
    assert first.insert_text == "sin"
    assert first.caret_offset == 3


def test_strings_and_attribute_access_are_not_completed():
    assert completion_at('Symbol("si")', 9) == []
    assert completion_at("x.si", 4) == []


def test_numbers_and_operators_have_no_name_token():
    assert completion_at("2+", 2) == []
    assert completion_at("12", 2, allow_empty=True) == []


def test_an_empty_prefix_needs_an_explicit_request():
    assert completion_at("si", 0) == []
    rows = completion_at("si", 0, allow_empty=True)
    assert rows
    assert all((row.replace_start, row.replace_end) == (0, 2) for row in rows)


def test_the_result_is_capped():
    rows = completion_at("si", 0, allow_empty=True, limit=5)
    assert len(rows) == 5


def test_the_parser_refuses_names_completion_never_offers():
    """``plot`` and ``sympify`` are in SymPy's namespace but not the language."""
    assert UNSAFE_CALLS & SYMPY_CALLABLES
    assert not (UNSAFE_CALLS & EXPRESSION_CALLABLES)
    assert "sympify" not in _labels(completion_at("symp", 4))
    labels = _labels(completion_at("p", 1, allow_empty=True, limit=500))
    assert "plot" not in labels
    assert "print_latex" not in labels
    assert "pi" in labels


def test_the_policy_only_changes_the_token_boundary():
    """``split_symbols`` turns ``xy`` into two symbols at parse time, not here:
    the whole name remains the replacement range."""
    policy = policy_from_options({**default_options(), "split_symbols": True})
    rows = completion_at("xy", 2, {"xy": "Integer"}, policy=policy)
    assert rows
    assert rows[0].label == "xy"
    assert (rows[0].replace_start, rows[0].replace_end) == (0, 2)


def test_completion_imports_neither_qt_nor_sympy():
    script = (
        "import json, sys\n"
        "import python.completion\n"
        "print(json.dumps(sorted(name for name in ('sympy', 'PySide6') "
        "if name in sys.modules)))\n"
    )
    result = subprocess.run(
        [sys.executable, "-c", script],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=60,
    )
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout.strip()) == []


def main() -> int:
    """Run every test_* function in this module."""
    tests = sorted(
        (name, obj)
        for name, obj in globals().items()
        if name.startswith("test_") and callable(obj)
    )
    failures = []
    for name, fn in tests:
        try:
            fn()
        except Exception as exc:
            failures.append(name)
            print(f"FAIL  {name}\n      {type(exc).__name__}: {exc}")
        else:
            print(f"PASS  {name}")
    print(f"\n{len(tests) - len(failures)}/{len(tests)} passed")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
