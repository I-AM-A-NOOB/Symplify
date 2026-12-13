"""Documentation for the name under the pointer (pure, zero Qt/SymPy).

Hover asks one question the completion list already answers for a whole list:
which name is this, and what does the app know about it? The token comes from
the same lexer boundary as completion and the highlighter; the prose and
signatures are the same generated static tables. Nothing here talks to a
worker, so a pointer move never becomes an IPC request.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass

from .lexer import name_token_at, tokenize
from .names import EXPRESSION_CALLABLES, SYMPY_CONSTANTS
from .signatures import signature_for
from .symbol_docs import documentation
from .worker_protocol import ParsePolicy

#: Kinds, matching completion's vocabulary so the UI can label both the same.
VARIABLE = "variable"
CONSTANT = "constant"
FUNCTION = "function"


@dataclass(frozen=True)
class HoverInfo:
    """What one name resolves to, as the hover card shows it."""

    name: str
    kind: str
    signature: str = ""
    documentation: str = ""
    #: The variable's display value, kept separate from prose so the card can
    #: syntax-highlight the ``name = value`` line.
    value: str = ""

    def to_dict(self) -> dict[str, str]:
        """The QML-facing shape (camelCase, one object per name)."""
        return {
            "name": self.name,
            "kind": self.kind,
            "signature": self.signature,
            "documentation": self.documentation,
            "value": self.value,
        }


#: One character cell as ``(left, top, line height)`` in the editor's
#: coordinates, from the editor's caret rectangles.
CellAt = Callable[[int], tuple[float, float, float]]


def character_at(
    text: str,
    x: float,
    y: float,
    position_at: Callable[[float, float], int],
    cell_at: CellAt,
    width: float,
) -> int:
    """The character index under a pointer at ``(x, y)``, or -1.

    ``position_at`` is the editor's caret hit test (Qt's ``positionAt``): it
    answers the *nearest insertion point*, not the glyph. It splits every
    character at its midpoint, so the right half of a glyph maps to the
    insertion point after it (``sin``'s ``n`` maps to 3, which names nothing),
    and a point in the padding or below the text snaps in to the nearest
    character. That is why it only nominates the characters on either side of
    the insertion point; the glyph cell decides: the pointer is over ``c``
    when ``y`` is inside its line and ``x`` is inside
    ``[cellX(c), cellX(c + 1))``. ``cell_at`` reports each insertion point's
    ``(x, y, line height)``; ``width`` bounds the last glyph of a soft-wrapped
    line, whose next insertion point is on the following line.

    Returns -1 for empty text, padding, blank space and line-end padding.
    """
    if not text:
        return -1
    index = min(max(position_at(x, y), 0), len(text))
    candidates = [index] if index < len(text) else []
    if index > 0:
        candidates.append(index - 1)
    for candidate in candidates:
        left, top, height = cell_at(candidate)
        if y < top or y > top + height:
            continue
        next_left, next_top, _ = cell_at(candidate + 1)
        right = next_left if abs(next_top - top) < 0.5 else width
        if left <= x < right:
            return candidate
    return -1


def hover_at(
    text: str,
    position: int,
    scope: Mapping[str, str] | None = None,
    policy: ParsePolicy | None = None,
    values: Mapping[str, str] | None = None,
) -> HoverInfo | None:
    """What the editor knows about the name at ``position``, or None.

    Args:
        text: The editor's full text.
        position: The *character* index under the pointer, not a caret between
            characters: hovering the last character of ``sin`` is ``2``.
        scope: Committed variable names (value is the type label), the same
            mapping completion receives. A variable shadows a SymPy name.
        policy: The active parser profile, so token boundaries match the
            highlighter, completion and the parser.
        values: Committed variable names -> their display value. The hover
            card appends ``name = value`` for a stored variable; completion
            passes none and keeps its compact type detail.

    Returns:
        The name and its kind/signature/documentation. None for whitespace,
        numbers, strings, attribute access (``x.sin``), unknown names, and
        parser-refused names (``plot``): there is nothing true to say.
    """
    if not isinstance(text, str) or not isinstance(position, int):
        return None
    if position < 0 or position >= len(text):
        return None

    scope = {} if scope is None else scope
    tokens = tokenize(text, scope, policy)
    token = name_token_at(tokens, position)
    if token is None:
        return None
    # `x.sin` is the method surface, not the free function `sin`.
    if token.start > 0 and text[token.start - 1] == ".":
        return None

    name = text[token.start:token.start + token.length]
    if name in scope:
        detail = scope[name]
        type_label = str(detail) if detail else "variable"
        prose = f"Stored variable of type {type_label}."
        value = values.get(name, "") if values else ""
        return HoverInfo(
            name,
            VARIABLE,
            documentation=prose,
            value=value,
        )
    if name in SYMPY_CONSTANTS:
        return HoverInfo(name, CONSTANT, documentation=documentation(name))
    if name in EXPRESSION_CALLABLES:
        spec = signature_for(name)
        return HoverInfo(
            name,
            FUNCTION,
            signature=spec.display if spec is not None else "",
            documentation=documentation(name),
        )
    return None


__all__ = [
    "CONSTANT",
    "FUNCTION",
    "VARIABLE",
    "HoverInfo",
    "character_at",
    "hover_at",
]
