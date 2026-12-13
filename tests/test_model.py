"""Behaviour tests for the calculation model and its viewmodels.

Run from the repository root:

    uv run python -m tests.test_model

The file is also pytest-compatible (`pytest tests/` once pytest is a dev
dependency), but needs no test framework: it is plain asserts plus a runner.

These tests lock the *contract*, including the parts that are deliberately
permissive — sympy's defaults are indulged, unknown symbols stay symbolic, and
juxtaposition means multiplication. Locking those on purpose is the point: a
change to the parser transformations or the error handling must show up here as
a diff instead of as a surprise in the app.
"""

import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import warnings

from PySide6.QtCore import QObject, Signal, Slot
from PySide6.QtGui import QColor, QTextCharFormat, QTextDocument
from sympy import Integer, Integral, Matrix, Rational, Symbol, cos, factorial, sin

from python.brackets import (
    DEFAULT_COLORS,
    ERROR_COLOR,
    pair_at,
    parse_colors,
    spans,
)
from python.code_style import (
    DEFAULT_STYLES,
    CodeSpan,
    Style,
    color_for,
    mask_strings,
    string_ranges,
    surface,
    theme,
    to_rich_text,
)
from python.code_style import spans as code_spans
from python.code_themes import FAMILIES, VSCODE_BRACKET_COLORS
from python.editing import Edit
from python.editing import apply as edit_apply
from python.indent_rainbow import spans as indent_spans
from python.latex_render import (
    MAX_LATEX_CHARS,
    MAX_LATEX_CHARS_CALCULATOR,
    LatexStyle,
    render_data_url,
)
from python.lexer import TokenKind, tokenize
from python.model.calculator import (
    Assignment,
    Calculator,
    ErrorKind,
    Failure,
    Success,
)
from python.model.plotting import plot_series, plot_variables
from python.model.variable import VariableManager, is_sympy_name, validate_name
from python.model.variants import variants
from python.parse_options import default_options, policy_from_options
from python.result_payload import result_view
from python.settings import DEFAULTS, SettingsStore
from python.store_worker import VariableStore
from python.viewmodel.history_viewmodel import HistoryModel, HistoryWindowModel
from python.viewmodel.inline_backend import InlineBackend
from python.viewmodel.main_viewmodel import MainViewModel
from python.viewmodel.search import (
    HistoryFilterModel,
    HistorySearchMode,
    VariableSearchMode,
    VariablesFilterModel,
)
from python.viewmodel.variables_viewmodel import VariablesModel
from python.worker_protocol import (
    ERROR_SYNTAX,
    ERROR_UNKNOWN_FUNCTION,
    ERROR_UNSAFE_ATTRIBUTE,
    CommitRequest,
    ResultView,
    ScopeDelta,
    ScopeSnapshot,
    StoreEntryCandidate,
)

X = Symbol("x")
Y = Symbol("y")


def temp_dir() -> Path:
    return Path(tempfile.mkdtemp(prefix="symplify_test_"))


def history_role(vm, row, role):
    """Read one history role, so tests can inspect what a card will show."""
    return vm.history.data(vm.history.index(row, 0), role)


def evaluate(text, scope=None):
    """Run an expression request through a fresh Calculator."""
    return Calculator().evaluate(text, scope or {})


def ok(text, scope=None):
    """Assert an expression succeeded and return its value."""
    result = evaluate(text, scope)
    assert isinstance(result, Success), f"{text!r} unexpectedly failed: {result!r}"
    return result.value


def bad(text, kind, scope=None):
    """Assert an expression failed with ``kind`` and return the Failure."""
    result = evaluate(text, scope)
    assert isinstance(result, Failure), f"{text!r} unexpectedly succeeded: {result!r}"
    assert result.kind is kind, f"{text!r} -> {result.kind}, expected {kind}"
    return result


def assign(target, op, expression, scope=None):
    """Run an assignment request through a fresh Calculator."""
    return Calculator().assign(Assignment(target, op, expression), scope or {})


# --------------------------------------------------------------------------
# Expression language: the semantics we deliberately indulge
# --------------------------------------------------------------------------

def test_juxtaposition_is_multiplication():
    assert ok("2x") == 2 * X


def test_caret_is_power():
    assert ok("x^2") == X**2


def test_parser_switches_are_allowlisted_and_change_syntax():
    """The settings switches change only the named transformation."""
    default = Calculator()
    assert default.evaluate("2x").value == 2 * X
    assert default.evaluate("x^2").value == X**2
    assert default.evaluate("x!").value == factorial(X)

    no_implicit = Calculator(policy_from_options({
        **default_options(), "implicit_multiplication": False,
    }))
    assert isinstance(no_implicit.evaluate("2x"), Failure)
    assert no_implicit.evaluate("2*x").value == 2 * X

    no_xor = Calculator(policy_from_options({
        **default_options(), "convert_xor": False,
    }))
    assert isinstance(no_xor.evaluate("x^2"), Failure)
    assert no_xor.evaluate("x**2").value == X**2

    no_factorial = Calculator(policy_from_options({
        **default_options(), "factorial_notation": False,
    }))
    assert isinstance(no_factorial.evaluate("x!"), Failure)

    implicit_application = Calculator(policy_from_options({
        **default_options(), "implicit_application": True,
    }))
    assert implicit_application.evaluate("sin x").value == sin(X)
    assert isinstance(default.evaluate("sin x"), Failure)

    function_exponentiation = Calculator(policy_from_options({
        **default_options(), "function_exponentiation": True,
    }))
    assert function_exponentiation.evaluate("sin^2(x)").value == sin(X)**2
    assert isinstance(default.evaluate("sin^2(x)"), Failure)

    split = Calculator(policy_from_options({
        **default_options(), "split_symbols": True,
    }))
    assert split.evaluate("xy").value == X * Y
    assert default.evaluate("xy").value == Symbol("xy")


def test_parser_settings_reach_new_requests():
    settings = SettingsStore(temp_dir() / "config.yaml")
    settings.load()
    vm = MainViewModel(settings)

    vm.settings.implicitMultiplication = False
    vm.calculator.calculate("2x")
    assert vm.calculator.errorMessage
    assert vm.calculator.resultText == ""

    vm.settings.implicitMultiplication = True
    vm.calculator.calculate("2x")
    assert vm.calculator.resultText == "2*x"

    vm.settings.convertXor = False
    vm.calculator.calculate("x^2")
    assert vm.calculator.errorMessage
    vm.calculator.calculate("x**2")
    assert vm.calculator.resultText == "x**2"


def test_canonical_input_normalizes_syntax_without_evaluating():
    calculator = Calculator()
    canonical = calculator.canonical_input("2x + x^2")
    assert canonical == "2 * x + x ** 2"
    assert calculator.canonical_input("x!") == "factorial(x)"
    assert calculator.canonical_input("sin(x)") == "sin(x)"

    integral = calculator.canonical_input("integrate(x**2, x)")
    assert integral == "integrate(x ** 2, x)"
    assert "x ** 3 / 3" not in integral

    no_implicit = Calculator(policy_from_options({
        **default_options(), "implicit_multiplication": False,
    }))
    assert no_implicit.canonical_input("2x") == ""


def test_history_keeps_canonical_input_separate_from_result():
    history = HistoryModel()
    history.add_item(
        "integrate(x**2, x)", "x**3/3", "Code",
        canonical_input="integrate(x ** 2, x)",
    )
    index = history.index(0, 0)
    assert history.data(index, history.CanonicalInputRole) == \
        "integrate(x ** 2, x)"
    assert history.data(index, history.ResultRole) == "x**3/3"


def test_unknown_symbol_stays_symbolic():
    assert ok("z + 1") == Symbol("z") + 1


def test_known_functions_resolve():
    assert ok("integrate(x**2, x)") == X**3 / 3


def test_matrix_constructor_is_allowed():
    assert ok("Matrix([[1, 2], [3, 4]])") == Matrix([[1, 2], [3, 4]])


def test_scope_values_are_visible():
    assert ok("a + 1", {"a": Integer(2)}) == 3


def test_numeric_juxtaposition_is_not_a_call():
    assert ok("2(x + 1)") == 2 * (X + 1)


def test_shadowed_function_is_indulged():
    """A variable named `sin` makes sin(x) mean 5*x — permissive by design."""
    assert ok("sin(x)", {"sin": Integer(5)}) == 5 * X


def test_call_to_scoped_name_is_juxtaposition():
    """f(x) with f in scope resolves to a value, so it stays multiplication."""
    assert ok("f(x)", {"f": Integer(2)}) == 2 * X


def test_a_missing_comma_is_reported_as_syntax_not_a_security_problem():
    """`integrate(x^2 (x, 0, 1))` is a typo, not an escape attempt.

    A newline stops implicit multiplication from inserting `*`, so the text
    becomes a call on `x**2`; with a space it becomes a product with a tuple.
    Both used to surface as an unsafe-expression / TypeError message.
    """
    failure = bad(
        "integrate(\n    x^2\n    (x, 0, 1)\n)",
        ErrorKind.SYNTAX,
        {"x": X},
    )
    assert failure.message == "a call must name a function"
    assert "comma" in failure.hint

    failure = bad("integrate(x^2 (x, 0, 1))", ErrorKind.SYNTAX, {"x": X})
    assert failure.message == "a tuple cannot be multiplied"
    assert "comma" in failure.hint

    assert ok("integrate(x^2, (x, 0, 1))", {"x": X}) == Rational(1, 3)


# --------------------------------------------------------------------------
# Unknown calls: reported instead of silently rewritten into a product
# --------------------------------------------------------------------------

def test_unknown_call_is_reported():
    failure = bad("bar(2)", ErrorKind.UNKNOWN_NAME)
    assert failure.message == "unknown function 'bar'"


def test_unknown_call_hint_mentions_multiplication():
    assert "multiplication" in bad("bar(2)", ErrorKind.UNKNOWN_NAME).hint


def test_typo_gets_a_suggestion():
    assert "solve" in bad("sovle(x**2 - 4, x)", ErrorKind.UNKNOWN_NAME).hint


def test_only_the_first_unknown_call_is_reported():
    failure = bad("foo(1) + bar(2)", ErrorKind.UNKNOWN_NAME)
    assert failure.message == "unknown function 'foo'"


def test_unknown_symbol_alone_is_fine():
    assert ok("z") == Symbol("z")


def test_python_escape_syntax_is_rejected():
    """The parser is an eval underneath; no Python attribute/comprehension
    traversal, string-eval helper or builtin call may reach its evaluator."""
    for text in (
        "().__class__.__bases__[0].__subclasses__()",
        "x.__class__.mro()",
        "x.subs.__globals__",
        "x.__getattribute__('subs')",
        "x.func(1)",
        "x.func",
        "x.free_symbols.pop()",
        "x.free_symbols.__class__",
        "parse_expr('1 + 1')",
        "sympify('1 + 1')",
        "S('1 + 1')",
        "open('nope.txt', 'w')",
        "__import__('os')",
        'symbols("__import__(\'os\')")',
    ):
        assert isinstance(evaluate(text), Failure), text
    assert isinstance(evaluate("x.__class__", {"x": X}), Failure)

    # Strings that are data for a constructor are still allowed; arbitrary
    # string expressions are not.
    assert ok('Symbol("y")') == Symbol("y")


def test_sympy_methods_and_symbol_lists_are_allowed():
    """The gate follows SymPy's object language without reopening Python.

    Whitelisted method calls, dict literals for substitution and the name-list
    form of symbols() are data operations on sympy objects; bare attributes and
    unlisted methods remain the escape routes the gate refuses.
    """
    assert ok("Matrix([[1, 2], [3, 4]]).det()") == -2
    assert ok("x.subs({x: 1})") == 1
    assert ok("symbols('x y')") == (X, Y)
    assert ok("x.diff(x)") == 1
    assert ok("x.subs({x: 1}).doit()") == 1
    assert ok("x.replace(x, y)") == Y
    assert ok("Matrix([[1, 2], [3, 4]]).inv()") == Matrix(
        [[-2, 1], [Rational(3, 2), Rational(-1, 2)]]
    )
    assert ok("x.free_symbols") == {X}
    assert ok("(x + 1).args") == (1, X)
    assert ok("Matrix([[1, 2], [3, 4]]).shape") == (2, 2)
    assert ok("Matrix([[1, 2], [3, 4]]).T") == Matrix([[1, 3], [2, 4]])
    assert ok("solve(x**2 - 4, x, dict=True)") == [{X: -2}, {X: 2}]


# --------------------------------------------------------------------------
# Failures are classified
# --------------------------------------------------------------------------

def test_a_result_with_more_digits_than_python_s_default_cap_can_be_shown():
    """Python caps int -> str at 4300 digits — a guard against a DoS from
    *untrusted* input (CVE-2020-10735) — and the input here is the user's own.
    `2**100000` evaluates to a Success whose 30103 digits used to raise
    ValueError in the viewmodel's `str(result.value)`, inside a Qt slot: the app
    computed an answer it could not display. `python/model/__init__.py` raises the
    cap for the process, and this is the case that needs it — it fails without."""
    result = evaluate("2**100000")
    assert isinstance(result, Success)
    assert len(str(result.value)) == 30103
    assert result.latex != ""      # the latex path stringifies the digits too


def test_a_result_is_simplified():
    """The parser is not a simplifier: `sin**2 + cos**2` arrives as typed and
    `1/x + 1/y` as two fractions. Both answers are correct and neither is what
    the user asked for, so every value goes through `sympy.simplify`."""
    calculator = Calculator()
    assert calculator.evaluate("sin(x)**2 + cos(x)**2").value == Integer(1)
    assert calculator.evaluate("1/x + 1/y").value == (X + Y) / (X * Y)
    assert calculator.evaluate("2*x + 3*x").value == 5 * X


def test_simplification_leaves_lists_alone_and_keeps_provenance():
    """`solve` answers with a list, which `simplify` cannot take (it raises on
    one), and the transform origin is decided on the parser's own object —
    `simplify` returns a new expression, so identity must be settled first."""
    calculator = Calculator()
    solved = calculator.evaluate("solve(x**2 - 4, x)")
    assert solved.value == [-2, 2]
    assert solved.origin is not None and solved.origin.call == "solve"

    derivative = calculator.evaluate("diff(x**2, x)")
    assert derivative.value == 2 * X
    assert derivative.origin is not None and derivative.origin.call == "diff"


def test_syntax_error():
    assert bad("x +", ErrorKind.SYNTAX).expression == "x +"


def test_syntax_failures_carry_the_offending_text():
    trailing = bad("x +", ErrorKind.SYNTAX)
    assert (trailing.source, trailing.start, trailing.length) == ("x +", 2, 1)
    assert trailing.code == ERROR_SYNTAX

    doubled = bad("2 + * 3", ErrorKind.SYNTAX)
    assert (doubled.start, doubled.length) == (4, 1)
    assert doubled.code == ERROR_SYNTAX

    unclosed = bad("sin(", ErrorKind.SYNTAX)
    assert (unclosed.start, unclosed.length) == (3, 1)
    assert unclosed.code == "unclosed-bracket"

    unmatched = bad("x)", ErrorKind.SYNTAX)
    assert (unmatched.start, unmatched.length) == (1, 1)
    assert unmatched.code == "unmatched-bracket"


def test_empty_input():
    failure = bad("   ", ErrorKind.SYNTAX)
    assert failure.message == "nothing to evaluate"


def test_domain_error_is_internal_not_syntax():
    """A shape mismatch is sympy's domain error, not a typo in the input."""
    assert bad(
        "Matrix([[1, 2], [3, 4]]) + Matrix([[1, 2]])", ErrorKind.INTERNAL
    )


def test_success_keeps_provenance():
    assert ok("  x + 1  ") == X + 1
    assert evaluate("  x + 1  ").expression == "  x + 1  "


# --------------------------------------------------------------------------
# Assignment requests
# --------------------------------------------------------------------------

def test_plain_assignment():
    result = assign("y", "=", "3")
    assert isinstance(result, Success) and result.value == 3
    assert result.expression == "y = 3"


def test_an_assignment_builds_its_store_candidate():
    from python.model.srepr import restore_srepr
    from python.result_payload import assignment_candidate

    result = assign("a", "=", "2 + 3")
    assert isinstance(result, Success)
    candidate = assignment_candidate("a", result.value)
    assert candidate.name == "a"
    assert candidate.display == "5"
    assert candidate.type_label == "Integer"
    assert candidate.valid is True
    assert candidate.warning == ""
    assert candidate.latex == "a = 5"
    assert restore_srepr(candidate.srepr) == Integer(5)


def test_a_plotting_name_candidate_warns():
    from python.result_payload import assignment_candidate

    result = assign("x", "=", "5")
    assert isinstance(result, Success)
    assert "plotting variable" in assignment_candidate("x", result.value).warning


def test_assignment_rhs_uses_the_expression_language():
    """The right-hand side stays text, so `2y` means 2*y."""
    assert assign("z", "=", "2y", {"y": Integer(3)}).value == 6


def test_augmented_assignment_needs_an_existing_variable():
    failure = assign("x", "+=", "1")
    assert failure.kind is ErrorKind.UNKNOWN_NAME
    assert "'x' is not defined" == failure.message


def test_augmented_operators():
    scope = {"y": Integer(3)}
    assert assign("y", "+=", "1", scope).value == 4
    assert assign("y", "-=", "1", scope).value == 2
    assert assign("y", "*=", "2", scope).value == 6
    assert assign("y", "/=", "2", scope).value == Rational(3, 2)
    assert assign("y", "%=", "2", scope).value == 1


