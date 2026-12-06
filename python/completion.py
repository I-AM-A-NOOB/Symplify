"""Completion candidates for a code input (pure Python, zero Qt, zero SymPy).

The editor asks for a list while the reader types. This module answers the two
questions that decide whether a completion is *correct*:

- which name token the caret is in (the lexer's token boundary, not a regex);
- which candidates match its prefix and what each one replaces.

The list is data only. Names come from two sources the UI already owns: the
static SymPy table (``names.py``, generated without importing SymPy) and the
Store's committed variable names. Nothing here parses or evaluates an
expression, and nothing here talks to a worker — the whole answer is a pure
function of ``(text, caret, scope, policy)``.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from .lexer import Token, TokenKind, tokenize
from .names import EXPRESSION_CALLABLES, SYMPY_CONSTANTS
from .worker_protocol import ParsePolicy

#: Candidate kinds, as the popup displays them.
VARIABLE = "variable"
CONSTANT = "constant"
FUNCTION = "function"

_KIND_RANK = {VARIABLE: 0, CONSTANT: 1, FUNCTION: 2}

#: A name token can be completed by replacing its whole extent. A caret in a
#: ``STRING`` is data (``Symbol("x")``), not a name to complete.
_NAME_KINDS = frozenset({
    TokenKind.NAME,
    TokenKind.VARIABLE,
    TokenKind.CALLABLE,
    TokenKind.CONSTANT,
})

#: How many candidates one answer may hold. The popup shows eight at a time;
#: this cap keeps a one-letter prefix from serialising the whole SymPy table.
DEFAULT_LIMIT = 50


@dataclass(frozen=True)
class CompletionItem:
    """One candidate and the edit it applies.

    ``replace_start``/``replace_end`` cover the *whole* token under the caret,
    not just the prefix before it: completing ``si|n`` must not leave the old
    suffix behind. ``insert_text`` is the bare name: the expression language
    also spells a function application without parentheses (``sin^2 x``), so a
    completion must not force a call shape; the caret follows the inserted name.
    """

    label: str
    insert_text: str
    kind: str
    detail: str
    replace_start: int
    replace_end: int
    caret_offset: int

    def to_dict(self) -> dict[str, Any]:
        """The QML-facing shape (camelCase, one object per row)."""
        return {
            "label": self.label,
            "insertText": self.insert_text,
            "kind": self.kind,
            "detail": self.detail,
            "replaceStart": self.replace_start,
            "replaceEnd": self.replace_end,
            "caretOffset": self.caret_offset,
        }


@dataclass(frozen=True)
class _Entry:
    """A candidate before the token/prefix/insertion decisions are applied."""

    label: str
    kind: str
    detail: str = ""


def _static_entries() -> list[_Entry]:
    """The parts of SymPy's namespace the parser resolves, as candidates."""
    constants = sorted(SYMPY_CONSTANTS)
    callables = sorted(EXPRESSION_CALLABLES)
    entries = [_Entry(name, CONSTANT, "constant") for name in constants]
    entries.extend(_Entry(name, FUNCTION, "function") for name in callables)
    return entries


_STATIC = tuple(_static_entries())


def _name_token(tokens: list[Token], caret: int) -> Token | None:
    """The name token containing ``caret``, or None.

    ``caret == token.start + token.length`` counts: a caret at the end of a
    just-typed name is the normal completion position.
    """
    for token in tokens:
        if token.kind not in _NAME_KINDS:
            continue
        end = token.start + token.length
        if token.start <= caret <= end:
            return token
    return None


def _score(label: str, prefix: str) -> int | None:
    """0 for an exact-case prefix, 1 for a case-insensitive one, None otherwise."""
    if not prefix:
        return 0
    if label.startswith(prefix):
        return 0
    if label.lower().startswith(prefix.lower()):
        return 1
    return None


def completion_at(
    text: str,
    caret: int,
    scope: Mapping[str, str] | None = None,
    policy: ParsePolicy | None = None,
    *,
    allow_empty: bool = False,
    limit: int = DEFAULT_LIMIT,
) -> list[CompletionItem]:
    """The candidates for the name token at ``caret``.

    Args:
        text: The editor's full text.
        caret: A Python string index in ``text``.
        scope: Committed variable names (value is the type label shown as the
            row's detail). A variable shadows a static SymPy name of the same
            label, matching the parser's resolution order.
        policy: The active parser profile, so token boundaries match the
            highlighter and the parser (``split_symbols``, ``!``, juxtaposition).
        allow_empty: Offer everything at an empty prefix. Automatic triggers
            leave this off; Ctrl+Space passes it on.
        limit: Maximum rows returned.

    Returns:
        Rows sorted by match quality, then kind, then name. Empty when the caret
        is not in a name token, inside a string, after a dot, or nothing matches.
    """
    if not isinstance(text, str) or not isinstance(caret, int):
        return []
    if caret < 0 or caret > len(text) or limit <= 0:
        return []

    scope = {} if scope is None else scope
    tokens = tokenize(text, scope, policy)
    token = _name_token(tokens, caret)
    if token is None:
        if not allow_empty:
            return []
        # Ctrl+Space works at an empty editor or after an operator. A string or
        # a number still owns the caret, so there is no name to insert.
        if any(
            item.kind in (TokenKind.STRING, TokenKind.NUMBER)
            and item.start <= caret <= item.start + item.length
            for item in tokens
        ):
            return []
        replace_start = replace_end = caret
        prefix = ""
    else:
        # Attribute access (`x.subs`, `x.func`) is the parser's method surface,
        # not a namespace of free names; completing there would offer expression
        # names where only a method can go.
        if token.start > 0 and text[token.start - 1] == ".":
            return []
        prefix = text[token.start:caret]
        if not prefix and not allow_empty:
            return []
        replace_start = token.start
        replace_end = token.start + token.length

    entries: list[_Entry] = []
    seen: set[str] = set()
    # Variables first: the parser resolves a stored name before SymPy's table,
    # so a variable named `sin` must not be listed twice.
    for name, detail in scope.items():
        if name in seen:
            continue
        seen.add(name)
        entries.append(_Entry(name, VARIABLE, str(detail) if detail else "variable"))
    for entry in _STATIC:
        if entry.label in seen:
            continue
        seen.add(entry.label)
        entries.append(entry)

    matches: list[tuple[int, int, str, _Entry]] = []
    for entry in entries:
        score = _score(entry.label, prefix)
        if score is None:
            continue
        matches.append((score, _KIND_RANK[entry.kind], entry.label.lower(), entry))

    matches.sort(key=lambda row: (row[0], row[1], row[2], row[3].label))

    items: list[CompletionItem] = []
    for _score_value, _kind_rank, _lower, entry in matches[:limit]:
        items.append(
            CompletionItem(
                label=entry.label,
                insert_text=entry.label,
                kind=entry.kind,
                detail=entry.detail,
                replace_start=replace_start,
                replace_end=replace_end,
                caret_offset=len(entry.label),
            )
        )
    return items
