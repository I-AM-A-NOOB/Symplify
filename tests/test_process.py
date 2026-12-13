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
        from PySide6.QtTest import QTest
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


def test_soft_keyboard_pairs_and_closes_brackets():
    """A soft-key `(` opens a pair just like the physical key does.

    `InputPane.insertToInput` used to call `TextArea.insert` directly, bypassing
    `editing.apply`: the on-screen `(` inserted a lone bracket, `)` inserted a
    second closer instead of stepping over the existing one, wrapping a
    selection was impossible, and soft Backspace could not delete an empty pair
    or an indentation level. The soft path now uses the same `editCode` action.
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
            @Slot(str)
            def finish(self, payload):
                print(payload)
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
        import "components"

        Window {
            width: 900
            height: 600
            visible: true

            InputPane { id: pane; anchors.fill: parent }

            Timer {
                interval: 700
                running: true
                onTriggered: {
                    pane.codeInput.forceActiveFocus()
                    calcVM.inputText = ""
                    pane.codeInput.cursorPosition = 0

                    pane.insertToInput("(")
                    const pair = [pane.codeInput.text,
                                  pane.codeInput.cursorPosition]

                    pane.insertToInput("x")
                    const typed = [pane.codeInput.text,
                                   pane.codeInput.cursorPosition]

                    pane.insertToInput(")")
                    const skipped = [pane.codeInput.text,
                                     pane.codeInput.cursorPosition]

                    calcVM.inputText = ""
                    pane.codeInput.cursorPosition = 0
                    pane.insertToInput("(")
                    pane.backspaceInput()
                    const emptyPair = [pane.codeInput.text,
                                       pane.codeInput.cursorPosition]

                    calcVM.inputText = "xy"
                    pane.codeInput.cursorPosition = 2
                    pane.codeInput.select(0, 2)
                    pane.insertToInput("[")
                    const wrapped = [pane.codeInput.text,
                                     pane.codeInput.selectionStart,
                                     pane.codeInput.selectionEnd]

                    calcVM.inputText = "    "
                    pane.codeInput.cursorPosition = 4
                    pane.backspaceInput()
                    const dedented = [pane.codeInput.text,
                                      pane.codeInput.cursorPosition]

                    probe.finish(JSON.stringify(
                        [pair, typed, skipped, emptyPair, wrapped, dedented]))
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
        ["()", 1],
        ["(x)", 2],
        ["(x)", 3],
        ["", 0],
        ["[xy]", 1, 3],
        ["", 0],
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

            signature = root.findChild(QObject, "signaturePopup")
            area.setProperty("text", "sin(")
            area.setProperty("cursorPosition", 4)
            QMetaObject.invokeMethod(
                signature, "refresh", Qt.ConnectionType.DirectConnection,
                Q_ARG("QVariant", True))
            sv = signature.property("signature")
            info = sv.toVariant() if hasattr(sv, "toVariant") else (sv or {})

            print(json.dumps({
                "errors": [str(e) for e in component.errors()],
                "requested": requested,
                "accepted": accepted,
                "rows": len(rows),
                "labels": labels,
                "movedIndex": moved_index,
                "text": area.property("text"),
                "cursor": area.property("cursorPosition"),
                "signature": info.get("html"),
                "activeParameter": info.get("activeParameter"),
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
    assert events["text"] == "sin(", events
    assert events["cursor"] == 4, events
    assert "<b>arg</b>" in events["signature"], events
    assert events["activeParameter"] == 0, events


def test_hover_popup_describes_the_name_under_the_pointer():
    """The real card: `vm.hover` -> the card's QVariantMap.

    This drives `showTextPosition`, the dwell's half below the pointer mapping,
    so it checks the data path rather than hit testing (`vm.hover` -> card). A
    position over an argument must close the card again rather than keep the
    previous name. The pointer mapping itself has its own real-pointer test
    below.
    """
    events = run_script(
        r"""
        import json
        import os
        import tempfile
        from pathlib import Path

        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

        from PySide6.QtCore import Q_ARG, QMetaObject, QObject, QPointF, Qt, QUrl
        from PySide6.QtGui import QGuiApplication
        from PySide6.QtQml import QQmlComponent, QQmlEngine
        from PySide6.QtTest import QTest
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

            hover = root.findChild(QObject, "hoverPopup")
            signature = root.findChild(QObject, "signaturePopup")
            completion = root.findChild(QObject, "completionPopup")
            editor = root.findChild(QObject, "printExpressionInput")
            area = editor.findChild(QObject, "codeTextArea") if editor else None
            if hover is None or signature is None or completion is None or area is None:
                print(json.dumps({
                    "errors": [str(e) for e in component.errors()],
                    "popup": hover is not None,
                    "signature": signature is not None,
                    "completion": completion is not None,
                    "editor": editor is not None,
                }))
                app.quit()
                return

            def card():
                value = hover.property("info")
                info = value.toVariant() if hasattr(value, "toVariant") else (value or {})
                return info or {}

            def show(index):
                QMetaObject.invokeMethod(
                    hover, "showTextPosition", Qt.ConnectionType.DirectConnection,
                    Q_ARG("QVariant", index))

            area.setProperty("text", "sin(0)")
            show(1)
            first = card()

            show(4)
            after = card()

            print(json.dumps({
                "errors": [str(e) for e in component.errors()],
                "first": first,
                "after": after,
            }))
            app.quit()

        if __name__ == "__main__":
            main()
        """
    )
    assert events["errors"] == [], events["errors"]
    assert events["first"]["name"] == "sin", events
    assert events["first"]["kind"] == "function", events
    assert events["first"]["signature"] == "sin(arg)", events
    assert "sine function" in events["first"]["documentation"], events
    # The pointer moved from the name to its argument: the card is cleared.
    assert events["after"] == {}, events


def test_hover_hit_tests_the_real_editor_layout():
    """The glyph hit test against a real Qt text layout.

    Qt's ``positionAt`` splits every character at its midpoint, so the right
    half of ``sin``'s ``n`` answers the insertion point after it and the old
    card disappeared while the pointer was on the glyph; padding and blank
    space below the line snapped in to the nearest text and opened a card where
    no glyph is. ``hover.character_at`` (behind ``vm.hoverAt``) only uses
    ``positionAt`` to nominate the two neighbouring characters and lets the
    caret rectangles decide the cell.
    """
    events = run_script(
        r"""
        import json
        import os
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

        import tempfile
        from pathlib import Path

        from PySide6.QtCore import QObject, QUrl
        from PySide6.QtGui import QGuiApplication
        from PySide6.QtQml import QQmlComponent, QQmlEngine
        from PySide6.QtTest import QTest

        from python.settings import SettingsStore
        from python.viewmodel.main_viewmodel import MainViewModel

        QML = '''
        import QtQuick
        import QtQuick.Controls

        Window {
            width: 700; height: 400; visible: true

            TextArea {
                objectName: "editor"
                x: 0; y: 0
                width: 340; height: 110
                text: "sin(x) + n"
                font.family: "Consolas"; font.pixelSize: 16
                leftPadding: 8; topPadding: 6
            }
        }
        '''

        def main():
            app = QGuiApplication([])
            store = SettingsStore(Path(tempfile.mkdtemp()) / "config.yaml")
            store.load()
            vm = MainViewModel(store)

            engine = QQmlEngine()
            ctx = engine.rootContext()
            ctx.setContextProperty("vm", vm)
            component = QQmlComponent(engine)
            component.setData(
                QML.encode(), QUrl.fromLocalFile(
                    str(Path("qml/_hover_layout_probe.qml").resolve())))
            if component.isError():
                print(json.dumps({"errors": [str(e) for e in component.errors()]}))
                return
            root = component.create()
            if root is None:
                print(json.dumps({"errors": [str(e) for e in component.errors()]}))
                return

            area = root.findChild(QObject, "editor")
            if area is None:
                print(json.dumps({"missing": True}))
                return
            QTest.qWait(300)     # first layout, so the cell rects are real

            def hit(x, y):
                answer = vm.hoverAt(area, float(x), float(y))
                return (answer or {}).get("name", "")

            def cell(i):
                return area.positionToRectangle(i)

            text = area.property("text")
            line = cell(0)
            y = line.y() + line.height() / 2
            n = text.index("sin") + 2                  # the `n` of `sin`
            before, after = cell(n), cell(n + 1)
            right_half = before.x() + (after.x() - before.x()) * 0.75
            end = cell(len(text))

            print(json.dumps({
                "errors": [str(e) for e in component.errors()],
                "text": text,
                # The old mapping's answer, for the record: the caret after `n`.
                "nearest": area.positionAt(right_half, y),
                "midpoint": n,
                "rightHalf": hit(right_half, y),
                "leftHalf": hit(cell(0).x() + 2, y),
                "leftPadding": hit(cell(0).x() - 5, y),
                "belowLine": hit(cell(0).x() + 2,
                                 line.y() + line.height() + 30),
                "afterLine": hit(end.x() + 40, y),
            }))
            app.quit()

        if __name__ == "__main__":
            main()
        """
    )
    assert events["errors"] == [], events["errors"]
    assert events["text"] == "sin(x) + n", events
    # The contract this fix compensates for: Qt splits the glyph at its middle.
    assert events["nearest"] == events["midpoint"] + 1, events
    assert events["rightHalf"] == "sin", events    # the old dead zone
    assert events["leftHalf"] == "sin", events
    assert events["leftPadding"] == "", events
    assert events["belowLine"] == "", events
    assert events["afterLine"] == "", events


def test_the_hover_popup_asks_for_the_glyph_and_shows_the_card():
    """The popup's pointer door: ``showAt`` -> ``vm.hoverAt`` -> the card.

    The editor is a stub with fixed glyph cells, so this stays a test of the
    QML/Python contract (the coordinate the ``HoverHandler`` hands over, the
    function names and result shape) rather than of font metrics. RinUI's theme
    singleton zeroes text metrics under the offscreen platform, which is why
    the popup cannot carry a real ``TextArea`` here; the real layout is covered
    by the test above.
    """
    events = run_script(
        r"""
        import json
        import os
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

        import tempfile
        from pathlib import Path

        from PySide6.QtCore import (
            Q_ARG, QMetaObject, QObject, QPointF, Property, QRectF, Slot, Qt,
            QUrl,
        )
        from PySide6.QtGui import QGuiApplication
        from PySide6.QtQml import QQmlComponent, QQmlEngine
        from PySide6.QtTest import QTest
        from RinUI.core.config import RINUI_PATH

        from python.settings import SettingsStore
        from python.viewmodel.main_viewmodel import MainViewModel

        QML = '''
        import QtQuick
        import "../qml/components" as Comp

        Window {
            width: 700; height: 400; visible: true

            /* The code box's own size: narrower and shorter than the card, as
               the Calculator's Code/Assign inputs are. */
            Item {
                x: 20; y: 20; width: 340; height: 110

                Comp.HoverPopup {
                    objectName: "hoverPopup"
                    editor: fake
                }
            }
        }
        '''

        class FakeEditor(QObject):
            '''Cells are 10px wide from x=8 on one 20px-high line.'''

            def __init__(self, text):
                super().__init__()
                self._text = text

            def _get_text(self):
                return self._text

            text = Property(str, _get_text, constant=True)

            def _get_read_only(self):
                return False

            readOnly = Property(bool, _get_read_only, constant=True)

            def _get_width(self):
                return 200.0

            width = Property(float, _get_width, constant=True)

            @Slot(float, float, result=int)
            def positionAt(self, x, y):
                # Qt's contract: nearest insertion point, split at the midpoint.
                return min(len(self._text), max(0, int((x - 8 + 5) // 10)))

            @Slot(int, result="QRectF")
            def positionToRectangle(self, index):
                return QRectF(8.0 + 10.0 * index, 0.0, 1.0, 20.0)

            @Slot(QObject, float, float, result=QPointF)
            def mapToItem(self, item, x, y):
                return QPointF(20.0 + x, 20.0 + y)

        def main():
            app = QGuiApplication([])
            store = SettingsStore(Path(tempfile.mkdtemp()) / "config.yaml")
            store.load()
            vm = MainViewModel(store)

            engine = QQmlEngine()
            engine.addImportPath(str(RINUI_PATH))
            ctx = engine.rootContext()
            fake = FakeEditor("sin(x) + n")
            for name, obj in {
                "vm": vm,
                "settingsVM": vm.settings,
                "fake": fake,
            }.items():
                ctx.setContextProperty(name, obj)

            component = QQmlComponent(engine)
            component.setData(
                QML.encode(), QUrl.fromLocalFile(
                    str(Path("qml/_hover_popup_probe.qml").resolve())))
            if component.isError():
                print(json.dumps({"errors": [str(e) for e in component.errors()]}))
                return
            root = component.create()
            if root is None:
                print(json.dumps({"errors": [str(e) for e in component.errors()]}))
                return

            hover = root.findChild(QObject, "hoverPopup")
            if hover is None:
                print(json.dumps({"missing": True}))
                return

            def show(x, y):
                QMetaObject.invokeMethod(
                    hover, "showAt", Qt.ConnectionType.DirectConnection,
                    Q_ARG("QVariant", QPointF(x, y)))
                QTest.qWait(50)
                value = hover.property("info")
                info = value.toVariant() if hasattr(value, "toVariant") else (value or {})
                return (info or {}).get("name", "")

            def note(x, y):
                QMetaObject.invokeMethod(
                    hover, "notePointer", Qt.ConnectionType.DirectConnection,
                    Q_ARG("QVariant", QPointF(x, y)))

            def name():
                value = hover.property("info")
                info = value.toVariant() if hasattr(value, "toVariant") else (value or {})
                return (info or {}).get("name", "")

            # The dwell path: the pointer rests on `sin`'s `n` and the card
            # must survive the same-point hover event the window system
            # re-sends when a window appears there (measured: every open was
            # followed by one such event and a close — the blink).
            note(35, 10)
            QTest.qWait(500)
            dwell = name()
            placed = (hover.property("x"), hover.property("y"))
            note(35, 10)
            QTest.qWait(80)
            repeated = name()
            note(2, 10)                 # a real move: padding, delayed close
            QTest.qWait(80)
            moving = name()             # the grace period keeps the old card
            QTest.qWait(300)
            moved = name()

            print(json.dumps({
                "errors": [str(e) for e in component.errors()],
                "rightHalf": show(35, 10),   # 75% across `sin`'s `n`
                "leftHalf": show(9, 10),
                "padding": show(2, 10),
                "below": show(30, 60),
                "afterLine": show(128, 10),
                "dwell": dwell,
                "placed": list(placed),
                "repeated": repeated,
                "moving": moving,
                "moved": moved,
            }))
            app.quit()

        if __name__ == "__main__":
            main()
        """
    )
    assert events["errors"] == [], events["errors"]
    assert events["rightHalf"] == "sin", events   # Qt would answer index 3
    assert events["leftHalf"] == "sin", events
    assert events["padding"] == "", events
    assert events["below"] == "", events
    assert events["afterLine"] == "", events
    assert events["dwell"] == "sin", events
    # Placed from the window, not clamped to the 340x110 box: the old clamp put
    # the 380px-wide card at the box's x=0, on top of the pointer (35, 10).
    assert events["placed"][0] > 0, events
    assert events["placed"][1] > 10, events
    assert events["repeated"] == "sin", events    # the same-point event
    assert events["moving"] == "sin", events      # the grace period
    assert events["moved"] == "", events


def test_hover_card_and_signature_help_never_share_the_surface():
    """Pointer hover temporarily outranks signature help; the caret hint returns.

    The editor must keep showing signature help when the pointer merely enters
    the box; only a real hover over a name closes it. Leaving the name opens it
    again. The test drives the same methods the HoverHandler calls.
    """
    events = run_script(
        r"""
        import json
        import os
        import tempfile
        from pathlib import Path

        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        os.environ["QML_DISABLE_DISK_CACHE"] = "1"

        from PySide6.QtCore import Q_ARG, QMetaObject, QObject, QPointF, Qt, QUrl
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
            width: 700
            height: 500
            visible: true
            Comp.CodeScrollArea {
                objectName: "codeInput"
                width: 400
                height: 150
            }
        }
        '''

        def main():
            app = QGuiApplication([])
            store = SettingsStore(Path(tempfile.mkdtemp()) / "config.yaml")
            store.load()
            vm = MainViewModel(store, initial_variables={"answer": 42})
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
                QML.encode(),
                QUrl.fromLocalFile(
                    str(Path("qml/_hover_priority_probe.qml").resolve())))
            root = component.create()
            if root is None or component.isError():
                print(json.dumps({"errors": [str(e) for e in component.errors()]}))
                return
            area = root.findChild(QObject, "codeTextArea")
            signature = root.findChild(QObject, "signaturePopup")
            hover = root.findChild(QObject, "hoverPopup")
            completion = root.findChild(QObject, "completionPopup")
            if None in (area, signature, hover, completion):
                print(json.dumps({"missing": True}))
                return
            QMetaObject.invokeMethod(
                area, "forceActiveFocus", Qt.ConnectionType.DirectConnection)
            QTest.qWait(200)
            area.setProperty("text", "sin(0)")
            area.setProperty("cursorPosition", 4)
            QTest.qWait(150)
            QMetaObject.invokeMethod(
                completion, "close", Qt.ConnectionType.DirectConnection)
            QTest.qWait(100)
            before = {
                "signature": signature.property("visible"),
                "hover": hover.property("visible"),
            }
            QMetaObject.invokeMethod(
                hover, "showTextPosition", Qt.ConnectionType.DirectConnection,
                Q_ARG("QVariant", 1))
            QTest.qWait(200)
            on_name = {
                "signature": signature.property("visible"),
                "hover": hover.property("visible"),
            }
            QMetaObject.invokeMethod(
                hover, "showTextPosition", Qt.ConnectionType.DirectConnection,
                Q_ARG("QVariant", 4))
            QTest.qWait(200)
            after = {
                "signature": signature.property("visible"),
                "hover": hover.property("visible"),
            }
            sigText = root.findChild(QObject, "signatureText")
            if sigText is not None:
                QMetaObject.invokeMethod(
                    sigText, "forceActiveFocus", Qt.ConnectionType.DirectConnection)
                QTest.qWait(120)
                QMetaObject.invokeMethod(
                    sigText, "selectAll", Qt.ConnectionType.DirectConnection)
                QTest.qWait(80)
            sigFocused = sigText.property("activeFocus") if sigText else False
            sigSelected = len(sigText.property("selectedText") or "") if sigText else 0
            sigStillVisible = signature.property("visible")
            # A worker failure's span becomes a diagnostic card on the same
            # pointer gesture, not a name card.
            vm.calculator.calculate("foo(2)")
            area.setProperty("text", "foo(2)")
            area.setProperty("cursorPosition", 0)
            QTest.qWait(150)
            QMetaObject.invokeMethod(
                completion, "close", Qt.ConnectionType.DirectConnection)
            QTest.qWait(100)
            QMetaObject.invokeMethod(
                hover, "showTextPosition", Qt.ConnectionType.DirectConnection,
                Q_ARG("QVariant", 0))
            QTest.qWait(200)
            value = hover.property("info")
            diagnostic = value.toVariant() if hasattr(value, "toVariant") else (value or {})
            diagnosticVisible = hover.property("visible")
            docs = hover.findChild(QObject, "completionDocsText")
            docsScroll = hover.findChild(QObject, "completionDocsScroll")
            docsBar = hover.findChild(QObject, "completionDocsBar")
            fixButton = hover.findChild(QObject, "completionFixButton")
            fixAllButton = hover.findChild(QObject, "completionFixAllButton")
            # A move while the card is up must not close it immediately: the
            # pointer may be crossing the gap onto the card.
            QMetaObject.invokeMethod(
                hover, "notePointer", Qt.ConnectionType.DirectConnection,
                Q_ARG("QVariant", QPointF(20, 20)))
            keptAfterMove = hover.property("visible")
            # The real pointer is on the card at this point; the offscreen probe
            # sets the same state explicitly. (Focusing the offscreen TextEdit
            # itself is not meaningful: with no physical pointer the editor's
            # HoverHandler sends synthetic leave/enter events.)
            QMetaObject.invokeMethod(
                hover, "leaveEditor", Qt.ConnectionType.DirectConnection)
            QMetaObject.invokeMethod(
                hover, "noteCardHovered", Qt.ConnectionType.DirectConnection,
                Q_ARG("QVariant", True))
            QTest.qWait(300)
            keptOnCard = hover.property("visible")
            QMetaObject.invokeMethod(
                hover, "noteCardHovered", Qt.ConnectionType.DirectConnection,
                Q_ARG("QVariant", False))
            # Offscreen has no real pointer, so the editor's HoverHandler can
            # report hovered again after the synthetic leave; the timer logic is
            # what this probe owns.
            hover.setProperty("editorHovered", False)
            QTest.qWait(400)
            closedAfterCard = not hover.property("visible")
            # A variable card carries a highlighted `name = value` line.
            area.setProperty("text", "answer")
            area.setProperty("cursorPosition", 0)
            QTest.qWait(100)
            QMetaObject.invokeMethod(
                completion, "close", Qt.ConnectionType.DirectConnection)
            QMetaObject.invokeMethod(
                hover, "showTextPosition", Qt.ConnectionType.DirectConnection,
                Q_ARG("QVariant", 0))
            QTest.qWait(200)
            variable_value = hover.property("info")
            variable_value = (
                variable_value.toVariant()
                if hasattr(variable_value, "toVariant") else (variable_value or {}))
            value_text = hover.findChild(QObject, "hoverValueText")
            value_html = value_text.property("text") if value_text is not None else ""
            print(json.dumps({
                "errors": [str(e) for e in component.errors()],
                "before": before,
                "onName": on_name,
                "after": after,
                "sigFocused": sigFocused,
                "sigSelected": sigSelected,
                "sigStillVisible": sigStillVisible,
                "diagnostic": diagnostic,
                "diagnosticVisible": diagnosticVisible,
                "docs": docs is not None,
                "docsScroll": docsScroll is not None,
                "docsBar": docsBar is not None,
                "fixButton": fixButton is not None,
                "fixAllButton": fixAllButton is not None,
                "selectable": bool(docs.property("selectByMouse")) if docs is not None else False,
                "readOnly": bool(docs.property("readOnly")) if docs is not None else False,
                "keptAfterMove": keptAfterMove,
                "keptOnCard": keptOnCard,
                "closedAfterCard": closedAfterCard,
                "value": variable_value.get("value", ""),
                "valueText": value_text is not None,
                "valueHtml": value_html,
            }))
            app.quit()

        if __name__ == "__main__":
            main()
        """
    )
    assert events["errors"] == [], events["errors"]
    assert events["before"] == {"signature": True, "hover": False}, events
    assert events["onName"] == {"signature": False, "hover": True}, events
    assert events["after"] == {"signature": True, "hover": False}, events
    assert events["sigFocused"] is True, events
    assert events["sigSelected"] > 0, events
    assert events["sigStillVisible"] is True, events
    assert events["diagnostic"]["kind"] == "diagnostic", events
    assert events["diagnostic"]["code"] == "unknown-function", events
    assert "unknown function" in events["diagnostic"]["message"], events
    assert events["diagnosticVisible"] is True, events
    assert events["docs"] is True, events
    assert events["docsScroll"] is True, events
    assert events["docsBar"] is True, events
    assert events["fixButton"] is True, events
    assert events["fixAllButton"] is True, events
    assert events["selectable"] is True, events
    assert events["readOnly"] is True, events
    assert events["keptAfterMove"] is True, events
    assert events["keptOnCard"] is True, events
    assert events["closedAfterCard"] is True, events
    assert events["value"] == "42", events
    assert events["valueText"] is True, events
    assert "<span" in events["valueHtml"], events
    assert "answer" in events["valueHtml"], events
    assert "42" in events["valueHtml"], events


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

        from PySide6.QtCore import (
            Q_ARG, QCoreApplication, QEvent, QMetaObject, QObject, Qt, QUrl,
        )
        from PySide6.QtGui import QGuiApplication, QKeyEvent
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
            docs = root.findChild(QObject, "completionDocsText")
            docsPane = root.findChild(QObject, "completionDocsPane")
            if popup is None or area is None or view is None or docs is None:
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
                "docsVisible": popup.property("hasDocs"),
                "docsLength": len(docs.property("text") or ""),
                "docsX": docsPane.property("x"),
                "listWidth": view.property("width"),
            }

            # The document body is selectable/copyable while the list stays
            # open: focusing it must not close the popup.
            QMetaObject.invokeMethod(
                docs, "forceActiveFocus", Qt.ConnectionType.DirectConnection)
            QTest.qWait(100)
            first["docFocus"] = docs.property("activeFocus")
            first["stillOpen"] = popup.property("visible")
            QMetaObject.invokeMethod(
                docs, "selectAll", Qt.ConnectionType.DirectConnection)
            QTest.qWait(50)
            first["selected"] = len(docs.property("selectedText") or "")
            # The document owns focus after a drag; the list keys must still
            # move the completion selection from there.
            for key in (Qt.Key_Down, Qt.Key_Up):
                for kind in (QEvent.KeyPress, QEvent.KeyRelease):
                    QCoreApplication.sendEvent(
                        root, QKeyEvent(kind, key, Qt.NoModifier))
                QTest.qWait(80)
                first["down" if key == Qt.Key_Down else "up"] = (
                    popup.property("currentIndex"))
            QMetaObject.invokeMethod(
                area, "forceActiveFocus", Qt.ConnectionType.DirectConnection)
            QTest.qWait(100)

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
    assert events["first"]["docsVisible"] is True, events
    assert events["first"]["docsLength"] > 0, events
    assert events["first"]["docsX"] >= events["first"]["listWidth"], events
    assert events["first"]["docFocus"] is True, events
    assert events["first"]["stillOpen"] is True, events
    assert events["first"]["selected"] > 0, events
    assert events["first"]["down"] == 1, events
    assert events["first"]["up"] == 0, events
    assert events["second"]["visible"] is True, events
    assert events["second"]["opens"] == events["first"]["opens"], events
    assert events["second"]["opacity"] > 0.9, events


def test_completion_document_focus_ignores_a_pending_refresh():
    """Moving into the document must not let the last keystroke's debounce close it.

    The bug: a keypress starts the 90ms refresh timer; the reader reaches the
    document first, so `request(false)` sees an unfocused editor and closes the
    list under the pointer. Focus in the document is not "left the input": the
    pending automatic refresh is dropped instead.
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
            property int closes: 0

            Comp.CompletionPopup {
                id: popup
                editor: area
                onOpened: opens += 1
                onClosed: closes += 1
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
            docs = root.findChild(QObject, "completionDocsText")
            if popup is None or area is None or docs is None:
                print(json.dumps({"missing": True}))
                return

            QMetaObject.invokeMethod(
                area, "forceActiveFocus", Qt.ConnectionType.DirectConnection)
            QTest.qWait(100)
            area.setProperty("text", "")
            area.setProperty("cursorPosition", 0)
            QMetaObject.invokeMethod(
                popup, "request", Qt.ConnectionType.DirectConnection,
                Q_ARG("QVariant", True))
            QTest.qWait(400)
            before = {
                "visible": popup.property("visible"),
                "docsVisible": popup.property("hasDocs"),
                "opens": root.property("opens"),
            }

            # The next keystroke starts the debounce; focus reaches the document
            # before it fires.
            area.setProperty("text", "s")
            area.setProperty("cursorPosition", 1)
            QMetaObject.invokeMethod(
                docs, "forceActiveFocus", Qt.ConnectionType.DirectConnection)
            QTest.qWait(250)

            print(json.dumps({
                "errors": [str(e) for e in component.errors()],
                "before": before,
                "after": {
                    "visible": popup.property("visible"),
                    "docsFocused": popup.property("docsFocused"),
                    "docFocus": docs.property("activeFocus"),
                    "opens": root.property("opens"),
                    "closes": root.property("closes"),
                },
            }))

        if __name__ == "__main__":
            main()
        """
    )
    assert events["errors"] == [], events["errors"]
    assert events["before"]["visible"] is True, events
    assert events["before"]["docsVisible"] is True, events
    assert events["after"]["docFocus"] is True, events
    assert events["after"]["docsFocused"] is True, events
    assert events["after"]["visible"] is True, events
    assert events["after"]["closes"] == 0, events
    assert events["after"]["opens"] == events["before"]["opens"], events


def test_completion_document_scrolls_with_the_wheel():
    """`interactive: false` keeps drag-selection but disables Flickable's wheel.

    The pane restores the wheel with a WheelHandler; the attached bar is
    RinUI's own. A 40px pane with a long document must move its contentY.
    """
    events = run_script(
        r"""
        import json
        import os
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

        import tempfile
        from pathlib import Path

        from PySide6.QtCore import QObject, QPoint, Qt, QUrl
        from PySide6.QtGui import QGuiApplication
        from PySide6.QtQml import QQmlComponent, QQmlEngine
        from PySide6.QtTest import QTest
        from RinUI.core.config import RINUI_PATH

        from python.settings import SettingsStore
        from python.viewmodel.main_viewmodel import MainViewModel

        QML = '''
        import QtQuick
        import "../qml/components" as Comp

        Window {
            width: 400; height: 200; visible: true

            Comp.CompletionDocsPane {
                objectName: "pane"
                width: 320
                height: 40
                item: ({ label: "long", documentation: "word word word word word word word word word word word word word word word word word word word word word word word word word word word word word word word word word word word word word word word word word word word word word word word word word word word word word word word word word word word word word word word word word word word word word word word word word word word word word word word word word word word word word word word word" })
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
            ctx.setContextProperty("settingsVM", vm.settings)

            component = QQmlComponent(engine)
            component.setData(
                QML.encode(), QUrl.fromLocalFile(
                    str(Path("qml/_docs_scroll_probe.qml").resolve())))
            if component.isError():
                print(json.dumps({"errors": [str(e) for e in component.errors()]}))
                return
            root = component.create()
            if root is None:
                print(json.dumps({"errors": [str(e) for e in component.errors()]}))
                return

            scroll = root.findChild(QObject, "completionDocsScroll")
            bar = root.findChild(QObject, "completionDocsBar")
            docs = root.findChild(QObject, "completionDocsText")
            if scroll is None or bar is None or docs is None:
                print(json.dumps({"missing": True}))
                return

            before = scroll.property("contentY")
            QTest.wheelEvent(root, QPoint(20, 20), QPoint(0, -120))
            QTest.qWait(150)
            after = scroll.property("contentY")
            # The wheel passes the end, then the settle animation springs back.
            QTest.qWait(700)
            settled = scroll.property("contentY")
            print(json.dumps({
                "errors": [str(e) for e in component.errors()],
                "contentHeight": scroll.property("contentHeight"),
                "height": scroll.property("height"),
                "before": before,
                "after": after,
                "settled": settled,
                "scrollWidth": scroll.property("width"),
                "barRight": bar.property("x") + bar.property("width"),
                "docsWidth": docs.property("width"),
            }))

        if __name__ == "__main__":
            main()
        """
    )
    assert events["errors"] == [], events["errors"]
    assert events["contentHeight"] > events["height"], events
    assert events["before"] == 0, events
    max_y = events["contentHeight"] - events["height"]
    assert events["after"] > max_y + 1, events       # scroll-past (overshoot)
    assert abs(events["settled"] - max_y) < 1.5, events  # spring back to the edge
    # The attached bar hugs the pane's right edge; the text leaves it a lane.
    assert abs(events["barRight"] - events["scrollWidth"]) < 1, events
    assert events["docsWidth"] <= events["scrollWidth"] - 12 + 1, events


def test_a_caret_move_cancels_a_pending_automatic_open():
    """Moving the caret while the list is closed must not let a debounce open it.

    Typing starts the 90ms refresh timer; an arrow key or click before it fires
    used to leave the timer alive, so the list surfaced after a navigation the
    reader had made to dismiss it. The following text edit must still open.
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

            Comp.CompletionPopup {
                id: popup
                editor: area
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
                    str(Path("qml/_caret_cancel_probe.qml").resolve())))
            if component.isError():
                print(json.dumps({"errors": [str(e) for e in component.errors()]}))
                return
            root = component.create()
            if root is None:
                print(json.dumps({"errors": [str(e) for e in component.errors()]}))
                return

            area = root.findChild(QObject, "editor")
            popup = root.findChild(QObject, "completionPopup")
            if area is None or popup is None:
                print(json.dumps({"missing": True}))
                return

            area.forceActiveFocus()
            QTest.qWait(150)
            popup.setProperty("armed", True)

            # Type one character; move the caret before the 90ms debounce.
            area.setProperty("text", "s")
            QTest.qWait(20)
            area.setProperty("cursorPosition", 0)
            QTest.qWait(250)
            cancelled = popup.property("visible")

            # A real edit after the navigation must still open the list.
            area.setProperty("text", "si")
            area.setProperty("cursorPosition", 2)
            QTest.qWait(300)
            reopened = popup.property("visible")
            rows = popup.property("items")
            rows = rows.toVariant() if hasattr(rows, "toVariant") else (rows or [])

            print(json.dumps({
                "errors": [str(e) for e in component.errors()],
                "cancelled": cancelled,
                "reopened": reopened,
                "rows": len(rows),
            }))

        if __name__ == "__main__":
            main()
        """
    )
    assert events["errors"] == [], events["errors"]
    assert events["cancelled"] is False, events
    assert events["reopened"] is True, events
    assert events["rows"] > 0, events


def test_ctrl_space_opens_and_escape_only_dismisses_the_card():
    """VSCode-like: no global toggle. Ctrl+Space asks; Esc dismisses this card.

    Esc must not disable code intelligence: typing after Esc opens the list
    again. A running calculation closes the overlay and hides marks temporarily.
    """
    events = run_script(
        r"""
        import json
        import os
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

        import tempfile
        from pathlib import Path

        from PySide6.QtCore import QCoreApplication, QEvent, QObject, Qt, QUrl
        from PySide6.QtGui import QGuiApplication, QKeyEvent
        from PySide6.QtQml import QQmlComponent, QQmlEngine
        from PySide6.QtTest import QTest
        from RinUI.core.config import RINUI_PATH

        from python.settings import SettingsStore
        from python.viewmodel.main_viewmodel import MainViewModel

        QML = '''
        import QtQuick
        import "../qml/components" as Comp

        Window {
            width: 700; height: 500; visible: true

            Comp.CodeScrollArea {
                objectName: "codeInput"
                width: 300
                height: 110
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
                    str(Path("qml/_code_intelligence_keys_probe.qml").resolve())))
            if component.isError():
                print(json.dumps({"errors": [str(e) for e in component.errors()]}))
                return
            root = component.create()
            if root is None:
                print(json.dumps({"errors": [str(e) for e in component.errors()]}))
                return

            area = root.findChild(QObject, "codeTextArea")
            popup = root.findChild(QObject, "completionPopup")
            if area is None or popup is None:
                print(json.dumps({"missing": True}))
                return

            def key(key_code, text="", modifiers=Qt.NoModifier):
                for kind in (QEvent.KeyPress, QEvent.KeyRelease):
                    QCoreApplication.sendEvent(
                        root, QKeyEvent(kind, key_code, modifiers, text))

            area.forceActiveFocus()
            QTest.qWait(400)
            for ch in "si":
                key(getattr(Qt, "Key_" + ch.upper()), ch)
            QTest.qWait(300)
            opened = popup.property("visible")

            key(Qt.Key_Escape)
            QTest.qWait(150)
            escaped = popup.property("visible")

            # Esc did not turn the feature off: a real edit still opens it.
            key(Qt.Key_N, "n")
            QTest.qWait(300)
            reopened = popup.property("visible")

            key(Qt.Key_Escape)
            QTest.qWait(150)
            key(Qt.Key_Space, " ", Qt.ControlModifier)
            QTest.qWait(150)
            ctrl_space = popup.property("visible")

            vm.calculator._set_backend_state(True, "calculating")
            QTest.qWait(120)
            busy = popup.property("visible")
            vm.calculator._set_backend_state(False, "ready")
            QTest.qWait(120)

            print(json.dumps({
                "errors": [str(e) for e in component.errors()],
                "opened": opened,
                "escaped": escaped,
                "reopened": reopened,
                "ctrlSpace": ctrl_space,
                "busy": busy,
            }))
            app.quit()

        if __name__ == "__main__":
            main()
        """
    )
    assert events["errors"] == [], events["errors"]
    assert events["opened"] is True, events
    assert events["escaped"] is False, events
    assert events["reopened"] is True, events
    assert events["ctrlSpace"] is True, events
    assert events["busy"] is False, events


def test_ctrl_period_applies_a_quick_fix():
    """Ctrl+. applies the first local fix in one undoable editor edit."""
    events = run_script(
        r"""
import json
import os
import tempfile
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["QML_DISABLE_DISK_CACHE"] = "1"

from PySide6.QtCore import QCoreApplication, QEvent, QObject, Qt, QUrl
from PySide6.QtGui import QGuiApplication, QKeyEvent
from PySide6.QtQml import QQmlComponent, QQmlEngine
from PySide6.QtTest import QTest

from RinUI.core.config import RINUI_PATH
from python.settings import SettingsStore
from python.viewmodel.main_viewmodel import MainViewModel

QML = '''
import QtQuick
import "../qml/components" as Comp
Window {
    width: 700
    height: 300
    visible: true
    Comp.CodeScrollArea {
        objectName: "codeInput"
        width: 400
        height: 110
    }
}
'''

def main():
    app = QGuiApplication([])
    store = SettingsStore(Path(tempfile.mkdtemp()) / "config.yaml")
    store.load()
    store.set("parser.implicit_multiplication", False)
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
        QML.encode(),
        QUrl.fromLocalFile(str(Path("qml/_quick_fix_probe.qml").resolve())),
    )
    root = component.create()
    if root is None or component.isError():
        print(json.dumps({"errors": [str(e) for e in component.errors()]}))
        return
    area = root.findChild(QObject, "codeTextArea")
    if area is None:
        print(json.dumps({"missing": True}))
        return
    area.setProperty("text", "2x")
    area.setProperty("cursorPosition", 2)
    area.forceActiveFocus()
    QTest.qWait(100)
    QCoreApplication.sendEvent(
        area,
        QKeyEvent(QEvent.KeyPress, Qt.Key_Period, Qt.ControlModifier, "."),
    )
    QTest.qWait(100)
    first_text = area.property("text")
    first_cursor = area.property("cursorPosition")
    area.setProperty("text", "2x + 3y")
    area.setProperty("cursorPosition", 8)
    all_applied = vm.applyAllQuickFixes(area)
    print(json.dumps({
        "errors": [str(e) for e in component.errors()],
        "text": first_text,
        "cursor": first_cursor,
        "allApplied": all_applied,
        "allText": area.property("text"),
    }))
    app.quit()

if __name__ == "__main__":
    main()
"""
    )
    assert events["errors"] == [], events["errors"]
    assert events["text"] == "2*x", events
    assert events["cursor"] == 2, events
    assert events["allApplied"] is True, events
    assert events["allText"] == "2*x + 3*y", events


def test_caret_navigation_never_reopens_a_closed_list():
    """The highlighter's `textChanged` must not be read as typing.

    Qt's TextEdit emits `textChanged` for selection/caret and format updates, so
    a Left/Right key in a highlighted CodeScrollArea restarted the 90ms debounce;
    a closed list then reopened on the next caret move. Only a different text
    string is an edit. Up/Down still navigate while the list is open.
    """
    events = run_script(
        r"""
        import json
        import os
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

        import tempfile
        from pathlib import Path

        from PySide6.QtCore import QCoreApplication, QEvent, QObject, Qt, QUrl
        from PySide6.QtGui import QGuiApplication, QKeyEvent
        from PySide6.QtQml import QQmlComponent, QQmlEngine
        from PySide6.QtTest import QTest
        from RinUI.core.config import RINUI_PATH

        from python.settings import SettingsStore
        from python.viewmodel.main_viewmodel import MainViewModel

        QML = '''
        import QtQuick
        import "../qml/components" as Comp

        Window {
            width: 700; height: 500; visible: true

            Comp.CodeScrollArea {
                objectName: "codeInput"
                width: 300
                height: 110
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
                    str(Path("qml/_caret_highlighter_probe.qml").resolve())))
            if component.isError():
                print(json.dumps({"errors": [str(e) for e in component.errors()]}))
                return
            root = component.create()
            if root is None:
                print(json.dumps({"errors": [str(e) for e in component.errors()]}))
                return

            area = root.findChild(QObject, "codeTextArea")
            popup = root.findChild(QObject, "completionPopup")
            if area is None or popup is None:
                print(json.dumps({"missing": True}))
                return

            def key(key_code, text=""):
                for kind in (QEvent.KeyPress, QEvent.KeyRelease):
                    QCoreApplication.sendEvent(
                        root, QKeyEvent(kind, key_code, Qt.NoModifier, text))

            def visible():
                return popup.property("visible")

            area.forceActiveFocus()
            QTest.qWait(500)
            for ch in "si":
                key(getattr(Qt, "Key_" + ch.upper()), ch)
            QTest.qWait(300)
            opened = visible()

            after_moves = []
            for _ in range(2):
                key(Qt.Key_Left)
                QTest.qWait(150)
                after_moves.append(visible())
            for _ in range(2):
                key(Qt.Key_Right)
                QTest.qWait(150)
                after_moves.append(visible())

            key(Qt.Key_N, "n")
            QTest.qWait(300)
            retyped = visible()
            for _ in range(2):
                key(Qt.Key_Down)
                QTest.qWait(100)
            down = popup.property("currentIndex")
            for _ in range(2):
                key(Qt.Key_Up)
                QTest.qWait(100)
            up = popup.property("currentIndex")

            key(Qt.Key_Escape)
            QTest.qWait(120)
            escaped = visible()
            key(Qt.Key_Left)
            QTest.qWait(150)
            after_escape = visible()

            print(json.dumps({
                "errors": [str(e) for e in component.errors()],
                "opened": opened,
                "moves": after_moves,
                "retyped": retyped,
                "down": down,
                "up": up,
                "escaped": escaped,
                "afterEscape": after_escape,
            }))

        if __name__ == "__main__":
            main()
        """
    )
    assert events["errors"] == [], events["errors"]
    assert events["opened"] is True, events
    assert events["moves"] == [False, False, False, False], events
    assert events["retyped"] is True, events
    assert events["down"] == 2, events
    assert events["up"] == 0, events
    assert events["escaped"] is False, events
    assert events["afterEscape"] is False, events


def test_the_first_keystroke_arms_automatic_completion():
    """A cold launch must not leave automatic completion disarmed.

    The popup used to learn "the page has settled" from one `Qt.callLater`
    reading the editor's focus. With a recompiled QML cache that callback can
    run before focus lands, so the first typed character closed the list and
    nothing reopened it. A key is the user edit; it arms the popup itself.
    """
    events = run_script(
        r"""
        import json
        import os
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

        import tempfile
        from pathlib import Path

        from PySide6.QtCore import QCoreApplication, QEvent, QObject, Qt, QUrl
        from PySide6.QtGui import QGuiApplication, QKeyEvent
        from PySide6.QtQml import QQmlComponent, QQmlEngine
        from PySide6.QtTest import QTest
        from RinUI.core.config import RINUI_PATH

        from python.settings import SettingsStore
        from python.viewmodel.main_viewmodel import MainViewModel

        QML = '''
        import QtQuick
        import "../qml/components" as Comp

        Window {
            width: 700; height: 500; visible: true

            Comp.CodeScrollArea {
                objectName: "codeInput"
                width: 300
                height: 110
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
                    str(Path("qml/_first_key_probe.qml").resolve())))
            if component.isError():
                print(json.dumps({"errors": [str(e) for e in component.errors()]}))
                return
            root = component.create()
            if root is None:
                print(json.dumps({"errors": [str(e) for e in component.errors()]}))
                return

            area = root.findChild(QObject, "codeTextArea")
            popup = root.findChild(QObject, "completionPopup")
            if area is None or popup is None:
                print(json.dumps({"missing": True}))
                return

            area.forceActiveFocus()
            QTest.qWait(150)
            popup.setProperty("armed", False)
            for kind in (QEvent.KeyPress, QEvent.KeyRelease):
                QCoreApplication.sendEvent(
                    root, QKeyEvent(kind, Qt.Key_S, Qt.NoModifier, "s"))
            QTest.qWait(300)

            rows = popup.property("items")
            rows = rows.toVariant() if hasattr(rows, "toVariant") else (rows or [])
            print(json.dumps({
                "errors": [str(e) for e in component.errors()],
                "armed": popup.property("armed"),
                "text": area.property("text"),
                "visible": popup.property("visible"),
                "rows": len(rows),
            }))

        if __name__ == "__main__":
            main()
        """
    )
    assert events["errors"] == [], events["errors"]
    assert events["armed"] is True, events
    assert events["text"] == "s", events
    assert events["visible"] is True, events
    assert events["rows"] > 0, events


def test_completion_popup_follows_the_caret_across_the_window():
    """The popup is wider than the input once docs open; it must still track x/y.

    Clamping to `parent.width` pinned a 621px popup to x=0 in a 300px input.
    The viewport is the window, and the fake editor's `cursorRectangleChanged`
    is the same signal path the real TextArea uses.
    """
    events = run_script(
        r"""
        import json
        import os
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

        import tempfile
        from pathlib import Path

        from PySide6.QtCore import QObject, QRectF, Qt, QUrl
        from PySide6.QtGui import QGuiApplication
        from PySide6.QtQml import QQmlComponent, QQmlEngine
        from PySide6.QtQuick import QQuickItem
        from PySide6.QtTest import QTest
        from RinUI.core.config import RINUI_PATH

        from python.settings import SettingsStore
        from python.viewmodel.main_viewmodel import MainViewModel

        QML = '''
        import QtQuick
        import "../qml/components" as Comp

        Window {
            width: 900; height: 600; visible: true

            Comp.CompletionPopup {
                id: popup
                editor: fake
            }

            Item {
                id: fake
                objectName: "fake"
                x: 0; y: 200; width: 300; height: 80
                focus: true
                property rect cursorRectangle: Qt.rect(10, 0, 1, 17)
                property string text: "sin"
                property int cursorPosition: 3
                property int selectionStart: 3
                property int selectionEnd: 3
                property bool readOnly: false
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
                    str(Path("qml/_follow_probe.qml").resolve())))
            if component.isError():
                print(json.dumps({"errors": [str(e) for e in component.errors()]}))
                return
            root = component.create()
            if root is None:
                print(json.dumps({"errors": [str(e) for e in component.errors()]}))
                return

            popup = root.findChild(QObject, "completionPopup")
            fake = root.findChild(QQuickItem, "fake")
            if popup is None or fake is None:
                print(json.dumps({"missing": True}))
                return

            fake.forceActiveFocus()
            popup.setProperty("items", [{
                "label": "sin",
                "insertText": "sin",
                "kind": "function",
                "detail": "function",
                "replaceStart": 0,
                "replaceEnd": 3,
                "caretOffset": 3,
                "documentation": "doc",
                "signature": "sin(arg)",
            }])
            popup.open()
            QTest.qWait(100)

            def moved(x, y):
                fake.setProperty("cursorRectangle", QRectF(x, y, 1, 17))
                QTest.qWait(50)
                return [popup.property("x"), popup.property("y")]

            print(json.dumps({
                "errors": [str(e) for e in component.errors()],
                "focus": fake.property("activeFocus"),
                "width": popup.property("width"),
                "inputWidth": fake.property("width"),
                "first": moved(20, 0),
                "second": moved(200, 50),
            }))

        if __name__ == "__main__":
            main()
        """
    )
    assert events["errors"] == [], events["errors"]
    assert events["focus"] is True, events
    assert events["width"] > events["inputWidth"], events
    assert events["first"][0] == 20, events
    assert events["second"][0] == 200, events
    assert events["second"][1] > events["first"][1], events


def test_ctrl_space_invokes_completion_from_a_code_scroll_area():
    """The real key path: CodeScrollArea -> completion.handleKey -> request.

    This is the invocation contract a reader uses; it must not depend on the
    popup having been armed by an earlier edit.
    """
    events = run_script(
        r"""
        import json
        import os
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

        import tempfile
        from pathlib import Path

        from PySide6.QtCore import QCoreApplication, QEvent, QObject, Qt, QUrl
        from PySide6.QtGui import QGuiApplication, QKeyEvent
        from PySide6.QtQml import QQmlComponent, QQmlEngine
        from PySide6.QtTest import QTest
        from RinUI.core.config import RINUI_PATH

        from python.settings import SettingsStore
        from python.viewmodel.main_viewmodel import MainViewModel

        QML = '''
        import QtQuick
        import "../qml/components" as Comp

        Window {
            width: 700; height: 500; visible: true

            Comp.CodeScrollArea {
                objectName: "codeInput"
                width: 300
                height: 110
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
                    str(Path("qml/_keys_probe.qml").resolve())))
            if component.isError():
                print(json.dumps({"errors": [str(e) for e in component.errors()]}))
                return
            root = component.create()
            if root is None:
                print(json.dumps({"errors": [str(e) for e in component.errors()]}))
                return

            area = root.findChild(QObject, "codeTextArea")
            popup = root.findChild(QObject, "completionPopup")
            if area is None or popup is None:
                print(json.dumps({"missing": True}))
                return

            area.forceActiveFocus()
            QTest.qWait(150)
            for kind in (QEvent.KeyPress, QEvent.KeyRelease):
                QCoreApplication.sendEvent(
                    root, QKeyEvent(kind, Qt.Key_Space, Qt.ControlModifier, " "))
            QTest.qWait(300)

            rows = popup.property("items")
            rows = rows.toVariant() if hasattr(rows, "toVariant") else (rows or [])
            print(json.dumps({
                "errors": [str(e) for e in component.errors()],
                "focus": area.property("activeFocus"),
                "visible": popup.property("visible"),
                "rows": len(rows),
            }))

        if __name__ == "__main__":
            main()
        """
    )
    assert events["errors"] == [], events["errors"]
    assert events["focus"] is True, events
    assert events["visible"] is True, events
    assert events["rows"] > 0, events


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
