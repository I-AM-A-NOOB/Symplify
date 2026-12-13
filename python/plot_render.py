"""Which qmlmathplot renderer this launch can use (zero Qt/SymPy).

qmlmathplot's GPU path is a compute-shader pipeline: its baked shaders carry
SPIR-V/HLSL/MSL, not GLSL. Qt Quick's default Linux backend is OpenGL, so the
compute pipeline cannot be created there (the visible failure is
``cannot create the path compute pipeline``); WSL hits the same path. The
QPainter CPU fallback needs neither RHI nor compute and draws every curve, so
it is the safe default when the window is not on a compute-capable backend.

The rule:
  * ``SYMPLIFY_PLOT_RENDER_MODE=gpu|cpu`` wins, for a user who has fixed the
    backend (for example WSL's Vulkan device permissions);
  * a non-RHI backend (OpenGL/software/null) means ``cpu``;
  * Linux without an explicit Vulkan backend means ``cpu`` (Qt's default there
    is OpenGL); an explicit ``QSG_RHI_BACKEND=vulkan`` means ``gpu``;
  * Windows (D3D11 default) and macOS (Metal default) keep ``gpu``.

This is deliberately a *launch* decision: Qt reads ``QSG_RHI_BACKEND``/the
window's graphics API before a plot can query it, so there is no reliable
runtime capability probe to fall back on.
"""

from __future__ import annotations

import os
import sys
from collections.abc import Mapping

GPU = "gpu"
CPU = "cpu"

#: The explicit override users can put in front of the command.
ENV_OVERRIDE = "SYMPLIFY_PLOT_RENDER_MODE"
#: Qt's scene-graph backend and its RHI backend, when either is forced.
ENV_QUICK_BACKEND = "QT_QUICK_BACKEND"
ENV_RHI_BACKEND = "QSG_RHI_BACKEND"

#: Explicit backends that cannot create qmlmathplot's compute pipelines. An
#: *unset* backend is not one of these: Qt's default is D3D11/Metal on
#: Windows/macOS and OpenGL on Linux, and only the platform rule can know that.
_NON_COMPUTE_BACKENDS = frozenset({"opengl", "software", "null"})


def render_mode(
    env: Mapping[str, str] | None = None,
    platform: str | None = None,
) -> str:
    """``"gpu"`` or ``"cpu"`` for qmlmathplot on this launch.

    Args:
        env: Environment mapping; defaults to ``os.environ``.
        platform: ``sys.platform``-style value; defaults to this interpreter's.
            Injected by tests so the platform rule is exercised off-target.
    """
    values = os.environ if env is None else env
    override = str(values.get(ENV_OVERRIDE, "")).strip().lower()
    if override in (GPU, CPU):
        return override

    quick = str(values.get(ENV_QUICK_BACKEND, "")).strip().lower()
    if quick == "software":
        return CPU
    rhi = str(values.get(ENV_RHI_BACKEND, "")).strip().lower()
    if rhi in _NON_COMPUTE_BACKENDS:
        return CPU

    system = sys.platform if platform is None else platform
    if system.startswith("linux") and rhi != "vulkan":
        return CPU
    return GPU


__all__ = ["CPU", "GPU", "render_mode"]
