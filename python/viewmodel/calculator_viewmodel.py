"""Calculator viewmodel for the QML Symplify app.

Exposes the Calculator model to QML through typed properties and slots.
The widgets app's eager plot-data computation (``create_plot_data`` /
``compute_plot_data``) and legacy assignment path are not carried over.
"""

import random
from collections.abc import Callable
from typing import TYPE_CHECKING, Any

from PySide6.QtCore import Property, QCoreApplication, QObject, QTimer, Signal, Slot
from qmlmathplot import Curve, Plot
from qmlmathplot.protocol import Program

from ..diagnostics import Diagnostic, semantic_diagnostic
from ..latex_render import LatexStyle, svg_data_url
from ..names import reserved_name_kind
from ..plot_render import render_mode
from ..worker_protocol import (
    PRINT_FORMATS,
    Assignment,
    ParsePolicy,
    PrintExpression,
    PrintRequest,
    PrintResult,
    ResultView,
    StoreEntryCandidate,
)
from .history_viewmodel import HistoryModel
from .input_mode import InputMode
from .latex_jobs import LatexJobs
from .latex_service import LatexRenderService
from .log_viewmodel import LogViewModel
from .warnings import localize_warning, reserved_warning

if TYPE_CHECKING:
    from .variables_viewmodel import VariablesModel

#: The plot's theme, per UI side: Matplotlib's own default and its
#: `dark_background` counterpart (qmlmathplot ships both as style sheets). The
#: plot follows the app's theme (the window re-applies this on every switch), and
#: the theme name is the whole of that: the style owns its colours, so nothing
#: here paints over them.
PLOT_THEMES = {False: "default", True: "dark_background"}

#: The random watermark's default pool, used when the settings pool is empty.
#: Pure mathematics only, so nothing drawn can ever be wrong; the shipped keys
#: in `python/settings.py` mirror this list.
WATERMARK_POOL = (
    r"e^{i\pi}+1=0",
    r"\sum_{n=1}^{\infty}\frac{1}{n^{2}}=\frac{\pi^{2}}{6}",
    r"\int_{-\infty}^{\infty} e^{-x^{2}}\,\mathrm{d}x=\sqrt{\pi}",
    r"\lim_{x\to 0}\frac{\sin x}{x}=1",
    r"\nabla\cdot\mathbf{B}=0",
)

#: The watermark's typesetting size, in points — fixed on purpose. It is a mark
#: in an empty pane, not a result: it must not follow the result size setting and
#: must not be scaled up to the pane, or a long pool item outgrows the formula it
#: stands in for.
WATERMARK_SIZE = 48


