"""Function signature help for the expression editors (pure, zero Qt/SymPy).

The caret tells us two things: the innermost call parenthesis it is inside, and
which comma-separated argument that makes current. This module answers that
from the same tokens the lexer gives the highlighter, then looks the callable up
in the static signature table generated from the installed SymPy.

The table is generated data (``scripts/update_sympy_names.py`` writes
``sympy_help.json``); this module only reads it. Nothing here evaluates an
expression, and the UI never imports SymPy to show a signature.
"""

from __future__ import annotations

import html
import inspect
import json
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .code_style import mask_strings
from .lexer import tokenize
from .worker_protocol import ParsePolicy

#: Hand-tuned signatures where ``inspect.signature`` is too generic to read.
#: Values are the parameters as displayed; the generator and the runtime test
#: both use this table, so a signature cannot drift from what users see.
SIGNATURE_OVERRIDES: dict[str, tuple[str, ...]] = {
    "integrate": ("f", "*symbols", "**assumptions"),
    "product": ("f", "*symbols", "**kwargs"),
}

_OPENERS = "([{"
_CLOSERS = ")]}"
_MATCH = {"(": ")", "[": "]", "{": "}"}


@dataclass(frozen=True)
class SignatureSpec:
    """One callable's display signature and the table's parameter metadata."""

    display: str
    params: tuple[str, ...]
    #: Index of the ``*args`` parameter, or -1. Later arguments highlight it
    #: instead of walking into ``**kwargs``.
    variadic: int

    def to_dict(self) -> dict[str, Any]:
        return {
            "display": self.display,
            "params": list(self.params),
            "variadic": self.variadic,
        }


@dataclass(frozen=True)
class SignatureHelp:
    """The signature to show for the caret, and the active parameter."""

    name: str
    display: str
    html: str
    active_parameter: int

    def to_dict(self) -> dict[str, Any]:
        """The QML-facing shape (camelCase, one object per request)."""
        return {
            "name": self.name,
            "display": self.display,
            "html": self.html,
            "activeParameter": self.active_parameter,
        }


def _label(parameter: inspect.Parameter) -> str:
    """One parameter as shown in the popup, with only stable defaults."""
    if parameter.kind is inspect.Parameter.VAR_POSITIONAL:
        return f"*{parameter.name}"
    if parameter.kind is inspect.Parameter.VAR_KEYWORD:
        return f"**{parameter.name}"
    text = parameter.name
    default = parameter.default
    if default is not inspect.Parameter.empty and isinstance(
        default, (str, int, float, bool, type(None))
    ):
        text += f"={default!r}"
    return text


def describe_callable(name: str, value: Any) -> dict[str, Any] | None:
    """The generated signature for one callable, or None when unavailable.

    The generator calls this for every expression callable; the runtime table
    test calls it again with the installed SymPy, so the JSON is held to what
    ``inspect`` actually reports. The function itself imports no SymPy.
    """
    params = SIGNATURE_OVERRIDES.get(name)
    if params is None:
        try:
            signature = inspect.signature(value)
        except (TypeError, ValueError):
            return None
        params = tuple(_label(parameter) for parameter in signature.parameters.values())
    variadic = next(
        (
            index
            for index, parameter in enumerate(params)
            if parameter.startswith("*") and not parameter.startswith("**")
        ),
        -1,
    )
    display = f"{name}({', '.join(params)})"
    return {"display": display, "params": list(params), "variadic": variadic}


def generated_signatures(callables: Mapping[str, Any]) -> dict[str, dict[str, Any]]:
    """The complete static table for ``callables`` (name -> object)."""
    return {
        name: spec
        for name in sorted(callables)
        if (spec := describe_callable(name, callables[name])) is not None
    }


