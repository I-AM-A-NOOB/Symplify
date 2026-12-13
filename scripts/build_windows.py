"""Build Symplify for Windows with Nuitka (MSVC, standalone dir, optimized).

Produces ``build/main.dist/symplify.exe`` plus the QML/RinUI resources, then
prunes the Qt modules the app never loads — Nuitka's PySide6 plugin bundles
*every* Qt module otherwise (QtWebEngineCore alone is 205 MB of the 513 MB dist).

Run from the repository root::

    uv run python scripts/build_windows.py                # build + prune
    uv run python scripts/build_windows.py --data-only    # refresh QML/i18n/icons/data only
    uv run python scripts/build_windows.py --prune-only   # re-prune an existing dist
"""

import argparse
import importlib.util
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "build" / "main.dist"

#: qmlmathplot bakes the GLSL it generates into ``.qsb`` **at runtime** (the
#: shader carries the user's expression), and its `qsb` lookup looks exactly
#: here: the PySide6 package directory. In this venv that is where the wheel
#: put it; in the build it has to be put back, because Nuitka does not copy it.
_PYSIDE6_DIR = Path(importlib.util.find_spec("PySide6").submodule_search_locations[0])
_QSB = _PYSIDE6_DIR / ("qsb.exe" if os.name == "nt" else "qsb")
#: Qt 6.12's Windows style chain loads this DLL from the
#: `QtQuick/NativeStyle` QML plugin, not from Python. Nuitka's dependency scan
#: does not reliably see a DLL opened by a QML plugin, so it must be copied
#: explicitly; `KEEP_QT_DLLS` only protects it from the later prune.
_NATIVE_STYLE_DLL = _PYSIDE6_DIR / "Qt6QuickNativeStyle.dll"


CMD = [
    sys.executable, "-m", "nuitka",
    "--standalone",
    "--assume-yes-for-downloads",
    "--output-dir=build",
    "--output-filename=symplify",
    "--enable-plugin=pyside6",
    "--include-qt-plugins=qml",
    "--msvc=latest",
    # LTO off on purpose: the /GL + /LTCG link is single-threaded and is a large
    # slice of the build time, for no measurable runtime gain in a calculator.
    "--lto=no",
    # Fewer C compilations at once, so the one that needs it can have the memory.
    # sympy has modules whose generated C is huge — `polys.rootisolation`,
    # `polys.polyquinticconst` — and MSVC's second pass died on them on the CI
    # runner (`fatal error C1002: compiler is out of heap space in pass 2`) while
    # the same files compiled here, where cl had more room. This is the flag
    # Nuitka documents for exactly that; it costs build time, not correctness.
    "--low-memory",
    "--windows-console-mode=disable",
    # The exe's own icon (Explorer, taskbar, alt-tab, the title bar of a windowed
    # build). `icon/Symplify.ico` holds all nine sizes Windows asks for, so one
    # flag is enough; regenerate it from the SVG with `scripts/build_icon.py`
    # (see `.Agent/DEVELOPER_GUIDE.md`).
    "--windows-icon-from-ico=icon/Symplify.ico",
    # The plot view (qmlmathplot): its Python package, its QML module and the
    # Matplotlib style sheets a Plot reads at construction, and the Qt Shader
    # Baker it runs — see _QSB. Without the data files the build has no
    # PlotView.qml (the page's import fails), and without qsb.exe every curve
    # fails to bake. Both are silent until something is actually plotted.
    "--include-package=qmlmathplot",
    "--include-package-data=qmlmathplot",
    f"--include-data-files={_QSB}=PySide6/{_QSB.name}",
    # RinUI (python package + its QML module tree)
    "--include-package=RinUI",
    "--include-package-data=RinUI",
    # math font assets bundled in ziamath/ziafont (loaded via
    # importlib.resources, which Nuitka cannot discover by itself)
    "--include-module=ziamath.fonts",
    "--include-module=ziafont.fonts",
    "--include-package-data=ziamath",
    "--include-package-data=ziafont",
    # latex2mathml ships a symbol table that ziamath reads at runtime
    "--include-package-data=latex2mathml",
    # Pygments finds lexers by name through its registry, so its lexer modules
    # are imported dynamically and Nuitka cannot see them from `python/syntax.py`.
    # The styles package is not used: the app paints with its own theme table.
    "--include-package=pygments.lexers",
    # fontTools reads installed fonts (python/fonts.py: which ones can typeset
    # maths). Imported lazily inside functions, so make it explicit — but only
    # `ttLib`, which is the whole of our usage (`TTCollection`, `TTFont`).
    # `--include-package=fontTools` asked for the *entire* package, and that
    # brought in `fontTools.pens.momentsPen`: its generated C file runs to ~30k
    # lines and MSVC's second pass dies on it ("fatal error C1002: ran out of
    # heap space"), which is where the local build stopped. Nothing in our path
    # imports it — `import fontTools.ttLib` loads `fontTools.pens` (base, filter,
    # point, recording, transform pens) and stops there, measured.
    # `--prefer-source-code` would not have helped: it chooses `.py` over `.pyc`
    # and does not change how much C a module generates.
    "--include-package=fontTools.ttLib",
    # our package data (keyboard_config.yaml lives next to the module)
    "--include-package-data=python",
    # QML views (loaded by path at runtime next to the exe)
    "--include-data-dir=qml=qml",
    # Compiled Qt translation catalogues; `.ts` sources are fine to ship in the
    # repository, but `update_translations.py` produces the `.qm` files the app
    # actually loads.
    "--include-data-dir=i18n=i18n",
    # The icon files the running app reads: the title-bar/window SVG, the
    # embedded .ico (also used by the window), the two pre-toned watermark
    # monograms, and the iconfont-style Sigma variants kept for future UI use.
    # Include them by name: `icon/` also holds design references (the Python
    # logo and the hand sketch), which must not ship.
    "--include-data-files=icon/Symplify.svg=icon/Symplify.svg",
    "--include-data-files=icon/Symplify.ico=icon/Symplify.ico",
    "--include-data-files=icon/Symplify_mono_light.svg=icon/Symplify_mono_light.svg",
    "--include-data-files=icon/Symplify_mono_dark.svg=icon/Symplify_mono_dark.svg",
    "--include-data-files=icon/Sigma_regular.svg=icon/Sigma_regular.svg",
    "--include-data-files=icon/Sigma_filled.svg=icon/Sigma_filled.svg",
    "main.py",
]