def test_augmented_assignment_does_not_become_self_referential():
    """The old string splice stored `x = x + 1` for `x += 1`."""
    result = assign("x", "+=", "1", {"x": Integer(1)})
    assert result.value == 2


def test_invalid_target_is_rejected_before_evaluating():
    failure = assign("1x", "=", "5")
    assert failure.kind is ErrorKind.INVALID_NAME
    assert failure.expression == "1x = 5"


def test_keyword_target_is_rejected():
    assert assign("lambda", "=", "1").kind is ErrorKind.INVALID_NAME


def test_unsupported_operator():
    assert assign("y", "**=", "2").kind is ErrorKind.UNSUPPORTED


def test_assignment_failure_propagates_the_parse_error():
    assert assign("y", "=", "x +").kind is ErrorKind.SYNTAX


# --------------------------------------------------------------------------
# Plotting: what a result draws. The plot itself is qmlmathplot's; the decisions
# below are the model's — which curves, in what role, and never by text.
# --------------------------------------------------------------------------

def test_plot_detection_is_by_free_symbols_not_by_text():
    """x matters when the *value* has it: `x = 2` is the number 2."""
    calculator = Calculator()
    assert plot_series(calculator.evaluate("2 + 2").value) == ()
    (series,) = plot_series(calculator.evaluate("x**2").value)
    assert series.expression == X**2
    assert series.implicit is False
    # y makes it a level set, which is what the result (an expression, not an
    # equation) means: `x + y` draws the line x + y = 0.
    (implicit,) = plot_series(calculator.evaluate("x + y").value)
    assert implicit.implicit is True
    assert implicit.label == "x + y = 0"


def test_a_result_with_an_unbound_parameter_is_not_drawn():
    """qmlmathplot refuses free symbols other than x/y; deciding here keeps the
    refusal out of a Qt slot. An Eq is normalized to a level set."""
    calculator = Calculator()
    assert plot_series(calculator.evaluate("a*x").value) == ()
    assert plot_series(calculator.evaluate("Matrix([[1, 2]])").value) == ()
    (equation,) = plot_series(calculator.evaluate("Eq(x**2, 1)").value)
    assert equation.implicit is True
    assert equation.expression == X**2 - 1


def test_a_derivative_plots_the_function_it_came_from_and_itself():
    result = Calculator().evaluate("diff(x**2, x)")
    assert isinstance(result, Success) and result.origin is not None
    assert result.origin.call == "diff"
    source, derived = plot_series(result.value, result.origin)
    assert (source.expression, source.label, source.role) == (X**2, "f", "source")
    assert (derived.expression, derived.label, derived.role) == (2*X, "f′", "result")


def test_an_integral_plots_the_integrand_and_the_antiderivative():
    result = Calculator().evaluate("integrate(x**2, x)")
    source, integrated = plot_series(result.value, result.origin)
    assert source.expression == X**2
    assert integrated.expression == X**3 / 3
    assert integrated.label == "∫ f dx"


def test_an_unevaluated_integral_is_not_handed_to_the_plotter():
    """An `Integral` has no GLSL spelling. Its integrand is the curve the plot
    can show; the evaluated form belongs to the result card's `doit` row."""
    result = Calculator().evaluate("Integral(sin(x**2), x)")
    assert isinstance(result.value, Integral)
    (series,) = plot_series(result.value, result.origin)
    assert series.expression == sin(X**2)
    assert series.role == "source"

    # The same rule applies when `doit()` would have a closed form: the plot
    # still skips the unevaluated result object rather than evaluating it.
    closed = Calculator().evaluate("Integral(x**2, x)")
    (series,) = plot_series(closed.value, closed.origin)
    assert series.expression == X**2


def test_a_solution_plots_the_expression_it_solved():
    result = Calculator().evaluate("solve(x**2 - 4, x)")
    (series,) = plot_series(result.value, result.origin)
    assert series.expression == X**2 - 4
    assert series.role == "source"


def test_a_call_inside_a_larger_expression_explains_nothing():
    """`diff(f, x) + 1` is not a derivative request: the user changed the result,
    so the plot is that result and nothing else."""
    result = Calculator().evaluate("diff(x**2, x) + 1")
    assert result.origin is None
    (series,) = plot_series(result.value)
    assert series.expression == 2*X + 1


def test_an_assignment_plots_its_value_only():
    result = Calculator().assign(Assignment("f", "=", "diff(x**2, x)"))
    assert result.origin is None
    (series,) = plot_series(result.value, result.origin)
    assert series.expression == 2*X


def test_a_derivative_of_something_already_linear_is_one_curve():
    """`diff(x, x)` is the number 1: the source is the only curve, and the
    result does not duplicate it."""
    result = Calculator().evaluate("diff(x, x)")
    (series,) = plot_series(result.value, result.origin)
    assert series.expression == X


# --------------------------------------------------------------------------
# Names
# --------------------------------------------------------------------------

def test_validate_name_table():
    for name in ("x", "_a", "x1", "λ"):
        assert validate_name(name), name
    for name in ("1x", "lambda", "", "a b", "a-b"):
        assert not validate_name(name), name


def test_validate_name_rejects_unparseable_numerics():
    """`isalnum` admits superscripts/fractions, but sympy's tokenizer does not:
    a name that passes validation must stay referenceable in an expression."""
    assert not validate_name("x²")   # superscript two (No) is not an identifier
    assert not validate_name("x½")   # vulgar fraction (No) either
    assert validate_name("x٣")       # an Arabic-Indic digit (Nd) is a real one


def test_reserved_names_table():
    for name in ("solve", "sin", "Matrix", "E", "pi", "S"):
        assert is_sympy_name(name), name
    # Plain module attributes are not names an expression could collide with
    # (the old hasattr(sympy, name) probe flagged these).
    for name in ("x", "_a", "core", "printing"):
        assert not is_sympy_name(name), name


def test_variable_manager_crud():
    manager = VariableManager()
    manager.save("a", Integer(1))
    manager.save("b", Integer(2))
    assert manager.names() == ["a", "b"]
    assert manager.list_all() == {"a": Integer(1), "b": Integer(2)}
    assert manager.rename("a", "c") is True
    assert manager.names() == ["c", "b"]
    assert manager.delete("c") is True
    assert manager.exists("c") is False
    manager.clear()
    assert manager.list_all() == {}


def test_invalid_entries_are_excluded_from_evaluation():
    manager = VariableManager()
    manager.save("a", Integer(1))
    manager.save_invalid("b", "x +")
    assert manager.list_all() == {"a": Integer(1)}
    assert manager.entry("b").type_label == "Invalid"
    assert manager.entry("b").expr_str == "x +"


# --------------------------------------------------------------------------
# Alternative forms: the result card offers only forms that say something new
# --------------------------------------------------------------------------

def test_variants_keep_only_forms_that_differ_from_the_answer():
    # The model simplifies before answering, so a re-simplify is normally a
    # duplicate and must not become a row; here it is given the *unsimplified*
    # identity to show the candidate is real when it does change something.
    assert [v.kind for v in variants(sin(X) ** 2 + cos(X) ** 2)] == ["simplify"]
    assert [v.kind for v in variants(Integer(5))] == []
    assert [v.kind for v in variants(Symbol("x") + 1)] == []


def test_variants_offer_the_numeric_expanded_and_factored_forms():
    numeric = variants(Rational(1, 3))
    assert [v.kind for v in numeric] == ["numeric"]
    assert numeric[0].expression == "0.333333333333333"
    assert numeric[0].latex                                      # typeset too

    expanded = variants((X + 1) ** 2)
    assert [v.kind for v in expanded] == ["expand"]
    assert expanded[0].expression == "x**2 + 2*x + 1"

    factored = variants(X ** 2 - 1)
    assert [v.kind for v in factored] == ["factor"]
    assert factored[0].expression == "(x - 1)*(x + 1)"


def test_variants_evaluate_unevaluated_forms():
    # The parser keeps `Integral` as typed; `doit()` is the extra form the card
    # offers, and there is no other candidate for x**3/3.
    closed = variants(Integral(X**2, X))
    assert [v.kind for v in closed] == ["doit"]
    assert closed[0].expression == "x**3/3"
    assert closed[0].latex

    # Even when sympy can only answer with special functions, the evaluated
    # form is still a row (the renderer is sympy's, not the plot's).
    special = variants(Integral(sin(X**2), X))
    assert [v.kind for v in special] == ["doit"]
    assert "fresnels" in special[0].expression
    assert special[0].latex


def test_variants_stop_at_their_degree_and_type_guards():
    # Expanding/ factoring this would be the hang the card exists not to cause.
    assert variants((X + 1) ** 13) == ()
    # solve() answers with a list, which has no expansion or factoring.
    assert variants([X, Y]) == ()
    assert variants(Matrix([[1, 2]])) == ()


def test_every_qml_viewmodel_reference_exists():
    """QML fails *silently* on a name the viewmodel does not have: the binding
    reads `undefined`, and `!undefined` is true — which is how a watermark test
    written against `calcVM.hasResult` (a property that never existed) kept the
    mark on screen behind a result instead of hiding it. This holds every
    `calcVM.`/`settingsVM.`/... reference in the QML to the real objects."""
    import re
    from pathlib import Path

    store = SettingsStore(temp_dir() / "config.yaml")
    store.load()
    viewmodel = MainViewModel(store)
    owners = {
        "vm": viewmodel,
        "calcVM": viewmodel.calculator,
        "varsVM": viewmodel.variables,
        "variablesModel": viewmodel.variables.model,
        "variablesFilter": viewmodel.variablesFilter,
        "historyVM": viewmodel.history,
        "historyFilter": viewmodel.historyFilter,
        "historyWindow": viewmodel.historyWindow,
        "logVM": viewmodel.log,
        "settingsVM": viewmodel.settings,
    }
    pattern = re.compile(r"\b(" + "|".join(owners) + r")\.([A-Za-z_][A-Za-z0-9_]*)")
    qml_root = Path(__file__).resolve().parents[1] / "qml"
    missing = {}
    for path in qml_root.rglob("*.qml"):
        for owner, prop in pattern.findall(path.read_text(encoding="utf-8")):
            if not hasattr(owners[owner], prop):
                missing.setdefault(f"{owner}.{prop}", []).append(path.name)
    assert missing == {}, missing


def test_the_watermark_setting_round_trips_and_reaches_the_calculator():
    """``resultWatermark`` is a writable setting that re-rolls the calculator's
    empty pane. The icon is the single-ink light/dark monogram selected by UI
    side, using the same text colours as the LaTeX watermark (never recoloured
    in Python); the random kind typesets at one fixed size, whatever the result
    size is set to; the pool validates and falls back."""
    store = SettingsStore(temp_dir() / "config.yaml")
    store.load()
    vm = MainViewModel(store)
    assert vm.settings.resultWatermark == "icon"

    # The icon files carry the LaTeX text ink themselves: the app chooses light
    # or dark artwork and must not substitute the LaTeX colour any more.
    icon_url = vm.calculator.watermarkSvgUrl
    assert icon_url.startswith("data:image/svg+xml")
    vm.set_latex_color("#ff0000")
    assert vm.calculator.watermarkSvgUrl == icon_url
    vm.calculator.setPlotTheme(True)
    dark_url = vm.calculator.watermarkSvgUrl
    assert dark_url.startswith("data:image/svg+xml")
    assert dark_url != icon_url
    vm.calculator.setPlotTheme(False)
    assert vm.calculator.watermarkSvgUrl == icon_url

    # The settings write reaches the calculator through the shared `changed`
    # signal, so the switch happens in the write itself, and the random pick's
    # artwork follows synchronously (the renderer answers on its own channel).
    vm.settings.resultWatermark = "random"
    assert vm.calculator.watermarkSvgUrl.startswith("data:image/svg+xml")
    width = vm.calculator.watermarkWidth
    height = vm.calculator.watermarkHeight
    assert width > 0 and height > 0
    # The mark is fixed-size: the result size setting does not touch it.
    vm.settings.latexSize = 96
    assert (vm.calculator.watermarkWidth, vm.calculator.watermarkHeight) == (
        width, height)
    vm.settings.resultWatermark = "icon"

    # The pool: the store drops blank entries and falls back to the shipped
    # list for non-list input; an unknown kind falls back to the icon.
    vm.settings.resultWatermarkPool = ["", r"e+1"]
    assert vm.settings.resultWatermarkPool == [r"e+1"]
    vm.settings.resultWatermarkPool = "nonsense"
    assert vm.settings.resultWatermarkPool == list(
        DEFAULTS["workspace"]["result_watermark_pool"])
    vm.settings.resultWatermark = "nonsense"
    assert vm.settings.resultWatermark == "icon"


def test_the_watermark_assets_are_one_solid_ink_per_ui_side():
    """The icon and the LaTeX watermark use the same solid theme ink."""
    import re

    icon_dir = Path(__file__).resolve().parents[1] / "icon"
    light = (icon_dir / "Symplify_mono_light.svg").read_text(encoding="utf-8")
    dark = (icon_dir / "Symplify_mono_dark.svg").read_text(encoding="utf-8")
    assert light != dark
    for markup, ink in ((light, "1b1b1b"), (dark, "ffffff")):
        # One copy of each unique path, all filled with the side's text ink.
        assert "Gradient" not in markup
        assert markup.count("<path ") == 3
        colours = set(re.findall(r"#([0-9a-fA-F]{6})", markup))
        assert colours == {ink}
        assert "#8d8d8d" not in markup  # the old placeholder


def test_a_failure_is_not_an_empty_pane_for_the_watermark():
    """A failure's prose *is* the result surface, so the empty-pane mark stays put.

    The page's emptiness rule has always been `resultText === "" && !isError`
    (the mark must not show behind an error). The viewmodel tested only
    `resultText`, so every failed calculation asked the renderer for the mark's
    artwork again — work the page then hid."""
    vm = new_vm()
    renders = []
    vm.calculator._latex_service.rendered.connect(
        lambda token, *_: renders.append(token))
    vm.settings.resultWatermark = "random"
    assert len(renders) == 1          # the rolled item of the empty pane
    url = vm.calculator.watermarkSvgUrl
    width, height = vm.calculator.watermarkWidth, vm.calculator.watermarkHeight
    assert width > 0 and height > 0

    vm.calculator.calculate("sin(")
    assert vm.calculator.isError
    assert len(renders) == 1, "a failure re-rendered the hidden watermark"
    assert (vm.calculator.watermarkSvgUrl, vm.calculator.watermarkWidth,
            vm.calculator.watermarkHeight) == (url, width, height)

    # A real empty visit shows the mark again, so it is rendered again.
    vm.calculator.clear_result()
    assert len(renders) == 2
    assert vm.calculator.watermarkWidth > 0


def test_calculator_exposes_rendered_variants_and_clears_them():
    vm = new_vm()
    vm.calculator.calculate("sqrt(2)")
    rows = vm.calculator.variants
    assert [row["kind"] for row in rows] == ["numeric"]
    assert rows[0]["expression"] == "1.41421356237310"
    assert rows[0]["latex"]
    assert rows[0]["latexUrl"].startswith("data:image/svg+xml")
    assert rows[0]["naturalWidth"] > 0

    # A theme/font change redraws the card's artwork, not only the main strip.
    first_url = rows[0]["latexUrl"]
    vm.calculator.set_latex_style(LatexStyle(size=48))
    assert vm.calculator.variants[0]["latexUrl"] != first_url

    # Errors and a cleared result have no forms.
    vm.calculator.calculate("bar(2)")
    assert vm.calculator.variants == []
    vm.calculator.calculate("x**2 - 1")
    assert [row["kind"] for row in vm.calculator.variants] == ["factor"]
    vm.calculator.clear_result()
    assert vm.calculator.variants == []


# --------------------------------------------------------------------------
# ViewModel invariants: a rejected write leaves no variable behind, but it does
# leave an error card (the input has to come back so a typo can be fixed)
# --------------------------------------------------------------------------

class DeferredBackend(QObject):
    """A backend that records requests and lets the test answer them.

    The same signals as `InlineBackend`/`ProcessBackend`, so the viewmodel's
    busy/timeout/cancel path can be exercised without a process or event loop.
    """

    finished = Signal(int, object)
    variantsReady = Signal(int, object)
    timedOut = Signal(int)
    failed = Signal(int, str)
    cancelled = Signal(int)
    timeout_seconds = 10.0

    def __init__(self):
        super().__init__()
        self.requests = []
        self.cancels = 0

    def submit(self, request_id, kind, payload, scope):
        self.requests.append((request_id, kind, payload, scope))

    def respond(self, request_id, result, rows=()):
        """Deliver a result and its optional rows through the real signals."""
        self.finished.emit(request_id, result)
        self.variantsReady.emit(request_id, rows)

    def cancel(self, *, notify=False):
        self.cancels += 1
        if notify and self.requests:
            self.cancelled.emit(self.requests[-1][0])

    def shutdown(self):
        pass


def new_vm(backend=None):
    """A root viewmodel over a throwaway settings store (temp dir, no Qt app)."""
    store = SettingsStore(temp_dir() / "config.yaml")
    store.load()
    return MainViewModel(store, calculation_backend=backend)


