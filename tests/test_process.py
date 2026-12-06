"""Process-boundary tests.

The model tests intentionally use an in-process backend. These tests exercise
the real spawn/pipe code in a child interpreter so a QCoreApplication created
for one test cannot change the in-process tests' rendering path.

Run from the repository root:

    uv run python -m tests.test_process
"""

import json
import os
import subprocess
import sys
import tempfile
import textwrap
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
PYTHON = sys.executable

#: Every child script's preamble. Qt's build tools sit beside the interpreter, and
#: `shutil.which` only finds them when `Scripts/` is on PATH — which `uv run`
#: arranges and a direct `.venv/Scripts/python.exe` invocation does not. Resolving
#: beside the interpreter first keeps the suite runnable either way. Concatenated
#: *after* the dedent on purpose: the scripts below are written indented.
TOOL_LOOKUP = '''\
import os
import shutil
import sys
from pathlib import Path

def lrelease() -> str:
    """pyside6-lrelease, beside this interpreter first, then on PATH."""
    beside = Path(sys.executable).with_name(
        "pyside6-lrelease" + (".exe" if os.name == "nt" else ""))
    if beside.is_file():
        return str(beside)
    return shutil.which("pyside6-lrelease") or "pyside6-lrelease"
'''


def run_script(source: str) -> list[Any]:
    """Run a small script in a fresh interpreter and return its JSON events."""
    path = Path(tempfile.mkdtemp(prefix="symplify_process_")) / "smoke.py"
    path.write_text(TOOL_LOOKUP + textwrap.dedent(source), encoding="utf-8")
    env = {**os.environ}
    env["PYTHONPATH"] = str(REPO_ROOT) + os.pathsep + env.get("PYTHONPATH", "")
    result = subprocess.run(
        [PYTHON, str(path)],
        cwd=str(REPO_ROOT),
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=120,
    )
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout.strip().splitlines()[-1])


def test_process_backend_sends_result_before_variants():
    events = run_script(
        r"""
        import json
        from PySide6.QtCore import QCoreApplication, QTimer
        from python.viewmodel.calculation_backend import ProcessBackend

        def main():
            app = QCoreApplication([])
            backend = ProcessBackend(timeout_seconds=30.0)
            events = []

            def finished(request_id, result):
                events.append(["result", type(result).__name__])

            def variants(request_id, rows):
                events.append(["variants", len(rows)])
                app.quit()

            backend.finished.connect(finished)
            backend.variantsReady.connect(variants)
            backend.failed.connect(lambda request_id, message: (
                events.append(["failed", message]), app.quit()))
            backend.submit(1, "evaluate", "sqrt(2)", {})
            QTimer.singleShot(15000, app.quit)
            app.exec()
            backend.shutdown()
            print(json.dumps(events))

        if __name__ == "__main__":
            main()
        """
    )
    assert events[:2] == [["result", "ResultView"], ["variants", 1]]


def test_process_backend_prints_without_a_scope_or_policy():
    events = run_script(
        r"""
        import json
        from PySide6.QtCore import QCoreApplication, QTimer
        from sympy import Symbol, sin, srepr
        from python.viewmodel.calculation_backend import ProcessBackend
        from python.worker_protocol import PrintRequest

        def main():
            app = QCoreApplication([])
            backend = ProcessBackend(timeout_seconds=30.0)
            events = []

            def printed(request_id, result):
                events.append([
                    request_id,
                    result.format_id,
                    result.label,
                    result.source,
                    result.error_message,
                ])
                app.quit()

            backend.printed.connect(printed)
            backend.printFailed.connect(lambda request_id, message: (
                events.append(["failed", request_id, message]), app.quit()))
            x = Symbol("x")
            backend.submit(
                7,
                "print",
                PrintRequest(srepr(sin(x) + x**2 / 2), "c99", "y"),
                {},
            )
            QTimer.singleShot(15000, app.quit)
            app.exec()
            backend.shutdown()
            print(json.dumps(events))

        if __name__ == "__main__":
            main()
        """
    )
    assert len(events) == 1, events
    assert events[0][0:3] == [7, "c99", "C99"]
    assert "y =" in events[0][3]
    assert "pow(x, 2)" in events[0][3]
    assert events[0][4] == ""


def test_process_backend_prints_markup_without_a_scope_or_policy():
    events = run_script(
        r"""
        import json
        from PySide6.QtCore import QCoreApplication, QTimer
        from sympy import Symbol, sin, srepr
        from python.viewmodel.calculation_backend import ProcessBackend
        from python.worker_protocol import PrintRequest

        def main():
            app = QCoreApplication([])
            backend = ProcessBackend(timeout_seconds=30.0)
            events = []

            def printed(request_id, result):
                events.append([
                    request_id,
                    result.format_id,
                    result.label,
                    result.source,
                    result.error_message,
                ])
                app.quit()

            backend.printed.connect(printed)
            backend.printFailed.connect(lambda request_id, message: (
                events.append(["failed", request_id, message]), app.quit()))
            x = Symbol("x")
            backend.submit(
                11,
                "print",
                PrintRequest(srepr(sin(x) ** 2), "latex"),
                {},
            )
            QTimer.singleShot(15000, app.quit)
            app.exec()
            backend.shutdown()
            print(json.dumps(events))

        if __name__ == "__main__":
            main()
        """
    )
    assert len(events) == 1, events
    assert events[0][0:3] == [11, "latex", "LaTeX"]
    assert "\\sin" in events[0][3], events
    assert events[0][4] == ""


def test_process_backend_expression_conversion_uses_scope():
    events = run_script(
        r"""
        import json
        from PySide6.QtCore import QCoreApplication, QTimer
        from python.viewmodel.calculation_backend import ProcessBackend
        from python.worker_protocol import (
            PrintExpression, ScopeSnapshot, StoreEntry,
        )

        def main():
            app = QCoreApplication([])
            backend = ProcessBackend(timeout_seconds=30.0)
            events = []

            def printed(request_id, result):
                events.append([request_id, result.source, result.error_message])
                app.quit()

            backend.printed.connect(printed)
            backend.printFailed.connect(lambda request_id, message: (
                events.append(["failed", request_id, message]), app.quit()))
            entry = StoreEntry(
                name="a",
                srepr="Integer(2)",
                display="2",
                type_label="Integer",
                latex="a = 2",
                revision=1,
                valid=True,
            )
            backend.submit(
                9,
                "print_expression",
                PrintExpression("a*x", "c99"),
                ScopeSnapshot(1, (entry,)),
            )
            QTimer.singleShot(15000, app.quit)
            app.exec()
            backend.shutdown()
            print(json.dumps(events))

        if __name__ == "__main__":
            main()
        """
    )
    assert len(events) == 1, events
    assert events[0][0] == 9
    assert "2" in events[0][1], events
    assert "a" not in events[0][1], events
    assert events[0][2] == ""