# ---------------------------------------------------------------------------
# Pruning the Qt modules the app never loads
# ---------------------------------------------------------------------------
# The lists below are not guesses. Both come from the running build, and each
# entry is justified by evidence:
#
# * KEEP_QT_DLLS is exactly what a started ``main.dist/symplify.exe`` has mapped
#   (``(Get-Process symplify).Modules``). Note the non-obvious entries: Qt6Pdf
#   and Qt6ShaderTools *are* loaded (the Qt Quick Controls stack pulls them in),
#   and Qt6QuickControls2Fusion + ...WindowsStyleImpl are loaded alongside the
#   Basic style the pages import explicitly.
# * PRUNE_QML_DIRS holds QML modules nothing reaches. Verified by walking the
#   ``import`` closure from the app's and RinUI's own QML: e.g. QtMultimedia and
#   Qt.labs.folderlistmodel are imported *only* from QtQuick/VirtualKeyboard and
#   QtQuick/Dialogs, which nothing imports in turn. QtQuick/NativeStyle is
#   deliberately absent from this list — the Windows style (38 files under
#   QtQuick/Controls/Windows) imports it.
#
# Keep both in step with the Qt version: a bump can add or rename DLLs, and a
# name that is missing from KEEP_QT_DLLS is deleted.

#: The Qt whose running build the two lists below were measured on. Bump it only
#: together with a fresh measurement — and when the installed Qt's major.minor
#: differs, `main` says exactly what to re-check before shipping (see
#: :func:`qt_hint`). Patch releases are fine: the check compares major.minor.
QT_VERIFIED = (6, 12)