def _load() -> tuple[str, dict[str, SignatureSpec]]:
    path = Path(__file__).with_name("sympy_help.json")
    # The generator imports this module before it writes the file for the first
    # time; a missing table is an empty one, not a failed import.
    if not path.exists():
        return "", {}
    data = json.loads(path.read_text(encoding="utf-8"))
    signatures = {
        name: SignatureSpec(
            display=str(spec["display"]),
            params=tuple(spec.get("params", ())),
            variadic=int(spec.get("variadic", -1)),
        )
        for name, spec in data.get("signatures", {}).items()
    }
    return str(data.get("sympy_version", "")), signatures


SYMPY_HELP_VERSION, SIGNATURES = _load()


def signature_for(name: str) -> SignatureSpec | None:
    """The signature for ``name``, or None when it is not a known callable."""
    return SIGNATURES.get(name)


def _enclosing_paren(masked: str, caret: int) -> int | None:
    """Index of the innermost unmatched ``(`` before ``caret``."""
    stack: list[tuple[str, int]] = []
    for index, char in enumerate(masked[:caret]):
        if char in _OPENERS:
            stack.append((char, index))
        elif char in _CLOSERS and stack:
            if _MATCH[stack[-1][0]] == char:
                stack.pop()
    if not stack or stack[-1][0] != "(":
        return None
    return stack[-1][1]


def _name_before(masked: str, open_index: int) -> tuple[str, int]:
    """The identifier immediately before ``open_index``, ignoring spaces."""
    end = open_index
    while end > 0 and masked[end - 1].isspace():
        end -= 1
    start = end
    while start > 0 and (masked[start - 1] == "_" or masked[start - 1].isalnum()):
        start -= 1
    name = masked[start:end]
    if not name or not name.isidentifier():
        return "", end
    # `x.sin(` is attribute access, not the free function `sin`.
    if start > 0 and masked[start - 1] == ".":
        return "", end
    return name, end


def _active_parameter(masked: str, open_index: int, caret: int) -> int:
    """Number of top-level commas between ``open_index`` and ``caret``."""
    depth = 0
    active = 0
    for char in masked[open_index + 1:caret]:
        if char in _OPENERS:
            depth += 1
        elif char in _CLOSERS:
            depth = max(0, depth - 1)
        elif char == "," and depth == 0:
            active += 1
    return active


def signature_help(
    text: str,
    caret: int,
    policy: ParsePolicy | None = None,
) -> SignatureHelp | None:
    """The signature at ``caret``, or None when the caret is not in a known call.

    Only an explicit ``name(...)`` call triggers help: the app also accepts
    ``sin x`` and ``sin^2 x``, where there are no parentheses and therefore no
    parameter index to highlight. Strings are masked before bracket/comma
    scanning, exactly as the highlighter does.
    """
    if not isinstance(text, str) or not isinstance(caret, int):
        return None
    if caret < 0 or caret > len(text):
        return None
    tokens = tokenize(text, {}, policy)
    masked = mask_strings(text, tokens)
    open_index = _enclosing_paren(masked, caret)
    if open_index is None:
        return None
    name, _name_end = _name_before(masked, open_index)
    spec = signature_for(name)
    if spec is None:
        return None

    active = _active_parameter(masked, open_index, caret)
    if spec.params:
        if spec.variadic >= 0 and active >= spec.variadic:
            active = spec.variadic
        elif active >= len(spec.params):
            active = len(spec.params) - 1
    else:
        active = -1

    pieces = []
    for index, parameter in enumerate(spec.params):
        escaped = html.escape(parameter)
        pieces.append(f"<b>{escaped}</b>" if index == active else escaped)
    rendered = f"{html.escape(name)}({', '.join(pieces)})"
    return SignatureHelp(
        name=name,
        display=spec.display,
        html=rendered,
        active_parameter=active,
    )


__all__ = [
    "SIGNATURES",
    "SIGNATURE_OVERRIDES",
    "SYMPY_HELP_VERSION",
    "SignatureHelp",
    "SignatureSpec",
    "describe_callable",
    "generated_signatures",
    "signature_for",
    "signature_help",
]