def test_print_page_cleared_editor_does_not_refill_from_calculator():
    """Clearing the Printing editor must disconnect the Calculator mirror, not refill."""
    events = run_script(
        r"""
        import json
        import os
        import tempfile
        from pathlib import Path

        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

        from PySide6.QtCore import QObject, QTimer, QUrl
        from PySide6.QtGui import QGuiApplication
        from PySide6.QtQml import QQmlComponent, QQmlEngine
        from RinUI.core.config import RINUI_PATH

        from python.settings import SettingsStore
        from python.viewmodel.main_viewmodel import MainViewModel

        def main():
            app = QGuiApplication([])
            store = SettingsStore(Path(tempfile.mkdtemp()) / "config.yaml")
            store.load()
            vm = MainViewModel(store)
            vm.calculator.inputText = "sin(x)"

            engine = QQmlEngine()
            engine.addImportPath(str(RINUI_PATH))
            ctx = engine.rootContext()
            for name, obj in {
                "vm": vm,
                "calcVM": vm.calculator,
                "settingsVM": vm.settings,
            }.items():
                ctx.setContextProperty(name, obj)

            component = QQmlComponent(
                engine,
                QUrl.fromLocalFile(str(Path("qml/pages/PrintingPage.qml").resolve())),
            )
            root = component.create()
            root.setProperty("width", 900)
            root.setProperty("height", 600)
            editor = root.findChild(QObject, "printExpressionInput")

            def clear_and_change():
                editor.setProperty("text", "")
                vm.calculator.inputText = "cos(x)"
                QTimer.singleShot(100, inspect)

            def inspect():
                print(json.dumps({
                    "errors": [str(e) for e in component.errors()],
                    "editor": editor.property("text"),
                    "left": root.property("leftText"),
                    "touched": root.property("leftTouched"),
                }))
                app.quit()

            QTimer.singleShot(100, clear_and_change)
            QTimer.singleShot(5000, inspect)
            app.exec()

        if __name__ == "__main__":
            main()
        """
    )
    assert events["errors"] == [], events
    assert events["editor"] == "", events
    assert events["left"] == "", events
    assert events["touched"] is True, events


def test_process_backend_converts_editable_expression():
    events = run_script(
        r"""
        import json
        from PySide6.QtCore import QCoreApplication, QTimer
        from python.viewmodel.calculation_backend import ProcessBackend
        from python.worker_protocol import PrintExpression

        def main():
            app = QCoreApplication([])
            backend = ProcessBackend(timeout_seconds=30.0)
            events = []

            def printed(request_id, result):
                events.append([request_id, result.source, result.error_message])
                app.quit()

            backend.printed.connect(printed)
            backend.printFailed.connect(lambda request_id, message: (
                events.append(["failed", request_id, message]), app.quit()))
            backend.submit(
                8,
                "print_expression",
                PrintExpression("sin(x) + x**2/2", "c99", "y"),
                {},
            )
            QTimer.singleShot(15000, app.quit)
            app.exec()
            backend.shutdown()
            print(json.dumps(events))

        if __name__ == "__main__":
            main()
        """
    )
    assert len(events) == 1, events
    assert events[0][0] == 8
    assert "y =" in events[0][1]
    assert "pow(x, 2)" in events[0][1]
    assert events[0][2] == ""


def test_print_page_loads_and_shows_the_current_result():
    """The Printing page is a real QML surface, not just a Python slot.

    It mirrors the Calculator input and converts on demand. The child interpreter
    needs a QGuiApplication for QML; the main test process stays SymPy-free.
    """
    events = run_script(
        r"""
        import json
        import os
        import tempfile
        from pathlib import Path

        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

        from PySide6.QtCore import QMetaObject, QObject, QTimer, QUrl
        from PySide6.QtGui import QGuiApplication
        from PySide6.QtQml import QQmlComponent, QQmlEngine
        from RinUI.core.config import RINUI_PATH

        from python.settings import SettingsStore
        from python.viewmodel.calculation_backend import ProcessBackend
        from python.viewmodel.main_viewmodel import MainViewModel
        from python.worker_protocol import PRINT_FORMATS

        def main():
            app = QGuiApplication([])
            store = SettingsStore(Path(tempfile.mkdtemp()) / "config.yaml")
            store.load()
            backend = ProcessBackend(timeout_seconds=30.0)
            vm = MainViewModel(store, calculation_backend=backend)
            vm.calculator.inputText = "sin(x) + x**2/2"

            engine = QQmlEngine()
            engine.addImportPath(str(RINUI_PATH))
            ctx = engine.rootContext()
            for name, obj in {
                "vm": vm,
                "calcVM": vm.calculator,
                "settingsVM": vm.settings,
            }.items():
                ctx.setContextProperty(name, obj)

            component = QQmlComponent(
                engine,
                QUrl.fromLocalFile(str(Path("qml/pages/PrintingPage.qml").resolve())),
            )
            if component.isError():
                print(json.dumps({"errors": [str(e) for e in component.errors()]}))
                app.quit()
                return
            root = component.create()
            if root is None:
                print(json.dumps({"errors": [str(e) for e in component.errors()]}))
                app.quit()
                return

            language_ids = []
            for fmt in PRINT_FORMATS:
                if fmt.language not in language_ids:
                    language_ids.append(fmt.language)
            latex_index = language_ids.index("LaTeX")

            def start_calculation():
                vm.calculator.calculate("sin(x) + x**2/2")

            finished = False
            phase = {"value": "code"}
            first_code = {"text": ""}

            def inspect():
                nonlocal finished
                if finished:
                    return
                finished = True
                code = root.findChild(QObject, "printCode")
                editor = root.findChild(QObject, "printExpressionInput")
                language = root.findChild(QObject, "printLanguageCombo")
                version = root.findChild(QObject, "printVersionCombo")
                copy = root.findChild(QObject, "printCopyButton")
                print(json.dumps({
                    "errors": [str(e) for e in component.errors()],
                    "code": code.property("text") if code else None,
                    "firstCode": first_code["text"],
                    "left": editor.property("text") if editor else None,
                    "leftWidth": editor.property("width") if editor else None,
                    "leftHeight": editor.property("height") if editor else None,
                    "codeWidth": code.property("width") if code else None,
                    "codeHeight": code.property("height") if code else None,
                    "language": language.property("currentIndex") if language else None,
                    "latexIndex": latex_index,
                    "version": version.property("currentIndex") if version else None,
                    "copyEnabled": copy.property("enabled") if copy else None,
                    "kinds": sorted({row["kind"] for row in vm.calculator.printFormats}),
                    "source": vm.calculator.printSource,
                    "error": vm.calculator.printError,
                }))
                backend.shutdown()
                app.quit()

            def start_convert():
                QMetaObject.invokeMethod(root, "convert")

            def wait_for_source():
                if vm.calculator.printSource or vm.calculator.printError:
                    if phase["value"] == "code":
                        phase["value"] = "markup"
                        first_code["text"] = root.findChild(
                            QObject, "printCode").property("text")
                        language = root.findChild(QObject, "printLanguageCombo")
                        language.setProperty("currentIndex", latex_index)
                        language.activated.emit(latex_index)
                        QMetaObject.invokeMethod(root, "convert")
                        QTimer.singleShot(50, wait_for_source)
                        return
                    inspect()
                    return
                QTimer.singleShot(50, wait_for_source)

            def wait_for_result():
                if vm.calculator.resultSrepr and not vm.calculator.printPreparing:
                    start_convert()
                    QTimer.singleShot(50, wait_for_source)
                    return
                QTimer.singleShot(50, wait_for_result)

            QTimer.singleShot(100, start_calculation)
            QTimer.singleShot(50, wait_for_result)
            QTimer.singleShot(15000, inspect)
            app.exec()

        if __name__ == "__main__":
            main()
        """
    )
    assert events["errors"] == [], events["errors"]
    assert "pow(x, 2)" in events["firstCode"], events
    assert "\\sin" in events["code"], events
    assert "sin(x)" in events["left"], events
    assert events["leftWidth"] > 0, events
    assert events["leftHeight"] > 100, events
    assert events["codeWidth"] > 0, events
    assert events["codeHeight"] > 0, events
    assert events["language"] == events["latexIndex"], events
    assert events["version"] == -1, events
    assert events["kinds"] == ["code", "markup", "text"], events
    assert events["copyEnabled"] is True