#: Qt DLLs the app actually loads. Lowercase; everything else ``qt6*.dll`` goes.
KEEP_QT_DLLS = frozenset({
    "qt6core.dll",
    "qt6gui.dll",
    "qt6network.dll",
    "qt6opengl.dll",
    "qt6pdf.dll",
    "qt6qml.dll",
    "qt6qmlmeta.dll",
    "qt6qmlmodels.dll",
    "qt6qmlworkerscript.dll",
    "qt6quick.dll",
    "qt6quickcontrols2.dll",
    "qt6quickcontrols2basic.dll",
    "qt6quickcontrols2basicstyleimpl.dll",
    "qt6quickcontrols2fusion.dll",
    "qt6quickcontrols2impl.dll",
    # Qt 6.12's Windows style chain: the plugin needs Qt6QuickControls2Windows,
    # and the NativeStyle plugin it imports needs Qt6QuickNativeStyle. Both were
    # absent from the 6.11-era list; pruning them made the packaged exe fail to
    # load QML (`qtquickcontrols2windowsstyleplugin.dll: module not found`) and
    # then abort in QThread cleanup. Keep the names in step with Qt.
    "qt6quickcontrols2windows.dll",
    "qt6quickcontrols2windowsstyleimpl.dll",
    "qt6quickenativestyle.dll",
    "qt6quickeffects.dll",
    "qt6quicklayouts.dll",
    "qt6quickshapes.dll",
    "qt6quicktemplates2.dll",
    "qt6shadertools.dll",
    "qt6svg.dll",
    "qt6widgets.dll",
})

#: QML module directories under ``PySide6/qml`` the app never reaches.
PRUNE_QML_DIRS = (
    # whole modules nothing imports
    "Qt3D",
    "QtCharts",
    "QtDataVisualization",
    "QtGraphs",
    "QtLocation",
    "QtMultimedia",
    "QtPositioning",
    "QtQuick3D",
    "QtRemoteObjects",
    "QtScxml",
    "QtSensors",
    "QtTest",
    "QtTextToSpeech",
    "QtWebChannel",
    "QtWebEngine",
    "QtWebSockets",
    "QtWebView",
    "Qt",                                # only Qt.labs.*, reached from the dirs below
    # QtQuick submodules nothing imports
    "QtQuick/Dialogs",
    "QtQuick/VirtualKeyboard",
    "QtQuick/LocalStorage",
    "QtQuick/Particles",
    "QtQuick/Timeline",
    "QtQuick/VectorImage",
    "QtQuick/Scene2D",
    "QtQuick/Scene3D",
    "QtQuick/tooling",
    # Nothing imports QtQuick.Pdf; its +Material/+Universal style variants are
    # what still referenced the two style dirs pruned above. (qt6pdf.dll itself
    # *is* loaded by the Qt Quick Controls stack, so the DLL stays.)
    "QtQuick/Pdf",
    # Controls styles other than the ones in use (Basic, plus the Fusion base of
    # the Windows style); the running app loads neither of these style plugins
    "QtQuick/Controls/FluentWinUI3",
    "QtQuick/Controls/Imagine",
    "QtQuick/Controls/Material",
    "QtQuick/Controls/Universal",
    "QtQuick/Controls/designer",
)


#: Files loaded at runtime from the distribution rather than compiled into it.
#: `--data-only` refreshes these in seconds after a QML/i18n/icon/docs edit; it
#: deliberately does not claim to handle a Python source change.
_DATA_DIRS = ("qml", "i18n")
_DATA_FILES = (
    "icon/Symplify.svg",
    "icon/Symplify.ico",
    "icon/Symplify_mono_light.svg",
    "icon/Symplify_mono_dark.svg",
    "icon/Sigma_regular.svg",
    "icon/Sigma_filled.svg",
    "python/keyboard_config.yaml",
    "python/sympy_docs.json",
    "python/sympy_help.json",
    "python/sympy_names.json",
)


