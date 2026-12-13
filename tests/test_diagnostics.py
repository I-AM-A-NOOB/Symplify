"""Contract tests for lexical diagnostics and the worker-span translation
(plain Python, zero Qt, zero SymPy).

Run from the repository root:

    uv run python -m tests.test_diagnostics

These are the rules the editor can answer without asking the backend: an
unterminated string, an unmatched bracket, a character the expression language
has no use for, and the spellings an active parser profile marks invalid. The
test is deliberately about the range as much as the message - an underline at
the wrong characters is worse than none.
"""

import json
import os
import subprocess
import sys

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO_ROOT)

from python.diagnostics import (  # noqa: E402
    FACTORIAL_DISABLED,
    IMPLICIT_MULTIPLICATION,
    UNCLOSED_BRACKET,
    UNEXPECTED_CHARACTER,
    UNMATCHED_BRACKET,
    UNTERMINATED_STRING,
    Severity,
    diagnostics,
    semantic_diagnostic,
)
from python.parse_options import default_options, policy_from_options  # noqa: E402
from python.worker_protocol import (  # noqa: E402
    ERROR_UNKNOWN_FUNCTION,
    ResultView,
)


def _policy(**changes):
    options = default_options()
    options.update(changes)
    return policy_from_options(options)


def test_clean_expressions_have_no_diagnostics():
    assert diagnostics("sin(x) + 1") == []
    assert diagnostics("") == []
    assert diagnostics('Symbol("(")') == []       # brackets inside strings are data


def test_an_unterminated_string_is_one_error_at_its_quote():
    rows = diagnostics('Symbol("x)')
    assert [row.code for row in rows] == [UNCLOSED_BRACKET, UNTERMINATED_STRING]
    string = rows[-1]
    assert (string.start, string.length) == (7, 3)
    assert string.severity is Severity.ERROR
    assert "string" in string.message


def test_a_disabled_juxtaposition_marks_the_whole_pair():
    off = _policy(implicit_multiplication=False)
    rows = diagnostics("2x", None, off)
    assert len(rows) == 1
    assert rows[0].code == IMPLICIT_MULTIPLICATION
    assert (rows[0].start, rows[0].length) == (0, 2)  # the whole `2x`
    assert "'*'" in rows[0].message
    assert [(fix.title, fix.start, fix.end, fix.text)
            for fix in rows[0].fixes] == [("Insert '*'", 1, 1, "*")]
    spaced = diagnostics("2 x", None, off)
    assert (spaced[0].start, spaced[0].length) == (0, 3)
    assert diagnostics("2x") == []               # the default policy allows it
    assert diagnostics("2*x", None, off) == []   # already explicit


def test_a_disabled_factorial_points_at_the_bang():
    off = _policy(factorial_notation=False)
    rows = diagnostics("a!", None, off)
    assert [row.code for row in rows] == [FACTORIAL_DISABLED]
    assert (rows[0].start, rows[0].length) == (1, 1)
    assert diagnostics("a!") == []               # the default policy allows it
    assert diagnostics("a != b", None, off) == []  # != is one operator either way


def test_brackets_report_whether_they_are_unmatched_or_unclosed():
    closing = diagnostics("a)b")
    assert [row.code for row in closing] == [UNMATCHED_BRACKET]
    assert (closing[0].start, closing[0].length) == (1, 1)
    assert ")" in closing[0].message

    opening = diagnostics("(a")
    assert [row.code for row in opening] == [UNCLOSED_BRACKET]
    assert (opening[0].start, opening[0].length) == (0, 1)
    assert opening[0].fixes[0].text == ")"
    assert (opening[0].fixes[0].start, opening[0].fixes[0].end) == (2, 2)


def test_an_unknown_character_is_reported_at_its_position():
    rows = diagnostics("a#b")
    assert [row.code for row in rows] == [UNEXPECTED_CHARACTER]
    assert (rows[0].start, rows[0].length) == (1, 1)
    assert "#" in rows[0].message