def test_print_page_reads_a_result_that_already_exists():
    """The real navigation order: calculate, then open the page and Convert.

    The page is created after `ResultView` already exists; it mirrors the
    Calculator input from a slot and converts on the explicit button.
    """
    events = run_script(
        r"""
        import json
        import os
        import tempfile
        from pathlib import Path

        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

        from PySide6.QtCore import QMetaObject, QObject, QTimer, QUrl
        from PySide6.QtGui import QGuiApplication
        from PySide6.QtQml import QQmlComponent, QQmlEngine
        from RinUI.core.config import RINUI_PATH

        from python.settings import SettingsStore
        from python.viewmodel.calculation_backend import ProcessBackend
        from python.viewmodel.main_viewmodel import MainViewModel

        def main():
            app = QGuiApplication([])
            store = SettingsStore(Path(tempfile.mkdtemp()) / "config.yaml")
            store.load()
            backend = ProcessBackend(timeout_seconds=30.0)
            vm = MainViewModel(store, calculation_backend=backend)
            vm.calculator.inputText = "sin(x) + x**2/2"

            engine = QQmlEngine()
            engine.addImportPath(str(RINUI_PATH))
            ctx = engine.rootContext()
            for name, obj in {
                "vm": vm,
                "calcVM": vm.calculator,
                "settingsVM": vm.settings,
            }.items():
                ctx.setContextProperty(name, obj)

            state = {"component": None, "root": None, "finished": False}

            def inspect():
                if state["finished"]:
                    return
                state["finished"] = True
                component = state["component"]
                root = state["root"]
                code = root.findChild(QObject, "printCode") if root else None
                editor = root.findChild(QObject, "printExpressionInput") if root else None
                language = root.findChild(QObject, "printLanguageCombo") if root else None
                version = root.findChild(QObject, "printVersionCombo") if root else None
                copy = root.findChild(QObject, "printCopyButton") if root else None
                print(json.dumps({
                    "errors": [str(e) for e in component.errors()]
                        if component else ["no component"],
                    "code": code.property("text") if code else None,
                    "left": editor.property("text") if editor else None,
                    "leftWidth": editor.property("width") if editor else None,
                    "leftHeight": editor.property("height") if editor else None,
                    "codeWidth": code.property("width") if code else None,
                    "codeHeight": code.property("height") if code else None,
                    "language": language.property("currentIndex") if language else None,
                    "version": version.property("currentIndex") if version else None,
                    "copyEnabled": copy.property("enabled") if copy else None,
                    "kinds": sorted({row["kind"] for row in vm.calculator.printFormats}),
                    "source": vm.calculator.printSource,
                    "error": vm.calculator.printError,
                }))
                backend.shutdown()
                app.quit()

            def start_convert():
                QMetaObject.invokeMethod(state["root"], "convert")

            def make_page():
                component = QQmlComponent(
                    engine,
                    QUrl.fromLocalFile(str(Path("qml/pages/PrintingPage.qml").resolve())),
                )
                root = component.create()
                state["component"] = component
                state["root"] = root
                if component.isError() or root is None:
                    inspect()
                    return
                root.setProperty("width", 900)
                root.setProperty("height", 600)
                QTimer.singleShot(50, wait_for_left)

            def wait_for_left():
                editor = state["root"].findChild(QObject, "printExpressionInput")
                if editor is not None and editor.property("text"):
                    editor.setProperty("text", "cos(x)")
                    QTimer.singleShot(50, wait_for_edit)
                    return
                QTimer.singleShot(50, wait_for_left)

            def wait_for_edit():
                if state["root"].property("leftText") == "cos(x)":
                    start_convert()
                    QTimer.singleShot(50, wait_for_code)
                    return
                QTimer.singleShot(50, wait_for_edit)

            def wait_for_code():
                if vm.calculator.printSource or vm.calculator.printError:
                    inspect()
                    return
                QTimer.singleShot(50, wait_for_code)

            def wait_for_result():
                if vm.calculator.resultSrepr and not vm.calculator.printPreparing:
                    make_page()
                    return
                QTimer.singleShot(50, wait_for_result)

            QTimer.singleShot(100, lambda: vm.calculator.calculate("sin(x) + x**2/2"))
            QTimer.singleShot(150, wait_for_result)
            QTimer.singleShot(15000, inspect)
            app.exec()

        if __name__ == "__main__":
            main()
        """
    )
    assert events["errors"] == [], events["errors"]
    assert "cos(x)" in events["left"], events
    assert "cos(x)" in events["code"], events
    assert events["error"] == ""
    assert events["leftWidth"] > 0, events
    assert events["leftHeight"] > 100, events
    assert events["codeWidth"] > 0, events
    assert events["language"] == 0, events
    assert events["version"] == 1, events
    assert events["kinds"] == ["code", "markup", "text"], events
    assert events["copyEnabled"] is True


