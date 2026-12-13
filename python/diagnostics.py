"""Lexical diagnostics for the expression editors (pure, zero Qt/SymPy).

This is the *lexical* half of inline diagnostics: what the text itself says is
wrong, before anything is evaluated. The rules are the lexer's, not a second
parser's - an active parser profile only changes which spellings the lexer
already marks ``invalid`` (a disabled juxtaposition or standalone ``!``), and
bracket pairing is the same ``brackets.spans`` the highlighter paints.

Semantic errors (an unknown function, a rejected method) arrive with a span from
the worker: :func:`semantic_diagnostic` turns that span into the same shape, and
the worker's ``error_source`` is checked against the editor's text so a failure
stops marking a line the reader has since edited. The lexical rules above remain
local, which is what lets every keystroke run them without a backend round trip.

A diagnostic range is an absolute ``(start, length)`` in the expression text, so
both the QML editor and a read-only renderer can use it without translating
line/column pairs.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass
from enum import Enum
from typing import Any

from .brackets import spans as bracket_spans
from .lexer import Token, TokenKind, tokenize
from .worker_protocol import ERROR_UNKNOWN_FUNCTION, ParsePolicy, ResultView


class Severity(Enum):
    """How loudly a diagnostic should be drawn.

    Lexical diagnostics are errors today; warnings are kept for the semantic
    layer (an unused name, a deprecated spelling) and for quick fixes that want
    a quieter mark.
    """

    ERROR = "error"
    WARNING = "warning"


@dataclass(frozen=True)
class QuickFix:
    """One replacement a reader can apply from a diagnostic card.

    ``start``/``end`` are absolute offsets in the editor text. The editor
    applies the replacement in one undo block, exactly like a completion.
    """

    title: str
    start: int
    end: int
    text: str

    def to_dict(self) -> dict[str, object]:
        return {
            "title": self.title,
            "start": self.start,
            "end": self.end,
            "text": self.text,
        }


@dataclass(frozen=True)
class Diagnostic:
    """One problem in the expression, as an absolute text range."""

    start: int
    length: int
    severity: Severity
    message: str
    code: str
    hint: str = ""
    fixes: tuple[QuickFix, ...] = ()

    def to_dict(self) -> dict[str, object]:
        """The QML-facing shape: a card can identify a diagnostic by kind."""
        return {
            "kind": "diagnostic",
            "start": self.start,
            "length": self.length,
            "severity": self.severity.value,
            "message": self.message,
            "code": self.code,
            "hint": self.hint,
            "fixes": [fix.to_dict() for fix in self.fixes],
        }


#: A stable machine id per rule. Tests and a future quick-fix table key off
#: these, never off the translated prose.
UNTERMINATED_STRING = "unterminated-string"
IMPLICIT_MULTIPLICATION = "implicit-multiplication"
FACTORIAL_DISABLED = "factorial-disabled"
UNEXPECTED_CHARACTER = "unexpected-character"
UNMATCHED_BRACKET = "unmatched-bracket"
UNCLOSED_BRACKET = "unclosed-bracket"


def _masked(text: str, tokens: list[Token]) -> str:
    """``text`` with strings blanked, for bracket pairing.

    A bracket inside a quoted literal is data: ``Symbol("(")`` must not report
    the string's ``(`` as unclosed, and an unterminated string blanks its tail
    so the characters after its opening quote are not paired either.
    """
    pieces = list(text)
    for token in tokens:
        if token.kind is TokenKind.STRING:
            end = token.start + token.length
            pieces[token.start:end] = " " * (end - token.start)
    return "".join(pieces)


def diagnostics(
    text: str,
    scope: Mapping[str, Any] | None = None,
    policy: ParsePolicy | None = None,
) -> list[Diagnostic]:
    """Every lexical problem in ``text``, ordered by position.

    Args:
        text: The whole expression, as the editor holds it.
        scope: Name -> value, only so the lexer classifies a stored variable the
            same way the highlighter does. Diagnostics never resolve names.
        policy: The live parser profile. ``None`` means every convenience is on,
            matching ``lexer.tokenize``.

    Returns:
        ``Diagnostic`` rows; empty for clean text.
    """
    tokens = tokenize(text, scope, policy)
    factorial = policy is None or "factorial_notation" in policy.transformations
    found: list[Diagnostic] = []
    previous: Token | None = None

    for token in tokens:
        prior = previous
        if token.kind is not TokenKind.SPACE:
            previous = token
        if token.invalid and token.kind is TokenKind.STRING:
            quote = text[token.start:token.start + 1]
            found.append(
                Diagnostic(
                    token.start,
                    token.length,
                    Severity.ERROR,
                    "Unterminated string literal",
                    UNTERMINATED_STRING,
                    fixes=(QuickFix("Close string", len(text), len(text), quote),)
                    if quote in ("'", '"')
                    else (),
                )
            )
            continue
        if token.invalid:
            spelling = text[token.start:token.start + token.length]
            # The error is the juxtaposition, not just the right operand:
            # underline from the previous significant token through this one.
            # `2x` is fully marked, `2 x` includes the space, and a bracket
            # junction marks the two touching brackets.
            start = prior.start if prior is not None else token.start
            found.append(
                Diagnostic(
                    start,
                    token.start + token.length - start,
                    Severity.ERROR,
                    f"Implicit multiplication is disabled; insert '*' before '{spelling}'",
                    IMPLICIT_MULTIPLICATION,
                    fixes=(
                        QuickFix("Insert '*'", token.start, token.start, "*"),
                    ),
                )
            )
            continue
        if token.kind is TokenKind.UNKNOWN:
            spelling = text[token.start:token.start + token.length]
            if spelling == "!" and not factorial:
                found.append(
                    Diagnostic(
                        token.start,
                        token.length,
                        Severity.ERROR,
                        "Factorial notation is disabled; enable it in Settings or remove '!'",
                        FACTORIAL_DISABLED,
                    )
                )
            else:
                found.append(
                    Diagnostic(
                        token.start,
                        token.length,
                        Severity.ERROR,
                        f"Unexpected character '{spelling}'",
                        UNEXPECTED_CHARACTER,
                    )
                )

    masked = _masked(text, tokens)
    for start, _length, layer in bracket_spans(masked):
        if layer is not None:
            continue
        char = text[start]
        closing = char in ")]}"
        closer = {"(": ")", "[": "]", "{": "}"}.get(char, "")
        fix = (
            QuickFix(f"Remove '{char}'", start, start + 1, "")
            if closing
            else QuickFix(f"Close '{closer}'", len(text), len(text), closer)
        ) if closer or closing else None
        found.append(
            Diagnostic(
                start,
                1,
                Severity.ERROR,
                (f"Unmatched '{char}'" if closing else f"Unclosed '{char}'"),
                UNMATCHED_BRACKET if closing else UNCLOSED_BRACKET,
                fixes=(fix,) if fix is not None else (),
            )
        )

    found.sort(key=lambda item: (item.start, item.length, item.code))
    return found


def semantic_diagnostic(result: ResultView, text: str) -> Diagnostic | None:
    """The worker's failure as a mark on ``text``, or ``None``.

    The worker reports a span only when it can point at the user's own
    characters — an unresolved call, a rejected method. ``error_source`` is the
    text the offsets index (an assignment's value field, not its
    ``name op value`` request), so a failure is painted only on an editor that
    still holds exactly that text; once the reader edits it, the mark goes away
    with the characters it described. The diagnostic keeps the worker's stable
    ``error_code`` so a quick fix can recognise the rule without reading prose.
    """
    if not result.is_error or not result.error_length:
        return None
    if result.error_source != text:
        return None
    fixes: list[QuickFix] = []
    if result.error_code in (UNCLOSED_BRACKET, UNMATCHED_BRACKET):
        char = text[result.error_start:result.error_start + 1]
        closer = {"(": ")", "[": "]", "{": "}"}.get(char, "")
        if result.error_code == UNCLOSED_BRACKET and closer:
            fixes.append(
                QuickFix(f"Close '{closer}'", len(text), len(text), closer)
            )
        elif result.error_code == UNMATCHED_BRACKET:
            fixes.append(
                QuickFix(
                    f"Remove '{char}'",
                    result.error_start,
                    result.error_start + 1,
                    "",
                )
            )
    if result.error_code == ERROR_UNKNOWN_FUNCTION:
        match = re.search(r"did you mean '([^']+)'", result.hint, re.IGNORECASE)
        if match is not None:
            fixes.append(
                QuickFix(
                    f"Use '{match.group(1)}'",
                    result.error_start,
                    result.error_start + result.error_length,
                    match.group(1),
                )
            )
        elif "multiplication" in result.hint.lower():
            end = result.error_start + result.error_length
            fixes.append(QuickFix("Insert '*'", end, end, "*"))
    return Diagnostic(
        result.error_start,
        result.error_length,
        Severity.ERROR,
        result.error_message,
        result.error_code,
        hint=result.hint,
        fixes=tuple(fixes),
    )


__all__ = [
    "Diagnostic",
    "QuickFix",
    "Severity",
    "diagnostics",
    "semantic_diagnostic",
]
