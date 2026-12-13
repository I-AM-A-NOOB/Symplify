"""Static one-paragraph documentation for the expression names (zero Qt/SymPy).

The completion popup's floating docs are generated from SymPy's docstrings at
build time, because the UI must not import SymPy. The generator writes
``sympy_docs.json``; this module only reads it and offers the same summarizer to
the generator and the runtime table test.
"""

from __future__ import annotations

import inspect
import json
import re
from pathlib import Path

_HEADING = re.compile(r"[=\-~^#*]{3,}")
_DOC_LIMIT = 800

#: Paragraphs that are navigation/boilerplate rather than prose.
_SKIP_PREFIXES = (
    ".. ",
    ">>>",
    "examples",
    "example",
    "see also",
    "references",
    "notes",
    "explanation",
)


def summarize(doc: str | None, *, limit: int = _DOC_LIMIT) -> str:
    """The readable first paragraphs of a docstring, without reST noise.

    SymPy docs use reST headings, directives and doctest blocks. A floating
    completion document needs prose, so headings and directives are dropped,
    code/example sections end the summary, and the result is capped.
    """
    text = inspect.cleandoc(doc or "")
    if not text:
        return ""
    paragraphs: list[str] = []
    for paragraph in re.split(r"\n\s*\n", text):
        cleaned = " ".join(line.strip() for line in paragraph.splitlines()).strip()
        if not cleaned or cleaned.startswith(">>>"):
            continue
        if cleaned.startswith("..") or _HEADING.fullmatch(cleaned):
            continue
        lowered = cleaned.lower()
        if lowered.startswith(_SKIP_PREFIXES) and len(cleaned) < 80:
            continue
        paragraphs.append(cleaned)
        if sum(len(item) + 2 for item in paragraphs) >= limit:
            break
    return "\n\n".join(paragraphs)[:limit].strip()


def _load() -> tuple[str, dict[str, str]]:
    path = Path(__file__).with_name("sympy_docs.json")
    if not path.exists():
        return "", {}
    data = json.loads(path.read_text(encoding="utf-8"))
    docs = {
        str(name): str(text)
        for name, text in data.get("docs", {}).items()
        if str(text).strip()
    }
    return str(data.get("sympy_version", "")), docs


SYMPY_DOCS_VERSION, DOCS = _load()


def documentation(name: str) -> str:
    """The generated summary for ``name``, or '' when it has none."""
    return DOCS.get(name, "")


__all__ = [
    "DOCS",
    "SYMPY_DOCS_VERSION",
    "documentation",
    "summarize",
]
