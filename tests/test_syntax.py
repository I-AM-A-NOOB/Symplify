"""Behaviour tests for the generated-code (Pygments) span producer.

Run from the repository root:

    uv run python -m tests.test_syntax
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from python.code_style import Style, theme
from python.syntax import _lexer_for, supported_formats, syntax_spans
from python.worker_protocol import PRINT_FORMATS


def _marked(text, format_id):
    """``[(substring, style)]`` for the non-empty spans in ``text``."""
    return [
        (text[span.start:span.start + span.length], span.style)
        for span in syntax_spans(text, format_id)
    ]


def test_every_print_target_has_a_grammar():
    """A new printer must not silently lose its colours."""
    assert {fmt.id for fmt in PRINT_FORMATS} <= supported_formats()


def test_every_mapped_format_resolves_to_a_lexer():
    """An alias typo would otherwise show up only as a colourless preview."""
    for format_id in supported_formats():
        assert _lexer_for(format_id) is not None, format_id


def test_c_keywords_comments_and_numbers_are_classified():
    marked = _marked("int x = 1; // note\n", "c99")
    by_text = dict(marked)
    assert by_text["int"] is Style.STORAGE
    assert by_text["1"] is Style.NUMBER
    assert any(style is Style.COMMENT and "// note" in text for text, style in marked)


def test_pygments_tokens_are_placed_at_the_right_offsets():
    text = "int x = 1; // note"
    marked = syntax_spans(text, "c99")
    assert all(text[span.start:span.start + span.length] for span in marked)
    assert all(span.start >= 0 and span.length > 0 for span in marked)


def test_brackets_are_paired_and_strings_do_not_steal_them():
    marked = _marked("int f(int x) { return x; }", "c99")
    brackets = [text for text, style in marked if style is Style.BRACKET]
    assert brackets == ["(", ")", "{", "}"]

    # The parenthesis is string data, not a delimiter: no bracket span may
    # appear, and the string still gets its own colour.
    string_marked = _marked('const char *s = "(";', "c99")
    assert all(style is not Style.BRACKET for _text, style in string_marked)
    assert any(style is Style.STRING for _text, style in string_marked)


def test_smtlib_gets_its_own_lexer():
    """Pygments has no SMT-LIB lexer; the local one covers commands, sorts,
    attributes, quoted symbols, strings, comments and the word operators."""
    text = (
        "; a note\n"
        "(set-logic QF_LIA)\n"
        '(assert (! (=> (= |x y| 1) (and (> y 0) true)) :named foo))\n'
    )
    marked = _marked(text, "smtlib")
    by_text = dict(marked)
    assert by_text["set-logic"] is Style.KEYWORD
    assert by_text["QF_LIA"] is Style.TYPE
    assert by_text[":named"] is Style.KEYWORD
    assert by_text["=>"] is Style.OPERATOR
    assert by_text["|x y|"] is Style.VARIABLE
    assert by_text["and"] is Style.OPERATOR
    assert by_text["true"] is Style.CONSTANT
    assert ("; a note", Style.COMMENT) in marked


def test_markup_and_text_previews_are_coloured():
    """LaTeX commands, XML tags and Python-style call names keep their colour."""
    latex = _marked(r"\frac{x}{2}", "latex")
    assert any(style is Style.KEYWORD and "\\frac" in text for text, style in latex), latex

    mathml = _marked('<apply kind="x"/>', "mathml-content")
    assert any(style is Style.TAG and "apply" in text for text, style in mathml), mathml
    assert any(style is Style.ATTRIBUTE and "kind" in text for text, style in mathml), mathml

    srepr = _marked("sin(Symbol('x'))", "srepr")
    assert any(style is Style.CALLABLE and text == "sin" for text, style in srepr), srepr
    assert any(style is Style.TYPE and text == "Symbol" for text, style in srepr), srepr

    sstr = _marked("sin(x)**2", "sstr")
    assert any(style is Style.CALLABLE and "sin" in text for text, style in sstr), sstr


def test_an_unknown_target_is_plain_text():
    assert syntax_spans("int x = 1;", "not-a-format") == []


def test_the_theme_names_the_syntax_kinds():
    """The extractor now reads these scopes from upstream, so Atom One keeps its
    own comment/keyword/type colours instead of the expression-kind aliases."""
    styles, _brackets = theme("one", True)
    assert styles[Style.COMMENT] == "#5c6370"
    assert styles[Style.KEYWORD] == "#c678dd"
    assert styles[Style.VARIABLE] == "#e06c75"
    assert styles[Style.STORAGE] == "#c678dd"
    assert styles[Style.TYPE] == "#e5c07b"
    assert styles[Style.BUILTIN] == "#56b6c2"
    assert styles[Style.TAG] == "#e06c75"
    assert styles[Style.ATTRIBUTE] == "#d19a66"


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
