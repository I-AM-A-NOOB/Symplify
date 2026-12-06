"""The printers this app exposes: source code, markup and text.

This module is the only place that knows how a target id becomes a printer. It
runs in the Compute worker (or the synchronous test backend), never in the UI:
the UI gets :class:`~python.worker_protocol.PrintFormat` metadata from
``worker_protocol`` and sends a ``srepr`` back here.

Code output is an expression or one assignment line, not a complete translation
unit. C headers, Fortran program units and Python/NumPy imports remain the
caller's responsibility; pretending otherwise would produce files that do not
compile. Markup (LaTeX, MathML) and text (Unicode pretty, plain ``sstr``) are
whole representations of the same value.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Any, cast

from sympy.printing.c import ccode
from sympy.printing.codeprinter import rust_code
from sympy.printing.cxx import cxxcode
from sympy.printing.fortran import fcode
from sympy.printing.glsl import glsl_code
from sympy.printing.jscode import jscode
from sympy.printing.julia import julia_code
from sympy.printing.latex import latex
from sympy.printing.maple import maple_code
from sympy.printing.mathematica import mathematica_code
from sympy.printing.mathml import mathml
from sympy.printing.numpy import CuPyPrinter, JaxPrinter, NumPyPrinter, SciPyPrinter
from sympy.printing.octave import octave_code
from sympy.printing.pretty import pretty
from sympy.printing.pycode import pycode
from sympy.printing.pytorch import torch_code
from sympy.printing.rcode import rcode
from sympy.printing.repr import srepr
from sympy.printing.smtlib import smtlib_code
from sympy.printing.str import sstr
from sympy.printing.tensorflow import tensorflow_code

from .model.srepr import restore_srepr
from .worker_protocol import (
    PRINT_FORMATS,
    PrintFormat,
    PrintRequest,
    PrintResult,
)

#: One printer callable per format id. The callable receives the restored
#: expression, the assignment target (empty for expression-only output), and
#: the native printer settings the user changed.
_Printer = Callable[[Any, str, Mapping[str, Any]], str]


def _c(standard: str) -> _Printer:
    return lambda value, assign_to, settings: cast(
        str,
        ccode(
            value,
            assign_to=assign_to or None,
            **{**settings, "standard": standard},
        ),
    )


def _cpp(standard: str) -> _Printer:
    return lambda value, assign_to, settings: cast(
        str,
        cxxcode(
            value,
            assign_to=assign_to or None,
            **{**settings, "standard": standard},
        ),
    )


def _fortran(standard: int, source_format: str) -> _Printer:
    return lambda value, assign_to, settings: cast(
        str,
        fcode(
            value,
            assign_to=assign_to or None,
            **{
                **settings,
                "standard": standard,
                "source_format": source_format,
            },
        ),
    )


def _numpy_printer(printer_cls: Any) -> _Printer:
    return lambda value, assign_to, settings: cast(
        str,
        printer_cls(settings).doprint(value, assign_to=assign_to or None),
    )


def _plain(printer: Callable[..., Any], *, assign: bool = True) -> _Printer:
    def render(
        value: Any, assign_to: str, settings: Mapping[str, Any]
    ) -> str:
        if assign:
            return cast(
                str,
                printer(value, assign_to=assign_to or None, **settings),
            )
        return cast(str, printer(value, **settings))

    return render


def _pytorch(
    value: Any, assign_to: str, settings: Mapping[str, Any]
) -> str:
    return cast(
        str,
        torch_code(value, assign_to=assign_to or None, **settings),
    )


def _mathematica(
    value: Any, assign_to: str, settings: Mapping[str, Any]
) -> str:
    if assign_to:
        raise ValueError("Mathematica printing does not support assign_to")
    return cast(str, mathematica_code(value, **settings))


def _tensorflow(
    value: Any, assign_to: str, settings: Mapping[str, Any]
) -> str:
    if assign_to:
        raise ValueError("TensorFlow printing does not support assign_to")
    return cast(str, tensorflow_code(value, **settings))


def _smtlib(
    value: Any, assign_to: str, settings: Mapping[str, Any]
) -> str:
    if assign_to:
        raise ValueError("SMT-LIB printing does not support assign_to")
    return str(smtlib_code(value, **settings))


def _python(
    value: Any, assign_to: str, settings: Mapping[str, Any]
) -> str:
    if assign_to:
        raise ValueError("Python printing does not support assign_to")
    return cast(str, pycode(value, **settings))


def _only(settings: Mapping[str, Any], allowed: set[str]) -> dict[str, Any]:
    """Keep only the options this printer accepts.

    The UI resets a format's settings when the picker moves, but a stale draft
    must still not turn a supported format into a ``TypeError``.
    """
    return {key: value for key, value in settings.items() if key in allowed}


def _latex(
    value: Any, assign_to: str, settings: Mapping[str, Any]
) -> str:
    if assign_to:
        raise ValueError("LaTeX printing does not support assign_to")
    return cast(str, latex(value, **_only(settings, {"mode"})))


def _mathml(printer: str) -> _Printer:
    def render(
        value: Any, assign_to: str, settings: Mapping[str, Any]
    ) -> str:
        if assign_to:
            raise ValueError("MathML printing does not support assign_to")
        return cast(str, mathml(value, printer=printer))

    return render


def _unicode(
    value: Any, assign_to: str, settings: Mapping[str, Any]
) -> str:
    if assign_to:
        raise ValueError("Unicode printing does not support assign_to")
    return cast(
        str,
        pretty(value, use_unicode=True, **_only(settings, {"num_columns"})),
    )


def _sstr(
    value: Any, assign_to: str, settings: Mapping[str, Any]
) -> str:
    if assign_to:
        raise ValueError("Plain-text printing does not support assign_to")
    return cast(str, sstr(value))


def _srepr(
    value: Any, assign_to: str, settings: Mapping[str, Any]
) -> str:
    if assign_to:
        raise ValueError("srepr printing does not support assign_to")
    return cast(str, srepr(value))


_PRINTERS: Mapping[str, _Printer] = {
    "c89": _c("C89"),
    "c99": _c("C99"),
    "c11": _c("C11"),
    "cpp11": _cpp("c++11"),
    "cpp17": _cpp("c++17"),
    "fortran66-fixed": _fortran(66, "fixed"),
    "fortran77-fixed": _fortran(77, "fixed"),
    "fortran90-fixed": _fortran(90, "fixed"),
    "fortran90-free": _fortran(90, "free"),
    "fortran95-fixed": _fortran(95, "fixed"),
    "fortran95-free": _fortran(95, "free"),
    "fortran2003-fixed": _fortran(2003, "fixed"),
    "fortran2003-free": _fortran(2003, "free"),
    "fortran2008-fixed": _fortran(2008, "fixed"),
    "fortran2008-free": _fortran(2008, "free"),
    "python": _python,
    "numpy": _numpy_printer(NumPyPrinter),
    "scipy": _numpy_printer(SciPyPrinter),
    "jax": _numpy_printer(JaxPrinter),
    "cupy": _numpy_printer(CuPyPrinter),
    "octave": _plain(octave_code),
    "r": _plain(rcode),
    "julia": _plain(julia_code),
    "rust": _plain(rust_code),
    "javascript": _plain(jscode),
    "glsl": _plain(glsl_code),
    "mathematica": _mathematica,
    "maple": _plain(maple_code),
    "smtlib": _smtlib,
    "pytorch": _pytorch,
    "tensorflow": _tensorflow,
    "latex": _latex,
    "mathml-content": _mathml("content"),
    "mathml-presentation": _mathml("presentation"),
    "unicode": _unicode,
    "sstr": _sstr,
    "srepr": _srepr,
}

#: ``PRINT_FORMATS`` is the public list; this mapping is its executable half.
#: The assertion makes a registry edit that forgets one side fail at import
#: rather than in a user's print.
assert set(_PRINTERS) == {fmt.id for fmt in PRINT_FORMATS}, (
    "PRINT_FORMATS and _PRINTERS disagree"
)
_BY_ID: dict[str, PrintFormat] = {fmt.id: fmt for fmt in PRINT_FORMATS}


def _render(
    value: Any,
    format_id: str,
    assign_to: str,
    settings: Mapping[str, Any] | None = None,
) -> PrintResult:
    """Print an already-restored SymPy value, converting errors to results."""
    fmt = _BY_ID[format_id]
    try:
        source = _PRINTERS[format_id](value, assign_to, settings or {})
        if not source:
            raise ValueError("the printer returned no source")
    except Exception as exc:  # noqa: BLE001 - the dialog shows this text
        return PrintResult(
            format_id=format_id,
            label=fmt.label,
            is_error=True,
            error_message=f"{type(exc).__name__}: {exc}",
        )
    return PrintResult(format_id=format_id, label=fmt.label, source=source)


def render(request: PrintRequest) -> PrintResult:
    """Print one restored expression; a printer failure is a result, not a raise.

    ``restore_srepr`` is SymPy's AST allowlist, not ``eval``. The worker keeps
    this call off the UI thread; an invalid or oversized source becomes a
    :class:`PrintResult` the Printing page can display.
    """
    try:
        value = restore_srepr(request.srepr)
    except Exception as exc:  # noqa: BLE001 - the dialog shows this text
        fmt = _BY_ID[request.format_id]
        return PrintResult(
            format_id=request.format_id,
            label=fmt.label,
            is_error=True,
            error_message=f"{type(exc).__name__}: {exc}",
        )
    return _render(value, request.format_id, request.assign_to)


def render_value(
    value: Any,
    format_id: str,
    assign_to: str = "",
    settings: Mapping[str, Any] | None = None,
) -> PrintResult:
    """Print a value the worker already evaluated from editable text."""
    return _render(value, format_id, assign_to, settings)