def test_print_writes_the_current_result_and_clears_with_it():
    vm = new_vm()
    vm.calculator.calculate("sin(x) + x**2/2")
    assert vm.calculator.resultSrepr
    assert vm.calculator.printSource == ""
    assert vm.calculator.printBusy is False
    assert any(row["id"] == "c99" for row in vm.calculator.printFormats)

    vm.calculator.printResult("c99")
    assert vm.calculator.printBusy is False
    assert vm.calculator.printError == ""
    assert "pow(x, 2)" in vm.calculator.printSource
    assert "sin(x)" in vm.calculator.printSource

    vm.calculator.printResult("python")
    assert "math.sin(x)" in vm.calculator.printSource

    vm.calculator.clear_result()
    assert vm.calculator.resultSrepr == ""
    assert vm.calculator.printSource == ""
    assert vm.calculator.printError == ""


def test_print_expression_generates_without_touching_calculator_state():
    vm = new_vm()
    assert vm.calculator.resultText == ""
    vm.calculator.convertExpression("sin(x) + x**2/2", "c99")
    assert vm.calculator.printBusy is False
    assert vm.calculator.printError == ""
    assert "pow(x, 2)" in vm.calculator.printSource
    assert vm.calculator.resultText == ""
    assert vm.history.count == 0


def test_print_expression_prints_markup_and_text():
    vm = new_vm()
    vm.calculator.convertExpression("sin(x)**2", "latex")
    assert vm.calculator.printError == ""
    assert "\\sin" in vm.calculator.printSource

    vm.calculator.convertExpression("sin(x)**2", "mathml-presentation")
    assert vm.calculator.printError == ""
    assert "<msup>" in vm.calculator.printSource

    vm.calculator.convertExpression("sin(x)**2", "unicode")
    assert vm.calculator.printError == ""
    assert "sin" in vm.calculator.printSource

    vm.calculator.convertExpression("sin(x)**2", "sstr")
    assert vm.calculator.printError == ""
    assert "sin(x)**2" in vm.calculator.printSource

    vm.calculator.convertExpression("sin(x)**2", "srepr")
    assert vm.calculator.printError == ""
    assert "sin(Symbol('x'))" in vm.calculator.printSource


def test_completions_use_the_store_scope_and_static_names():
    vm = new_vm()
    assert vm.variables.addVariable("alpha", "2") is True

    rows = vm.completions("al", 2, False)
    assert rows
    assert rows[0]["label"] == "alpha"
    assert rows[0]["kind"] == "variable"
    assert rows[0]["detail"] == "Integer"
    assert (rows[0]["replaceStart"], rows[0]["replaceEnd"]) == (0, 2)
    assert rows[0]["insertText"] == "alpha"

    # A static function is offered by name; the reader decides the call shape.
    sin = next(row for row in vm.completions("si", 2, False)
               if row["label"] == "sin")
    assert sin["insertText"] == "sin"
    assert sin["caretOffset"] == 3

    # An empty prefix is only the explicit Ctrl+Space path.
    assert vm.completions("", 0, False) == []
    assert vm.completions("", 0, True)


class _CompletionEditor(QObject):
    """The two things ``applyCompletion`` needs from a QML ``TextArea``."""

    def __init__(self, text):
        super().__init__()
        self.doc = QTextDocument()
        self.doc.setPlainText(text)
        self.selected = None
        self.setProperty("textDocument", self)

    def textDocument(self):
        return self.doc

    @Slot(int, int)
    def select(self, start, end):
        self.selected = (start, end)


def test_apply_completion_is_one_undo_step():
    vm = new_vm()
    editor = _CompletionEditor("si")
    vm.applyCompletion(editor, 0, 2, "sin()", 4)

    assert editor.doc.toPlainText() == "sin()"
    assert editor.selected == (4, 4)
    assert editor.doc.isUndoAvailable()
    editor.doc.undo()
    assert editor.doc.toPlainText() == "si"


def test_signature_help_comes_from_the_static_table():
    vm = new_vm()
    info = vm.signatureHelp("sin(0", 5)
    assert info["name"] == "sin"
    assert info["activeParameter"] == 0
    assert "arg" in info["html"]

    assert vm.signatureHelp("sin^2 x", 7) == {}
    assert vm.signatureHelp("foo(1)", 6) == {}


def test_hover_comes_from_the_static_tables():
    vm = new_vm()
    info = vm.hover("sin(0)", 1)
    assert info["name"] == "sin"
    assert info["kind"] == "function"
    assert info["signature"] == "sin(arg)"
    assert "sine function" in info["documentation"]

    # The pointer is on an argument, and then on an unknown name.
    assert vm.hover("sin(0)", 4) == {}
    assert vm.hover("foo(1)", 1) == {}


def test_print_draft_is_a_session_property():
    vm = new_vm()
    changes = []
    vm.printDraftChanged.connect(lambda: changes.append(vm.printDraft))
    assert vm.printDraft == ""
    vm.printDraft = "sin(x) + x**2/2"
    assert vm.printDraft == "sin(x) + x**2/2"
    assert changes == ["sin(x) + x**2/2"]


def test_print_expression_accepts_assignment_and_native_settings():
    vm = new_vm()
    vm.calculator.convertExpression(
        "sin(x)", "python", "", {"fully_qualified_modules": False}
    )
    assert vm.calculator.printError == ""
    assert "math." not in vm.calculator.printSource

    vm.calculator.convertExpression("sin(x)", "c99", "y")
    assert vm.calculator.printError == ""
    assert vm.calculator.printSource.startswith("y = ")


def test_print_refuses_a_busy_backend_without_cancelling_it():
    backend = DeferredBackend()
    vm = new_vm(backend)
    vm.calculator.calculate("x + 1")
    assert vm.calculator.backendBusy is True
    before = len(backend.requests)

    seen = []
    vm.calculator.warningOccurred.connect(
        lambda title, content: seen.append((title, content))
    )
    vm.calculator.printResult("c99")

    assert len(backend.requests) == before
    assert seen and seen[0][0] == "Backend busy"


def test_the_static_sympy_name_table_matches_the_runtime():
    import sympy

    from python.model.variable import sympy_callables
    from python.names import SYMPY_CALLABLES, SYMPY_CONSTANTS, SYMPY_VERSION

    assert SYMPY_VERSION == sympy.__version__
    assert set(SYMPY_CONSTANTS) == {"pi", "E", "I", "oo", "zoo", "nan",
                                    "GoldenRatio", "EulerGamma", "Catalan"}
    assert set(SYMPY_CALLABLES) == set(sympy_callables())


def test_the_static_signature_table_matches_the_runtime():
    import sympy

    from python.names import EXPRESSION_CALLABLES
    from python.signatures import (
        SIGNATURES,
        SYMPY_HELP_VERSION,
        generated_signatures,
    )

    assert SYMPY_HELP_VERSION == sympy.__version__
    expected = generated_signatures(
        {name: getattr(sympy, name) for name in EXPRESSION_CALLABLES}
    )
    actual = {name: spec.to_dict() for name, spec in SIGNATURES.items()}
    assert actual == expected


def test_the_static_doc_table_matches_the_runtime():
    import inspect

    import sympy

    from python.names import EXPRESSION_CALLABLES, SYMPY_CONSTANTS
    from python.symbol_docs import DOCS, SYMPY_DOCS_VERSION, summarize

    assert SYMPY_DOCS_VERSION == sympy.__version__
    expected = {}
    for name in sorted(set(SYMPY_CONSTANTS) | set(EXPRESSION_CALLABLES)):
        text = summarize(inspect.getdoc(getattr(sympy, name)) or "")
        if text:
            expected[name] = text
    assert DOCS == expected


def test_scope_for_sends_deltas_and_falls_back_to_snapshot():
    store = VariableStore()
    model = VariablesModel(None, backend=InlineBackend(), store=store)

    first = model.scope_for(0, None)
    assert isinstance(first, ScopeSnapshot)
    assert first.revision == 0

    assert model.commit_candidate(
        StoreEntryCandidate(
            name="a",
            srepr="Integer(5)",
            display="5",
            type_label="Integer",
            latex="a = 5",
        )
    )
    delta = model.scope_for(0, first.revision)
    assert isinstance(delta, ScopeDelta)
    assert (delta.base_revision, delta.revision) == (0, 1)
    assert [change.name for change in delta.changes] == ["a"]

    empty = model.scope_for(0, 1)
    assert isinstance(empty, ScopeDelta)
    assert empty.changes == ()

    replaced = model.scope_for(1, 1)
    assert isinstance(replaced, ScopeSnapshot)
    assert replaced.revision == 1


def test_variable_worker_uses_store_deltas_after_its_first_write():
    """The Variables worker reuses its own scope cache, not a full snapshot."""
    store = VariableStore()
    backend = _FakeVariablesBackend()
    model = VariablesModel(None, backend=backend, store=store)

    assert model.add("a", "1") is True
    first = backend.requests[0][3]
    assert isinstance(first, ScopeSnapshot)
    assert first.revision == 0

    request_id = backend.requests[0][0]
    backend.finished.emit(
        request_id,
        ResultView(
            request_id=request_id,
            expression="1",
            text="1",
            latex="",
            is_error=False,
            error_message="",
            hint="",
            variants=(),
            plot=(),
            scope_revision=0,
            profile_id="default",
            entry=StoreEntryCandidate(
                name="a",
                srepr="Integer(1)",
                display="1",
                type_label="Integer",
                latex="a = 1",
            ),
        ),
    )
    assert store.entry("a").display == "1"

    assert model.add("b", "2") is True
    second = backend.requests[1][3]
    assert isinstance(second, ScopeDelta)
    assert (second.base_revision, second.revision) == (0, 1)
    assert [change.name for change in second.changes] == ["a"]


def test_store_backed_rename_to_a_builtin_warns_about_the_new_name():
    """The Store's rename clears the entry's warning; the new name still warns.

    The legacy path always asked both ends; the store-backed path only emitted
    the old entry's warning, so renaming `a` to `pi` silently shadowed the
    constant.
    """
    store = VariableStore()
    assert store.commit(CommitRequest(store.revision, StoreEntryCandidate(
        name="a", srepr="Integer(1)", display="1", type_label="Integer",
        latex="a = 1",
    ))).ok
    model = VariablesModel(None, backend=InlineBackend(), store=store)
    warnings = []
    model.warningOccurred.connect(lambda name, body: warnings.append((name, body)))

    assert model.rename("a", "pi") is True
    assert warnings[-1][0] == "pi"
    assert "SymPy built-in" in warnings[-1][1]


def test_reserved_warning_is_derived_from_the_static_name_table():
    """The warning no longer depends on the persisted English sentence."""
    from python.names import reserved_name_kind
    from python.viewmodel.warnings import reserved_warning

    assert reserved_name_kind("pi") == "builtin"
    assert reserved_name_kind("x") == "plotting"
    assert reserved_name_kind("a") is None
    assert reserved_warning("pi", "builtin").startswith("pi is a SymPy built-in")
    assert reserved_warning("x", "plotting").startswith("x is a plotting variable")
    assert reserved_warning("a", "") == ""


def test_a_scope_error_retries_the_write_once_with_a_snapshot():
    """A worker whose scope cache drifted must not fail the user's edit.

    A gap/conflict is the worker's bookkeeping, not the expression: keep the
    draft, reset the sent revision, and retry the same request with a snapshot.
    """
    store = VariableStore()
    backend = _FakeVariablesBackend()
    model = VariablesModel(None, backend=backend, store=store)
    added = []
    model.variableAdded.connect(lambda name, ok: added.append((name, ok)))

    assert model.add("a", "1") is True
    request_id = backend.requests[0][0]
    assert isinstance(backend.requests[0][3], ScopeSnapshot)

    backend.finished.emit(
        request_id,
        ResultView(
            request_id=request_id,
            expression="1",
            text="",
            latex="",
            is_error=True,
            error_message="ScopeGapError: delta starts at 4, state is at 1",
            hint="",
            variants=(),
            plot=(),
            scope_revision=0,
            profile_id="default",
            error_kind="INTERNAL",
        ),
    )

    assert len(backend.requests) == 2
    retry_id, _, _, retry_scope = backend.requests[1]
    assert retry_id == request_id
    assert isinstance(retry_scope, ScopeSnapshot)
    assert store.entry("a") is None            # the failed attempt committed nothing

    backend.finished.emit(
        retry_id,
        ResultView(
            request_id=retry_id,
            expression="1",
            text="1",
            latex="",
            is_error=False,
            error_message="",
            hint="",
            variants=(),
            plot=(),
            scope_revision=0,
            profile_id="default",
            entry=StoreEntryCandidate(
                name="a",
                srepr="Integer(1)",
                display="1",
                type_label="Integer",
                latex="a = 1",
            ),
        ),
    )
    assert store.entry("a").display == "1"
    assert added == [("a", True)]


class RecordingInlineBackend(InlineBackend):
    """Inline backend that records the scope of every submitted request."""

    def __init__(self):
        super().__init__()
        self.scopes = []

    def submit(self, request_id, kind, payload, scope):
        self.scopes.append(scope)
        super().submit(request_id, kind, payload, scope)


def test_store_backed_variables_and_assignments_share_one_source():
    settings = SettingsStore(temp_dir() / "config.yaml")
    settings.load()
    store = VariableStore()

    calculation = RecordingInlineBackend()
    vm = MainViewModel(
        settings,
        calculation_backend=calculation,
        variables_backend=InlineBackend(),
        store_client=store,
    )
    model = vm.variables.model
    assert [model.nameAt(row) for row in range(model.rowCount())] == []

    assert vm.variables.addVariable("a", "2 + 3") is True
    assert model.nameAt(0) == "a"
    assert model.cellAt(0, 1) == "5"
    assert model.cellAt(0, 2) == "Integer"
    assert store.entry("a").display == "5"

    assert vm.variables.updateVariable("a", "7") is True
    assert model.cellAt(0, 1) == "7"
    assert store.entry("a").display == "7"

    assert vm.variables.renameVariable("a", "b") is True
    assert [model.nameAt(row) for row in range(model.rowCount())] == ["b"]
    assert store.entry("b").srepr == "Integer(7)"
    assert store.entry("a") is None

    assert vm.variables.deleteVariable("b") is True
    assert [model.nameAt(row) for row in range(model.rowCount())] == []
    assert store.entry("b") is None

    vm.calculator.calculateAssign("c", "=", "6")
    assert store.entry("c").display == "6"
    assert model.nameAt(0) == "c"
    vm.calculator.calculate("c + 1")
    assert vm.calculator.resultText == "7"
    assert isinstance(calculation.scopes[0], ScopeSnapshot)
    assert isinstance(calculation.scopes[1], ScopeDelta)
    assert calculation.scopes[1].base_revision == calculation.scopes[0].revision


def test_zen_mode_toggles_and_notifies():
    vm = new_vm()
    seen = []
    vm.zenModeChanged.connect(lambda: seen.append(vm.zenMode))
    assert vm.zenMode is False
    vm.toggleZen()
    assert vm.zenMode is True
    vm.setZenMode(True)                 # idempotent: no second signal
    vm.setZenMode(False)
    assert vm.zenMode is False
    assert seen == [True, False]

def test_latex_keycaps_render_and_follow_the_keyboard_style():
    vm = new_vm()
    revision = vm.keyboardRevision
    cap = vm.latexKeycap(r"\sqrt{x}", revision)
    assert cap["url"].startswith("data:image/svg+xml")
    assert cap["width"] > 0 and cap["height"] > 0
    # Same source + same revision is served from the cache, not re-rendered.
    assert vm.latexKeycap(r"\sqrt{x}", revision) is cap
    # The cache key is the exact source: one extra space is a new entry.
    assert vm.latexKeycap(r"\sqrt{x} ", revision) is not cap
    # Another key does not evict the first one.
    vm.latexKeycap(r"\pi", revision)
    assert vm.latexKeycap(r"\sqrt{x}", revision) is cap

    # The keyboard size is the keycap size: result-sized LaTeX must not
    # resize the keyboard, and a keyboard-size change must bust the cache.
    vm.settings.latexSize = 30
    assert vm.keyboardRevision == revision
    assert vm.latexKeycap(r"\sqrt{x}", revision) is cap
    vm.settings.keyboardSize = 24
    assert vm.keyboardRevision != revision
    bigger = vm.latexKeycap(r"\sqrt{x}", vm.keyboardRevision)
    assert bigger["width"] > cap["width"]
    assert bigger is not cap

    # A source ziamath refuses is reported as empty artwork, so QML can show
    # the plain label instead of a blank key.
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        assert vm.latexKeycap("\\notacommand{", vm.keyboardRevision)["url"] == ""


def test_switching_keyboard_layout_reloads_the_model():
    from python.keyboard_config import new_keyboard_file

    vm = new_vm()
    path = new_keyboard_file(Path(vm.settings.keyboardFolder))
    path.write_text(
        "tiny:\n"
        "  title: Tiny\n"
        "  grid:\n"
        "    - ['z']\n",
        encoding="utf-8",
    )

    vm.settings.keyboardLayout = path.name
    assert [tab["title"] for tab in vm.keyboardTabs] == ["Tiny"]

    path.write_text(
        "tiny2:\n"
        "  title: Tiny 2\n"
        "  grid:\n"
        "    - ['z']\n",
        encoding="utf-8",
    )
    vm.reloadKeyboardLayouts()
    assert [tab["title"] for tab in vm.keyboardTabs] == ["Tiny 2"]

    path.write_text("- broken\n", encoding="utf-8")
    vm.reloadKeyboardLayouts()
    assert vm.keyboardLoadError and path.name in vm.keyboardLoadError
    assert "Could not load" in vm.log.formattedLogs
    assert vm.keyboardTabs[0]["key"] == "basic"
    assert vm.keyboardLoadErrorShown is False
    vm.markKeyboardLoadErrorShown()
    assert vm.keyboardLoadErrorShown is True

    vm.settings.keyboardLayout = ""
    assert vm.keyboardLoadError == ""