class CalculatorViewModel(QObject):
    """Connects the Calculator model to the QML calculator page.

    Signals:
        inputModeChanged: Emitted when the input mode changes.
        plotChanged: Emitted when the plot's curves or its error changed.
        warningOccurred: Emitted when the user assigns to a SymPy built-in or to
            a plotting variable.
            Args:
                title (str): Warning title.
                content (str): Warning content.
    """

    inputModeChanged = Signal()
    keyboardCollapsedChanged = Signal()
    inputTextChanged = Signal()
    assignInputChanged = Signal()
    resultChanged = Signal()
    watermarkChanged = Signal()
    variantsChanged = Signal()
    plotChanged = Signal()
    warningOccurred = Signal(str, str)
    #: ``backendBusy`` / ``backendStatus`` changed.
    backendStateChanged = Signal()
    #: ``printBusy`` / ``printSource`` / ``printError`` changed.
    printStateChanged = Signal()
    #: A generated source is ready (format id, text), or the print failed.
    #: The Printing page consumes these imperatively; property bindings are not
    #: its only path to the result.
    printReady = Signal(str, str)
    printFailed = Signal(str)

    def __init__(
        self,
        variable_manager: Any | None,
        history: HistoryModel,
        log: LogViewModel,
        variables_model: VariablesModel | None = None,
        parent: QObject | None = None,
        backend: QObject | None = None,
        latex_service: LatexRenderService | None = None,
        icon_svg_light: str = "",
        icon_svg_dark: str = "",
        scope_source: Callable[[], Any] | None = None,
    ):
        """Initialize the calculator viewmodel.

        Args:
            variables_model: The shared variables model, refreshed when an
                assignment saves a new variable (optional).
            backend: Calculation transport. None keeps the synchronous in-process
                backend (tests/headless); the application passes a process
                backend with a timeout.
            latex_service: Renderer shared with History. None creates one; with
                no QCoreApplication it renders inline.
            icon_svg_light: The single-ink monogram for the light UI side
                (``icon/Symplify_mono_light.svg``), filled with the light
                theme's text colour. Empty means no icon artwork.
            icon_svg_dark: The same geometry in the dark theme's text colour
                (``icon/Symplify_mono_dark.svg``). The viewmodel chooses one by
                the plot/UI side; it never substitutes a fill.
        """
        super().__init__(parent)
        self._variable_manager = variable_manager
        self._scope_source = scope_source
        self._sent_scope_revision: int | None = None
        self._parse_policy = ParsePolicy()
        self._history = history
        self._log = log
        self._variables_model = variables_model
        self._input_mode = InputMode.CODE
        self._keyboard_collapsed = False
        self._input_text = ""
        self._assign_name = ""
        self._assign_operator = "="
        self._assign_value = ""
        self._result_text = ""
        self._result_latex = ""
        #: The displayed result's constructor syntax, for the Printing page. Empty
        #: for a failure, a legacy test backend, or an unspellable result.
        self._result_srepr = ""
        self._is_error = False
        self._error_message = ""
        #: The displayed outcome, so an attached editor can ask whether its text
        #: is the one that failed and get the failure's span (see
        #: `error_diagnostic`). ``None`` after `clear_result`.
        self._last_result: ResultView | None = None
        self._latex_svg_url = ""
        self._latex_width = 0
        self._latex_height = 0
        #: Printing is a second, explicitly submitted use of the same worker.
        #: It is never started from another page; the Printing page owns it.
        self._print_formats = [fmt.to_dict() for fmt in PRINT_FORMATS]
        self._print_busy = False
        self._print_request_id: int | None = None
        self._print_format_id = "c99"
        self._print_source = ""
        self._print_error = ""
        #: Alternative forms of the current answer; their artwork is filled by
        #: the renderer as each request completes.
        self._variants: tuple[Any, ...] = ()
        self._variant_items: list[dict] = []
        #: Calculation crosses a backend boundary. The default is synchronous
        #: (tests, headless callers); the application passes a process backend
        #: with a timeout. The viewmodel allocates request ids, so both take the
        #: same path and stale replies are ignored.
        if backend is None:
            from .inline_backend import InlineBackend

            backend = InlineBackend(self)
        self._backend = backend
        self._backend.finished.connect(self._on_backend_finished)
        self._backend.variantsReady.connect(self._on_variants_ready)
        self._backend.timedOut.connect(self._on_backend_timed_out)
        self._backend.failed.connect(self._on_backend_failed)
        self._backend.cancelled.connect(self._on_backend_cancelled)
        # Test doubles predate printing and expose only the calculation signals.
        # The production and inline backends all four; a missing one just means
        # that backend cannot generate code.
        for signal_name, slot in (
            ("printed", self._on_print_finished),
            ("printTimedOut", self._on_print_timed_out),
            ("printFailed", self._on_print_failed),
            ("printCancelled", self._on_print_cancelled),
        ):
            signal = getattr(self._backend, signal_name, None)
            if signal is not None:
                signal.connect(slot)
        self._request_seq = 0
        self._active_request: int | None = None
        self._pending: dict | None = None
        #: The request whose result is displayed. Only its late variant rows may
        #: be applied; a new request clears it immediately.
        self._last_completed_request: int | None = None
        self._backend_busy = False
        self._backend_status = "ready"
        #: Theme ink, font size and LaTeX font file, in one value; built by
        #: `MainViewModel`, which owns the settings and sees the theme.
        self._latex_style = LatexStyle()
        # One renderer process shared with History. With no QApplication the
        # service renders inline, keeping the tests free of event-loop setup.
        self._latex_service = (
            latex_service if latex_service is not None else LatexRenderService(self)
        )
        #: The result, variant and watermark artwork, keyed by display target
        #: (`("result", -1)`, `("variant", row)`, `("watermark", -1)`). A new
        #: result or style calls `reset`, which makes late completions stale.
        self._latex_jobs = LatexJobs(self._latex_service, "calculator", self)
        self._latex_jobs.rendered.connect(self._on_latex_rendered)
        self._latex_jobs.failed.connect(self._on_latex_failed)
        self._latex_jobs.tooLong.connect(self._on_latex_too_long)
        #: Source markup, not a URL: each file carries its side's solid ink,
        #: so the app selects one by theme instead of recolouring it.
        self._icon_svg_light = icon_svg_light
        self._icon_svg_dark = icon_svg_dark
        self._dark = False
        self._latex_service.warning.connect(self._on_latex_warning)
        # The plot is state that has to survive a page switch — RinUI rebuilds
        # pages on every navigation — so it lives here, and the page injects it
        # into its `PlotView`. The curves are its children and outlive the page
        # with it.
        self._plot = Plot(parent=self)
        #: The GPU path is compute shaders; Qt Quick's default OpenGL (and WSL's
        #: window backend) cannot create them, so the QPainter fallback is chosen
        #: there. An explicit environment override wins (see plot_render.py).
        self._plot.renderMode = render_mode()
        # qmlmathplot 0.7.2 defaults to 4x MSAA, but keep the memory/quality
        # choice explicit: a future default change must not silently enlarge the
        # plot's largest render target.
        self._plot.sampleCount = 4
        # Square units: one world unit is the same length on both axes, so a circle
        # draws round and a slope reads as its value. The camera then shows more
        # canvas when the area grows instead of stretching what is drawn.
        self._plot.aspect = 1.0
        # The built-in legend names the labelled curves (`f`, `f′`) and is part of
        # the scene, so an export carries it too. qmlmathplot starts without one;
        # everything we draw is labelled, so it is always wanted.
        self._plot.legend = True
        self._curves: list[Curve] = []
        #: The worker's plain plot specs, kept so a theme change can reapply the
        #: same Programs with the new cycle without re-parsing anything.
        self._plot_specs: tuple = ()
        self._plot_error = ""
        self._plot.plotErrorChanged.connect(self._on_plot_error_changed)
        #: Incremented for every result; a scheduled plot from an older result
        #: must not replace the curves of a newer one.
        self._plot_token = 0
        #: The empty result pane's watermark. Its `kind` (`icon` or `random`)
        #: is pushed from the settings viewmodel on every settings change; the
        #: `pick` is the LaTeX item the pool rolled for the current empty visit
        #: (re-rolled only when a request's outcome leaves the empty state), and
        #: its artwork is filled by the renderer like the result's.
        self._watermark_kind = "icon"
        self._watermark_pool: tuple[str, ...] = ()
        self._watermark_pick: str | None = None
        self._watermark_dirty = False
        self._watermark_svg_url = ""
        self._watermark_width = 0
        self._watermark_height = 0
        # A fresh page has nothing to typeset: the formula area stays empty and the
        # outcome box above it carries the placeholder.
        self._refresh_strip()

    def _get_input_mode(self) -> int:
        """Current input mode as a stable int (InputMode.CODE.value)."""
        return int(self._input_mode.value)

    def _set_input_mode(self, mode: int) -> None:
        """Set the input mode from a QML int, notifying on change."""
        new_mode = InputMode(mode)
        if new_mode != self._input_mode:
            self._input_mode = new_mode
            self.inputModeChanged.emit()

    def _get_keyboard_collapsed(self) -> bool:
        return self._keyboard_collapsed

    def _set_keyboard_collapsed(self, collapsed: bool) -> None:
        """Collapse the keyboard to its toolbar without losing the page."""
        collapsed = bool(collapsed)
        if collapsed != self._keyboard_collapsed:
            self._keyboard_collapsed = collapsed
            self.keyboardCollapsedChanged.emit()

    def _get_input_text(self) -> str:
        return self._input_text

    def _set_input_text(self, text: str) -> None:
        """Persist the code-mode expression across page rebuilds."""
        if text != self._input_text:
            self._input_text = text
            self.inputTextChanged.emit()

    def _get_assign_name(self) -> str:
        return self._assign_name

    def _set_assign_name(self, name: str) -> None:
        if name != self._assign_name:
            self._assign_name = name
            self.assignInputChanged.emit()

    def _get_assign_operator(self) -> str:
        return self._assign_operator

    def _set_assign_operator(self, operator: str) -> None:
        if operator != self._assign_operator:
            self._assign_operator = operator
            self.assignInputChanged.emit()

    def _get_assign_value(self) -> str:
        return self._assign_value

    def _set_assign_value(self, value: str) -> None:
        if value != self._assign_value:
            self._assign_value = value
            self.assignInputChanged.emit()

    def _get_result_text(self) -> str:
        return self._result_text

    def _get_result_latex(self) -> str:
        return self._result_latex

    def _get_is_error(self) -> bool:
        return self._is_error

    def _get_error_message(self) -> str:
        return self._error_message

    def _get_latex_svg_url(self) -> str:
        """Data URL of the rendered LaTeX SVG, or '' if unavailable."""
        return self._latex_svg_url

    def _get_latex_width(self) -> int:
        return self._latex_width

    def _get_latex_height(self) -> int:
        return self._latex_height

    def _clear_latex(self) -> None:
        """Empty the formula area's artwork."""
        self._latex_svg_url = ""
        self._latex_width = 0
        self._latex_height = 0
        self._result_latex_too_long = False

    def _request_result_latex(self) -> None:
        """Ask the renderer for the result's SVG, if there is one."""
        self._clear_latex()
        if not self._result_latex:
            return
        self._latex_jobs.request(
            ("result", -1), self._result_latex, self._latex_style
        )

    def _refresh_strip(self) -> None:
        """Decide what the formula area holds, and request its artwork.

        The result's own LaTeX, or nothing at all: the area is the formula's alone,
        and the outcome line above carries whatever there is to *read* — a value, a
        failure, or the placeholder. (The empty state used to be typeset here, which
        turned a sentence into artwork and put the placeholder where the formula
        goes.)
        """
        self._request_result_latex()
        self._refresh_watermark()

    def set_watermark(self, kind: str, pool: Any) -> None:
        """Apply the watermark configuration pushed by the settings viewmodel.

        Args:
            kind: Which artwork to show while the pane is empty — `icon` (the
                app's monogram) or `random` (one item of the pool, rendered by
                the same process that renders results).
            pool: The LaTeX items to roll from; empty or non-list input keeps
                the viewmodel's built-in pool.
        """
        kind = str(kind).strip().lower() or "icon"
        if kind not in ("icon", "random"):
            kind = "icon"
        raw_pool = list(pool) if isinstance(pool, (list, tuple)) else []
        items = [str(item).strip() for item in raw_pool if str(item).strip()]
        pool_items = tuple(items) if items else WATERMARK_POOL
        if (kind, pool_items) == (self._watermark_kind, self._watermark_pool):
            return
        self._watermark_kind = kind
        self._watermark_pool = pool_items
        self._watermark_pick = None
        self._watermark_dirty = True
        self._refresh_watermark()

    def _refresh_watermark(self) -> None:
        """Prepare the watermark for the current empty visit.

        "Empty" is the pane's own rule, shared with QML's `watermark.empty`: no
        value *and* no failure. A failure's prose stands where the mark would go,
        so preparing — or re-rendering — artwork then is work nobody ever sees.

        The random item is rolled once per configuration: `set_watermark` clears
        the pick, and nothing else does. Leaving and re-entering the empty state
        therefore re-renders the same item, and a style change re-renders the
        artwork in the new ink.
        """
        self._watermark_dirty = not self._result_text and not self._is_error
        if not self._watermark_dirty:
            return
        if self._watermark_kind == "icon":
            self._show_icon_watermark()
            return
        if not self._watermark_pool:
            self._watermark_pool = WATERMARK_POOL
        if self._watermark_pick is None:
            self._watermark_pick = random.choice(self._watermark_pool)
        self._latex_jobs.request(
            ("watermark", -1), self._watermark_pick, self._watermark_style()
        )

    @Slot()
    def prepareWatermark(self) -> None:
        """Make the shared watermark artwork available on a non-empty result.

        The Calculator normally prepares it only for its own empty pane. The
        Printing page also shows the mark while its code pane is empty, even when
        the Calculator already has a result, so it explicitly asks for the same
        artwork without changing the result or the empty-state rule.
        """
        if self._watermark_kind == "icon":
            self._show_icon_watermark()
            return
        if not self._watermark_pool:
            self._watermark_pool = WATERMARK_POOL
        if self._watermark_pick is None:
            self._watermark_pick = random.choice(self._watermark_pool)
        self._latex_jobs.request(
            ("watermark", -1), self._watermark_pick, self._watermark_style()
        )

    def _watermark_style(self) -> LatexStyle:
        """The fixed style the watermark typesets in.

        Same ink and font as the results — so the two watermark kinds read as one
        colour — but its own size, so the mark stays a mark whatever the result
        size is set to.
        """
        return LatexStyle(
            color=self._latex_style.color,
            size=WATERMARK_SIZE,
            font=self._latex_style.font,
        )

    def _show_icon_watermark(self) -> None:
        """Hand QML the monogram for the current UI side.

        The two committed SVGs are one solid ink each (see
        ``scripts/build_icon.py``): light mode picks the file filled with the
        light theme's text colour, dark mode the dark theme's. That ink is also
        what the LaTeX watermark renders in. Selecting the file is the whole
        contract; no fill is substituted here, so a theme change swaps artwork
        by URL.
        """
        markup = self._icon_svg_dark if self._dark else self._icon_svg_light
        url = svg_data_url(markup) if markup else ""
        if (url, 0, 0) == (
            self._watermark_svg_url,
            self._watermark_width,
            self._watermark_height,
        ):
            return
        self._watermark_svg_url = url
        self._watermark_width = 0
        self._watermark_height = 0
        self.watermarkChanged.emit()

    def _get_watermark_svg_url(self) -> str:
        return self._watermark_svg_url

    def _get_watermark_width(self) -> int:
        return self._watermark_width

    def _get_watermark_height(self) -> int:
        return self._watermark_height

    def _apply_variants(self, rows: Any) -> None:
        """Publish the alternative forms computed by the backend.

        The symbolic work (`doit`, `expand`, `factor`, `N`) already happened
        inside the backend's deadline. The rows are visible immediately; each
        row's artwork follows from the renderer.
        """
        self._variants = tuple(rows or ())
        self._render_variants()

    def _clear_variants(self) -> None:
        """Forget the alternative forms (a failure or a cleared result)."""
        self._variants = ()
        self._variant_items = []
        self.variantsChanged.emit()

    def _render_variants(self) -> None:
        """Build the card rows now and request their artwork in parallel."""
        items: list[dict] = []
        for variant in self._variants:
            items.append({
                "kind": variant.kind,
                "expression": variant.expression,
                "latex": variant.latex,
                "latexUrl": "",
                "naturalWidth": 0,
                "naturalHeight": 0,
                "latexTooLong": False,
            })
        self._variant_items = items
        self.variantsChanged.emit()
        for index, variant in enumerate(self._variants):
            if not variant.latex:
                continue
            self._latex_jobs.request(
                ("variant", index), variant.latex, self._latex_style
            )

    def _on_latex_rendered(
        self, target: tuple[str, int], url: str, width: int, height: int
    ) -> None:
        """Fill the result strip or one variant row when its SVG is ready."""
        kind, index = target
        if kind == "result":
            self._latex_svg_url = url
            self._latex_width = width
            self._latex_height = height
            self._result_latex_too_long = False
            self.resultChanged.emit()
        if kind == "watermark":
            self._watermark_svg_url = url
            self._watermark_width = width
            self._watermark_height = height
            self.watermarkChanged.emit()
            return
        if 0 <= index < len(self._variant_items):
            row = self._variant_items[index]
            row["latexUrl"] = url
            row["naturalWidth"] = width
            row["naturalHeight"] = height
            row["latexTooLong"] = False
            self.variantsChanged.emit()

    def _on_latex_failed(self, target: tuple[str, int], message: str) -> None:
        """Log an unexpected renderer failure; the text surfaces still work."""
        self._log.add_warning(f"LaTeX render failed: {message}", "Calculator")

    def _on_latex_too_long(
        self, target: tuple[str, int], length: int, cap: int
    ) -> None:
        """Flag a formula the renderer refused, so QML can say why it is blank."""
        kind, index = target
        message = (
            f"LaTeX source is {length} characters; the {cap}-character cap "
            "left it as text only."
        )
        self._log.add_warning(message, "Calculator")
        if kind == "result":
            self._result_latex_too_long = True
            self.resultChanged.emit()
            return
        if kind == "variant" and 0 <= index < len(self._variant_items):
            self._variant_items[index]["latexTooLong"] = True
            self.variantsChanged.emit()

    def _on_latex_warning(self, message: str) -> None:
        """Write a renderer warning on the UI thread, where the log lives."""
        self._log.add_warning(message, "Calculator")

    def _get_variants(self) -> list[dict]:
        return self._variant_items

    def set_latex_style(self, style: LatexStyle, rerender: bool = True) -> None:
        """Take a new style, and re-render now unless a burst is in progress.

        A single change (a font pick, one size) asks for the artwork at once;
        later steps of a spin-box drag only move the style, and
        `refresh_latex_artwork` runs once when the burst ends — otherwise every
        step re-rendered the result and every variant.
        """
        if style == self._latex_style:
            return
        self._latex_style = style
        if rerender:
            self.refresh_latex_artwork()

    def refresh_latex_artwork(self) -> None:
        """Re-request the current result and variants in the current style."""
        self._latex_jobs.reset()
        self._refresh_strip()
        self._render_variants()
        self.resultChanged.emit()

    inputMode = Property(
        int, _get_input_mode, _set_input_mode, notify=inputModeChanged
    )
    keyboardCollapsed = Property(
        bool, _get_keyboard_collapsed, _set_keyboard_collapsed,
        notify=keyboardCollapsedChanged,
    )
    inputText = Property(str, _get_input_text, _set_input_text, notify=inputTextChanged)
    assignName = Property(
        str, _get_assign_name, _set_assign_name, notify=assignInputChanged
    )
    assignOperator = Property(
        str, _get_assign_operator, _set_assign_operator, notify=assignInputChanged
    )
    assignValue = Property(
        str, _get_assign_value, _set_assign_value, notify=assignInputChanged
    )
    resultText = Property(str, _get_result_text, notify=resultChanged)
    resultLatex = Property(str, _get_result_latex, notify=resultChanged)
    resultLatexTooLong = Property(
        bool, lambda self: self._result_latex_too_long, notify=resultChanged
    )
    isError = Property(bool, _get_is_error, notify=resultChanged)
    errorMessage = Property(str, _get_error_message, notify=resultChanged)
    latexSvgUrl = Property(str, _get_latex_svg_url, notify=resultChanged)
    latexWidth = Property(int, _get_latex_width, notify=resultChanged)
    latexHeight = Property(int, _get_latex_height, notify=resultChanged)
    #: The result card's rows: {kind, expression, latex, latexUrl,
    #: naturalWidth, naturalHeight, latexTooLong}. Empty on an error or a result with no
    #: alternative worth showing.
    variants = Property("QVariantList", _get_variants, notify=variantsChanged)
    #: The current result's constructor syntax; empty when there is nothing to
    #: print. Used by the retained result path, not by the editable Printing
    #: page (which evaluates its own left-editor text).
    resultSrepr = Property(str, lambda self: self._result_srepr, notify=resultChanged)
    #: [{id, label, group, supportsAssignTo}] from the zero-SymPy protocol
    #: registry. Constant: the targets are build-time, not settings.
    printFormats = Property(
        "QVariantList", lambda self: self._print_formats, constant=True
    )
    printBusy = Property(
        bool, lambda self: self._print_busy, notify=printStateChanged
    )
    printSource = Property(
        str, lambda self: self._print_source, notify=printStateChanged
    )
    printError = Property(
        str, lambda self: self._print_error, notify=printStateChanged
    )
    #: True while the worker is still producing optional variant rows. A result
    #: is already displayable, but generating code now would replace that work.
    printPreparing = Property(
        bool,
        lambda self: bool(getattr(self._backend, "variants_pending", False)),
        notify=printStateChanged,
    )

    def _get_backend_busy(self) -> bool:
        return self._backend_busy

    def _get_backend_status(self) -> str:
        """``ready`` | ``calculating`` | ``timedout`` | ``failed``."""
        return self._backend_status

    def _get_backend_timeout(self) -> float:
        return float(getattr(self._backend, "timeout_seconds", 0.0))

    backendBusy = Property(
        bool, _get_backend_busy, notify=backendStateChanged
    )
    backendStatus = Property(
        str, _get_backend_status, notify=backendStateChanged
    )
    #: Seconds a single request may run; 0 means the inline backend (no limit).
    backendTimeout = Property(
        float, _get_backend_timeout, constant=True
    )

    def _set_backend_state(self, busy: bool, status: str) -> None:
        """Publish one backend state transition."""
        if busy == self._backend_busy and status == self._backend_status:
            return
        self._backend_busy = busy
        self._backend_status = status
        self.backendStateChanged.emit()

    def _get_plot(self) -> Plot:
        """The plot the calculator page renders; owned here, so it survives pages."""
        return self._plot

    plot = Property(QObject, _get_plot, constant=True)

    def _get_has_plot(self) -> bool:
        """True while there is something to draw (the page hides the area otherwise)."""
        return bool(self._curves)

    watermarkSvgUrl = Property(str, _get_watermark_svg_url, notify=watermarkChanged)
    watermarkWidth = Property(int, _get_watermark_width, notify=watermarkChanged)
    watermarkHeight = Property(int, _get_watermark_height, notify=watermarkChanged)
    hasPlot = Property(bool, _get_has_plot, notify=plotChanged)

    def _get_plot_error(self) -> str:
        """The first curve's shader error, or '' — a failed bake must be visible."""
        return self._plot_error

    plotError = Property(str, _get_plot_error, notify=plotChanged)

    @Slot(bool)
    def setPlotTheme(self, dark: bool) -> None:
        """Use the seaborn style that belongs to the UI's current side.

        Called by the window on start-up and after every theme switch (RinUI
        rebuilds the theme object on one, so a binding would not survive). The
        style sheet owns the plot's colours; this sets the name and nothing else.
        The same side also selects which single-ink watermark file is current,
        so an open empty pane swaps its monogram with the theme.
        """
        dark = bool(dark)
        if dark != self._dark:
            self._dark = dark
            if self._watermark_kind == "icon":
                self._show_icon_watermark()
        theme = PLOT_THEMES[dark]
        if theme == self._plot.theme:
            return
        self._plot.theme = theme
        # Each style brings its own colour cycle (tab10 against
        # dark_background's bright set) and a curve keeps the colour it was
        # given — so re-dress what is already drawn, or the palette and the
        # legend would disagree with the new theme.
        if self._plot_specs:
            self._set_plot(self._plot_specs)

    def _colour(self, index: int) -> str:
        """The cycle colour for slot ``index``, as the string a curve takes."""
        cycle = self._plot.color_cycle
        return cycle[index % len(cycle)] if cycle else ""

    def _on_plot_error_changed(self) -> None:
        """Mirror qmlmathplot's first curve error into the result card."""
        error = self._plot.plotError
        if error == self._plot_error:
            return
        self._plot_error = error
        if error:
            self._log.add_warning(f"Plot failed: {error}", "Calculator")
        self.plotChanged.emit()

    def _set_plot(self, specs: tuple) -> None:
        """Reconcile the plot's curves with the worker's plain Programs.

        The worker already decided what is drawable and produced the Program
        (GLSL + math/numpy source); the UI only sets them, so qmlmathplot can
        import neither SymPy nor a calculator. Curves are reused slot by slot;
        a program whose kind changes reuses its curve, and qmlmathplot switches
        the shader. Nothing here may raise: a plotting failure is a log/plotError
        line, not a broken Qt slot.
        """
        self._plot_specs = tuple(specs)
        try:
            keep = min(len(self._curves), len(self._plot_specs))
            while len(self._curves) > keep:
                self._plot.remove_curve(self._curves.pop())
            for index, spec in enumerate(self._plot_specs):
                program = spec["program"]
                label = spec.get("label", "")
                colour = self._colour(index)
                if index < keep:
                    curve = self._curves[index]
                    curve.set_program(program)
                    curve.label = label
                    curve.color = colour
                else:
                    self._curves.append(
                        self._plot.add_program(program, colour, None, label)
                    )
        except Exception as exc:  # noqa: BLE001 - a plot must not break the result
            for curve in list(self._curves):
                self._plot.remove_curve(curve)
            self._curves.clear()
            self._plot_specs = ()
            self._plot_error = f"{type(exc).__name__}: {exc}"
            self._log.add_warning(f"Plot failed: {self._plot_error}", "Calculator")
        else:
            self._on_plot_error_changed()
        self.plotChanged.emit()

    @Slot()
    def cancelCalculation(self) -> None:
        """Cancel the in-flight calculator request; the previous result stays."""
        self._backend.cancel(notify=True)

    @Slot(result=str)
    def currentInputText(self) -> str:
        """The Calculator's current input text, for the Printing page's sync."""
        return self._input_text

    @Slot(str)
    def printResult(self, format_id: str) -> None:
        """Generate code for the current result's ``srepr`` in one format.

        The editable Printing page uses :meth:`convertExpression` instead. This
        remains for a value that is already a result; it refuses a busy
        calculation, pending variants or a second print rather than cancelling
        work silently.
        """
        if self._backend_busy:
            self.warningOccurred.emit(
                "Backend busy",
                "A calculation is still running. Printing will be available when "
                "it finishes.",
            )
            return
        if getattr(self._backend, "variants_pending", False):
            self.warningOccurred.emit(
                "Result still being prepared",
                "The alternative forms are still being computed. Try printing "
                "again in a moment.",
            )
            return
        if self._print_busy:
            self.warningOccurred.emit(
                "Printing already running",
                "The previous print request has not finished yet.",
            )
            return
        if not self._result_srepr or self._is_error:
            self.warningOccurred.emit(
                "Nothing to print",
                "Calculate an expression in the Calculator first.",
            )
            return
        fmt = next(
            (row for row in self._print_formats if row["id"] == format_id),
            None,
        )
        if fmt is None:
            self.warningOccurred.emit(
                "Unknown format", f"There is no print format named {format_id!r}."
            )
            return

        # Allocate before submitting: InlineBackend emits `printed` inside
        # `submit`, and both backends then follow the same stale-reply path.
        self._request_seq += 1
        request_id = self._request_seq
        self._print_request_id = request_id
        self._print_format_id = format_id
        self._print_busy = True
        self._print_source = ""
        self._print_error = ""
        self.printStateChanged.emit()
        try:
            self._backend.submit(
                request_id,
                "print",
                PrintRequest(srepr=self._result_srepr, format_id=format_id),
                {},
            )
        except Exception as exc:  # noqa: BLE001 - a broken boundary is reported
            if self._print_request_id == request_id:
                self._print_busy = False
                self._print_request_id = None
                self._print_error = f"{type(exc).__name__}: {exc}"
                self.printFailed.emit(self._print_error)
                self.printStateChanged.emit()

    @Slot(str, str, str, "QVariantMap")
    def convertExpression(
        self,
        expression: str,
        format_id: str,
        assign_to: str = "",
        settings: dict[str, Any] | None = None,
    ) -> None:
        """Evaluate editable text and generate code for it, without touching Calculator state.

        This is the Printing page's Convert path: the left editor is authoritative,
        and the worker parses it against the current scope and parser policy.
        A new print replaces no calculation; while one is running the page is
        warned and the request is refused.
        """
        if self._backend_busy:
            self.warningOccurred.emit(
                "Backend busy",
                "A calculation is still running. Convert will be available when "
                "it finishes.",
            )
            return
        if getattr(self._backend, "variants_pending", False):
            self.warningOccurred.emit(
                "Result still being prepared",
                "The alternative forms are still being computed. Try converting "
                "again in a moment.",
            )
            return
        if self._print_busy:
            self.warningOccurred.emit(
                "Printing already running",
                "The previous print request has not finished yet.",
            )
            return
        if not isinstance(expression, str) or not expression.strip():
            self.warningOccurred.emit(
                "Nothing to convert",
                "Enter an expression in the left editor first.",
            )
            return
        fmt = next(
            (row for row in self._print_formats if row["id"] == format_id),
            None,
        )
        if fmt is None:
            self.warningOccurred.emit(
                "Unknown format", f"There is no print format named {format_id!r}."
            )
            return

        self._request_seq += 1
        request_id = self._request_seq
        self._print_request_id = request_id
        self._print_format_id = format_id
        self._print_busy = True
        self._print_source = ""
        self._print_error = ""
        self.printStateChanged.emit()
        try:
            set_policy = getattr(self._backend, "set_parse_policy", None)
            if set_policy is not None:
                set_policy(self._parse_policy)
            scope = self._scope_for_request()
            # The conversion syncs the same cache as a calculation. Do not
            # pretend the next delta starts at the old confirmed revision: a
            # fresh snapshot is cheaper than a stale/conflicting delta.
            self._sent_scope_revision = None
            self._backend.submit(
                request_id,
                "print_expression",
                PrintExpression(
                    expression,
                    format_id,
                    assign_to=assign_to,
                    settings=settings,
                ),
                scope,
            )
        except Exception as exc:  # noqa: BLE001 - a broken boundary is reported
            if self._print_request_id == request_id:
                self._print_busy = False
                self._print_request_id = None
                self._print_error = f"{type(exc).__name__}: {exc}"
                self.printFailed.emit(self._print_error)
                self.printStateChanged.emit()

    @Slot(int, object)
    def _on_print_finished(self, request_id: int, result: object) -> None:
        """Publish printed source, or the printer's own failure."""
        if request_id != self._print_request_id:
            return
        self._print_busy = False
        self._print_request_id = None
        if not isinstance(result, PrintResult):
            self._print_source = ""
            self._print_error = "the backend returned no print result"
            self.printFailed.emit(self._print_error)
        elif result.is_error:
            self._print_source = ""
            self._print_error = result.error_message
            self._log.add_warning(f"Printing failed: {result.error_message}", "Printing")
            self.printFailed.emit(self._print_error)
        else:
            self._print_source = result.source
            self._print_error = ""
            self._log.add_info(f"Printed as {result.label}.", "Printing")
            self.printReady.emit(result.format_id, result.source)
        self.printStateChanged.emit()

    @Slot(int)
    def _on_print_timed_out(self, request_id: int) -> None:
        if request_id != self._print_request_id:
            return
        self._print_busy = False
        self._print_request_id = None
        self._print_source = ""
        self._print_error = "The print request timed out."
        self._log.add_warning(self._print_error, "Printing")
        self.printFailed.emit(self._print_error)
        self.printStateChanged.emit()

    @Slot(int, str)
    def _on_print_failed(self, request_id: int, message: str) -> None:
        if request_id != self._print_request_id:
            return
        self._print_busy = False
        self._print_request_id = None
        self._print_source = ""
        self._print_error = f"Printing failed: {message}"
        self._log.add_warning(self._print_error, "Printing")
        self.printFailed.emit(self._print_error)
        self.printStateChanged.emit()

    @Slot(int)
    def _on_print_cancelled(self, request_id: int) -> None:
        if request_id != self._print_request_id:
            return
        self._print_busy = False
        self._print_request_id = None
        self._print_source = ""
        self._print_error = "Printing cancelled."
        self.printFailed.emit(self._print_error)
        self.printStateChanged.emit()

    def _cancel_print_for_calculation(self) -> None:
        """Drop print UI state before a new calculation reuses the worker."""
        if self._print_request_id is None and not self._print_busy:
            return
        self._print_busy = False
        self._print_request_id = None
        self._print_source = ""
        self._print_error = ""
        self.printStateChanged.emit()

    @Slot()
    def clear_result(self) -> None:
        """Clear the result display area (the outcome box then shows the placeholder)."""
        self._backend.cancel()
        self._active_request = None
        self._pending = None
        self._last_completed_request = None
        self._sent_scope_revision = None
        self._latex_jobs.reset()
        self._plot_token += 1
        self._set_backend_state(False, "ready")
        self._result_text = ""
        self._result_latex = ""
        self._result_srepr = ""
        self._is_error = False
        self._error_message = ""
        self._last_result = None
        self._print_busy = False
        self._print_request_id = None
        self._print_source = ""
        self._print_error = ""
        self.printStateChanged.emit()
        self._clear_variants()
        self._set_plot(())
        self._refresh_strip()
        self.resultChanged.emit()

    def _apply_result(self, result: ResultView, legacy: Any | None = None) -> None:
        """Apply a request's outcome, then schedule its plot separately."""
        # A new outcome invalidates every render from the previous one, even if
        # it is still in the renderer's queue.
        self._last_result = result
        self._latex_jobs.reset()
        self._clear_variants()
        if result.is_error:
            self._result_text = ""
            self._result_latex = ""
            self._is_error = True
            self._error_message = self._format_failure(result)
        else:
            self._result_text = result.text
            self._result_latex = result.latex
            self._is_error = False
            self._error_message = ""
        self._result_srepr = "" if result.is_error else result.srepr
        self._print_source = ""
        self._print_error = ""
        self.printStateChanged.emit()
        # Capture the generation before any notification: the renderer can
        # complete synchronously in headless mode, and a listener may start
        # another calculation, which must own the plot.
        self._plot_token += 1
        token = self._plot_token
        self._refresh_strip()
        self.resultChanged.emit()

        # Plot preparation is not part of the result. It stays on the UI thread
        # (qmlmathplot is Qt/GPU state) but runs after this notification.
        if QCoreApplication.instance() is None:
            self._apply_plot(result, token, legacy)
        else:
            QTimer.singleShot(0, lambda: self._apply_plot(result, token, legacy))

    def _apply_plot(
        self, result: ResultView, token: int, legacy: Any | None = None
    ) -> None:
        """Apply the curves for one result if it is still the current one."""
        if token != self._plot_token:
            return
        if legacy is not None:
            self._set_plot(getattr(legacy, "plot", ()))
            return
        if result.is_error:
            self._set_plot(())
            return
        try:
            specs = tuple(
                {
                    "program": Program.from_dict(spec.program),
                    "label": spec.label,
                    "role": spec.role,
                }
                for spec in result.plot
            )
        except Exception as exc:  # noqa: BLE001 - a bad plot must not break the result
            self._log.add_warning(f"Plot failed: {type(exc).__name__}: {exc}", "Calculator")
            specs = ()
        self._set_plot(specs)

    def error_diagnostic(self, text: str) -> Diagnostic | None:
        """The current failure as a mark on ``text``, or ``None``.

        The highlighter asks this for each attached editor: a failure is shown
        only on the editor that still holds the text it was computed from, so
        the mark cannot follow an edited line or another field.
        """
        if self._last_result is None:
            return None
        return semantic_diagnostic(self._last_result, text)

    @staticmethod
    def _format_failure(failure: ResultView) -> str:
        """User-facing error text: the message plus its hint, when there is one."""
        if failure.hint:
            return f"{failure.error_message} — {failure.hint}"
        return failure.error_message

    def _start_request(
        self,
        kind: str,
        payload: Any,
        pending: dict,
    ) -> None:
        """Hand one request to the backend, replacing any previous one.

        The id is allocated here, before submitting: a synchronous backend emits
        `finished` inside `submit`, and both backends then follow the same
        stale-reply path.
        """
        # A new request replaces anything in flight, including a worker only
        # waiting to deliver variants. Do this before asking for the scope: the
        # replacement increments the worker generation, which forces a snapshot.
        self._cancel_print_for_calculation()
        self._backend.cancel()
        # A variant message from the previous answer must not attach to the
        # result of this request, even if it arrives while this one is running.
        self._last_completed_request = None
        self._request_seq += 1
        self._active_request = self._request_seq
        self._pending = pending
        self._set_backend_state(True, "calculating")
        try:
            set_policy = getattr(self._backend, "set_parse_policy", None)
            if set_policy is not None:
                set_policy(self._parse_policy)
            scope = self._scope_for_request()
            pending["scope_revision"] = getattr(scope, "revision", None)
            self._backend.submit(
                self._active_request,
                kind,
                payload,
                scope,
            )
        except Exception as exc:  # noqa: BLE001 - a broken boundary is reported
            self._on_backend_failed(
                self._active_request, f"{type(exc).__name__}: {exc}"
            )

    def _scope_for_request(self) -> Any:
        """The snapshot or delta that brings this worker up to date."""
        if self._scope_source is not None:
            generation = getattr(self._backend, "generation", 0)
            return self._scope_source(generation, self._sent_scope_revision)
        if self._variable_manager is not None:
            return self._variable_manager.list_all()
        return {}

    def _take_pending(self, request_id: int) -> dict | None:
        """Claim a reply, or return None when it belongs to a cancelled request."""
        if request_id != self._active_request:
            return None
        pending = self._pending
        self._pending = None
        self._active_request = None
        return pending

    def _on_backend_finished(self, request_id: int, result: Any) -> None:
        """A model answer arrived: display it, then record its effects."""
        pending = self._take_pending(request_id)
        if pending is None:
            return
        self._set_backend_state(False, "ready")
        # Identify the displayed result before notifying: a listener may start
        # another request, which must invalidate this one's late variants.
        self._last_completed_request = request_id
        legacy = None if isinstance(result, ResultView) else result
        view = result if isinstance(result, ResultView) else self._legacy_view(
            result, request_id
        )
        # A successful answer means the worker applied the scope first. A model
        # failure also synced, but resetting on error is cheap insurance against
        # a scope-sync failure masquerading as an internal model error.
        self._sent_scope_revision = (
            None if view.is_error else pending.get("scope_revision")
        )
        # Result first: it no longer waits for optional variant rows.
        self._apply_result(view, legacy)
        if view.is_error:
            self._record_failure(pending, view, allow_invalid=True)
        else:
            self._record_success(pending, view, legacy)

    def _legacy_view(self, result: Any, request_id: int) -> ResultView:
        """The compatibility path for the in-process/Deferred test backends."""
        from ..model.calculator import Success

        if isinstance(result, Success):
            return ResultView(
                request_id=request_id,
                expression=result.expression,
                text=str(result.value),
                latex=result.latex,
                is_error=False,
                error_message="",
                hint="",
                variants=(),
                plot=(),
                scope_revision=0,
                profile_id="default",
            )
        return ResultView(
            request_id=request_id,
            expression=result.expression,
            text="",
            latex="",
            is_error=True,
            error_message=result.message,
            hint=result.hint,
            variants=(),
            plot=(),
            scope_revision=0,
            profile_id="default",
            error_kind=result.kind.name,
            error_code=result.code,
            error_source=result.source,
            error_start=result.start,
            error_length=result.length,
        )

    @Slot(int)
    def _on_backend_cancelled(self, request_id: int) -> None:
        """The user cancelled the in-flight request: keep the previous result."""
        pending = self._take_pending(request_id)
        if pending is None:
            return
        self._set_backend_state(False, "ready")
        self._sent_scope_revision = None
        self._log.add_info("Calculation cancelled.", "Calculator")

    @Slot(int, object)
    def _on_variants_ready(self, request_id: int, rows: object) -> None:
        """Attach optional rows to the already displayed result, if it is current."""
        if request_id != self._last_completed_request:
            return
        if self._active_request is not None:
            return
        self._apply_variants(rows)
        self.printStateChanged.emit()

    def _on_backend_timed_out(self, request_id: int) -> None:
        """The backend killed a request at its deadline."""
        pending = self._take_pending(request_id)
        if pending is None:
            return
        self._set_backend_state(False, "timedout")
        self._sent_scope_revision = None
        timeout = self._get_backend_timeout()
        view = ResultView(
            request_id=request_id,
            expression=pending["expression"],
            text="",
            latex="",
            is_error=True,
            error_message=f"Calculation timed out after {timeout:g} s.",
            hint="",
            variants=(),
            plot=(),
            scope_revision=0,
            profile_id="default",
            error_kind="TIMEOUT",
        )
        self._apply_result(view)
        self._record_failure(pending, view, allow_invalid=False)

    def _on_backend_failed(self, request_id: int, message: str) -> None:
        """The worker died or the boundary could not start/send."""
        pending = self._take_pending(request_id)
        if pending is None:
            return
        self._set_backend_state(False, "failed")
        self._sent_scope_revision = None
        view = ResultView(
            request_id=request_id,
            expression=pending["expression"],
            text="",
            latex="",
            is_error=True,
            error_message=f"Calculation backend failed: {message}",
            hint="",
            variants=(),
            plot=(),
            scope_revision=0,
            profile_id="default",
            error_kind="INTERNAL",
        )
        self._apply_result(view)
        self._record_failure(pending, view, allow_invalid=False)

    def _record_success(
        self, pending: dict, result: ResultView, legacy: Any | None = None
    ) -> None:
        """History, log and variable-store effects of a successful request."""
        if pending["kind"] == "evaluate":
            self._history.add_item(
                pending["expression"], self._result_text, "Code",
                latex=result.latex,
                canonical_input=result.canonical_input,
            )
        else:
            self._history.add_item(
                pending["expression"],
                self._result_text,
                "Assign",
                latex=result.latex,
                name=pending["name"],
                op=pending["operator"],
                canonical_input=result.canonical_input,
            )
            self._save_variable(pending["name"], result, legacy)
        self._log.add_info(f"= {result.text}", "Calculator")

    def _record_failure(
        self,
        pending: dict,
        failure: ResultView,
        allow_invalid: bool,
    ) -> None:
        """History and log effects of a failed request.

        ``allow_invalid`` is false for a timeout or backend crash: those say
        nothing about the value the user typed, so an Assign mode write must not
        be recorded as an invalid variable.
        """
        if pending["kind"] == "evaluate":
            # Failures are part of the history too: keeping the input and the
            # failure text is what lets a typo be sent back and fixed.
            self._history.add_item(
                pending["expression"], "", "Code",
                error=self._format_failure(failure),
                canonical_input=failure.canonical_input,
            )
        else:
            self._history.add_item(
                pending["expression"],
                "",
                "Assign",
                name=pending["name"],
                op=pending["operator"],
                error=self._format_failure(failure),
                canonical_input=failure.canonical_input,
            )
        self._log.add_error(f"Error: {failure.error_message}", "Calculator")

        if (pending["kind"] != "assign"
                or not allow_invalid
                or failure.error_kind == "INVALID_NAME"
                or pending["operator"] != "="
                or self._variables_model is None):
            return
        try:
            if self._variables_model.is_store_backed():
                self._variables_model.commit_candidate(
                    StoreEntryCandidate(
                        name=pending["name"],
                        srepr="",
                        display=pending["expression"],
                        type_label="Invalid",
                        latex="",
                        valid=False,
                    )
                )
            else:
                self._variables_model.save_invalid(
                    pending["name"], pending["expression"]
                )
        except Exception as exc:  # noqa: BLE001 - a store failure is a warning
            self._log.add_warning(
                f"Failed to store invalid entry: {exc}", "Calculator"
            )

    def set_parse_policy(self, policy: ParsePolicy) -> None:
        """Use ``policy`` for subsequent calculation requests."""
        if not isinstance(policy, ParsePolicy):
            raise TypeError(
                f"parse_policy must be ParsePolicy, got {type(policy).__name__}"
            )
        self._parse_policy = policy

    @Slot()
    def warmUpBackend(self) -> None:
        """Start the calculation and renderer processes after the first frame.

        The application calls this once after the first frame; the workers'
        imports then overlap window setup instead of the first Enter/result.
        """
        self._backend.warm_up()
        self._latex_service.warm_up()

    @Slot(str)
    def calculate(self, expression: str) -> None:
        """Submit an expression in code mode to the calculation backend."""
        self._log.add_info(expression, "Calculator")
        self._start_request(
            "evaluate",
            expression,
            {"kind": "evaluate", "expression": expression},
        )

    @Slot(str, str, str)
    def calculateAssign(self, name: str, operator: str, value_str: str) -> None:
        """Submit an assignment in assign mode to the calculation backend.

        The model still validates the target before evaluating anything, so a
        rejected write never reaches the history, the "= value" log line or the
        variable store. An unparsable value is still kept as an invalid (NaN)
        entry, so the user's input survives.
        """
        self._log.add_info(f"{name} {operator} {value_str}", "Calculator")
        self._start_request(
            "assign",
            Assignment(name, operator, value_str),
            {
                "kind": "assign",
                "expression": value_str,
                "name": name,
                "operator": operator,
            },
        )

    def _save_variable(
        self, name: str, view: ResultView, legacy: Any | None = None
    ) -> None:
        """Save an assigned variable, warning about the names input depends on."""
        candidate = view.entry
        try:
            if self._variables_model is not None:
                if self._variables_model.is_store_backed():
                    if candidate is None and legacy is not None:
                        from ..result_payload import assignment_candidate

                        candidate = assignment_candidate(name, legacy.value)
                    if candidate is not None:
                        self._variables_model.commit_candidate(candidate)
                elif self._variable_manager is not None:
                    if legacy is not None:
                        self._variables_model.save(name, legacy.value)
                    elif candidate is not None:
                        from ..model.srepr import restore_srepr

                        self._variables_model.save(
                            name, restore_srepr(candidate.srepr)
                        )
        except Exception as e:
            self._log.add_warning(f"Failed to save variable: {e}", "Calculator")
            return

        # Derive the warning from the name/kind, not the persisted sentence:
        # the source string may change and old entries may carry the old one.
        kind = reserved_name_kind(name)
        if kind:
            warning = reserved_warning(name, kind)
        elif candidate is not None and candidate.warning:
            warning = localize_warning(name, candidate.warning)
        else:
            warning = ""
        if warning:
            self.warningOccurred.emit(name, warning)