def test_print_page_cascades_language_version_and_source_form():
    """Language → version → option must select the exact final format."""
    events = run_script(
        r"""
        import json
        import os
        import tempfile
        from pathlib import Path

        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

        from PySide6.QtCore import QMetaObject, QObject, QTimer, QUrl
        from PySide6.QtGui import QGuiApplication
        from PySide6.QtQml import QQmlComponent, QQmlEngine
        from RinUI.core.config import RINUI_PATH

        from python.settings import SettingsStore
        from python.viewmodel.calculation_backend import ProcessBackend
        from python.viewmodel.main_viewmodel import MainViewModel

        def row_index(rows, key, value):
            for i, row in enumerate(rows or []):
                if row.get(key) == value:
                    return i
            return -1

        def main():
            app = QGuiApplication([])
            store = SettingsStore(Path(tempfile.mkdtemp()) / "config.yaml")
            store.load()
            backend = ProcessBackend(timeout_seconds=30.0)
            vm = MainViewModel(store, calculation_backend=backend)
            vm.calculator.inputText = "sin(x) + x**2/2"

            engine = QQmlEngine()
            engine.addImportPath(str(RINUI_PATH))
            ctx = engine.rootContext()
            for name, obj in {
                "vm": vm,
                "calcVM": vm.calculator,
                "settingsVM": vm.settings,
            }.items():
                ctx.setContextProperty(name, obj)

            component = QQmlComponent(
                engine,
                QUrl.fromLocalFile(str(Path("qml/pages/PrintingPage.qml").resolve())),
            )
            root = component.create()
            root.setProperty("width", 900)
            root.setProperty("height", 600)
            state = {"done": False}

            def inspect():
                if state["done"]:
                    return
                state["done"] = True
                language = root.findChild(QObject, "printLanguageCombo")
                version = root.findChild(QObject, "printVersionCombo")
                code = root.findChild(QObject, "printCode")
                print(json.dumps({
                    "errors": [str(e) for e in component.errors()],
                    "language": language.property("currentIndex"),
                    "version": version.property("currentIndex"),
                    "optionId": root.property("optionId"),
                    "code": code.property("text"),
                    "error": vm.calculator.printError,
                }))
                backend.shutdown()
                app.quit()

            def choose_fortran_free():
                root.setProperty("languageId", "Fortran")
                root.setProperty("versionId", "2003")
                root.setProperty("optionId", "Free")
                QMetaObject.invokeMethod(root, "syncSelectorRows")
                QMetaObject.invokeMethod(root, "convert")
                QTimer.singleShot(50, wait_for_code)

            def wait_for_code():
                if vm.calculator.printSource or vm.calculator.printError:
                    inspect()
                    return
                QTimer.singleShot(50, wait_for_code)

            QTimer.singleShot(100, choose_fortran_free)
            QTimer.singleShot(15000, inspect)
            app.exec()

        if __name__ == "__main__":
            main()
        """
    )
    assert events["errors"] == [], events
    assert events["language"] >= 0, events
    assert events["version"] >= 0, events
    assert events["optionId"] == "Free", events
    assert "sin(x)" in events["code"], events
    assert not events["code"].startswith(" "), events
    assert events["error"] == "", events


def test_importing_the_entry_point_is_worker_safe():
    """Spawn re-imports main.py in every worker; it must not pull Qt/SymPy in.

    The UI imports live inside `main()` now. Before that, a calculation worker
    paid for PySide6/qmlmathplot before its own target even started.
    """
    events = run_script(
        r"""
        import json
        import sys
        import main
        print(json.dumps({
            "pyside": any(name.startswith("PySide6") for name in sys.modules),
            "sympy": "sympy" in sys.modules,
            "qmlmathplot": any(name.startswith("qmlmathplot") for name in sys.modules),
        }))
        """
    )
    assert events == {"pyside": False, "sympy": False, "qmlmathplot": False}


def test_process_backend_applies_parse_policy():
    """The policy travels to the Compute worker; 2x becomes invalid when off."""
    events = run_script(
        r"""
        import json
        from PySide6.QtCore import QCoreApplication, QTimer
        from python.parse_options import default_options, policy_from_options
        from python.viewmodel.calculation_backend import ProcessBackend

        def main():
            app = QCoreApplication([])
            backend = ProcessBackend(timeout_seconds=30.0)
            backend.set_parse_policy(policy_from_options({
                **default_options(), "implicit_multiplication": False
            }))
            events = []

            def finished(request_id, result):
                events.append([result.is_error, result.profile_id, result.text])
                app.quit()

            def variants(request_id, rows):
                pass

            backend.finished.connect(finished)
            backend.variantsReady.connect(variants)
            backend.failed.connect(lambda request_id, message: (
                events.append(["failed", message]), app.quit()))
            backend.submit(1, "evaluate", "2x", {})
            QTimer.singleShot(15000, app.quit)
            app.exec()
            backend.shutdown()
            print(json.dumps(events))

        if __name__ == "__main__":
            main()
        """
    )
    assert events and events[0][0] is True
    assert events[0][1] == "custom"


def test_process_backend_attaches_plot_programs():
    """The worker builds qmlmathplot Programs; the UI never parses for the plot."""
    events = run_script(
        r"""
        import json
        from PySide6.QtCore import QCoreApplication, QTimer
        from python.viewmodel.calculation_backend import ProcessBackend

        def main():
            app = QCoreApplication([])
            backend = ProcessBackend(timeout_seconds=30.0)
            events = []

            def finished(request_id, result):
                events.append([type(result).__name__, len(result.plot),
                               result.plot[0].label if result.plot else ""])
                app.quit()

            backend.finished.connect(finished)
            backend.failed.connect(lambda request_id, message: (
                events.append(["failed", message]), app.quit()))
            backend.submit(1, "evaluate", "x**2", {})
            QTimer.singleShot(15000, app.quit)
            app.exec()
            backend.shutdown()
            print(json.dumps(events))

        if __name__ == "__main__":
            main()
        """
    )
    assert events == [["ResultView", 1, "x**2"]]