def test_log_rich_text_waits_for_its_page():
    from python.viewmodel.log_viewmodel import LogViewModel

    log = LogViewModel()
    log.add_info("first", "Probe")
    assert "first" in log.formattedLogs
    assert log.richLogs == ""

    log.setDisplayActive(True)
    assert "first" in log.richLogs

    log.setDisplayActive(False)
    log.add_info("second", "Probe")
    assert "second" in log.formattedLogs
    assert "second" not in log.richLogs
    log.setDisplayActive(True)
    assert "second" in log.richLogs


def test_calculation_waits_for_the_backend_and_reports_busy():
    backend = DeferredBackend()
    vm = new_vm(backend)
    assert vm.calculator.backendStatus == "ready"

    vm.calculator.calculate("x + 1")
    request_id, kind, payload, _scope = backend.requests[-1]
    assert (kind, payload) == ("evaluate", "x + 1")
    assert vm.calculator.backendBusy is True
    assert vm.calculator.backendStatus == "calculating"

    result = Calculator().evaluate("x + 1", {})
    backend.respond(request_id, result, variants(result.value))
    assert vm.calculator.backendBusy is False
    assert vm.calculator.backendStatus == "ready"
    assert vm.calculator.resultText == "x + 1"
    assert vm.history.count == 1


def test_user_cancel_keeps_the_previous_result_and_does_not_add_history():
    backend = DeferredBackend()
    vm = new_vm(backend)

    vm.calculator.calculate("2 + 2")
    first_id = backend.requests[-1][0]
    result = Calculator().evaluate("2 + 2", {})
    backend.respond(first_id, result, variants(result.value))
    assert vm.calculator.resultText == "4"
    assert vm.history.count == 1

    vm.calculator.calculate("x + 1")
    assert vm.calculator.backendBusy is True
    vm.calculator.cancelCalculation()

    assert backend.cancels >= 1
    assert vm.calculator.backendBusy is False
    assert vm.calculator.backendStatus == "ready"
    assert vm.calculator.resultText == "4"
    assert vm.history.count == 1


def test_result_arrives_before_optional_variants_and_stale_variants_are_ignored():
    backend = DeferredBackend()
    vm = new_vm(backend)
    vm.calculator.calculate("sqrt(2)")
    request_id, kind, payload, _scope = backend.requests[-1]
    assert (kind, payload) == ("evaluate", "sqrt(2)")

    result = Calculator().evaluate("sqrt(2)", {})
    backend.finished.emit(request_id, result)
    assert vm.calculator.resultText == "sqrt(2)"
    assert vm.calculator.variants == []
    assert vm.calculator.backendBusy is False

    backend.variantsReady.emit(request_id, variants(result.value))
    assert [row["kind"] for row in vm.calculator.variants] == ["numeric"]
    assert vm.calculator.variants[0]["latexUrl"].startswith("data:image/svg+xml")

    # A new result invalidates the previous result's late optional work.
    vm.calculator.calculate("2 + 2")
    second_id = backend.requests[-1][0]
    second_result = Calculator().evaluate("2 + 2", {})
    backend.finished.emit(second_id, second_result)
    assert vm.calculator.resultText == "4"
    assert vm.calculator.variants == []
    backend.variantsReady.emit(request_id, variants(result.value))
    assert vm.calculator.variants == []
    assert vm.calculator.resultText == "4"


def test_a_result_listener_starting_a_new_calculation_keeps_the_new_plot_state():
    vm = new_vm()
    started = []

    def on_result():
        if not started:
            started.append(True)
            vm.calculator.calculate("2 + 2")

    vm.calculator.resultChanged.connect(on_result)
    vm.calculator.calculate("x**2")
    assert started
    assert vm.calculator.resultText == "4"
    assert vm.calculator.hasPlot is False


def test_a_renderer_request_renders_inline_and_reuses_its_cache():
    from python.viewmodel.latex_service import LatexRenderService

    service = LatexRenderService()
    rendered = []
    service.rendered.connect(
        lambda token, url, width, height: rendered.append(
            (token, url, width, height)
        )
    )
    style = LatexStyle()
    service.request("first", r"\sqrt{2}", style)
    assert len(rendered) == 1
    first_token, first_url, first_width, first_height = rendered[0]
    assert first_token == "first"
    assert first_url.startswith("data:image/svg+xml")
    assert first_width > 0 and first_height > 0

    service.request("second", r"\sqrt{2}", style)
    assert len(rendered) == 2
    second_token, second_url, second_width, second_height = rendered[1]
    assert second_token == "second"
    assert (second_url, second_width, second_height) == (
        first_url, first_width, first_height
    )
    service.shutdown()


def test_the_renderer_cache_stays_bounded():
    from python.viewmodel.latex_service import (
        MAX_CACHE_ENTRIES,
        LatexRenderService,
    )

    service = LatexRenderService()
    style = LatexStyle()
    for index in range(MAX_CACHE_ENTRIES + 4):
        service.request(f"cache-{index}", f"x + {index}", style)
    assert len(service._cache) == MAX_CACHE_ENTRIES
    service.shutdown()


def test_a_backend_timeout_becomes_a_failure_and_is_recorded():
    backend = DeferredBackend()
    vm = new_vm(backend)
    vm.calculator.calculate("solve(x**2 - 4, x)")
    request_id = backend.requests[-1][0]

    backend.timedOut.emit(request_id)
    assert vm.calculator.backendBusy is False
    assert vm.calculator.backendStatus == "timedout"
    assert vm.calculator.isError is True
    assert "timed out after 10 s" in vm.calculator.errorMessage
    assert vm.calculator.resultText == ""
    assert "timed out" in history_role(vm, 0, HistoryModel.ErrorRole)
    assert vm.history.count == 1


def test_a_timed_out_assignment_does_not_mark_the_variable_invalid():
    backend = DeferredBackend()
    vm = new_vm(backend)
    vm.calculator.calculateAssign("k", "=", "x +")
    backend.timedOut.emit(backend.requests[-1][0])

    assert vm.calculator.backendStatus == "timedout"
    assert vm.variables.model.count == 0
    assert "timed out" in history_role(vm, 0, HistoryModel.ErrorRole)


def test_backend_failure_keeps_existing_variables_history_and_log():
    backend = DeferredBackend()
    vm = new_vm(backend)
    vm.calculator.calculateAssign("x", "=", "2")
    first_id = backend.requests[-1][0]
    first_result = Calculator().assign(Assignment("x", "=", "2"), {})
    backend.finished.emit(first_id, first_result)
    assert vm.variables.model.cellAt(0, 1) == "2"
    assert vm.history.count == 1

    vm.calculator.calculateAssign("x", "=", "3")
    second_id = backend.requests[-1][0]
    backend.failed.emit(second_id, "worker died")

    assert vm.variables.model.count == 1
    assert vm.variables.model.cellAt(0, 0) == "x"
    assert vm.variables.model.cellAt(0, 1) == "2"
    assert vm.history.count == 2
    assert "backend failed" in history_role(vm, 0, HistoryModel.ErrorRole)
    assert "worker died" in vm.log.formattedLogs


def test_a_new_request_cancels_the_old_one_and_ignores_its_reply():
    backend = DeferredBackend()
    vm = new_vm(backend)
    vm.calculator.calculate("1 + 1")
    first = backend.requests[-1][0]
    vm.calculator.calculate("2 + 2")
    second = backend.requests[-1][0]
    assert backend.cancels >= 1

    first_result = Calculator().evaluate("1 + 1", {})
    backend.respond(first, first_result, variants(first_result.value))
    assert vm.calculator.backendBusy is True
    assert vm.calculator.resultText == ""

    second_result = Calculator().evaluate("2 + 2", {})
    backend.respond(second, second_result, variants(second_result.value))
    assert vm.calculator.resultText == "4"
    assert vm.calculator.backendStatus == "ready"


def test_clear_result_cancels_the_inflight_request():
    backend = DeferredBackend()
    vm = new_vm(backend)
    vm.calculator.calculate("1 + 1")
    request_id = backend.requests[-1][0]

    vm.calculator.clear_result()
    assert backend.cancels >= 1
    assert vm.calculator.backendBusy is False
    assert vm.calculator.backendStatus == "ready"

    result = Calculator().evaluate("1 + 1", {})
    backend.respond(request_id, result, variants(result.value))
    assert vm.calculator.resultText == ""


def test_rejected_assignment_adds_an_error_card_and_no_variable():
    vm = new_vm()
    vm.calculator.calculateAssign("1x", "=", "5")
    assert vm.calculator.isError is True
    assert "invalid variable name" in vm.calculator.errorMessage
    assert vm.variables.model.count == 0
    assert vm.history.count == 1
    assert history_role(vm, 0, HistoryModel.ErrorRole) != ""
    assert history_role(vm, 0, HistoryModel.ResultRole) == ""


def test_undefined_augmented_assignment_adds_an_error_card():
    vm = new_vm()
    vm.calculator.calculateAssign("x", "+=", "1")
    assert vm.calculator.isError is True
    assert vm.variables.model.count == 0
    assert vm.history.count == 1
    assert "is not defined" in history_role(vm, 0, HistoryModel.ErrorRole)


def test_failed_code_request_records_input_and_reason():
    vm = new_vm()
    vm.calculator.calculate("bar(2)")
    assert vm.history.count == 1
    assert history_role(vm, 0, HistoryModel.ExpressionRole) == "bar(2)"
    assert history_role(vm, 0, HistoryModel.ModeRole) == "Code"
    error = history_role(vm, 0, HistoryModel.ErrorRole)
    assert "unknown function 'bar'" in error
    assert "multiplication" in error  # the hint travels with the message


def test_failed_assign_card_can_be_sent_back():
    """The card keeps name/op/expression, so Recalculate can restore them."""
    vm = new_vm()
    vm.calculator.calculateAssign("y", "+=", "2z")
    assert vm.history.count == 1
    assert history_role(vm, 0, HistoryModel.ModeRole) == "Assign"
    assert history_role(vm, 0, HistoryModel.NameRole) == "y"
    assert history_role(vm, 0, HistoryModel.OpRole) == "+="
    assert history_role(vm, 0, HistoryModel.ExpressionRole) == "2z"
    assert history_role(vm, 0, HistoryModel.ErrorRole) != ""


def test_successful_assignment_writes_history_and_variable():
    vm = new_vm()
    vm.calculator.calculateAssign("y", "=", "3")
    vm.calculator.calculateAssign("y", "+=", "1")
    assert vm.history.count == 2
    assert vm.variables.model.count == 1
    assert vm.variables.model.cellAt(0, 0) == "y"
    assert vm.variables.model.cellAt(0, 1) == "4"
    assert vm.variables.model.cellAt(0, 2) == "Integer"
    assert history_role(vm, 0, HistoryModel.ErrorRole) == ""
    assert history_role(vm, 0, HistoryModel.ResultRole) == "4"


def test_unparsable_value_is_kept_as_an_invalid_entry():
    vm = new_vm()
    vm.calculator.calculateAssign("k", "=", "x +")
    assert vm.calculator.isError is True
    assert vm.variables.model.count == 1
    assert vm.variables.model.cellAt(0, 2) == "Invalid"
    assert vm.history.count == 1
    assert history_role(vm, 0, HistoryModel.ErrorRole) != ""


def test_code_mode_still_selects_and_reports():
    vm = new_vm()
    vm.calculator.calculate("2 + 2")
    assert vm.calculator.resultText == "4"
    assert vm.calculator.isError is False
    assert vm.history.count == 1


# --------------------------------------------------------------------------
# The variables table's inline edit path (also a write route)
#
# NOTE: keep the viewmodel in a variable. Chaining a PySide6 Property off a
# temporary (`MainViewModel().variables.model`) hands back the Property
# descriptor instead of the model on the Python side; the metaobject path QML
# uses is unaffected.
# --------------------------------------------------------------------------

def test_inline_edit_parses_and_saves():
    vm = new_vm()
    model = vm.variables.model
    model.save("a", Integer(1))
    assert model.setData(model.index(0, 1), "a + 1") is True
    assert model.cellAt(0, 1) == "2"
    assert model.cellAt(0, 2) == "Integer"


def test_inline_edit_failure_keeps_the_raw_input():
    vm = new_vm()
    model = vm.variables.model
    model.save("a", Integer(1))
    assert model.setData(model.index(0, 1), "x +") is True
    assert model.cellAt(0, 1) == "x +"
    assert model.cellAt(0, 2) == "Invalid"


def test_inline_rename():
    vm = new_vm()
    model = vm.variables.model
    model.save("a", Integer(1))
    assert model.setData(model.index(0, 0), "b") is True
    assert model.cellAt(0, 0) == "b"
    assert model.setData(model.index(0, 0), "1x") is False
    assert model.cellAt(0, 0) == "b"


class _FakeVariablesBackend(QObject):
    finished = Signal(int, object)
    timedOut = Signal(int)
    failed = Signal(int, str)
    cancelled = Signal(int)

    def __init__(self):
        super().__init__()
        self.requests = []
        self.shutdowns = 0
        self.cancels = 0

    def shutdown(self):
        self.shutdowns += 1

    def submit(self, request_id, kind, payload, scope):
        self.requests.append((request_id, kind, payload, scope))

    def cancel(self, *, notify=False):
        self.cancels += 1
        if notify and self.requests:
            self.cancelled.emit(self.requests[-1][0])


def test_details_pending_lookup_follows_the_filter_proxy():
    from python.viewmodel.log_viewmodel import LogViewModel
    from python.viewmodel.search import VariablesFilterModel
    from python.viewmodel.variables_viewmodel import VariablesViewModel

    backend = _FakeVariablesBackend()
    viewmodel = VariablesViewModel(VariableManager(), LogViewModel(), backend=backend)
    proxy = VariablesFilterModel()
    proxy.setSourceModel(viewmodel.model)
    viewmodel.attach_filter(proxy)
    viewmodel.model.save("a", Integer(1))

    assert viewmodel.isPending(0) is False
    assert viewmodel.updateVariable("a", "2") is True
    assert viewmodel.isPending(0) is True
    assert proxy.cellAt(0, 1) == "2"
    assert viewmodel.cancelPending() is True
    assert viewmodel.isPending(0) is False
    assert proxy.cellAt(0, 2) == "Invalid"


def test_variables_viewmodel_busy_tracks_the_worker_queue():
    from python.viewmodel.log_viewmodel import LogViewModel
    from python.viewmodel.variables_viewmodel import VariablesViewModel

    backend = _FakeVariablesBackend()
    viewmodel = VariablesViewModel(VariableManager(), LogViewModel(), backend=backend)
    seen = []
    viewmodel.busyChanged.connect(lambda: seen.append(viewmodel.busy))

    assert viewmodel.busy is False
    assert viewmodel.addVariable("a", "2") is True
    assert viewmodel.busy is True
    request_id = backend.requests[0][0]
    backend.finished.emit(request_id, Success("2", Integer(2), "2"))
    assert viewmodel.busy is False
    assert seen == [True, False]


def test_pending_variable_update_shows_the_typed_text_and_abort_keeps_it_invalid():
    backend = _FakeVariablesBackend()
    manager = VariableManager()
    model = VariablesModel(manager, backend=backend)
    model.save("a", Integer(1))

    assert model.is_busy() is False
    assert model.update("a", "2") is True
    assert model.is_busy() is True
    assert model.is_pending("a") is True
    # The draft is visible, but the manager still holds the committed value.
    assert model.cellAt(0, 1) == "2"
    assert manager.get("a") == Integer(1)

    assert model.cancel_active() is True
    assert backend.cancels == 1
    assert model.is_busy() is False
    assert model.is_pending("a") is False
    assert model.cellAt(0, 1) == "2"
    assert model.cellAt(0, 2) == "Invalid"
    assert manager.get("a") is None


def test_store_backed_pending_abort_keeps_an_invalid_entry():
    store = VariableStore()
    assert store.commit(CommitRequest(0, StoreEntryCandidate(
        name="a", srepr="Integer(1)", display="1",
        type_label="Integer", latex="a = 1"))).ok
    backend = _FakeVariablesBackend()
    model = VariablesModel(None, backend=backend, store=store)

    assert model.update("a", "2") is True
    assert model.is_pending("a") is True
    assert model.cellAt(0, 1) == "2"
    assert model.cancel_active() is True
    assert model.cellAt(0, 1) == "2"
    assert model.cellAt(0, 2) == "Invalid"
    entry = store.entry("a")
    assert entry is not None and entry.valid is False and entry.display == "2"


def test_a_store_conflict_reloads_the_authoritative_snapshot():
    store = VariableStore()
    backend = _FakeVariablesBackend()
    model = VariablesModel(None, backend=backend, store=store)

    # Another writer advanced the Store while the model still thought revision 0.
    assert store.commit(CommitRequest(0, StoreEntryCandidate(
        name="x", srepr="Integer(1)", display="1",
        type_label="Integer", latex="x = 1"))).ok

    assert model.commit_candidate(StoreEntryCandidate(
        name="a", srepr="Integer(5)", display="5",
        type_label="Integer", latex="a = 5")) is False
    assert model.rowCount() == 1
    assert model.nameAt(0) == "x"
    assert model.cellAt(0, 1) == "1"
    assert store.entry("a") is None


