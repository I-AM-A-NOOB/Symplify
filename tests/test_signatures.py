"""Contract tests for signature help (plain Python, zero Qt, zero SymPy).

Run from the repository root:

    uv run python -m tests.test_signatures

The pure model decides the call, the active argument and the display; the
generated JSON is held to the installed SymPy in ``test_model``.
"""

import json
import os
import subprocess
import sys

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO_ROOT)

from python.signatures import signature_for, signature_help  # noqa: E402


def test_a_call_shows_its_signature_and_first_argument():
    text = "sin("
    help_ = signature_help(text, len(text))
    assert help_ is not None
    assert help_.name == "sin"
    assert help_.display == "sin(arg)"
    assert help_.active_parameter == 0
    assert help_.html == "sin(<b>arg</b>)"


def test_nested_calls_use_the_innermost_function():
    text = "sin(cos(0))"
    help_ = signature_help(text, text.index("0") + 1)
    assert help_ is not None
    assert help_.name == "cos"


def test_the_active_parameter_follows_top_level_commas():
    text = "integrate(x, y, z)"
    help_ = signature_help(text, text.index("y") + 1)
    assert help_ is not None
    assert help_.name == "integrate"
    assert help_.active_parameter == 1
    assert help_.html == "integrate(f, <b>*symbols</b>, **assumptions)"


def test_a_variadic_parameter_stays_active_for_later_arguments():
    text = "integrate(x, y, z)"
    help_ = signature_help(text, text.index("z") + 1)
    assert help_ is not None
    assert help_.active_parameter == 1


def test_commas_in_strings_do_not_change_the_parameter():
    text = 'Symbol("a,b")'
    help_ = signature_help(text, text.index(")") )
    assert help_ is not None
    assert help_.name == "Symbol"
    assert help_.active_parameter == 0


def test_calls_without_parentheses_or_known_names_do_not_trigger():
    assert signature_help("sin^2 x", 7) is None
    assert signature_help("foo(1)", 6) is None
    assert signature_help("sin(0)", 6) is None       # caret after the call
    assert signature_help("x.sin(", 6) is None       # attribute access, not a call


def test_whitespace_before_the_parenthesis_is_allowed():
    help_ = signature_help("sin (x", 6)
    assert help_ is not None
    assert help_.name == "sin"


def test_extra_arguments_clamp_to_the_last_parameter():
    help_ = signature_help("sin(x,", 6)
    assert help_ is not None
    assert help_.active_parameter == 0


def test_the_table_carries_the_curated_integrate_signature():
    spec = signature_for("integrate")
    assert spec is not None
    assert spec.display == "integrate(f, *symbols, **assumptions)"
    assert spec.variadic == 1


def test_signatures_import_neither_qt_nor_sympy():
    script = (
        "import json, sys\n"
        "import python.signatures\n"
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