#: One C compilation at a time, but only where the memory is short.
#:
#: `--low-memory` alone still runs several compilations at once, and the GitHub
#: runner could not get through `sympy.polys.polyquinticconst` (a 26k-line
#: generated C file) that way: MSVC's second pass died with `fatal error C1002:
#: compiler is out of heap space in pass 2` on the same commit that builds here.
#: `--jobs=1` is the same lever pulled all the way, and it costs build time —
#: which is the right trade on a CI runner (free, slow, less memory) and the
#: wrong one on a dev machine, where the local clcache makes parallelism cheap
#: and `--low-memory` is enough. So it is applied on CI and not locally; set
#: `CI=1` to force it anywhere.
CI_JOBS = os.environ.get("CI") or os.environ.get("GITHUB_ACTIONS")
#: Local builds can choose a bounded C-compilation width; memory, not CPU, is
#: the limit on a 16 GB machine because MSVC's second pass on the generated
#: SymPy C files is the peak. `SYMPLIFY_BUILD_JOBS=3` is the safe local setting.
BUILD_JOBS = os.environ.get("SYMPLIFY_BUILD_JOBS", "").strip()


def _style_dlls(dist: Path) -> None:
    """Copy the Qt 6.12 Windows style DLLs that Nuitka does not ship.

    `Qt6QuickControls2Windows.dll` and `Qt6QuickNativeStyle.dll` are opened by
    QML plugins, not imported by Python. Nuitka's dependency scan missed the
    latter even with an explicit `--include-data-files` entry, so the dist is
    completed here after the prune; `KEEP_QT_DLLS` documents their names but is
    not what puts them there.
    """
    for name in ("Qt6QuickControls2Windows.dll", "Qt6QuickNativeStyle.dll"):
        source = _PYSIDE6_DIR / name
        if not source.is_file():
            sys.exit(f"missing {source}: the packaged app cannot start without it")
        shutil.copy2(source, dist / name)


def _size(path: Path) -> int:
    """Bytes under ``path`` (a file or a directory tree)."""
    if path.is_file():
        return path.stat().st_size
    return sum(f.stat().st_size for f in path.rglob("*") if f.is_file())


def qt_hint() -> str | None:
    """What to re-verify when the installed Qt is not the measured one.

    The prune is a whitelist, so a Qt that renamed a DLL, added one or moved a
    QML module silently loses it here: the app then fails at *runtime* (a pruned
    QML style plugin is the 0.7.0 failure, `qtquickcontrols2windowsstyleplugin.dll:
    module not found`, then an abort in Qt's ``QThread`` cleanup). The build
    itself cannot tell — only a started, pruned dist can. Returns None when the
    installed Qt is the measured one.
    """
    from PySide6.QtCore import qVersion

    installed = tuple(int(part) for part in qVersion().split(".")[:2])
    if installed == QT_VERIFIED:
        return None
    verified = ".".join(str(part) for part in QT_VERIFIED)
    return (
        f"Qt {qVersion()} is installed, but KEEP_QT_DLLS/PRUNE_QML_DIRS were "
        f"measured on Qt {verified}.\n"
        "Before shipping this build:\n"
        "  1. build, start build/main.dist/symplify.exe, and map its modules\n"
        "     ((Get-Process symplify).Modules) against KEEP_QT_DLLS;\n"
        "  2. walk the QML `import` closure of the remaining files against\n"
        "     PRUNE_QML_DIRS (a renamed module is otherwise deleted unseen);\n"
        "  3. confirm the Windows style chain still needs Qt6QuickControls2Windows\n"
        "     and Qt6QuickNativeStyle (copied after the prune);\n"
        "  4. start the pruned dist once — it is the only step that fails loudly.\n"
        f"Then set QT_VERIFIED in {Path(__file__).name} to "
        f"({installed[0]}, {installed[1]})."
    )


def prune_qt(dist: Path) -> int:
    """Delete the unused Qt modules from ``dist``; return the bytes freed."""
    freed = 0

    for dll in sorted(dist.glob("qt6*.dll")):
        if dll.name.lower() not in KEEP_QT_DLLS:
            freed += _size(dll)
            dll.unlink()

    qml_root = dist / "PySide6" / "qml"
    for relative in PRUNE_QML_DIRS:
        target = qml_root / relative
        if target.exists():
            freed += _size(target)
            shutil.rmtree(target)

    return freed