def test_variable_writes_cross_a_real_worker():
    """The Variables page's writes use their own spawned worker.

    A successful add only reaches the model when the worker answers, and the
    row carries the canonical expression — the UI process never parsed it.
    """
    events = run_script(
        r"""
        import json
        from PySide6.QtCore import QCoreApplication, QTimer
        from python.store_worker import VariableStore
        from python.viewmodel.calculation_backend import ProcessBackend
        from python.viewmodel.variables_viewmodel import VariablesModel

        def main():
            app = QCoreApplication([])
            backend = ProcessBackend(timeout_seconds=30.0)
            model = VariablesModel(None, backend=backend, store=VariableStore())
            events = []

            def added(name, ok):
                events.append([name, ok, model.cellAt(0, 1),
                               model.cellAt(1, 1) if model.rowCount() > 1 else ""])
                if len(events) == 1:
                    model.add("b", "3")
                else:
                    app.quit()

            model.variableAdded.connect(added)
            model.add("a", "2")
            QTimer.singleShot(15000, app.quit)
            app.exec()
            backend.shutdown()
            print(json.dumps(events))

        if __name__ == "__main__":
            main()
        """
    )
    assert events == [["a", True, "2", ""], ["b", True, "2", "3"]]


def test_the_keyboard_target_uses_the_windows_active_focus_item():
    """The on-screen keyboard must find the focused editor without walking the tree.

    `InputPane.keyboardTarget()` used to recurse over every child (the 200+ keys
    included) on each virtual key press. It now takes `Window.activeFocusItem`
    and keeps the two rules the walk encoded: the input must belong to the pane,
    and it must be a text control. `T.TextArea`/`T.TextField` are the template
    bases, so RinUI's TextArea and the Basic-derived CodeField both match (the
    unqualified style names shadow each other and made a Basic field fall back to
    the wrong editor).

    The window has to be real for `activeFocusItem` to be populated; that is why
    this runs in a child interpreter with a QGuiApplication, like the process
    tests beside it.
    """
    events = run_script(
        r"""
        import json
        import os
        import tempfile
        from pathlib import Path

        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

        from PySide6.QtCore import QObject, QTimer, QUrl, Slot
        from PySide6.QtGui import QGuiApplication
        from PySide6.QtQml import QQmlComponent, QQmlEngine
        from RinUI.core.config import RINUI_PATH

        from python.settings import SettingsStore
        from python.viewmodel.main_viewmodel import MainViewModel

        class Probe(QObject):
            def __init__(self):
                super().__init__()
                self.events = []

            @Slot(str, bool)
            def record(self, name, ok):
                self.events.append([name, ok])

            @Slot()
            def finish(self):
                print(json.dumps(self.events))
                QGuiApplication.instance().quit()

        def main():
            app = QGuiApplication([])
            store = SettingsStore(Path(tempfile.mkdtemp()) / "config.yaml")
            store.load()
            vm = MainViewModel(store)
            engine = QQmlEngine()
            engine.addImportPath(str(RINUI_PATH))
            ctx = engine.rootContext()
            for name, obj in {
                "vm": vm,
                "calcVM": vm.calculator,
                "varsVM": vm.variables,
                "variablesModel": vm.variables.model,
                "variablesFilter": vm.variablesFilter,
                "historyVM": vm.history,
                "historyFilter": vm.historyFilter,
                "historyWindow": vm.historyWindow,
                "logVM": vm.log,
                "settingsVM": vm.settings,
            }.items():
                ctx.setContextProperty(name, obj)
            probe = Probe()
            ctx.setContextProperty("probe", probe)
            component = QQmlComponent(engine)
            component.setData(b'''import QtQuick
        import QtQuick.Window 2.15
        import QtQuick.Controls
        import "components"

        Window {
            width: 900
            height: 600
            visible: true

            InputPane { id: pane; anchors.fill: parent }
            TextField { id: outsideField; objectName: "outsideField" }

            Timer {
                id: first
                interval: 120
                running: true
                onTriggered: {
                    probe.record("own input", pane.editableInPane(pane.codeInput) === pane.codeInput)
                    probe.record("outside field", pane.editableInPane(outsideField) === null)
                    probe.record("nothing", pane.editableInPane(null) === null)

                    calcVM.inputMode = 1
                    pane.focusAssignName()
                    second.start()
                }
            }
            Timer {
                id: second
                interval: 120
                onTriggered: {
                    probe.record("focused name",
                        pane.keyboardTarget().objectName === "assignNameInput")
                    outsideField.forceActiveFocus()
                    third.start()
                }
            }
            Timer {
                id: third
                interval: 120
                onTriggered: {
                    probe.record("mode fallback",
                        pane.keyboardTarget().objectName === "assignValueInput")
                    probe.finish()
                }
            }
        }''', QUrl.fromLocalFile(str(Path("qml/harness.qml").resolve())))
            obj = component.create(ctx)
            assert obj is not None, component.errorString()
            obj.requestActivate()
            QTimer.singleShot(5000, app.quit)
            app.exec()

        if __name__ == "__main__":
            main()
        """
    )
    assert events == [
        ["own input", True],
        ["outside field", True],
        ["nothing", True],
        ["focused name", True],
        ["mode fallback", True],
    ]


def test_variant_timeout_does_not_fail_the_result():
    events = run_script(
        r"""
        import json
        from PySide6.QtCore import QCoreApplication, QTimer
        from python.viewmodel.calculation_backend import ProcessBackend

        def main():
            app = QCoreApplication([])
            backend = ProcessBackend(timeout_seconds=30.0)
            backend.VARIANTS_TIMEOUT_SECONDS = 0.05
            events = []

            def finished(request_id, result):
                events.append(["result", type(result).__name__])

            def variants(request_id, rows):
                events.append(["variants", len(rows)])
                app.quit()

            backend.finished.connect(finished)
            backend.variantsReady.connect(variants)
            backend.failed.connect(lambda request_id, message: (
                events.append(["failed", message]), app.quit()))
            backend.submit(1, "evaluate", "Integral(sin(x**2), x)", {})
            QTimer.singleShot(15000, app.quit)
            app.exec()
            backend.shutdown()
            print(json.dumps(events))

        if __name__ == "__main__":
            main()
        """
    )
    assert events[:2] == [["result", "ResultView"], ["variants", 0]]
    assert not any(event[0] == "failed" for event in events)