def test_ranges_stay_in_text_and_are_ordered():
    rows = diagnostics('x) + "open')
    assert rows == sorted(rows, key=lambda row: (row.start, row.length, row.code))
    assert all(0 <= row.start < len('x) + "open') for row in rows)
    assert all(row.start + row.length <= len('x) + "open') for row in rows)


def _failure_view(**changes):
    """The worker's ResultView for an unknown call, with optional overrides."""
    fields = dict(
        request_id=1,
        expression="1 + foo(2)",
        text="",
        latex="",
        is_error=True,
        error_message="unknown function 'foo'",
        hint="did you mean 'floor'?",
        variants=(),
        plot=(),
        scope_revision=0,
        profile_id="default",
        error_kind="UNKNOWN_NAME",
        error_code=ERROR_UNKNOWN_FUNCTION,
        error_source="1 + foo(2)",
        error_start=4,
        error_length=3,
    )
    fields.update(changes)
    return ResultView(**fields)


def test_a_failure_span_marks_the_text_it_was_computed_from():
    row = semantic_diagnostic(_failure_view(), "1 + foo(2)")
    assert row is not None
    assert (row.start, row.length) == (4, 3)
    assert row.code == ERROR_UNKNOWN_FUNCTION
    assert row.severity is Severity.ERROR
    assert row.message == "unknown function 'foo'"
    assert row.hint == "did you mean 'floor'?"
    assert len(row.fixes) == 1
    assert row.to_dict()["hint"] == row.hint


def test_a_failure_stops_marking_an_edited_or_absent_span():
    # The reader typed on: the mark goes away with the characters it described.
    assert semantic_diagnostic(_failure_view(), "1 + foo(3)") is None
    assert semantic_diagnostic(_failure_view(), "foo(2)") is None
    assert semantic_diagnostic(
        _failure_view(is_error=False, error_kind="", error_code="",
                      error_source="", error_start=-1, error_length=0),
        "1 + foo(2)",
    ) is None


def test_a_did_you_mean_failure_carries_a_replacement():
    row = semantic_diagnostic(_failure_view(), "1 + foo(2)")
    assert row is not None
    assert [(fix.title, fix.start, fix.end, fix.text)
            for fix in row.fixes] == [("Use 'floor'", 4, 7, "floor")]


def test_an_unknown_call_can_be_turned_into_multiplication():
    row = semantic_diagnostic(
        _failure_view(hint="if you meant multiplication, write the factors explicitly"),
        "1 + foo(2)",
    )
    assert row is not None
    assert [(fix.title, fix.start, fix.end, fix.text)
            for fix in row.fixes] == [("Insert '*'", 7, 7, "*")]


def test_semantic_diagnostic_import_neither_qt_nor_sympy():
    script = (
        "import json, sys\n"
        "from python.diagnostics import semantic_diagnostic\n"
        "bad = [name for name in sys.modules\n"
        "       if name.split('.')[0] in {'PySide6', 'sympy'}]\n"
        "print(json.dumps(bad))\n"
    )
    result = subprocess.run(
        [sys.executable, "-c", script],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=True,
    )
    assert json.loads(result.stdout.strip()) == []


def test_diagnostics_import_neither_qt_nor_sympy():
    script = (
        "import json, sys\n"
        "from python.diagnostics import diagnostics\n"
        "diagnostics('2x')\n"
        "bad = [name for name in sys.modules\n"
        "       if name.split('.')[0] in {'PySide6', 'sympy'}]\n"
        "print(json.dumps(bad))\n"
    )
    result = subprocess.run(
        [sys.executable, "-c", script],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=True,
    )
    assert json.loads(result.stdout.strip()) == []


def main() -> int:
    """Run every test_* function in this module."""
    tests = [(name, value) for name, value in sorted(globals().items())
             if name.startswith("test_") and callable(value)]
    failures = []
    for name, test in tests:
        try:
            test()
        except Exception as exc:  # noqa: BLE001 - a test runner reports, not raises
            failures.append((name, exc))
            print(f"FAIL {name}: {exc}")
        else:
            print(f"PASS {name}")
    print(f"\n{len(tests) - len(failures)}/{len(tests)} passed")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
