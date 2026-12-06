"""Contract tests for the printing registry (plain Python, zero Qt).

Run from the repository root:

    uv run python -m tests.test_printing

Every format in ``PRINT_FORMATS`` must be wired to a printer, produce a
representation of an ordinary expression, and either accept an assignment
target or report that it does not. The exact printer text belongs to SymPy and
is not pinned here beyond the few backend markers that identify the target.
"""

import os
import sys

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO_ROOT)

import sympy  # noqa: E402

from python.printing import _PRINTERS, render, render_value  # noqa: E402
from python.worker_protocol import (  # noqa: E402
    PRINT_FORMATS,
    PrintRequest,
)

X = sympy.Symbol("x")
EXPRESSION = sympy.sin(X) + X**2 / 2
SREPR = sympy.srepr(EXPRESSION)


def test_registry_and_printers_agree():
    ids = {fmt.id for fmt in PRINT_FORMATS}
    assert ids == set(_PRINTERS)
    assert len(ids) == len(PRINT_FORMATS)


def test_every_format_generates_an_expression():
    for fmt in PRINT_FORMATS:
        result = render(PrintRequest(SREPR, fmt.id))
        assert not result.is_error, (fmt.id, result.error_message)
        assert result.source.strip(), fmt.id
        assert result.label == fmt.label
        assert result.format_id == fmt.id


def test_key_targets_keep_their_language_marker():
    expected = {
        "c99": "pow(x, 2)",
        "cpp11": "std::pow(x, 2)",
        "fortran95-fixed": "x**2",
        "python": "math.sin(x)",
        "numpy": "numpy.sin(x)",
        "julia": "x .^ 2",
        "rust": "x.powi(2)",
        "javascript": "Math.pow(x, 2)",
        "glsl": "pow(x, 2.0)",
        "mathematica": "Sin[x]",
        "pytorch": "torch.sin(x)",
        "tensorflow": "tensorflow.math.sin(x)",
        "smtlib": "(declare-const x Real)",
        "latex": "\\sin",
        "mathml-content": "<apply>",
        "mathml-presentation": "<msup>",
        "unicode": "sin",
        "sstr": "x**2",
        "srepr": "sin(Symbol('x'))",
    }
    for format_id, marker in expected.items():
        result = render(PrintRequest(SREPR, format_id))
        assert not result.is_error, (format_id, result.error_message)
        assert marker in result.source, (format_id, result.source)


def test_representation_kinds_cover_code_markup_and_text():
    kinds = {fmt.kind for fmt in PRINT_FORMATS}
    assert kinds == {"code", "markup", "text"}
    by_id = {fmt.id: fmt for fmt in PRINT_FORMATS}
    assert by_id["c99"].kind == "code"
    assert by_id["latex"].kind == "markup"
    assert by_id["mathml-content"].kind == "markup"
    assert by_id["unicode"].kind == "text"
    assert by_id["sstr"].kind == "text"
    assert by_id["srepr"].kind == "text"


def test_latex_and_unicode_settings_reach_the_printer():
    equation = render_value(EXPRESSION, "latex", settings={"mode": "equation"})
    assert not equation.is_error, equation.error_message
    assert equation.source.startswith("\\begin{equation}")
    assert equation.source.endswith("\\end{equation}")

    inline = render_value(EXPRESSION, "latex", settings={"mode": "inline"})
    assert not inline.is_error, inline.error_message
    assert inline.source.startswith("$") and inline.source.endswith("$")

    # An option for a different printer is ignored rather than raised.
    unicode = render_value(EXPRESSION, "unicode", settings={"mode": "inline"})
    assert not unicode.is_error, unicode.error_message
    assert "sin" in unicode.source


def test_assignment_support_matches_the_registry():
    for fmt in PRINT_FORMATS:
        result = render(PrintRequest(SREPR, fmt.id, assign_to="y"))
        if fmt.supports_assign_to:
            assert not result.is_error, (fmt.id, result.error_message)
            assert "y" in result.source, (fmt.id, result.source)
        else:
            assert result.is_error, fmt.id
            assert "assign_to" in result.error_message, fmt.id


def test_native_printer_settings_reach_the_printer():
    python = render_value(
        EXPRESSION, "python", settings={"fully_qualified_modules": False}
    )
    assert not python.is_error
    assert "math." not in python.source

    numpy = render_value(
        EXPRESSION, "numpy", settings={"fully_qualified_modules": False}
    )
    assert not numpy.is_error
    assert "numpy." not in numpy.source

    smt = render_value(
        sympy.Integer(1), "smtlib", settings={"auto_declare": False, "auto_assert": False}
    )
    assert not smt.is_error
    assert "declare-const" not in smt.source


def test_fortran_source_form_is_explicit():
    fixed = render(PrintRequest(SREPR, "fortran95-fixed"))
    free = render(PrintRequest(SREPR, "fortran95-free"))
    assert not fixed.is_error and not free.is_error
    assert fixed.source.startswith("      "), repr(fixed.source)
    assert not free.source.startswith(" "), repr(free.source)
    assert "sin(x)" in fixed.source
    assert "sin(x)" in free.source


def test_fortran_standards_cover_every_source_form_that_exists():
    ids = {fmt.id for fmt in PRINT_FORMATS}
    for standard in ("66", "77", "90", "95", "2003", "2008"):
        assert f"fortran{standard}-fixed" in ids, standard
    for standard in ("90", "95", "2003", "2008"):
        assert f"fortran{standard}-free" in ids, standard
    # Free source form did not exist in Fortran 66/77; do not offer it.
    assert "fortran66-free" not in ids
    assert "fortran77-free" not in ids


def test_invalid_source_is_a_result_not_an_exception():
    result = render(PrintRequest("not valid srepr", "c99"))
    assert result.is_error
    assert result.source == ""
    assert result.error_message


def test_only_known_protocol_ids_are_accepted():
    ids = {fmt.id for fmt in PRINT_FORMATS}
    assert "c99" in ids
    assert "cpp17" in ids
    assert "fortran2003-fixed" in ids
    assert "fortran2003-free" in ids
    assert "latex" in ids
    assert "mathml-content" in ids
    assert "mathml-presentation" in ids
    assert "unicode" in ids
    assert "sstr" in ids
    assert "srepr" in ids
    assert "aesara" not in ids  # deprecated and needs an optional runtime
    assert "theano" not in ids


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
