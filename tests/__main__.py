"""Run every test module: ``uv run python -m tests``.

Each module is also runnable on its own (``python -m tests.test_model``); this
just saves remembering them.
"""


from . import (
    test_completion,
    test_diagnostics,
    test_hover,
    test_model,
    test_plot_render,
    test_printing,
    test_process,
    test_protocol,
    test_scope,
    test_settings,
    test_signatures,
    test_store,
    test_syntax,
)

MODULES = (
    test_completion,
    test_diagnostics,
    test_hover,
    test_model,
    test_plot_render,
    test_printing,
    test_protocol,
    test_store,
    test_scope,
    test_settings,
    test_process,
    test_signatures,
    test_syntax,
)


def main() -> int:
    """Run each test module and report a combined exit code."""
    failed = 0
    for module in MODULES:
        print(f"\n=== {module.__name__} ===")
        failed += module.main()
    # Each module's `main` answers 1 when *it* failed, so `failed` counts modules,
    # not tests — the per-module summary above already prints the test ratio.
    print(
        f"\nFAILED: {failed}/{len(MODULES)} module(s)" if failed
        else f"\nOK: {len(MODULES)} module(s)"
    )
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
