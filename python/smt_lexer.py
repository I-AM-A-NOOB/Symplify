"""A Pygments lexer for SMT-LIB 2.

Pygments ships lexers for every other Print target — Mathematica, Maple and
GLSL included — but not for SMT-LIB, so the preview would be the one generated
language left plain. This is deliberately a *lexer*, not a parser: it colours
the S-expressions SymPy's ``smtlib_code`` emits, and never decides whether a
formula is well-sorted.

Loaded lazily by ``python/syntax.py`` only when an SMT-LIB output is shown, so
Pygments' token machinery does not join the app startup path.

The command/keyword/sort split is cross-checked against the SMT-LIB
organisation's VS Code grammar (``SMT-LIB/vscode-smt``,
``syntaxes/smt.tmLanguage.json``), the maintained TextMate definition for the
language.
"""

from pygments.lexer import RegexLexer, words
from pygments.token import (
    Comment,
    Keyword,
    Name,
    Number,
    Operator,
    Punctuation,
    String,
    Whitespace,
)

#: SMT-LIB commands. ``smtlib_code`` emits ``(assert ...)`` and optionally
#: ``(set-logic ...)``; the rest are the commands an edited file may carry.
#: Cross-checked against the SMT-LIB organisation's official TextMate grammar
#: (``SMT-LIB/vscode-smt``): standard commands plus the common extension
#: commands its grammar highlights.
_COMMANDS = (
    "apply",
    "assert",
    "assert-not",
    "assert-soft",
    "assume",
    "block-model",
    "block-model-values",
    "check-sat",
    "check-sat-assuming",
    "check-sat-using",
    "check-synth",
    "check-synth-next",
    "constraint",
    "declare-codatatype",
    "declare-codatatypes",
    "declare-const",
    "declare-datatype",
    "declare-datatypes",
    "declare-fun",
    "declare-heap",
    "declare-map",
    "declare-pool",
    "declare-rel",
    "declare-sort",
    "declare-tactic",
    "declare-var",
    "define-const",
    "define-fun",
    "define-fun-rec",
    "define-funs-rec",
    "define-sort",
    "display",
    "display-dimacs",
    "echo",
    "euf-project",
    "eufi",
    "eval",
    "exit",
    "get-abduct",
    "get-abduct-next",
    "get-assertions",
    "get-assignment",
    "get-consequences",
    "get-difficulty",
    "get-info",
    "get-interpol",
    "get-interpol-next",
    "get-interpolant",
    "get-learned-literals",
    "get-model",
    "get-objectives",
    "get-option",
    "get-proof",
    "get-proof-graph",
    "get-qe",
    "get-qe-disjunct",
    "get-unsat-assumptions",
    "get-unsat-core",
    "get-user-tactics",
    "get-value",
    "help",
    "help-tactic",
    "include",
    "inv-constraint",
    "labels",
    "maximize",
    "mbi",
    "mbp",
    "minimize",
    "model-add",
    "model-del",
    "pop",
    "push",
    "query",
    "reset",
    "reset-assertions",
    "rule",
    "set-feature",
    "set-info",
    "set-logic",
    "set-option",
    "simplify",
    "synth-fun",
    "synth-inv",
)

#: Built-in sorts and the type constructors a generated term may name.
_SORTS = (
    "Array",
    "BitVec",
    "Bool",
    "FloatingPoint",
    "Int",
    "Real",
    "RegLan",
    "RoundingMode",
    "Seq",
    "String",
)

#: Word-shaped built-ins. Symbolic operators (``=>``, ``<=``, …) are handled by
#: the operator-character rule below; putting them in ``words`` would fail the
#: trailing ``\\b`` because ``>`` and whitespace are both non-word characters.
_WORD_OPERATORS = (
    "abs",
    "and",
    "ceil",
    "concat",
    "distinct",
    "div",
    "extract",
    "floor",
    "is_int",
    "ite",
    "mod",
    "not",
    "or",
    "select",
    "store",
    "to_int",
    "to_real",
    "xor",
)

#: The binders, qualifiers and annotation marker. The official SMT-LIB grammar
#: gives these ``keyword.control`` rather than operator scope: ``as`` and ``_``
#: in indexed identifiers, ``!`` the annotation marker, and the binding forms.
_CONTROL_KEYWORDS = ("_", "!", "as", "exists", "forall", "let", "match", "par")


class SmtLibLexer(RegexLexer):
    """Colour the SMT-LIB 2 forms SymPy prints."""

    name = "SMT-LIB"
    aliases = ["smtlib", "smt2"]
    filenames = ["*.smt2", "*.smt"]
    mimetypes = ["application/smt-lib2"]

    tokens = {
        "root": [
            (r"\s+", Whitespace),
            (r";.*$", Comment.Single),
            # SMT-LIB escapes a quote by doubling it; a string may hold newlines.
            (r'"(?:[^"]|"")*"', String),
            (r"\|[^|]*\|", Name),
            (r":[^\s()]+", Keyword),
            (r"#x[0-9A-Fa-f]+", Number.Hex),
            (r"#b[01]+", Number.Bin),
            (r"\d+\.\d+", Number.Float),
            (r"\d+", Number.Integer),
            (r"dbg-[a-z\-]+", Keyword),
            (words(tuple(sorted(_COMMANDS, key=len, reverse=True)), suffix=r"\b"), Keyword),
            (words(_SORTS, suffix=r"\b"), Keyword.Type),
            # The official grammar treats an identifier that starts uppercase as
            # a sort, even when it is a theory-specific name it cannot enumerate
            # (``QF_LIA`` is the common example).
            (r"[A-Z][A-Za-z0-9~!@$%^&*_\-+=<>.?/]*", Keyword.Type),
            (words(("true", "false"), suffix=r"\b"), Keyword.Constant),
            (words(_CONTROL_KEYWORDS, suffix=r"\b"), Keyword),
            (words(_WORD_OPERATORS, suffix=r"\b"), Operator.Word),
            (r"!", Keyword),
            (r"[()]", Punctuation),
            (r"[+\-*/=<>!&|^~]+", Operator),
            # Every other atom is a symbol. Keeping this rule last lets the
            # specific forms above win without trying to enumerate the full
            # SMT-LIB symbol alphabet.
            (r"[^\s()]+", Name),
        ],
    }
