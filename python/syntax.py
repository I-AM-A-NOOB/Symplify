"""Pygments spans for the printed-output preview (pure Python, zero Qt).

The expression editor keeps its own lexer (``python/lexer.py``): that one knows
what a *SymPy input* means, including the parser switches. This module is the
other half — it colours the text a printer produced, where the grammar is the
target representation and a token stream is all the preview needs.

The result is the same ``CodeSpan`` shape the QML highlighter already paints, so
Pygments is a second producer behind ``code_style.spans`` rather than a second
painter. Pygments is imported lazily: neither the app start-up path nor a
Printing-page visit imports it until the first printed output is actually coloured.
SMT-LIB has no upstream Pygments lexer, so ``python/smt_lexer.py`` supplies one
and is imported only for that format.
"""

from __future__ import annotations

from functools import cache

from .brackets import spans as bracket_spans
from .code_style import CodeSpan, Style

#: Print format id -> Pygments lexer alias. Format ids, not display languages:
#: ``numpy`` and ``pytorch`` are Python grammars, while ``fortran95-fixed`` and
#: ``fortran2003-fixed`` need the fixed-form lexer. The mapping is exhaustive
#: over ``worker_protocol.PRINT_FORMATS`` (locked by ``tests/test_syntax.py``).
_FORMAT_LEXERS: dict[str, str] = {
    "c89": "c",
    "c99": "c",
    "c11": "c",
    "cpp11": "cpp",
    "cpp17": "cpp",
    "fortran66-fixed": "fortranfixed",
    "fortran77-fixed": "fortranfixed",
    "fortran90-fixed": "fortranfixed",
    "fortran90-free": "fortran",
    "fortran95-fixed": "fortranfixed",
    "fortran95-free": "fortran",
    "fortran2003-fixed": "fortranfixed",
    "fortran2003-free": "fortran",
    "fortran2008-fixed": "fortranfixed",
    "fortran2008-free": "fortran",
    "python": "python",
    "numpy": "python",
    "scipy": "python",
    "jax": "python",
    "cupy": "python",
    "octave": "octave",
    "r": "r",
    "julia": "julia",
    "rust": "rust",
    "javascript": "javascript",
    "glsl": "glsl",
    "mathematica": "mathematica",
    "maple": "maple",
    "smtlib": "smtlib",
    "pytorch": "python",
    "tensorflow": "python",
    "latex": "latex",
    "mathml-content": "xml",
    "mathml-presentation": "xml",
    "unicode": "text",
    "sstr": "python",
    "srepr": "python",
}


def supported_formats() -> frozenset[str]:
    """Format ids with a Pygments grammar, for the registry test."""
    return frozenset(_FORMAT_LEXERS)


@cache
def _lexer_for(format_id: str):
    """The lexer for ``format_id``, or ``None`` when the target is unknown.

    A missing lexer is a colourless preview, never an exception in the QML
    slot: a Print request can only carry a registry id, but a stale draft or a
    future format must not take the whole page down.
    """
    name = _FORMAT_LEXERS.get(format_id)
    if name is None:
        return None
    if name == "smtlib":
        from .smt_lexer import SmtLibLexer

        return SmtLibLexer()
    try:
        from pygments.lexers import get_lexer_by_name

        return get_lexer_by_name(name)
    except Exception:  # noqa: BLE001 - a preview must not break a conversion
        return None


@cache
def _style_for(token_type) -> Style | None:
    """Map a Pygments token to the app's renderer-neutral style.

    Keyword and type are deliberately aliased to the palette's existing
    ``constant``/``callable`` entries in ``code_style.theme``; the theme data
    predates Pygments and has no separate scopes for them yet. Comments use the
    family's placeholder (its muted ink), which is the one concrete "quiet text"
    colour every family already carries.
    """
    from pygments.token import (
        Comment,
        Error,
        Keyword,
        Name,
        Number,
        Operator,
        String,
    )

    if token_type in Comment:
        return Style.COMMENT
    if token_type in String:
        return Style.STRING
    if token_type in Number:
        return Style.NUMBER
    if token_type in Keyword.Type:
        return Style.STORAGE
    if token_type in Keyword.Constant:
        return Style.CONSTANT
    if token_type in Keyword:
        return Style.KEYWORD
    if token_type in Name.Tag:
        return Style.TAG
    if token_type in Name.Attribute:
        return Style.ATTRIBUTE
    if token_type in Name.Function:
        return Style.CALLABLE
    if token_type in Name.Builtin:
        return Style.BUILTIN
    if token_type in Name.Class or token_type in Name.Namespace:
        return Style.TYPE
    if token_type in Name.Constant:
        return Style.CONSTANT
    if token_type in Name.Variable:
        return Style.VARIABLE
    if token_type in Name:
        return Style.VARIABLE
    if token_type in Operator:
        return Style.OPERATOR
    if token_type in Error:
        return Style.UNKNOWN
    # Punctuation is left to the bracket pass (and to the control's ink for
    # commas and semicolons).
    return None


def _call_style(
    token_type, value: str, text: str, start: int
) -> Style | None:
    """The style for a Pygments ``Name`` used as a call, if it is one.

    Pygments' Python lexer leaves call names as plain ``Name`` tokens. The
    TextMate convention distinguishes a function call from a class/constructor,
    so a capitalised name gets the type colour and the rest the callable one.
    """
    from pygments.token import Name

    if token_type not in Name:
        return None
    while start < len(text) and text[start] in " \t":
        start += 1
    if start >= len(text) or text[start] != "(":
        return None
    return Style.TYPE if value[:1].isupper() else Style.CALLABLE


def _mask_for_brackets(text: str, tokens) -> str:
    """Blank strings and comments before pairing brackets.

    A parenthesis in a C string or an SMT-LIB comment is data, not a delimiter;
    leaving it in would both paint an unclosed bracket and steal the partner of
    the real one.
    """
    from pygments.token import Comment, String

    masked = list(text)
    offset = 0
    for token_type, value in tokens:
        length = len(value)
        if token_type in Comment or token_type in String:
            masked[offset:offset + length] = " " * length
        offset += length
    return "".join(masked)


def syntax_spans(text: str, format_id: str) -> list[CodeSpan]:
    """Everything in ``text`` worth painting for a generated target.

    Returns an empty list when ``format_id`` has no lexer or Pygments fails;
    the caller then leaves the document in the control's normal ink. Each span
    is ``(start, length, style)``; bracket spans are overlaid last, exactly as
    in the expression lexer, so a pair keeps one colour at both ends.
    """
    if not text:
        return []
    lexer = _lexer_for(format_id)
    if lexer is None:
        return []
    try:
        tokens = list(lexer.get_tokens(text))
    except Exception:  # noqa: BLE001 - a preview must not break a conversion
        return []

    merged: list[CodeSpan] = []
    offset = 0
    for token_type, value in tokens:
        length = len(value)
        if not length:
            continue
        style = _style_for(token_type)
        if style is Style.VARIABLE:
            call_style = _call_style(token_type, value, text, offset + length)
            if call_style is not None:
                # Pygments' Python lexer leaves a call name as Token.Name; sstr
                # and srepr are full of those. A capitalised name is a class /
                # constructor (Symbol, Pow), the rest a function (sin).
                style = call_style
        if style is not None:
            merged.append(CodeSpan(offset, length, style))
        offset += length

    masked = _mask_for_brackets(text, tokens)
    merged.extend(
        CodeSpan(start, length, Style.BRACKET, layer)
        for start, length, layer in bracket_spans(masked)
    )
    merged.sort(key=lambda span: span.start)
    return merged
