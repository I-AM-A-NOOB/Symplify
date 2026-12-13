"""Contract tests for hover documentation (plain Python, zero Qt, zero SymPy).

Run from the repository root:

    uv run python -m tests.test_hover

Hover answers two questions that are easy to get subtly wrong: which character
the pointer is on (the lexer's token boundary, not a regex), and what the app
actually knows about that name (a variable, a constant, a callable, or
nothing). This file keeps both honest; the card itself is QML.
"""

import json
import os
import subprocess
import sys

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO_ROOT)

from python.hover import (  # noqa: E402
    CONSTANT,
    FUNCTION,
    VARIABLE,
    HoverInfo,
    character_at,
    hover_at,
)
from python.parse_options import default_options, policy_from_options  # noqa: E402


def test_a_callable_carries_its_signature_and_prose():
    info = hover_at("sin(0)", 1)
    assert info is not None
    assert info.name == "sin"
    assert info.kind == FUNCTION
    assert info.signature == "sin(arg)"
    assert "sine function" in info.documentation


def test_a_constant_carries_prose_but_no_signature():
    info = hover_at("2*pi", 2)
    assert info is not None
    assert info.name == "pi"
    assert info.kind == CONSTANT
    assert info.signature == ""
    assert "ratio" in info.documentation or "constant" in info.documentation


def test_a_variable_reports_its_type_and_shadows_sympy():
    info = hover_at("sin(x)", 1, {"sin": "Integer"})
    assert info == HoverInfo(
        name="sin",
        kind=VARIABLE,
        signature="",
        documentation="Stored variable of type Integer.",
    )


def test_a_variable_carries_its_display_value_when_supplied():
    info = hover_at(
        "a + 1", 0, {"a": "Integer"}, values={"a": "42"}
    )
    assert info is not None
    assert info.documentation == "Stored variable of type Integer."
    assert info.value == "42"


def test_the_pointer_must_be_on_a_name_character():
    # Whitespace, operators, the caret between names: no name under the pointer.
    assert hover_at("sin(0)", 3) is None       # `(`
    assert hover_at("sin(0)", 4) is None       # `0`
    assert hover_at("sin  x", 4) is None       # a space
    assert hover_at("sin", 3) is None          # past the last character
    assert hover_at("", 0) is None


def test_strings_and_attribute_access_have_no_hover():
    assert hover_at('Symbol("sin")', 8) is None
    assert hover_at("x.sin(y)", 2) is None


def test_unknown_and_refused_names_have_no_hover():
    assert hover_at("unknown(x)", 2) is None
    # `plot` is a SymPy callable the parser refuses; there is nothing to say.
    assert hover_at("plot(x)", 1) is None


def test_the_policy_does_not_split_a_name_token():
    options = default_options()
    options["split_symbols"] = True
    policy = policy_from_options(options)
    # `split_symbols` is a parser transformation, not a lexical one: `xy` stays
    # one name token, so the pointer cannot resolve `x` inside it. The policy is
    # still passed so token validity matches the highlighter and the parser.
    assert hover_at("xy", 1, policy=policy) is None
    info = hover_at("sin(x)", 1, policy=policy)
    assert info is not None and info.name == "sin"


def test_the_glyph_cell_decides_instead_of_the_nearest_caret():
    """Qt's `positionAt` nominates, the glyph cell decides.

    The fake oracle reproduces Qt's measured contract: every character is
    split at its midpoint, so the right half of a glyph answers the insertion
    point *after* it. That answer is one past `sin`, which used to mean "no
    card while the pointer is on the n"; cells and the line's vertical band
    turn it back into the character under the pointer.
    """
    text = "sin"

    def cell(i):
        return 8.0 + 10.0 * i, 0.0, 20.0

    def position_at(x, y):
        return max(0, min(len(text), int((x - 8.0 + 5.0) // 10.0)))

    def at(x, y=10.0):
        return character_at(text, x, y, position_at, cell, 200.0)

    assert position_at(33.0, 10.0) == 3          # the old mapping's answer
    assert at(33.0) == 2                         # ...but the pointer is on `n`
    assert at(29.0) == 2                         # the same glyph's left half
    assert at(2.0) == -1                         # left padding
    assert at(33.0, 40.0) == -1                  # below the line
    assert at(108.0) == -1                       # right of the line's end
    assert character_at("", 0.0, 0.0, position_at, cell, 200.0) == -1


def test_a_soft_wrap_bounds_the_last_glyph_by_the_editor_width():
    """At a wrap the next caret is on the next line; the box's width is the
    bound for the last glyph of the wrapped line."""
    text = "abcd"

    def cell(i):
        if i >= 2:
            return 8.0 + 10.0 * (i - 2), 20.0, 20.0
        return 8.0 + 10.0 * i, 0.0, 20.0

    def position_at(x, y):
        column = int((x - 8.0 + 5.0) // 10.0)
        if y < 20.0:
            return max(0, min(2, column))
        return max(2, min(4, 2 + column))

    # Right half of `b`: Qt answers the insertion point on the next line.
    assert position_at(33.0, 10.0) == 2
    assert character_at(text, 33.0, 10.0, position_at, cell, 200.0) == 1
    # The second line is an ordinary row of cells again.
    assert character_at(text, 9.0, 30.0, position_at, cell, 200.0) == 2
    assert character_at(text, 21.0, 30.0, position_at, cell, 200.0) == 3


def test_hover_imports_neither_qt_nor_sympy():
    script = (
        "import sys; import python.hover; "
        "print(sorted(name for name in ('PySide6', 'sympy', 'python.model') "
        "if name in sys.modules))"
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