def test_latex_renderer_process_returns_svg():
    events = run_script(
        r"""
        import json
        from PySide6.QtCore import QCoreApplication, QTimer
        from python.latex_render import LatexStyle
        from python.viewmodel.latex_service import LatexRenderService

        def main():
            app = QCoreApplication([])
            service = LatexRenderService(app)
            events = []

            def rendered(token, url, width, height):
                events.append(["rendered", token,
                               url.startswith("data:image/svg+xml"),
                               width > 0, height > 0])
                app.quit()

            service.rendered.connect(rendered)
            service.failed.connect(lambda token, message: (
                events.append(["failed", message]), app.quit()))
            service.request("r", r"\sqrt{2}", LatexStyle())
            QTimer.singleShot(15000, app.quit)
            app.exec()
            service.shutdown()
            print(json.dumps(events))

        if __name__ == "__main__":
            main()
        """
    )
    assert events == [["rendered", "r", True, True, True]]


def test_stale_renderer_jobs_are_skipped():
    events = run_script(
        r"""
        import json
        from PySide6.QtCore import QCoreApplication, QTimer
        from python.latex_render import LatexStyle
        from python.viewmodel.latex_service import LatexRenderService

        def main():
            app = QCoreApplication([])
            service = LatexRenderService(app)
            events = []

            def rendered(token, url, width, height):
                events.append(token)
                if token == "second":
                    app.quit()

            service.rendered.connect(rendered)
            service.failed.connect(lambda token, message: (
                events.append("failed"), app.quit()))
            style = LatexStyle()
            service.request("first", r"\sqrt{2}", style)
            service.begin_generation("calculator")
            service.request("second", r"\sqrt{3}", style)
            QTimer.singleShot(15000, app.quit)
            app.exec()
            service.shutdown()
            print(json.dumps(events))

        if __name__ == "__main__":
            main()
        """
    )
    assert events == ["second"]


def test_language_catalogue_loads_and_switches():
    events = run_script(
        r"""
        import json
        import subprocess
        import tempfile
        from pathlib import Path

        from PySide6.QtCore import QCoreApplication

        from python.settings import SettingsStore
        from python.viewmodel.settings_viewmodel import SettingsViewModel

        def main():
            root = Path(tempfile.mkdtemp())
            (root / "symplify_zh_CN.ts").write_text(
                '<?xml version="1.0" encoding="utf-8"?>'
                '<TS version="2.1" language="zh_CN">'
                '<context><name>SettingsLanguageSection</name><message>'
                '<source>Display language</source><translation>显示语言</translation>'
                '</message></context></TS>',
                encoding="utf-8",
            )
            subprocess.run(
                [lrelease(),
                 str(root / "symplify_zh_CN.ts"),
                 "-qm", str(root / "symplify_zh_CN.qm")],
                check=True, capture_output=True,
            )
            app = QCoreApplication([])
            store = SettingsStore(Path(tempfile.mkdtemp()) / "config.yaml")
            store.load()
            store.set("appearance.language", "zh_CN")
            vm = SettingsViewModel(store, translation_dir=root)
            events = [QCoreApplication.translate(
                "SettingsLanguageSection", "Display language")]
            vm.language = "en"
            events.append(QCoreApplication.translate(
                "SettingsLanguageSection", "Display language"))
            events.append([entry["code"] for entry in vm.languages])
            print(json.dumps(events))

        if __name__ == "__main__":
            main()
        """
    )
    assert events == ["显示语言", "Display language", ["en", "zh_CN"]]


def test_english_catalogue_can_override_source_copy():
    events = run_script(
        r"""
        import json
        import subprocess
        import tempfile
        from pathlib import Path

        from PySide6.QtCore import QCoreApplication

        from python.settings import SettingsStore
        from python.viewmodel.settings_viewmodel import SettingsViewModel

        def main():
            root = Path(tempfile.mkdtemp())
            (root / "symplify_en.ts").write_text(
                '<?xml version="1.0" encoding="utf-8"?>'
                '<TS version="2.1" language="en">'
                '<context><name>SettingsLanguageSection</name><message>'
                '<source>Display language</source>'
                '<translation>Interface language</translation>'
                '</message></context></TS>',
                encoding="utf-8",
            )
            subprocess.run(
                [lrelease(),
                 str(root / "symplify_en.ts"),
                 "-qm", str(root / "symplify_en.qm")],
                check=True, capture_output=True,
            )
            app = QCoreApplication([])
            store = SettingsStore(Path(tempfile.mkdtemp()) / "config.yaml")
            store.load()
            store.set("appearance.language", "en")
            vm = SettingsViewModel(store, translation_dir=root)
            print(json.dumps([QCoreApplication.translate(
                "SettingsLanguageSection", "Display language")]))

        if __name__ == "__main__":
            main()
        """
    )
    assert events == ["Interface language"]


def test_a_render_past_its_deadline_fails_instead_of_hanging():
    """A render that never comes back must not leave the UI waiting forever.

    The renderer runs in a separate process, so a pathological layout (or a
    wedged ziamath) used to leave the token pending forever: the pipe stayed open,
    the poll timer kept running and the artwork never arrived. The service now
    treats a missed deadline as a dead renderer: every pending token fails and the
    child is retired, so the next request starts fresh. This exercises the expiry
    branch directly — a real 10 s wait is not a unit test.
    """
    import time

    from python.latex_render import LatexStyle
    from python.viewmodel.latex_service import LatexRenderService

    service = LatexRenderService()
    failures = []
    service.failed.connect(lambda token, message: failures.append((token, message)))
    service._pending["expired"] = (("x", LatexStyle()), 0)
    service._deadline = time.monotonic() - 1

    service._poll()

    assert failures and "exceeded" in failures[0][1]
    assert not service._pending