def test_store_backed_timeout_keeps_the_old_value():
    store = VariableStore()
    assert store.commit(CommitRequest(0, StoreEntryCandidate(
        name="x", srepr="Integer(1)", display="1",
        type_label="Integer", latex="x = 1"))).ok
    backend = _FakeVariablesBackend()
    model = VariablesModel(None, backend=backend, store=store)

    assert model.update("x", "2") is True
    request_id = backend.requests[-1][0]
    backend.timedOut.emit(request_id)

    assert model.cellAt(0, 1) == "1"
    entry = store.entry("x")
    assert entry is not None and entry.display == "1"


def test_a_newer_pending_edit_wins_over_the_running_answer():
    backend = _FakeVariablesBackend()
    manager = VariableManager()
    model = VariablesModel(manager, backend=backend)
    model.save("a", Integer(1))

    assert model.update("a", "2") is True
    first_id = backend.requests[0][0]
    assert model.update("a", "3") is True
    assert model.cellAt(0, 1) == "3"
    assert len(backend.requests) == 1              # only the first is running

    backend.finished.emit(first_id, Success("2", Integer(2), "2"))
    assert model.cellAt(0, 1) == "3"               # stale answer is ignored
    assert len(backend.requests) == 2              # the newer draft now runs
    second_id = backend.requests[1][0]
    backend.finished.emit(second_id, Success("3", Integer(3), "3"))
    assert model.cellAt(0, 1) == "3"
    assert model.cellAt(0, 2) == "Integer"
    assert manager.get("a") == Integer(3)


def test_abort_uses_the_latest_draft_and_drops_same_name_queue():
    backend = _FakeVariablesBackend()
    manager = VariableManager()
    model = VariablesModel(manager, backend=backend)
    model.save("a", Integer(1))

    assert model.update("a", "2") is True
    assert model.update("a", "3") is True
    assert model.cancel_active() is True

    assert model.cellAt(0, 1) == "3"
    assert model.cellAt(0, 2) == "Invalid"
    assert len(backend.requests) == 1              # the queued "3" was dropped


def test_variable_writes_queue_through_the_backend():
    """The app's Variables path is a worker queue, not an in-process eval.

    One request is in flight at a time, an add exists only after its answer,
    and a failure keeps the raw input (update) or creates no row (add).
    """
    backend = _FakeVariablesBackend()
    manager = VariableManager()
    model = VariablesModel(manager, backend=backend)
    added = []
    model.variableAdded.connect(lambda name, ok: added.append((name, ok)))

    assert model.add("a", "2") is True
    assert model.rowCount() == 0                 # the worker has not answered
    request_id, kind, payload, scope = backend.requests[0]
    assert kind == "variable"
    assert payload.target == "a" and payload.expression == "2"
    backend.finished.emit(request_id, Success("2", Integer(2), "2"))
    assert model.rowCount() == 1 and model.cellAt(0, 1) == "2"
    assert added == [("a", True)]

    # Queue: update first, add b waits; a syntax failure keeps the raw input.
    assert model.update("a", "x +") is True
    assert model.add("b", "3") is True
    assert len(backend.requests) == 2
    update_id = backend.requests[1][0]
    backend.finished.emit(update_id, Failure("x +", ErrorKind.SYNTAX, "syntax"))
    assert model.cellAt(0, 1) == "x +" and model.cellAt(0, 2) == "Invalid"
    assert len(backend.requests) == 3
    add_id = backend.requests[2][0]
    backend.finished.emit(add_id, Success("3", Integer(3), "3"))
    assert model.rowCount() == 2 and model.cellAt(1, 0) == "b"

    # A timed-out add creates nothing and reports the failure.
    assert model.add("c", "bad +") is True
    timeout_id = backend.requests[3][0]
    backend.timedOut.emit(timeout_id)
    assert model.rowCount() == 2
    assert added[-1] == ("c", False)


def test_a_late_variable_answer_does_not_recreate_a_deleted_name():
    backend = _FakeVariablesBackend()
    manager = VariableManager()
    model = VariablesModel(manager, backend=backend)
    model.save("a", Integer(1))
    assert model.update("a", "2") is True
    request_id = backend.requests[0][0]
    assert model.remove("a") is True
    backend.finished.emit(request_id, Success("2", Integer(2), "2"))
    assert manager.exists("a") is False
    assert model.rowCount() == 0


def test_main_view_model_hands_variables_its_backend():
    store = SettingsStore(temp_dir() / "config.yaml")
    store.load()
    backend = _FakeVariablesBackend()
    vm = MainViewModel(store, variables_backend=backend)
    assert vm.variables.addVariable("a", "2") is True
    assert backend.requests[0][1] == "variable"


def test_variables_worker_shutdown_tolerates_a_deleted_qtimer():
    """Closing while the Variables page is active may run after Qt deleted the timer.

    `ProcessBackend.shutdown` is reached twice in that path: once from
    `aboutToQuit` and once from `VariablesPage.onDestruction`. The QTimer child
    can already be gone by the second call; it must not raise.
    """
    from python.viewmodel.calculation_backend import ProcessBackend

    class DeletedTimer:
        def stop(self) -> None:
            raise RuntimeError(
                "libshiboken: Internal C++ object (PySide6.QtCore.QTimer) "
                "already deleted."
            )

        def start(self) -> None:
            raise RuntimeError(
                "libshiboken: Internal C++ object (PySide6.QtCore.QTimer) "
                "already deleted."
            )

    backend = ProcessBackend()
    backend._poll_timer = DeletedTimer()
    backend.shutdown()
    backend.shutdown()


def test_variables_worker_is_lazy_and_stops_when_idle():
    from python.viewmodel.log_viewmodel import LogViewModel
    from python.viewmodel.variables_viewmodel import VariablesViewModel

    backend = _FakeVariablesBackend()
    viewmodel = VariablesViewModel(VariableManager(), LogViewModel(), backend=backend)
    assert backend.requests == []                 # construction starts nothing

    # The first write is what starts the worker; it is not a page-open warm-up.
    assert viewmodel.addVariable("a", "2") is True
    assert backend.requests
    viewmodel.stopBackendIfIdle()
    assert backend.shutdowns == 0

    # Once the answer landed and the queue is empty, leaving the page frees it.
    request_id = backend.requests[0][0]
    backend.finished.emit(request_id, Success("2", Integer(2), "2"))
    viewmodel.stopBackendIfIdle()
    assert backend.shutdowns == 1


def test_a_variable_update_timeout_keeps_the_previous_value():
    """A worker timeout is not a statement about the expression: keep the value."""
    backend = _FakeVariablesBackend()
    manager = VariableManager()
    model = VariablesModel(manager, backend=backend)
    model.save("a", Integer(1))

    assert model.update("a", "2") is True
    request_id = backend.requests[0][0]
    backend.timedOut.emit(request_id)

    assert model.cellAt(0, 1) == "1"
    assert model.cellAt(0, 2) == "Integer"
    assert manager.get("a") == Integer(1)


def test_a_variable_update_transport_failure_keeps_the_previous_value():
    backend = _FakeVariablesBackend()
    manager = VariableManager()
    model = VariablesModel(manager, backend=backend)
    model.save("a", Integer(1))

    assert model.update("a", "2") is True
    request_id = backend.requests[0][0]
    backend.failed.emit(request_id, "worker died")

    assert model.cellAt(0, 1) == "1"
    assert manager.get("a") == Integer(1)


def test_pending_adds_are_not_reused_as_unique_names():
    from python.viewmodel.log_viewmodel import LogViewModel
    from python.viewmodel.variables_viewmodel import VariablesViewModel

    backend = _FakeVariablesBackend()
    viewmodel = VariablesViewModel(VariableManager(), LogViewModel(), backend=backend)
    assert viewmodel.addVariable("var_1", "0") is True
    assert viewmodel.generateUniqueName() == "var_2"


# --------------------------------------------------------------------------
# Search filters (the pages' search boxes)
# --------------------------------------------------------------------------

def variable_filter():
    """A filter over three variables: alpha = 1, beta = 2, radius = 1/3."""
    manager = VariableManager()
    source = VariablesModel(manager)
    for name, value in [("alpha", Integer(1)), ("beta", Integer(2)),
                        ("radius", Rational(1, 3))]:
        source.save(name, value)
    model = VariablesFilterModel()
    model.setSourceModel(source)
    return model, source


def names(model):
    return [model.nameAt(row) for row in range(model.rowCount())]


def test_search_mode_order_matches_the_ui():
    """The combo boxes pass their index straight through, so order is a contract."""
    assert [m.name for m in VariableSearchMode] == ["FUZZY", "NAME", "VALUE", "TYPE"]
    assert [m.name for m in HistorySearchMode] == ["FUZZY", "EXPRESSION", "RESULT"]


def test_variable_filter_empty_query_shows_everything():
    model, _ = variable_filter()
    assert names(model) == ["alpha", "beta", "radius"]
    model.searchText = "zzz"
    assert names(model) == []
    model.searchText = ""
    assert names(model) == ["alpha", "beta", "radius"]


def test_variable_filter_is_case_insensitive():
    model, _ = variable_filter()
    model.searchText = "ALP"
    assert names(model) == ["alpha"]


def test_variable_filter_modes():
    model, _ = variable_filter()
    model.searchText = "2"
    assert names(model) == ["beta"]                  # fuzzy: value only
    model.searchMode = VariableSearchMode.NAME.value
    assert names(model) == []                        # no name holds 2
    model.searchMode = VariableSearchMode.VALUE.value
    assert names(model) == ["beta"]
    model.searchMode = VariableSearchMode.TYPE.value
    model.searchText = "rat"
    assert names(model) == ["radius"]                # Rational
    model.searchMode = VariableSearchMode.FUZZY.value
    assert names(model) == ["radius"]


def test_history_is_bounded_and_evicts_the_oldest_entry():
    """A long stress session must not keep every rendered SVG forever."""
    history = HistoryModel()
    history.MAX_HISTORY_ENTRIES = 3
    sizes = []
    history.countChanged.connect(lambda: sizes.append(history.count))
    for index in range(5):
        history.add_item(f"e{index}", f"r{index}")
    assert history.count == 3
    assert sizes == [1, 2, 3, 3, 3]
    assert [history.data(history.index(row, 0), HistoryModel.ExpressionRole)
            for row in range(3)] == ["e4", "e3", "e2"]


def test_history_persists_durable_entries_and_restores_order():
    path = temp_dir() / "history.json"
    history = HistoryModel(path=path)
    history.add_item(
        "x + 1", "x + 1", mode="Code", latex="x+1",
        canonical_input="x + 1",
    )
    history.add_item(
        "a", "4", mode="Assign", name="a", op="=", latex="a=4",
        canonical_input="a = 4",
    )
    history.add_item("bad(", "", mode="Code", error="syntax", latex="")

    restored = HistoryModel(path=path)
    assert restored.load_error == ""
    assert restored.count == 3
    rows = {
        restored.data(restored.index(row, 0), HistoryModel.ExpressionRole): row
        for row in range(restored.count)
    }
    assert rows == {"bad(": 0, "a": 1, "x + 1": 2}
    error_row = rows["bad("]
    assert restored.data(restored.index(error_row, 0), HistoryModel.ErrorRole) == "syntax"
    assign_row = rows["a"]
    assert restored.data(restored.index(assign_row, 0), HistoryModel.ModeRole) == "Assign"
    assert restored.data(restored.index(assign_row, 0), HistoryModel.NameRole) == "a"
    assert restored.data(restored.index(assign_row, 0), HistoryModel.ResultRole) == "4"
    assert restored.data(
        restored.index(assign_row, 0), HistoryModel.CanonicalInputRole
    ) == "a = 4"
    assert restored.data(restored.index(assign_row, 0), HistoryModel.TimeRole) != ""

    # Clear is durable too: a restart must not bring the entries back.
    restored.clear()
    assert HistoryModel(path=path).count == 0


def test_a_corrupt_history_file_is_set_aside():
    path = temp_dir() / "history.json"
    path.write_text("{ not json", encoding="utf-8")
    history = HistoryModel(path=path)
    assert history.count == 0
    assert "history not loaded" in history.load_error
    assert not path.exists()
    assert path.with_suffix(".json.corrupt").exists()


def test_count_is_a_notifying_property():
    """QML binds to `count` reactively; it must announce every size change so a
    Clear button / empty-state text re-evaluates without a page rebuild."""
    history = HistoryModel()
    h_sizes = []
    history.countChanged.connect(lambda: h_sizes.append(history.count))
    history.add_item("x + 1", "x + 1")
    history.clear()
    assert h_sizes == [1, 0]

    variables = VariablesModel(VariableManager())
    v_sizes = []
    variables.countChanged.connect(lambda: v_sizes.append(variables.count))
    variables.save("x", Integer(1))
    variables.remove("x")
    assert v_sizes == [1, 0]


def test_brackets_take_a_layer_from_their_nesting_depth():
    """A pair shares a colour, and each level of nesting steps the layer."""
    assert [(start, layer) for start, _, layer in spans("(a[b{c}])")] == [
        (0, 0), (2, 1), (4, 2), (6, 2), (7, 1), (8, 0),
    ]


def test_brackets_cycle_through_the_palette():
    """Past the last colour the layers wrap, so deep nesting still alternates."""
    assert [layer for _, _, layer in spans("((((((x))))))")] == [0, 1, 2, 3, 4, 5, 5, 4, 3, 2, 1, 0]


def test_brackets_without_a_partner_are_errors_and_shift_nothing():
    """A stray bracket gets no layer — and must not take one from its neighbours."""
    assert spans(")[x]") == [(0, 1, None), (1, 1, 0), (3, 1, 0)]
    assert spans("(a") == [(0, 1, None)]          # never closed
    assert spans("a)b") == [(1, 1, None)]         # never opened


def test_brackets_reach_across_lines():
    """An expression may be typed over several lines; the pair still matches."""
    assert spans("(a\nb)") == [(0, 1, 0), (4, 1, 0)]


def test_bracket_markup_escapes_the_expression_around_the_spans():
    """The result feeds a rich-text `Text`, so the rest of the line is escaped."""
    assert to_rich_text("a < b & (c)") == (
        'a &lt; b &amp; '
        '<span style="color:#ff6b6b;">(</span>c<span style="color:#ff6b6b;">)</span>'
    )
    assert to_rich_text("") == ""


def test_lexer_covers_the_expression_with_tokens():
    assert [(token.start, token.length, token.kind) for token in tokenize("2*x + 1")] == [
        (0, 1, TokenKind.NUMBER),
        (1, 1, TokenKind.OPERATOR),
        (2, 1, TokenKind.NAME),
        (3, 1, TokenKind.SPACE),
        (4, 1, TokenKind.OPERATOR),
        (5, 1, TokenKind.SPACE),
        (6, 1, TokenKind.NUMBER),
    ]


def test_lexer_takes_the_longest_operator():
    """`**` must not lex as two `*`, or the colouring would split a power."""
    assert [(token.length, token.kind) for token in tokenize("a**b")] == [
        (1, TokenKind.NAME),
        (2, TokenKind.OPERATOR),
        (1, TokenKind.NAME),
    ]
    assert [(token.length, token.kind) for token in tokenize("a^b")] == [
        (1, TokenKind.NAME),
        (1, TokenKind.OPERATOR),
        (1, TokenKind.NAME),
    ]
    assert [(token.length, token.kind) for token in tokenize("x!")] == [
        (1, TokenKind.NAME),
        (1, TokenKind.OPERATOR),
    ]


def test_a_disabled_factorial_makes_a_standalone_bang_unknown():
    """`!` is only this language's factorial operator while the switch is on.

    `!=` is Python's operator in either policy, so it must stay one — the
    longest-match rule already tries it first.
    """
    off = policy_from_options({**default_options(), "factorial_notation": False})
    assert [(token.start, token.kind) for token in tokenize("x!", None, off)] == [
        (0, TokenKind.NAME),
        (1, TokenKind.UNKNOWN),
    ]
    assert [(token.start, token.kind) for token in tokenize("x!=1", None, off)] == [
        (0, TokenKind.NAME),
        (1, TokenKind.OPERATOR),
        (3, TokenKind.NUMBER),
    ]
    assert tokenize("x!", None, off)[1].invalid is False   # unknown, not juxtaposed


def test_a_disabled_implicit_multiplication_marks_the_right_operand():
    """The right-hand side of a juxtaposition is where the missing `*` goes.

    Every spelling SymPy's `implicit_multiplication` accepts and Python's own
    grammar rejects: a number then a name/number/bracket, and a closing bracket
    then the same. `sin(x)` is a Python call and stays untouched, and so does
    `sin x`, which belongs to `implicit_application`.
    """
    off = policy_from_options({**default_options(), "implicit_multiplication": False})

    def invalid_at(text: str) -> list[str]:
        return [
            text[token.start:token.start + token.length]
            for token in tokenize(text, None, off)
            if token.invalid
        ]

    assert invalid_at("2x") == ["x"]
    assert invalid_at("2 x") == ["x"]          # whitespace is not an operator
    assert invalid_at("2pi") == ["pi"]
    assert invalid_at("2 3") == ["3"]
    assert invalid_at("2(x+1)") == ["("]
    assert invalid_at("(x+1)(x-1)") == ["("]
    assert invalid_at("f(x)y") == ["y"]
    assert invalid_at("sin(x)") == []
    assert invalid_at("sin x") == []           # implicit_application's business
    assert invalid_at("2*x") == []
    assert invalid_at("(x+1)*x") == []
    # Python subscripts are accepted by this language, so they are not a
    # missing `*`: only a paren counts after a number or a closing bracket.
    assert invalid_at("2[0]") == []
    assert invalid_at("Matrix([1, 2])[0]") == []

    # The kind survives: a stored variable is still a VARIABLE for a quick fix,
    # and only the painted span says the spelling is unusable.
    tokens = tokenize("2x", {"x": Integer(1)}, off)
    assert tokens[1].kind is TokenKind.VARIABLE and tokens[1].invalid
    assert [(span.start, span.style) for span in code_spans("2x", None, off)] == [
        (0, Style.NUMBER),
        (1, Style.UNKNOWN),
    ]
    assert [span.style for span in code_spans("2x")] == [Style.NUMBER]  # free name


