"""Contract tests for the qmlmathplot renderer choice (plain Python, no Qt).

Run from the repository root:

    uv run python -m tests.test_plot_render

The GPU path is compute-only; the CPU fallback is the one that works on Qt
Quick's default OpenGL backend (and WSL). The environment rule is small but
easy to invert, so it is pinned here rather than only exercised through a
window.
"""

import os
import sys

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO_ROOT)

from python.plot_render import CPU, ENV_OVERRIDE, GPU, render_mode  # noqa: E402


def test_the_explicit_override_wins_over_everything():
    assert render_mode({ENV_OVERRIDE: "cpu"}, "win32") == CPU
    assert render_mode({ENV_OVERRIDE: "GPU"}, "linux") == GPU
    assert render_mode({
        ENV_OVERRIDE: "cpu",
        "QSG_RHI_BACKEND": "vulkan",
    }, "linux") == CPU


def test_opengl_software_and_null_backends_use_the_cpu_fallback():
    assert render_mode({"QSG_RHI_BACKEND": "opengl"}, "win32") == CPU
    assert render_mode({"QSG_RHI_BACKEND": "opengl"}, "linux") == CPU
    assert render_mode({"QSG_RHI_BACKEND": "null"}, "linux") == CPU
    assert render_mode({"QT_QUICK_BACKEND": "software"}, "win32") == CPU


def test_linux_defaults_to_cpu_but_an_explicit_vulkan_keeps_gpu():
    assert render_mode({}, "linux") == CPU
    assert render_mode({"QSG_RHI_BACKEND": "vulkan"}, "linux") == GPU


def test_windows_and_macos_keep_the_gpu_default():
    assert render_mode({}, "win32") == GPU
    assert render_mode({}, "darwin") == GPU


def test_an_unknown_override_falls_through_to_the_backend_rule():
    assert render_mode({ENV_OVERRIDE: "auto"}, "win32") == GPU
    assert render_mode({ENV_OVERRIDE: "auto"}, "linux") == CPU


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
