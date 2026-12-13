"""Regenerate the static SymPy name and signature tables used by the UI.

The UI highlighter/completion must name SymPy callables/constants without
importing SymPy, and signature help needs their parameters. This script is the
one place that asks the installed SymPy; ``python/sympy_names.json`` and
``python/sympy_help.json`` and ``python/sympy_docs.json`` are the generated data,
and ``tests/test_model.py`` holds all three to the runtime namespace so an
upgrade cannot drift silently.

    uv run python scripts/update_sympy_names.py
"""

import inspect
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import sympy  # noqa: E402

from python.model.variable import SYMPY_CONSTANTS, sympy_callables  # noqa: E402
from python.names import is_expression_callable  # noqa: E402
from python.signatures import generated_signatures  # noqa: E402
from python.symbol_docs import summarize  # noqa: E402

OUT = ROOT / "python" / "sympy_names.json"
HELP_OUT = ROOT / "python" / "sympy_help.json"
DOCS_OUT = ROOT / "python" / "sympy_docs.json"


def main() -> None:
    callables = sympy_callables()
    data = {
        "sympy_version": sympy.__version__,
        "constants": sorted(SYMPY_CONSTANTS),
        "callables": sorted(callables),
    }
    OUT.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")

    # Signatures use the runtime namespace, not the just-written JSON: a new
    # SymPy callable gets help in the same regeneration run.
    expression_callables = {
        name: getattr(sympy, name)
        for name in callables
        if is_expression_callable(name, callables)
    }
    help_data = {
        "sympy_version": sympy.__version__,
        "signatures": generated_signatures(expression_callables),
    }
    HELP_OUT.write_text(json.dumps(help_data, indent=2) + "\n", encoding="utf-8")

    # Completion's floating docs use the same prose for constants and
    # callables; variables are described by the completion model itself.
    docs: dict[str, str] = {}
    for name in sorted(set(data["constants"]) | set(expression_callables)):
        summary = summarize(inspect.getdoc(getattr(sympy, name)) or "")
        if summary:
            docs[name] = summary
    docs_data = {"sympy_version": sympy.__version__, "docs": docs}
    DOCS_OUT.write_text(json.dumps(docs_data, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {OUT} ({len(data['callables'])} callables, "
          f"{len(data['constants'])} constants, SymPy {data['sympy_version']})")
    print(f"Wrote {HELP_OUT} ({len(help_data['signatures'])} signatures)")
    print(f"Wrote {DOCS_OUT} ({len(docs)} docs)")


if __name__ == "__main__":
    main()