def test_a_string_is_one_token_and_its_contents_are_data():
    """`Symbol("x!")` is a supported call, so its argument is not source.

    Before this, the `!` inside the quotes was a token and a disabled
    factorial painted it as an error, and bracket pairing coloured `(` inside
    the string as an unclosed bracket.
    """
    off = policy_from_options({**default_options(), "factorial_notation": False})
    tokens = tokenize('Symbol("x!")', None, off)
    assert [token.kind for token in tokens] == [
        TokenKind.CALLABLE,
        TokenKind.BRACKET,
        TokenKind.STRING,
        TokenKind.BRACKET,
    ]
    assert tokens[2].invalid is False
    assert [span.style for span in code_spans('Symbol("x!")', None, off)] == [
        Style.CALLABLE,
        Style.BRACKET,
        Style.STRING,
        Style.BRACKET,
    ]
    assert "#ff0000" not in to_rich_text('Symbol("x!")', None, None, None, off)

    assert string_ranges('Symbol("x!")') == [(7, 11)]

    # Brackets inside a string are not paired with anything outside it.
    marked = [(span.start, span.style, span.layer)
              for span in code_spans('Symbol("(")')]
    assert (6, Style.BRACKET, 0) in marked          # the call's own paren
    assert (10, Style.BRACKET, 0) in marked         # its closer
    assert all(start != 8 for start, _, _ in marked)  # the `(` inside the string


def test_an_unterminated_string_is_reported_as_invalid():
    token = tokenize('Symbol("x)')[2]
    assert token.kind is TokenKind.STRING and token.invalid
    assert (7, Style.UNKNOWN) in [
        (span.start, span.style) for span in code_spans('Symbol("x)')
    ]


def test_an_unmatched_bracket_uses_vscodes_unexpected_colour():
    """`editorBracketHighlight.unexpectedBracket.foreground`, not `unknown`.

    VS Code's registry states `#ff1212` for every theme kind, so that is the
    fallback; a theme that names its own wins through `Style.UNMATCHED`.
    """
    assert '<span style="color:#ff1212;">)</span>' in to_rich_text("a)b")
    assert '<span style="color:#abcdef;">)</span>' in to_rich_text(
        "a)b", styles={Style.UNMATCHED: "#abcdef"}
    )
    # The two kinds of wrong are independently addressable.
    off = policy_from_options({**default_options(), "factorial_notation": False})
    assert '<span style="color:#012345;">!</span>' in to_rich_text(
        "a!",
        styles={Style.UNKNOWN: "#012345", Style.UNMATCHED: "#abcdef"},
        policy=off,
    )


def test_an_invalid_bracket_juxtaposition_beats_the_bracket_rainbow():
    """Two producers, one paint: the bracket's layer would otherwise win.

    The highlighter applies spans in order, so a rainbow bracket at the same
    position as the invalid token erases the error. `spans` therefore drops the
    bracket span at an invalid position.
    """
    off = policy_from_options({**default_options(), "implicit_multiplication": False})
    assert (3, Style.UNKNOWN, None) in [
        (span.start, span.style, span.layer) for span in code_spans("(1)(2)", None, off)
    ]
    assert (3, Style.BRACKET, 0) in [
        (span.start, span.style, span.layer) for span in code_spans("(1)(2)")
    ]
    assert '<span style="color:#ff0000;">x</span>' in to_rich_text(
        "2x", None, None, None, off
    )


def test_bracket_pair_at_follows_the_caret_across_nesting():
    """The active-pair box: the bracket before the caret is tried first."""
    assert pair_at("f(x)", 2) == (1, 3)      # after the opening
    assert pair_at("f(x)", 3) == (1, 3)      # before the closing
    assert pair_at("f(x)", 4) == (1, 3)      # after the closing
    assert pair_at("((x))", 1) == (0, 4)     # after the outer opening
    assert pair_at("((x))", 2) == (1, 3)     # after the inner opening
    assert pair_at("((x))", 4) == (1, 3)     # after the inner closing
    assert pair_at("((x))", 5) == (0, 4)     # after the outer closing
    assert pair_at("([x])", 1) == (0, 4)     # nesting across bracket kinds
    assert pair_at("([)]", 1) is None        # interleaved is not a pair
    assert pair_at("(x", 0) is None
    assert pair_at("x)", 2) is None
    assert pair_at("", 0) is None

    # A bracket inside a quoted literal is data: masking removes it.
    assert pair_at(mask_strings('Symbol("(")'), 8) is None
    assert pair_at(mask_strings('Symbol("(")'), 6) == (6, 10)


def test_indent_rainbow_splits_each_line_into_levels():
    assert indent_spans("x") == []
    assert indent_spans("    x") == [(0, 4, 0)]
    assert indent_spans("        x") == [(0, 4, 0), (4, 4, 1)]
    assert indent_spans("    a\n        b") == [
        (0, 4, 0),
        (6, 4, 0),
        (10, 4, 1),
    ]
    assert indent_spans("\t\tx") == [(0, 1, 0), (1, 1, 1)]
    assert indent_spans("   x") == [(0, 3, 0)]      # a short hand-typed level
    assert indent_spans("    \nx") == [(0, 4, 0)]   # whitespace-only line keeps its level
    assert indent_spans("        \nx") == [(0, 4, 0), (4, 4, 1)]


def test_editor_pairs_brackets_and_steps_over_the_closer():
    """One contiguous answer per key, so the view can apply it in one edit."""
    assert edit_apply("", 0, 0, "(") == Edit(0, 0, "()", 1, 1)
    assert edit_apply("x", 1, 1, "[") == Edit(1, 1, "[]", 2, 2)
    # The closer is already there: move the caret, do not insert a second one.
    assert edit_apply("()", 1, 1, ")") == Edit(1, 1, "", 2, 2)
    assert edit_apply("(x)", 1, 1, ")") is None        # not the next character
    assert edit_apply("", 0, 0, ")") is None           # a lone closer is plain text
    assert edit_apply("x", 1, 1, "*") is None          # every other character


def test_editor_wraps_a_selection_instead_of_replacing_it():
    assert edit_apply("x+1", 0, 3, "(") == Edit(0, 3, "(x+1)", 1, 4)
    assert edit_apply("x+1", 0, 3, '"') == Edit(0, 3, '"x+1"', 1, 4)


def test_editor_deletes_an_empty_pair_with_backspace():
    assert edit_apply("()", 1, 1, "backspace") == Edit(0, 2, "", 0, 0)
    assert edit_apply('""', 1, 1, "backspace") == Edit(0, 2, "", 0, 0)
    assert edit_apply("(x)", 1, 1, "backspace") is None
    assert edit_apply("x", 1, 1, "backspace") is None
    assert edit_apply("(x)", 1, 2, "backspace") is None  # a selection is the control's


def test_editor_backspace_removes_one_indentation_level():
    """The other half of Tab: leading whitespace goes back a tab stop at a time."""
    assert edit_apply("    x", 4, 4, "backspace") == Edit(0, 4, "", 0, 0)
    assert edit_apply("        x", 8, 8, "backspace") == Edit(4, 8, "", 4, 4)
    assert edit_apply("      x", 6, 6, "backspace") == Edit(4, 6, "", 4, 4)
    assert edit_apply("     x", 5, 5, "backspace") == Edit(4, 5, "", 4, 4)
    assert edit_apply("   x", 3, 3, "backspace") == Edit(0, 3, "", 0, 0)
    assert edit_apply("\t\tx", 2, 2, "backspace") == Edit(1, 2, "", 1, 1)
    assert edit_apply("    ", 4, 4, "backspace") == Edit(0, 4, "", 0, 0)
    assert edit_apply("x", 1, 1, "backspace") is None


def test_editor_treats_string_contents_as_data():
    """Inside `Symbol("...")` a bracket is text, not a pair."""
    assert edit_apply('Symbol("x")', 9, 9, "(") == Edit(9, 9, "(", 10, 10)
    # The closing quote is already next: step over it instead of doubling it.
    assert edit_apply('Symbol("x")', 9, 9, '"') == Edit(9, 9, "", 10, 10)
    # Mid-string, with no quote next, one quote is a literal character.
    assert edit_apply('Symbol("xy")', 9, 9, '"') == Edit(9, 9, '"', 10, 10)
    # A quote after the opening quote closes the pair rather than nesting.
    assert edit_apply('""', 1, 1, '"') == Edit(1, 1, "", 2, 2)
    # An unterminated literal's end is still inside it: one quote closes it.
    assert edit_apply('"abc', 4, 4, '"') == Edit(4, 4, '"', 5, 5)


def test_editor_indents_and_outdents_the_touched_lines():
    assert edit_apply("x", 0, 0, "tab") == Edit(0, 0, "    ", 4, 4)
    assert edit_apply("a\nbb", 0, 4, "tab") == Edit(
        0, 4, "    a\n    bb", 0, 12
    )
    assert edit_apply("    a\n    bb", 0, 12, "outdent") == Edit(
        0, 12, "a\nbb", 0, 4
    )
    # A selection ending exactly at a line start does not touch that line, and
    # a selection starting at a line start grows to include its new indent.
    assert edit_apply("a\nb", 0, 2, "tab") == Edit(
        0, 1, "    a", 0, 6
    )
    assert edit_apply("a", 0, 0, "outdent") is None    # nothing to remove


def test_editor_keeps_the_indent_on_return_and_opens_a_block():
    assert edit_apply("x+1", 3, 3, "return") == Edit(3, 3, "\n", 4, 4)
    assert edit_apply("    x", 5, 5, "return") == Edit(5, 5, "\n    ", 10, 10)
    assert edit_apply("f(", 2, 2, "return") == Edit(2, 2, "\n    ", 7, 7)
    # Between a pair: the caret lands on the indented middle line.
    assert edit_apply("f()", 2, 2, "return") == Edit(
        2, 2, "\n    \n", 7, 7
    )
    assert edit_apply("f( )", 2, 2, "return") == Edit(2, 2, "\n    ", 7, 7)


def _names(text, scope=None):
    """The name-ish tokens of ``text`` as ``{source: kind}``."""
    wanted = (TokenKind.NAME, TokenKind.VARIABLE, TokenKind.CALLABLE, TokenKind.CONSTANT)
    return {
        text[token.start:token.start + token.length]: token.kind
        for token in tokenize(text, scope)
        if token.kind in wanted
    }


def test_lexer_resolves_names_against_the_scope():
    """A stored variable, a SymPy constant, a callable and a free symbol are
    four different colours — resolved in the order the parser resolves them."""
    assert _names("x + pi + sin(y)", {"x": Integer(1)}) == {
        "x": TokenKind.VARIABLE,
        "pi": TokenKind.CONSTANT,
        "sin": TokenKind.CALLABLE,
        "y": TokenKind.NAME,
    }


def test_lexer_follows_python_identifier_rules():
    """`λ` is a name, `²` is not part of one — the rule the parser tokenizes by."""
    assert [(token.kind, token.length) for token in tokenize("λ + x²")] == [
        (TokenKind.NAME, 1),
        (TokenKind.SPACE, 1),
        (TokenKind.OPERATOR, 1),
        (TokenKind.SPACE, 1),
        (TokenKind.NAME, 1),
        (TokenKind.UNKNOWN, 1),
    ]


def test_code_spans_merge_names_brackets_and_lexer_styles():
    """One span list for both renderers, brackets sitting on top of the text.

    A free symbol contributes nothing (its style is the control's own ink), and
    so does whitespace — but the operator is classified, and whether it gets
    painted is the palette's decision, not this function's.
    """
    assert [(span.start, span.style, span.layer) for span in code_spans("(1 + x)")] == [
        (0, Style.BRACKET, 0),
        (1, Style.NUMBER, None),
        (3, Style.OPERATOR, None),
        (6, Style.BRACKET, 0),
    ]


def test_code_markup_paints_the_merged_spans():
    """The read-only renderer paints exactly what the highlighter would."""
    assert to_rich_text("(1)") == (
        '<span style="color:#ff6b6b;">(</span>'
        "1"
        '<span style="color:#ff6b6b;">)</span>'
    )


def test_a_supplied_palette_paints_the_kinds():
    """The classification is always there; the colours are the caller's to set,
    which is what lets a themed palette (or Pygments) come later."""
    assert to_rich_text("(1)", styles={Style.NUMBER: "#123456"}) == (
        '<span style="color:#ff6b6b;">(</span>'
        '<span style="color:#123456;">1</span>'
        '<span style="color:#ff6b6b;">)</span>'
    )


def test_every_theme_family_answers_for_both_sides():
    """A family that cannot answer for one theme would leave the code bare the
    moment the UI flips — which is the whole point of pairing them."""
    for family, label in FAMILIES:
        for dark in (True, False):
            styles, brackets = theme(family, dark)
            side = "dark" if dark else "light"
            assert styles, f"{family} ({label}) has no {side} palette"
            assert all(color.startswith("#") for color in styles.values())
            assert all(color.startswith("#") for color in brackets), family


def test_a_theme_family_colours_the_kinds():
    """Spot checks against the extracted data. Dark+ numbers are its #b5cea8 —
    the same colour that theme gives its own `numberLiteral` semantic token —
    and Atom One Light names a keyword colour its sibling does not."""
    one_dark, _ = theme("one", True)
    assert one_dark[Style.NUMBER] == "#d19a66"
    assert one_dark[Style.CALLABLE] == "#61afef"
    assert one_dark[Style.VARIABLE] == "#e06c75"
    one_light, _ = theme("one", False)
    assert one_light[Style.KEYWORD] == "#a626a4"
    assert one_light[Style.OPERATOR] == "#383a42"    # the theme leaves operators at ink

    default, _ = theme("default", True)
    assert default[Style.NUMBER] == "#b5cea8"
    assert default[Style.CALLABLE] == "#dcdcaa"

    solarized, _ = theme("solarized", True)
    assert solarized[Style.CONSTANT] == "#b58900"


def test_a_family_that_names_its_own_bracket_colours_keeps_them():
    """Solarized brings its own editorBracketHighlight; its light half does not,
    and that half then follows VS Code the same way the rest of them do."""
    _, dark = theme("solarized", True)
    assert dark == ("#cdcdcd", "#b58900", "#d33682")
    _, light = theme("solarized", False)
    assert light == VSCODE_BRACKET_COLORS["light"]


def test_an_unknown_family_falls_back_instead_of_raising():
    """A config file can name a family this build does not have."""
    styles, brackets = theme("not-a-family", True)
    assert styles == DEFAULT_STYLES
    assert brackets == VSCODE_BRACKET_COLORS["dark"]


def test_the_family_reaches_the_renderer():
    """A kind the palette mentions is painted; one it omits is left alone."""
    dark, _ = theme("default", True)
    assert '<span style="color:#b5cea8;">1</span>' in to_rich_text("1", styles=dark)
    assert "<span" not in to_rich_text("x", styles=dark)        # a free symbol
    # Catppuccin names no `invalid`, so an unknown token stays the control's own.
    styles, brackets = theme("catppuccin", True)
    assert color_for(CodeSpan(0, 1, Style.UNKNOWN, None), styles, brackets) is None


class StubTextDocument(QObject):
    """What a QML ``TextArea.textDocument`` stands in for.

    The highlighter needs an object whose ``textDocument()`` hands back the
    ``QTextDocument`` the item edits; a ``QQuickTextDocument`` cannot be built
    from Python.
    """

    def __init__(self, text):
        super().__init__()
        self.doc = QTextDocument()
        self.doc.setPlainText(text)

    def textDocument(self):
        return self.doc

    def colors(self):
        """The colours painted on the first block, in text order."""
        return [entry.format.foreground().color().name()
                for entry in self.doc.firstBlock().layout().formats()]


def test_attaching_the_colouring_paints_the_named_family():
    """The path the app actually takes: the page hands over its document, the
    settings name the family, and the document comes back coloured.

    This is the seam the palette tests cannot see, and it is the one that broke:
    the slot read the settings through the wrong object, so every call raised
    inside QML, every input stayed uncoloured, and the suite stayed green.
    """
    store = SettingsStore(temp_dir() / "config.yaml")
    store.load()
    store.set("workspace.code_theme", "solarized")
    vm = MainViewModel(store)

    target = StubTextDocument("(1)")
    vm.attachCodeHighlighting(target, True)

    # Read the colours back off the document itself: the brackets take Solarized's
    # first bracket colour and the number its `constant.numeric`.
    colors = target.colors()
    assert "#cdcdcd" in colors, colors          # the bracketed pair
    assert "#d33682" in colors, colors          # the digit