def test_the_store_worker_crosses_a_real_process():
    events = run_script(
        r"""
        import json
        from python.child_process import ChildProcess
        from python.store_worker import worker_main
        from python.worker_protocol import CommitRequest, StoreEntryCandidate

        def main():
            child = ChildProcess(worker_main)
            events = []
            try:
                pipe = child.ensure()
                pipe.send((1, "snapshot", None))
                request_id, kind, snapshot = pipe.recv()
                events.append([request_id, kind, snapshot.revision, len(snapshot.entries)])

                pipe.send((2, "commit", CommitRequest(
                    0,
                    StoreEntryCandidate(
                        name="x",
                        srepr="Symbol('x')",
                        display="x",
                        type_label="Symbol",
                        latex="x",
                    ),
                )))
                request_id, kind, reply = pipe.recv()
                events.append([request_id, kind, reply.ok, reply.revision,
                               reply.delta.base_revision, reply.delta.revision])

                pipe.send((3, "snapshot", None))
                request_id, kind, snapshot = pipe.recv()
                events.append([request_id, kind, snapshot.revision,
                               [entry.name for entry in snapshot.entries]])
            finally:
                child.stop()
            print(json.dumps(events))

        if __name__ == "__main__":
            main()
        """
    )
    assert events == [
        [1, "snapshot", 0, 0],
        [2, "reply", True, 1, 0, 1],
        [3, "snapshot", 1, ["x"]],
    ]


def test_the_compute_worker_caches_scope_revisions():
    events = run_script(
        r"""
        import json
        from python.backend_worker import worker_main
        from python.child_process import ChildProcess
        from python.worker_protocol import ScopeChange, ScopeDelta, ScopeSnapshot, StoreEntry

        def entry(name, revision, srepr):
            return StoreEntry(
                name=name,
                srepr=srepr,
                display=name,
                type_label="Integer",
                latex="",
                revision=revision,
                valid=True,
            )

        def main():
            child = ChildProcess(worker_main)
            events = []
            try:
                pipe = child.ensure()
                snapshot = ScopeSnapshot(1, (entry("x", 1, "Symbol('x')"),))
                pipe.send((1, "evaluate", "x + 1", snapshot))
                result = pipe.recv()
                events.append(["snapshot", type(result[2]).__name__, result[2].text])
                pipe.recv()  # optional variants

                delta = ScopeDelta(
                    1,
                    2,
                    (ScopeChange("x", 2, entry("x", 2, "Integer(5)")),),
                )
                pipe.send((2, "evaluate", "x + 1", delta))
                result = pipe.recv()
                events.append(["delta", type(result[2]).__name__, result[2].text])
                pipe.recv()  # optional variants
            finally:
                child.stop()
            print(json.dumps(events))

        if __name__ == "__main__":
            main()
        """
    )
    assert events == [
        ["snapshot", "ResultView", "x + 1"],
        ["delta", "ResultView", "6"],
    ]


def test_building_the_app_viewmodels_does_not_import_sympy():
    events = run_script(
        r"""
        import json
        import sys
        import tempfile
        from pathlib import Path

        from PySide6.QtCore import QCoreApplication

        from python.settings import SettingsStore
        from python.store_worker import VariableStore
        from python.viewmodel.calculation_backend import ProcessBackend
        from python.viewmodel.main_viewmodel import MainViewModel

        def main():
            app = QCoreApplication([])
            settings = SettingsStore(Path(tempfile.mkdtemp()) / "config.yaml")
            settings.load()
            store = VariableStore()
            calculator = ProcessBackend()
            variables = ProcessBackend()
            try:
                MainViewModel(
                    settings,
                    calculation_backend=calculator,
                    variables_backend=variables,
                    store_client=store,
                )
                print(json.dumps({
                    "sympy": "sympy" in sys.modules,
                    "model": "python.model" in sys.modules,
                }))
            finally:
                calculator.shutdown()
                variables.shutdown()

        if __name__ == "__main__":
            main()
        """
    )
    assert events == {"sympy": False, "model": False}


def test_the_store_client_persists_variables_between_runs():
    events = run_script(
        r"""
        import json
        import tempfile
        from pathlib import Path

        from python.store_client import StoreClient
        from python.worker_protocol import CommitRequest, StoreEntryCandidate

        def main():
            path = Path(tempfile.mkdtemp()) / "variables.json"
            first = StoreClient(path)
            try:
                first.bootstrap()
                assert first.commit(CommitRequest(
                    first.snapshot().revision,
                    StoreEntryCandidate(
                        name="a", srepr="Integer(5)", display="5",
                        type_label="Integer", latex="a = 5",
                    ),
                )).ok
            finally:
                first.close()

            second = StoreClient(path)
            try:
                snapshot = second.bootstrap()
            finally:
                second.close()

            data = json.loads(path.read_text(encoding="utf-8"))
            print(json.dumps({
                "names": [entry.name for entry in snapshot.entries],
                "sympy_version": data["sympy_version"],
            }))

        if __name__ == "__main__":
            main()
        """
    )
    assert events["names"] == ["a"]
    assert events["sympy_version"]


def test_the_store_client_bootstraps_and_commits_in_a_child():
    events = run_script(
        r"""
        import json
        from python.store_client import StoreClient
        from python.worker_protocol import CommitRequest, StoreEntryCandidate

        def main():
            client = StoreClient()
            try:
                snapshot = client.bootstrap()
                reply = client.commit(CommitRequest(
                    snapshot.revision,
                    StoreEntryCandidate(
                        name="a",
                        srepr="Integer(5)",
                        display="5",
                        type_label="Integer",
                        latex="a = 5",
                    ),
                ))
                final = client.snapshot()
                print(json.dumps({
                    "seed_revision": snapshot.revision,
                    "reply": [reply.ok, reply.revision],
                    "names": [entry.name for entry in final.entries],
                    "a": next(
                        entry.display for entry in final.entries if entry.name == "a"
                    ),
                }))
            finally:
                client.close()

        if __name__ == "__main__":
            main()
        """
    )
    assert events == {
        "seed_revision": 0,
        "reply": [True, 1],
        "names": ["a"],
        "a": "5",
    }