def compile_translations() -> None:
    """Compile the committed .ts files so the build ships their .qm files.

    The `.qm` outputs are git-ignored (the .ts sources are the source of truth),
    so a clean checkout has none. Doing this here keeps the release and a local
    build equally complete; a translator only needs to run Qt Linguist.
    """
    i18n = ROOT / "i18n"
    #: `rinui_*.ts` are hand-maintained fragments for RinUI's own strings; they
    #: are compiled like the app catalogues (nothing reads .ts at runtime).
    sources = sorted(i18n.glob("symplify_*.ts")) + sorted(i18n.glob("rinui_*.ts"))
    if not sources:
        return
    executable = Path(sys.executable).with_name(
        "pyside6-lrelease.exe" if os.name == "nt" else "pyside6-lrelease"
    )
    if not executable.is_file():
        executable = Path(shutil.which("pyside6-lrelease") or "")
    if not executable.is_file():
        sys.exit("pyside6-lrelease was not found; cannot compile translations")
    for source in sources:
        subprocess.run(
            [str(executable), str(source), "-qm", str(source.with_suffix(".qm"))],
            cwd=ROOT, check=True,
        )


def refresh_data() -> None:
    """Copy the shipped non-Python data over an existing distribution.

    QML, translations, icons and the generated SymPy JSON are loaded from the
    tree beside the executable. A full Nuitka run recompiles/link the program
    even when only those files changed; this path updates them in place and
    then re-applies the same prune/style post-processing. Python changes still
    require a normal build.
    """
    if not DIST.is_dir():
        sys.exit(f"nothing to update: {DIST} does not exist; build first")
    compile_translations()
    for name in _DATA_DIRS:
        source = ROOT / name
        target = DIST / name
        if target.exists():
            shutil.rmtree(target)
        shutil.copytree(source, target)
    for relative in _DATA_FILES:
        source = ROOT / relative
        target = DIST / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target)
    print(f"Refreshed runtime data in {DIST}")
    print(f"Pruned {prune_qt(DIST) / 1e6:.1f} MB of unused Qt modules")
    _style_dlls(DIST)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-only", action="store_true",
                        help="refresh QML/i18n/icons/runtime data without Nuitka")
    parser.add_argument("--prune-only", action="store_true",
                        help="re-prune an existing build/main.dist (no Nuitka run)")
    args = parser.parse_args()

    hint = qt_hint()
    if hint:
        print("WARNING: the Qt module lists below are stale for this Qt.")
        print(hint)
    else:
        print(f"Qt {'.'.join(str(p) for p in QT_VERIFIED)}: module lists verified.")

    if args.data_only:
        refresh_data()
        return 0

    if args.prune_only:
        if not DIST.is_dir():
            sys.exit(f"no dist to prune at {DIST}")
        print(f"Pruned {prune_qt(DIST) / 1e6:.1f} MB from {DIST}")
        _style_dlls(DIST)
        return 0

    compile_translations()

    if not _QSB.is_file():
        sys.exit(
            f"missing {_QSB}: qmlmathplot bakes its generated GLSL with it, and "
            "a build without it draws no curves. It ships in the PySide6 wheel."
        )
    if not _NATIVE_STYLE_DLL.is_file():
        sys.exit(
            f"missing {_NATIVE_STYLE_DLL}: the Windows style chain loads it "
            "from QML, and the packaged app cannot start without it."
        )

    # Before the script path: Nuitka's parser is happy either way, but keeping
    # the flags ahead of the positional argument is the shape its own --help and
    # its docs use.
    # CI serializes C compilation to survive a small runner; a dev machine can
    # choose a bounded width with SYMPLIFY_BUILD_JOBS (memory is the limit).
    jobs = []
    if BUILD_JOBS:
        jobs = [f"--jobs={BUILD_JOBS}"]
        print(f"Building with --jobs={BUILD_JOBS} (SYMPLIFY_BUILD_JOBS)")
    elif CI_JOBS:
        jobs = ["--jobs=1"]
        print("CI detected: adding --jobs=1 (see the note on CI_JOBS)")
    command = CMD[:-1] + jobs + CMD[-1:]
    print("Nuitka build root:", ROOT)
    code = subprocess.call(command, cwd=ROOT)
    if code == 0:
        print(f"Pruned {prune_qt(DIST) / 1e6:.1f} MB of unused Qt modules")
        _style_dlls(DIST)
    return code


if __name__ == "__main__":
    sys.exit(main())