def test_lexical_diagnostics_are_wave_underlined():
    """A lexical error is a wave underline, not just a foreground colour.

    The formats are read off the QTextDocument the highlighter actually paints;
    the pure rules are covered by tests.test_diagnostics. The two cases here
    exercise different producers: an invalid juxtaposition token and an
    unmatched bracket.
    """
    store = SettingsStore(temp_dir() / "config.yaml")
    store.load()
    store.set("parser.implicit_multiplication", False)
    vm = MainViewModel(store)

    target = StubTextDocument("2x")
    vm.attachCodeHighlighting(target, True)
    ranges = target.doc.firstBlock().layout().formats()
    waves = [
        entry for entry in ranges
        if entry.format.underlineStyle() == QTextCharFormat.WaveUnderline
    ]
    assert [(entry.start, entry.length) for entry in waves] == [(0, 2)], [
        (entry.start, entry.length) for entry in ranges
    ]  # one diagnostic covers both operands
    assert all(
        entry.format.foreground().color().name() == QColor(ERROR_COLOR).name()
        and entry.format.underlineColor().name() == QColor(ERROR_COLOR).name()
        for entry in waves
    )

    store = SettingsStore(temp_dir() / "config.yaml")
    store.load()
    vm = MainViewModel(store)
    target = StubTextDocument("a)b")
    vm.attachCodeHighlighting(target, True)
    ranges = target.doc.firstBlock().layout().formats()
    assert any(
        entry.start == 1
        and entry.length == 1
        and entry.format.underlineStyle() == QTextCharFormat.WaveUnderline
        for entry in ranges
    ), [(entry.start, entry.length) for entry in ranges]


def test_a_failure_points_at_the_text_that_failed():
    """Semantic failures carry the user's own characters, not just a message.

    The parser reports names, never offsets, so the model finds the spelling it
    read: the call rather than an earlier bare name, the attribute after its
    dot, and the value field (not the `name op value` request) for an
    assignment.
    """
    calculator = Calculator()

    unknown = calculator.evaluate("1 + foo(2)")
    assert isinstance(unknown, Failure)
    assert (
        unknown.kind, unknown.code, unknown.source,
        unknown.start, unknown.length,
    ) == (
        ErrorKind.UNKNOWN_NAME, ERROR_UNKNOWN_FUNCTION, "1 + foo(2)", 4, 3,
    )

    # `foo` is also a free symbol here; the span is the call, not the first
    # spelling of the name.
    repeated = calculator.evaluate("foo + foo(2)")
    assert (repeated.start, repeated.length) == (6, 3)

    # A rejected method points at the name after its dot.
    attribute = calculator.evaluate("foo + x.nope()")
    assert isinstance(attribute, Failure)
    assert (attribute.code, attribute.start, attribute.length) == (
        ERROR_UNSAFE_ATTRIBUTE, 8, 4,
    )

    # Leading whitespace is part of the editor's text, so offsets include it.
    padded = calculator.evaluate("   foo(2)")
    assert (padded.source, padded.start) == ("   foo(2)", 3)

    assigned = calculator.assign(Assignment("y", "=", "1 + foo(2)"))
    assert isinstance(assigned, Failure)
    assert assigned.expression == "y = 1 + foo(2)"
    assert (assigned.source, assigned.start, assigned.length) == (
        "1 + foo(2)", 4, 3,
    )

    view = result_view(assigned, 3)
    assert (
        view.error_code, view.error_source, view.error_start, view.error_length,
    ) == (ERROR_UNKNOWN_FUNCTION, "1 + foo(2)", 4, 3)


def test_diagnostic_marks_hide_during_a_calculation():
    """A running calculation removes the squiggles until it finishes."""
    store = SettingsStore(temp_dir() / "config.yaml")
    store.load()
    store.set("parser.implicit_multiplication", False)
    vm = MainViewModel(store)
    target = StubTextDocument("2x")
    vm.attachCodeHighlighting(target, True)

    def waves():
        return [
            (entry.start, entry.length)
            for entry in target.doc.firstBlock().layout().formats()
            if entry.format.underlineStyle() == QTextCharFormat.WaveUnderline
        ]

    assert waves() == [(0, 2)]
    vm.calculator._set_backend_state(True, "calculating")
    assert waves() == []
    vm.calculator._set_backend_state(False, "ready")
    assert waves() == [(0, 2)]


def test_a_failed_call_is_wave_underlined_until_the_text_changes():
    """The worker's failure reaches the editor as a red wave, and stops short of
    an edited line or a replaced result."""
    store = SettingsStore(temp_dir() / "config.yaml")
    store.load()
    vm = MainViewModel(store)
    target = StubTextDocument("foo(2)")
    vm.attachCodeHighlighting(target, True)

    def marks():
        return [
            (entry.start, entry.length)
            for entry in target.doc.firstBlock().layout().formats()
            if entry.format.underlineStyle() == QTextCharFormat.WaveUnderline
            and entry.format.underlineColor().name() == QColor(ERROR_COLOR).name()
        ]

    vm.calculator.calculate("foo(2)")
    assert "unknown function" in vm.calculator.errorMessage
    assert marks() == [(0, 3)]

    target.doc.setPlainText("foo(3)")
    assert marks() == []        # the reader edited the text the span described

    target.doc.setPlainText("foo(2)")
    vm.calculator.calculate("1 + 1")
    assert marks() == []        # a success replaced the failure


def test_hover_text_explains_semantic_and_lexical_diagnostics():
    """The pointer card prefers the mark's message over a name's documentation."""
    store = SettingsStore(temp_dir() / "config.yaml")
    store.load()
    vm = MainViewModel(store)
    vm.calculator.calculate("foo(2)")
    semantic = vm.hover("foo(2)", 0)
    assert semantic["kind"] == "diagnostic", semantic
    assert semantic["severity"] == "error", semantic
    assert semantic["code"] == ERROR_UNKNOWN_FUNCTION, semantic
    assert "unknown function" in semantic["message"], semantic
    # The `(` after the span is not part of the mark.
    assert vm.hover("foo(2)", 3) == {}
    # A healthy name still gets its documentation when no diagnostic covers it.
    function = vm.hover("sin(0)", 1)
    assert function["kind"] == "function", function
    assert function["name"] == "sin", function

    store = SettingsStore(temp_dir() / "config.yaml")
    store.load()
    store.set("parser.implicit_multiplication", False)
    lexical = MainViewModel(store).hover("2x", 1)
    assert lexical["kind"] == "diagnostic", lexical
    assert lexical["code"] == "implicit-multiplication", lexical
    assert "'*'" in lexical["message"], lexical


def test_hover_text_shows_a_variable_display_value():
    store = SettingsStore(temp_dir() / "config.yaml")
    store.load()
    vm = MainViewModel(store, initial_variables={"answer": 42})
    card = vm.hover("answer + 1", 0)
    assert card["kind"] == "variable", card
    assert card["name"] == "answer", card
    assert "Stored variable of type" in card["documentation"], card
    assert card["value"] == "42", card


def test_a_live_theme_change_recolours_attached_highlighters():
    """Switching the theme from Settings navigates away and rebuilds the page;
    an OS scheme change does not. The attached highlighter must be recoloured
    in place, or the input keeps the old palette while the rest flips."""
    store = SettingsStore(temp_dir() / "config.yaml")
    store.load()
    vm = MainViewModel(store)

    target = StubTextDocument("(1)")
    vm.attachCodeHighlighting(target, False)
    light = target.colors()
    assert len(vm._code_highlighters) == 1

    vm.refreshCodeHighlighting(True)
    dark = target.colors()
    assert light and dark and light != dark, (light, dark)


def test_the_print_preview_colours_generated_code():
    """The Printing page's document takes the Pygments path, not the expression
    lexer: `int` is a target type, and its comment uses the theme's comment
    colour rather than ordinary ink."""
    store = SettingsStore(temp_dir() / "config.yaml")
    store.load()
    vm = MainViewModel(store)

    target = StubTextDocument("int x = 1; // note")
    vm.attachCodeSyntaxHighlighting(target, "c99", True)
    assert len(vm._syntax_highlighters) == 1

    colors = target.colors()
    assert "#c678dd" in colors, colors       # One Dark storage.type
    assert "#d19a66" in colors, colors       # One Dark number
    assert "#5c6370" in colors, colors       # One Dark comment

    vm.refreshCodeHighlighting(False)
    assert target.colors() != colors


def test_the_print_preview_colours_markup_and_text():
    """LaTeX commands, XML tags and Python-style call names are not left as ink."""
    store = SettingsStore(temp_dir() / "config.yaml")
    store.load()
    vm = MainViewModel(store)

    for format_id, text, expected in (
        ("latex", r"\frac{x}{2}", "#c678dd"),          # keyword (TeX command)
        ("mathml-content", "<apply/>", "#e06c75"),      # tag
        ("srepr", "sin(Symbol('x'))", "#61afef"),       # callable
        ("sstr", "sin(x)**2", "#61afef"),               # callable
    ):
        target = StubTextDocument(text)
        vm.attachCodeSyntaxHighlighting(target, format_id, True)
        colors = target.colors()
        assert expected in colors, (format_id, colors)


def test_the_print_preview_can_switch_to_smtlib():
    """The result names its format; the attached document must move grammar
    without being rebuilt (the page still has the same TextEdit)."""
    store = SettingsStore(temp_dir() / "config.yaml")
    store.load()
    vm = MainViewModel(store)

    target = StubTextDocument("int x = 1;")
    vm.attachCodeSyntaxHighlighting(target, "c99", True)
    # What QML gives `setCodeSyntaxLanguage`: the editor, whose textDocument
    # property is the wrapper the highlighter was attached through.
    target.setProperty("textDocument", target)
    target.doc.setPlainText("(set-logic QF_LIA)")
    vm.setCodeSyntaxLanguage(target, "smtlib")

    colors = target.colors()
    # `set-logic` is a Keyword; the SMT-LIB uppercase logic is a sort/type.
    assert "#c678dd" in colors, colors
    assert "#e5c07b" in colors, colors


def test_a_family_with_no_bracket_colours_follows_vscode():
    """A family that names no bracket colours still colourises brackets.

    Atom One is the default family and carries no ``editorBracketHighlight``, so
    following the code theme means VS Code's *registered defaults* for the kind —
    which is what VS Code itself does there — rather than a palette of our own.
    The seam must also not raise, because the highlighter recomputes *before*
    ``rehighlight()``: an exception there leaves the document painted with the
    previous text's formats and kills every later refresh (typing, pasting, a
    theme switch), which is exactly how the app lost its bracket colours and its
    highlighting at once.
    """
    store = SettingsStore(temp_dir() / "config.yaml")
    store.load()
    assert store.get("workspace.code_theme") == "one"      # the default family
    assert store.get("workspace.bracket_mode") == "theme"
    vm = MainViewModel(store)

    target = StubTextDocument("((1))")
    vm.attachCodeHighlighting(target, True)

    expected = VSCODE_BRACKET_COLORS["dark"]
    colors = target.colors()
    # Both ends of a pair share a colour, and the nesting steps the layer.
    assert colors[:2] == [expected[0], expected[1]], colors
    assert colors[-2:] == [expected[1], expected[0]], colors


def test_the_renderers_still_supply_a_palette_that_is_passed_none():
    """``color_for`` keeps a last-resort palette for a caller that passes none.

    ``theme()`` always answers with colours now (the family's own, or VS Code's
    defaults), so this is the seam a *direct* caller can still fall through — and
    reading an empty sequence as "a palette of zero colours" is the
    ZeroDivisionError that took the whole refresh path down with it."""
    styles, brackets = theme("one", True)
    assert brackets == VSCODE_BRACKET_COLORS["dark"]
    assert color_for(CodeSpan(0, 1, Style.BRACKET, 0), styles, ()) == DEFAULT_COLORS[0]
    assert DEFAULT_COLORS[0] in to_rich_text("(a)", styles=styles, bracket_colors=())


def test_a_custom_bracket_list_overrides_the_theme_and_keeps_only_what_it_can_use():
    """The setting's two modes, and what happens to a list that is half-typed."""
    vm = new_vm()
    assert parse_colors(" #FF0000 , nope, #00ff00 ,") == ("#ff0000", "#00ff00")

    # Following the code theme is the default; the family names none, so this is
    # VS Code's dark set.
    assert VSCODE_BRACKET_COLORS["dark"][0] in vm.highlighted("()", True)

    vm.settings.bracketMode = "custom"
    vm.settings.bracketColors = "#FF0000, nope, #00ff00"
    # The store normalises what it keeps, so the field shows what will be painted.
    assert vm.settings.bracketColors == "#ff0000,#00ff00"

    painted = vm.highlighted("(())", True)
    assert "#ff0000" in painted and "#00ff00" in painted
    assert VSCODE_BRACKET_COLORS["dark"][0] not in painted

    # A list that keeps nothing is repaired to the default palette — the same
    # rainbow `color_for` falls back to — so Custom never silently turns into
    # "follow the theme", and the field shows what is painted.
    vm.settings.bracketColors = "junk"
    assert vm.settings.bracketColors == ",".join(DEFAULT_COLORS)
    painted = vm.highlighted("(())", True)
    assert DEFAULT_COLORS[0] in painted and DEFAULT_COLORS[1] in painted
    assert VSCODE_BRACKET_COLORS["dark"][0] not in painted


def test_the_code_theme_setting_is_written_and_remembered():
    """The settings page's radio group writes this key, and reading it back is
    what the next page build colours from."""
    store = SettingsStore(temp_dir() / "config.yaml")
    store.load()
    vm = MainViewModel(store)
    settings = vm.settings
    assert settings.codeTheme == DEFAULTS["workspace"]["code_theme"]
    settings.codeTheme = "solarized"
    assert settings.codeTheme == "solarized"
    assert store.get("workspace.code_theme") == "solarized"


def test_every_family_carries_a_surface_for_both_sides():
    """The code box is painted in the family's own ``editor.background`` and text
    the palette leaves unpainted in its ``editor.foreground``, so a family that
    could not answer would leave a plainly UI-coloured box around themed code.

    Answering with ``""`` is allowed and meaningful — High Contrast Light states
    neither — which is why a consumer reads it as "no opinion", not as a value."""
    for family, label in FAMILIES:
        for dark in (True, False):
            background, ink, placeholder = surface(family, dark)
            assert isinstance(background, str), (family, label)
            assert isinstance(ink, str), (family, label)
            assert isinstance(placeholder, str), (family, label)
    assert surface("one", True) == ("#282c34", "#abb2bf", "#7a7c80")     # VSCode's derivation
    assert surface("solarized", False) == ("#fdf6e3", "#657b83", "#8f9b9a")   # the theme's own
    assert surface("highcontrast", False) == ("", "", "")    # nothing to say
    assert surface("not-a-family", True) == ("", "", "")


def test_the_highlighted_markup_survives_a_name():
    """The read-only labels' renderer, on an expression that *has* a name.

    `to_rich_text` takes the scope as a mapping, while the highlighter takes the
    provider so it can ask again on each keystroke. Handing the provider to both is
    the bug this holds down: the lexer then evaluates `name in <bound method>` and
    raises inside the QML binding. An expression of digits and brackets never
    reaches that lookup, which is exactly why the History cards looked right while
    every label holding a name was blank.
    """
    store = SettingsStore(temp_dir() / "config.yaml")
    store.load()
    vm = MainViewModel(store)
    markup = vm.highlighted("sin(x) + pi", True)          # callable, name, constant
    assert "<span" in markup, markup


def test_the_markup_cache_follows_the_scope_and_the_palette():
    """The memo in `MainViewModel` must not outlive what it was computed against.

    A cell's label is re-evaluated on every resize frame, so the markup is cached;
    the two things it depends on are the variable scope (a stored name is painted
    as a variable, a free one is not) and the code palette. Both invalidate it.
    """
    vm = new_vm()
    free = vm.highlighted("alpha", True)
    assert vm.highlighted("alpha", True) == free       # memo hit
    vm.variables.addVariable("alpha", "2")
    bound = vm.highlighted("alpha", True)
    assert bound != free                               # scope revision
    assert vm.highlighted("alpha", True) == bound      # memo hit again

    vm.settings.codeTheme = "solarized"
    assert vm.highlighted("alpha", True) != bound      # palette invalidated


def test_the_settings_viewmodel_hands_qml_the_surface():
    """What the page binds to: ``codeSurface(dark)`` is the map ``CodeSurface.qml``
    paints from. The argument is the *active* theme, as it is for the highlighter."""
    store = SettingsStore(temp_dir() / "config.yaml")
    store.load()
    vm = MainViewModel(store)
    settings = vm.settings
    settings.codeTheme = "solarized"
    assert settings.codeSurface(True) == {
        "background": "#002b36", "ink": "#839496", "placeholder": "#627a7d"}
    assert settings.codeSurface(False) == {
        "background": "#fdf6e3", "ink": "#657b83", "placeholder": "#8f9b9a"}


def test_variable_filter_reacts_to_later_writes():
    """An active query must hide a new non-matching row and drop matches on edit."""
    model, source = variable_filter()
    model.searchText = "alp"
    assert names(model) == ["alpha"]
    source.save("alphabet", Integer(0))              # matches -> appears
    assert names(model) == ["alpha", "alphabet"]
    source.save("gamma", Integer(0))                 # no match -> stays hidden
    assert names(model) == ["alpha", "alphabet"]
    assert source.count == 5
    source.save("alpha", Integer(9))                 # still matches -> stays
    assert names(model) == ["alpha", "alphabet"]
    model.searchText = "9"
    assert names(model) == ["alpha"]
    source.save("alpha", Integer(1))                 # stops matching -> dropped
    assert names(model) == []