def test_completion_popup_loads_and_accepts_a_candidate():
    """The popup is a real QML surface: request rows, accept one, get one edit.

    The page is not shown (the suite stays offscreen), so the test drives the
    popup's public functions instead of synthesising keys. That is still the
    contract the key handler calls: `vm.completions` -> `items` ->
    `vm.applyCompletion`.
    """
    events = run_script(
        r"""
        import json
        import os
        import tempfile
        from pathlib import Path

        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

        from PySide6.QtCore import Q_ARG, QMetaObject, QObject, Qt, QTimer, QUrl
        from PySide6.QtGui import QGuiApplication
        from PySide6.QtQml import QQmlComponent, QQmlEngine
        from RinUI.core.config import RINUI_PATH

        from python.settings import SettingsStore
        from python.viewmodel.main_viewmodel import MainViewModel

        def main():
            app = QGuiApplication([])
            store = SettingsStore(Path(tempfile.mkdtemp()) / "config.yaml")
            store.load()
            vm = MainViewModel(store)

            engine = QQmlEngine()
            engine.addImportPath(str(RINUI_PATH))
            ctx = engine.rootContext()
            for name, obj in {
                "vm": vm,
                "calcVM": vm.calculator,
                "settingsVM": vm.settings,
            }.items():
                ctx.setContextProperty(name, obj)

            component = QQmlComponent(
                engine,
                QUrl.fromLocalFile(
                    str(Path("qml/pages/PrintingPage.qml").resolve())),
            )
            if component.isError():
                print(json.dumps({"errors": [str(e) for e in component.errors()]}))
                app.quit()
                return
            root = component.create()
            if root is None:
                print(json.dumps({"errors": [str(e) for e in component.errors()]}))
                app.quit()
                return

            popup = root.findChild(QObject, "completionPopup")
            editor = root.findChild(QObject, "printExpressionInput")
            area = editor.findChild(QObject, "codeTextArea") if editor else None
            if popup is None or area is None:
                print(json.dumps({
                    "errors": [str(e) for e in component.errors()],
                    "popup": popup is not None,
                    "editor": editor is not None,
                }))
                app.quit()
                return

            area.setProperty("text", "si")
            area.setProperty("cursorPosition", 2)
            requested = QMetaObject.invokeMethod(
                popup, "request", Qt.ConnectionType.DirectConnection,
                Q_ARG("QVariant", True))
            value = popup.property("items")
            rows = value.toVariant() if hasattr(value, "toVariant") else (value or [])
            labels = [row.get("label") for row in rows if isinstance(row, dict)]
            sin_index = labels.index("sin") if "sin" in labels else 0
            # The list's selection contract, without needing a real window.
            QMetaObject.invokeMethod(
                popup, "move", Qt.ConnectionType.DirectConnection,
                Q_ARG("QVariant", 1))
            moved_index = popup.property("currentIndex")
            accepted = QMetaObject.invokeMethod(
                popup, "accept", Qt.ConnectionType.DirectConnection,
                Q_ARG("QVariant", sin_index))
            print(json.dumps({
                "errors": [str(e) for e in component.errors()],
                "requested": requested,
                "accepted": accepted,
                "rows": len(rows),
                "labels": labels,
                "movedIndex": moved_index,
                "text": area.property("text"),
                "cursor": area.property("cursorPosition"),
            }))
            app.quit()

        if __name__ == "__main__":
            main()
        """
    )
    assert events["errors"] == [], events["errors"]
    assert events["requested"] is True, events
    assert events["accepted"] is True, events
    assert events["movedIndex"] == 1, events
    assert events["rows"] > 0, events
    assert "sin" in events["labels"], events
    assert events["text"] == "sin", events
    assert events["cursor"] == 3, events


def test_completion_refresh_keeps_the_list_open():
    """Typing must refine the open list, not close/reopen it or replay its entry.

    The bug was visible as a flash on every key: the caret move closed the old
    popup, the debounced request reopened it, and reassigning the JS array reset
    the ListView. This drives the same path twice in a real window and observes
    the popup's `opened` count and the list's opacity.
    """
    events = run_script(
        r"""
        import json

        import os
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

        import tempfile
        from pathlib import Path

        from PySide6.QtCore import Q_ARG, QMetaObject, QObject, Qt, QUrl
        from PySide6.QtGui import QGuiApplication
        from PySide6.QtQml import QQmlComponent, QQmlEngine
        from PySide6.QtTest import QTest
        from RinUI.core.config import RINUI_PATH

        from python.settings import SettingsStore
        from python.viewmodel.main_viewmodel import MainViewModel

        QML = '''
        import QtQuick
        import QtQuick.Controls
        import "../qml/components" as Comp

        Window {
            width: 700; height: 500; visible: true
            property int opens: 0

            Comp.CompletionPopup {
                id: popup
                editor: area
                onOpened: opens += 1
            }

            TextArea {
                id: area
                objectName: "editor"
                width: 300
                height: 100
                text: ""
            }
        }
        '''

        def main():
            app = QGuiApplication([])
            store = SettingsStore(Path(tempfile.mkdtemp()) / "config.yaml")
            store.load()
            vm = MainViewModel(store)

            engine = QQmlEngine()
            engine.addImportPath(str(RINUI_PATH))
            ctx = engine.rootContext()
            for name, obj in {
                "vm": vm,
                "calcVM": vm.calculator,
                "settingsVM": vm.settings,
            }.items():
                ctx.setContextProperty(name, obj)

            component = QQmlComponent(engine)
            component.setData(
                QML.encode(), QUrl.fromLocalFile(
                    str(Path("qml/_completion_probe.qml").resolve())))
            if component.isError():
                print(json.dumps({"errors": [str(e) for e in component.errors()]}))
                return
            root = component.create()
            if root is None:
                print(json.dumps({"errors": [str(e) for e in component.errors()]}))
                return

            popup = root.findChild(QObject, "completionPopup")
            area = root.findChild(QObject, "editor")
            view = root.findChild(QObject, "completionList")
            if popup is None or area is None or view is None:
                print(json.dumps({"missing": True}))
                return

            def request():
                QMetaObject.invokeMethod(
                    popup, "request", Qt.ConnectionType.DirectConnection,
                    Q_ARG("QVariant", True))

            QMetaObject.invokeMethod(
                area, "forceActiveFocus", Qt.ConnectionType.DirectConnection)
            QTest.qWait(100)
            area.setProperty("text", "")
            area.setProperty("cursorPosition", 0)
            request()
            QTest.qWait(400)
            first = {
                "opens": root.property("opens"),
                "visible": popup.property("visible"),
                "opacity": view.property("opacity"),
                "rows": view.property("count"),
            }

            # Refine the prefix while the list is open (the debounced path).
            area.setProperty("text", "s")
            area.setProperty("cursorPosition", 1)
            request()
            QTest.qWait(120)
            second = {
                "opens": root.property("opens"),
                "visible": popup.property("visible"),
                "opacity": view.property("opacity"),
                "rows": view.property("count"),
            }
            print(json.dumps({"first": first, "second": second}))

        if __name__ == "__main__":
            main()
        """
    )
    assert events["first"]["visible"] is True, events
    assert events["first"]["rows"] > 0, events
    assert events["second"]["visible"] is True, events
    assert events["second"]["opens"] == events["first"]["opens"], events
    assert events["second"]["opacity"] > 0.9, events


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