def test_variable_filter_picks_up_removals_while_filtered():
    model, source = variable_filter()
    model.searchText = "a"
    assert names(model) == ["alpha", "beta", "radius"]
    source.remove("beta")
    assert names(model) == ["alpha", "radius"]


def history_filter():
    """A filter over an ok entry, an assignment and an error entry."""
    source = HistoryModel()
    source.add_item("x + 1", "x + 1", "Code", latex="x + 1")
    source.add_item("9", "9", "Assign", latex="9", name="y", op="=")
    source.add_item("bar(2)", "", "Code", error="unknown function 'bar'")
    model = HistoryFilterModel()
    model.setSourceModel(source)
    return model, source


def expressions(model):
    return [model.data(model.index(row, 0), HistoryModel.ExpressionRole)
            for row in range(model.rowCount())]


def test_history_filter_modes():
    model, _ = history_filter()
    assert expressions(model) == ["bar(2)", "9", "x + 1"]   # newest first

    # Expression mode searches the input line as the card renders it, so an
    # assignment is one whole `name op expression` statement and its name is
    # reachable through it (no separate name mode).
    model.searchMode = HistorySearchMode.EXPRESSION.value
    model.searchText = "y ="
    assert expressions(model) == ["9"]
    model.searchText = "y"
    assert expressions(model) == ["9"]
    model.searchText = "x + 1"
    assert expressions(model) == ["x + 1"]
    model.searchText = "unknown"                # a failure is not an expression
    assert expressions(model) == []

    # Result mode covers successes and failures alike.
    model.searchMode = HistorySearchMode.RESULT.value
    model.searchText = "x + 1"
    assert expressions(model) == ["x + 1"]
    model.searchText = "9"
    assert expressions(model) == ["9"]
    model.searchText = "unknown"
    assert expressions(model) == ["bar(2)"]
    model.searchText = "y ="                    # an expression, not a result
    assert expressions(model) == []


def test_history_window_builds_only_the_revealed_rows():
    """The page's Repeater builds one card per model row, so the window proxy is
    what keeps a long history from building every card when the page opens.

    The order is the filter's, so a window row is still the proxy row the page's
    reveal and selection arithmetic use; the search proxy still decides *which*
    rows, and the window only cuts the list.
    """
    filter_model, _source = history_filter()
    window = HistoryWindowModel()
    window.setSourceModel(filter_model)
    assert window.rowCount() == 0                  # nothing revealed yet
    window.limit = 2
    assert expressions(window) == ["bar(2)", "9"]
    window.limit = 99
    assert expressions(window) == ["bar(2)", "9", "x + 1"]
    window.limit = 1
    assert expressions(window) == ["bar(2)"]

    filter_model.searchText = "y"
    assert expressions(window) == ["9"]
    window.limit = 0
    assert expressions(window) == []


def test_a_size_burst_renders_once_but_a_single_change_is_immediate():
    """A drag must not re-render every surface per step.

    The first change of a burst is applied at once (a single pick is visible
    immediately); later steps only move the `LatexStyle`, and one refresh runs
    when the burst ends.
    """
    vm = new_vm()
    renders = []
    original = vm.calculator._refresh_strip

    def counting():
        renders.append(1)
        original()

    vm.calculator._refresh_strip = counting
    try:
        vm.settings.latexSize = 30
        assert len(renders) == 1           # a single change: at once
        vm.settings.latexSize = 31
        vm.settings.latexSize = 32
        assert vm.calculator._latex_style.size == 32   # the style is live
        assert len(renders) == 1           # inside the burst: deferred
        vm._flush_latex_style()            # what the timer does
        assert len(renders) == 2
    finally:
        vm.calculator._refresh_strip = original


def test_history_filter_fuzzy_covers_every_field():
    model, _ = history_filter()
    model.searchText = "unknown"                      # the failure text
    assert expressions(model) == ["bar(2)"]
    model.searchText = "y"                            # the assignment statement
    assert expressions(model) == ["9"]
    model.searchText = ""                             # the computed result
    assert len(expressions(model)) == 3
    model.searchText = "x + 1"
    assert expressions(model) == ["x + 1"]


def test_an_unusable_configured_font_falls_back_to_the_bundled_one():
    """`python/fonts.py` keeps a font when a MATH table is merely *present*, so a
    font whose MATH subtable cannot be parsed still reaches the dropdown and the
    config — a `latex_font` of UnifontExMono fails with `ValueError: Bad coverage
    table format 20`. ziamath refuses to substitute a font, so one bad file would
    blank every LaTeX surface in the app; the renderer falls back to its bundled
    STIX Two Math instead, and warns, so the reason is visible in the Log."""
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        url, width, height = render_data_url(
            "x^2", LatexStyle(font="/nonexistent/not-a-font.ttf")
        )
    assert url.startswith("data:image/svg+xml")      # the fallback rendered it
    assert width > 0 and height > 0
    assert any("falling back" in str(w.message) for w in caught)


def test_a_result_too_long_to_typeset_reports_no_artwork():
    """The other shape that has to answer ``('', 0, 0)``: a source past
    ``MAX_LATEX_CHARS``. The cost is linear in the glyph count, but a
    ``2**100000`` result is 30103 digits — 3.9 s and a 27 MB SVG on the UI
    thread, once per history card — where the result line above already carries
    the value and the strip takes no space without artwork. The boundary is the
    contract: at the cap it still renders, one character over it does not."""
    at_cap = render_data_url("1" * MAX_LATEX_CHARS, LatexStyle())
    assert at_cap[0].startswith("data:image/svg+xml")
    assert render_data_url("1" * (MAX_LATEX_CHARS + 1), LatexStyle()) == ("", 0, 0)


def test_calculator_latex_cap_is_larger_than_history():
    """The live Calculator gets 1500 chars; History/keycaps stay at 1000."""
    from python.viewmodel.latex_service import LatexRenderService

    service = LatexRenderService()
    notices = []
    service.tooLong.connect(
        lambda token, length, cap: notices.append((token, length, cap))
    )
    style = LatexStyle()
    service.request("history-too-long", "1" * (MAX_LATEX_CHARS + 1), style, owner="history")
    service.request(
        "calculator-too-long",
        "1" * (MAX_LATEX_CHARS_CALCULATOR + 1),
        style,
        owner="calculator",
    )
    assert notices == [
        ("history-too-long", MAX_LATEX_CHARS + 1, MAX_LATEX_CHARS),
        ("calculator-too-long", MAX_LATEX_CHARS_CALCULATOR + 1, MAX_LATEX_CHARS_CALCULATOR),
    ]
    service.shutdown()


def test_calculator_variant_marks_over_long_latex():
    vm = new_vm()
    from python.worker_protocol import VariantView

    result = vm.calculator._legacy_view(
        Calculator().evaluate("x + 1", {}), 1
    )
    result = result.__class__(
        request_id=1,
        expression="x + 1",
        text="x + 1",
        latex="1" * (MAX_LATEX_CHARS_CALCULATOR + 1),
        is_error=False,
        error_message="",
        hint="",
        variants=(VariantView("doit", "x + 1", "1" * (MAX_LATEX_CHARS_CALCULATOR + 1)),),
        plot=(),
        scope_revision=0,
        profile_id="default",
    )
    vm.calculator._apply_result(result)
    vm.calculator._apply_variants(
        (VariantView("doit", "x + 1", "1" * (MAX_LATEX_CHARS_CALCULATOR + 1)),)
    )
    assert vm.calculator.resultLatexTooLong is True
    assert vm.calculator.variants[0]["latexTooLong"] is True


def test_latex_style_renders_and_reports_empty():
    """The contract every LaTeX surface leans on: no artwork means ('', 0, 0).

    An empty URL is what makes a page fall back to plain text instead of showing
    a blank image, so it has to be the answer for *every* shape ziamath cannot
    typeset — and the style has to reach the artwork, or the theme's ink would
    never show up.
    """
    url, width, height = render_data_url("x^2", LatexStyle())
    assert url.startswith("data:image/svg+xml;charset=utf-8,")
    assert width > 0 and height > 0

    # Different knobs, different artwork: the style is not decoration.
    assert render_data_url("x^2", LatexStyle(color="#ff0000"))[0] != url
    assert render_data_url("x^2", LatexStyle(size=48))[1] > width

    # Unparsable, malformed, and empty all come back as "nothing to draw".
    for broken in ("", "x^", "\\frac{", "{"):
        assert render_data_url(broken, LatexStyle()) == ("", 0, 0)


def test_one_latex_style_reaches_every_surface():
    """One style object, three caches, and every one of them re-renders.

    The calculator holds a single result, the history renders each entry once,
    the details panel renders one row — so the caches differ on purpose. What
    must not differ is the style they render with, or the same formula would
    come out in three inks.
    """
    vm = MainViewModel(SettingsStore.open(temp_dir(), {}, "linux"))
    vm.variables.addVariable("alpha", "2*rho")
    vm.calculator.calculate("x^2")
    vm.calculator.calculate("y + 1")             # so the history has an entry

    first_calc = vm.calculator.latexSvgUrl
    assert first_calc.startswith("data:image/svg+xml")

    vm.set_latex_color("#ff0000")
    assert vm.calculator.latexSvgUrl != first_calc     # re-rendered in the new ink

    row = vm.history.index(0, 0)
    assert vm.history.data(row, HistoryModel.LatexUrlRole) == ""   # cache dropped
    vm.history.requestLatex(0)
    assert vm.history.data(row, HistoryModel.LatexUrlRole).startswith("data:image/svg+xml")

    # The panel asks the viewmodel for a row and gets artwork; the viewmodel
    # announced the change rather than being handed three arguments per call.
    seen = []
    vm.variables.latexStyleChanged.connect(lambda: seen.append(1))
    vm.set_latex_color("#00ff00")
    assert len(seen) == 1
    vm.set_latex_color("#00ff00")                      # unchanged: no second trip
    assert len(seen) == 1
    assert vm.variables.latexFor(0)["url"].startswith("data:image/svg+xml")
    assert vm.variables.latexAt(0) == "\\alpha = 2 \\rho"


def test_the_details_preview_is_memoized_until_the_style_moves():
    """The details panel re-asks for the selected row on every model change.

    A row's definition did not necessarily change, and a ziamath layout is ~7 ms,
    so the render is memoized by the definition text and the style; a style
    change (theme ink, size, font) must drop it.
    """
    from python.viewmodel import variables_viewmodel as vvm

    vm = new_vm()
    vm.variables.addVariable("alpha", "2*rho")
    calls = []
    original = vvm.render_data_url

    def counting(latex, style):
        calls.append(latex)
        return original(latex, style)

    vvm.render_data_url = counting
    try:
        first = vm.variables.latexFor(0)
        assert vm.variables.latexFor(0) == first
        assert len(calls) == 1
        vm.set_latex_color("#ff0000")
        vm.variables.latexFor(0)
        assert len(calls) == 2
    finally:
        vvm.render_data_url = original


def test_history_filter_sees_new_entries():
    model, source = history_filter()
    model.searchText = "function"
    assert expressions(model) == ["bar(2)"]
    source.add_item("foo(1)", "", "Code", error="unknown function 'foo'")
    assert expressions(model) == ["foo(1)", "bar(2)"]
    source.add_item("2 + 2", "4", "Code", latex="4")   # no match -> hidden
    assert expressions(model) == ["foo(1)", "bar(2)"]
    source.clear()
    assert expressions(model) == []


# --------------------------------------------------------------------------
# Plotting: the viewmodel owns the Plot (a page is rebuilt on every navigation),
# and the plotting variables are ordinary rows that warn when touched.
# --------------------------------------------------------------------------

def test_a_result_in_x_reaches_the_plot_and_a_plain_number_clears_it():
    vm = new_vm()
    vm.calculator.calculate("x**2")
    assert vm.calculator.hasPlot is True
    assert vm.calculator.plot.curves.rowCount() == 1
    assert vm.calculator.plot.curves.at(0).label == "x**2"
    # A curve exists only if its shaders baked, which is qsb doing its job.
    assert vm.calculator.plot.curves.at(0).error == ""
    assert vm.calculator.plotError == ""
    vm.calculator.calculate("2 + 2")
    assert vm.calculator.hasPlot is False
    assert vm.calculator.plot.curves.rowCount() == 0


def test_an_unevaluated_integral_plots_only_the_integrand():
    """The regression behind the GLSL error: an `Integral` result used to reach
    the shader printer. Now the plot carries the integrand, and the result
    card's `doit` row carries the evaluated form."""
    vm = new_vm()
    vm.calculator.calculate("Integral(sin(x**2), x)")
    assert vm.calculator.hasPlot is True
    curves = vm.calculator.plot.curves
    assert curves.rowCount() == 1
    assert curves.at(0).label == "f"
    assert curves.at(0).error == ""
    assert vm.calculator.plotError == ""
    assert [row["kind"] for row in vm.calculator.variants] == ["doit"]


def test_a_special_function_result_is_drawn_by_the_cpu_fallback():
    """0.7 no longer has to drop `fresnels`: the worker emits a CPU `adaptive`
    program as well as GLSL, so the result and its integrand both draw."""
    vm = new_vm()
    vm.calculator.calculate("integrate(sin(x**2), x)")
    assert vm.calculator.hasPlot is True
    curves = vm.calculator.plot.curves
    assert curves.rowCount() == 2
    assert [curves.at(row).label for row in range(curves.rowCount())] == [
        "f", "∫ f dx",
    ]
    assert curves.at(0).error == ""
    assert curves.at(1).error == ""
    assert vm.calculator.plotError == ""


def test_the_derivative_plots_two_labelled_curves():
    """The legend is qmlmathplot's, drawn from `Curve.label`, so the labels are
    what the viewmodel has to get right."""
    vm = new_vm()
    vm.calculator.calculate("diff(x**2, x)")
    curves = vm.calculator.plot.curves
    assert curves.rowCount() == 2
    assert [curves.at(row).label for row in range(curves.rowCount())] == ["f", "f′"]
    assert vm.calculator.plot.legend is True
    assert vm.calculator.plot.legend_position == "upper right"


def test_recalculating_reuses_the_curves():
    """A new result of the same shape must not rebuild (and re-bake) the plot."""
    vm = new_vm()
    vm.calculator.calculate("x**2")
    first = vm.calculator.plot.curves.at(0)
    vm.calculator.calculate("x**3")
    assert vm.calculator.plot.curves.at(0) is first
    assert vm.calculator.plot.curves.at(0).expression == "x**3"


def test_the_plot_has_square_units():
    """One world unit is the same length on both axes: a circle draws round and a
    slope reads as its value. The camera shows more canvas on resize instead of
    stretching the drawing, which is what `"auto"` would do."""
    vm = new_vm()
    assert vm.calculator.plot.aspect == 1.0
    assert vm.calculator.plot.camera.aspect == 1.0


def test_the_plot_style_follows_the_ui_side():
    vm = new_vm()
    vm.calculator.setPlotTheme(True)
    assert vm.calculator.plot.theme == "dark_background"
    assert vm.calculator.plot.background.name() == "#000000"
    vm.calculator.setPlotTheme(False)
    assert vm.calculator.plot.theme == "default"
    assert vm.calculator.plot.background.name() == "#ffffff"


def test_the_plot_renderer_can_be_forced_from_the_environment():
    """The GPU path is compute-only; a software RHI needs the CPU fallback."""
    from python.plot_render import ENV_OVERRIDE

    previous = os.environ.get(ENV_OVERRIDE)
    os.environ[ENV_OVERRIDE] = "cpu"
    try:
        vm = new_vm()
        assert vm.calculator.plot.renderMode == "cpu"
    finally:
        if previous is None:
            os.environ.pop(ENV_OVERRIDE, None)
        else:
            os.environ[ENV_OVERRIDE] = previous


def test_a_theme_switch_recolours_what_is_already_drawn():
    """Each style has its own colour cycle; a curve that kept the old one would
    disagree with the legend after the switch."""
    vm = new_vm()
    vm.calculator.calculate("x**2")
    light = vm.calculator.plot.curves.at(0).color.name()
    vm.calculator.setPlotTheme(True)
    dark = vm.calculator.plot.curves.at(0).color.name()
    assert dark != light
    assert dark == vm.calculator.plot.color_cycle[0]


def test_the_legacy_path_can_start_with_explicit_initial_variables():
    store = SettingsStore(temp_dir() / "config.yaml")
    store.load()
    vm = MainViewModel(store, initial_variables=plot_variables())
    model = vm.variables.model
    assert [model.nameAt(row) for row in range(model.rowCount())] == ["x", "y"]
    assert model.cellAt(0, 2) == "Symbol"


def test_touching_a_plotting_variable_warns_like_a_builtin():
    store = SettingsStore(temp_dir() / "config.yaml")
    store.load()
    vm = MainViewModel(store, initial_variables=plot_variables())
    warnings = []
    vm.variables.warningOccurred.connect(
        lambda title, body: warnings.append((title, body)))
    vm.calculator.warningOccurred.connect(
        lambda title, body: warnings.append((title, body)))
    model = vm.variables.model

    assert model.setData(model.index(0, 1), "5") is True      # x = 5, inline
    assert vm.variables.renameVariable("y", "z") is True      # y gone
    assert vm.variables.deleteVariable("x") is True           # x gone
    vm.calculator.calculateAssign("x", "=", "7")              # x written again

    bodies = [body for _title, body in warnings]
    assert "x is a plotting variable. You asked for it." in bodies
    assert "y is a plotting variable. You asked for it." in bodies
    assert all(title == body.split()[0] for title, body in warnings)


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
