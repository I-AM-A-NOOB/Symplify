# Symplify — Developer Guide for Agents

> **Maintenance rule (read this first):** this file is the living handbook for
> anyone (human or agent) changing Symplify. **After any major change** — new
> source modules, renamed/moved components, architecture or data-flow changes,
> build/versioning process changes — **update the relevant section here** in the
> same commit. Stale docs are worse than none.

## What Symplify is

A desktop **symbolic calculator** (SymPy backend) with a **PySide6/QML UI** styled
by **RinUI**, following **MVVM**. UI is QML-only; business logic lives in pure
Python (`python/model/`, zero Qt). Distribution is a **Nuitka** standalone folder
built by CI on Windows.

## Source layout

```
main.py                         # Entry / composition root. Starts the Store worker (loading
                                # variables.json beside the settings; a fresh Store is empty — no
                                # x/y seeding), builds MainViewModel with the ProcessBackends (10 s
                                # calculation deadline) and that Store, registers flat QML context properties,
                                # then RinUIWindow loads qml/MainWindow.qml. Calls
                                # multiprocessing.freeze_support() first. ROOT = exe dir when frozen
                                # (Nuitka), else __file__ dir.
python/
  model/                        # PURE PYTHON, must never import Qt. The Model owns what an
                                # input MEANS (syntax, name resolution, failure kinds).
    calculator.py               #   Calculator.evaluate(expr, scope) / .assign(Assignment, scope)
                                #   -> Success | Failure; Assignment; ErrorKind; the parse
                                #   transformations. Answers with a value *and* its TeX spelling,
                                #   plus `Success.origin` — the transform call the request *was*
                                #   (see Plotting), recorded without parsing the text. A Failure
                                #   that names the rejected text carries `code` and a span into
                                #   `source` (see "Lexical diagnostics").
    latex.py                    #   render_latex(value) / render_latex_definition(name, value): how a
                                #   value is spelled in TeX (sympy's printer). Pure representation,
                                #   so it is a peer of lexer.py rather than part of the evaluator —
                                #   and the definition line already has a second caller (the
                                #   Variables table). '' for "sympy cannot typeset it", never a raise.
    variable.py                 #   VariableManager (VariableEntry snapshots), validate_name,
                                #   is_sympy_name + sympy name table, classify_type
    plotting.py                 #   What a result draws (zero Qt): plot_series(value, origin) ->
                                #   Series(expression, label, implicit, role), the x/y rule, the
                                #   transform policy (diff/integrate show the source *and* the
                                #   result; solve shows the expression it solved) and the
                                #   plotting-variable warning. See Plotting.
    variants.py                 #   variants(value) -> the alternative forms the result card
                                #   offers: simplify (only when it differs), doit() for the
                                #   unevaluated Integral/Derivative/Sum/Product/Limit, N(),
                                #   expanded and factored. Deduped and guarded; zero Qt.
                                #   See Rendering.
    srepr.py                    #   restore_srepr(text): the Compute worker's one eval path, an
                                #   AST-whitelisted reconstruction of a Store entry's srepr with
                                #   no builtins. Never used by the UI or the Store worker.
  lexer.py                      # tokenize(text, scope, policy) -> [(start, length, kind, invalid)]:
                                # what each run of characters IS, plus the two Python-grammar
                                # exceptions a disabled switch creates (zero Qt, zero SymPy; the
                                # static SymPy name table lives in names.py). See Code colouring.
  diagnostics.py                # diagnostics(text, scope, policy) -> absolute (start, length,
                                # message, code, hint, fixes) rows for unterminated strings,
                                # invalid juxtapositions/!, unexpected characters and unmatched
                                # brackets. semantic_diagnostic(ResultView, text) turns a worker
                                # failure's span into the same row, but only while the editor
                                # still holds the failing text. Zero Qt/SymPy.
  brackets.py                   # Rainbow bracket pairing + nesting layers + parse_colors() for
                                # the custom palette (zero Qt). Ported from the v1 QWidget app's
                                # RainbowBracketsHighlighter.
  code_style.py                 # spans(text, scope, policy): the ONE colour-span list, merging
                                # lexer.py with brackets.py; theme(family, dark) -> (styles,
                                # brackets); to_rich_text() for the read-only Text items.
  syntax.py                     # Pygments spans for printed output, keyed by format id;
                                # lazy Pygments import, bracket overlay, no Qt.
  smt_lexer.py                  # The local Pygments SMT-LIB lexer (upstream Pygments has none).
  editing.py                    # What an editor key does (pure Python, zero Qt): one Edit per
                                # key — pairs, skip-over, wrap, empty-pair Backspace, Tab/Shift+Tab,
                                # Return indent. See Code editing.
  completion.py                 # completion_at(text, caret, scope, policy) -> CompletionItem rows:
                                # the name token under the caret, the prefix ranking and the
                                # whole-token replacement range. It inserts the bare name, never a
                                # call shape. Pure: the Store names and the static SymPy table are
                                # already in the UI. See Code editing.
  signatures.py                 # signature_help(text, caret, policy) -> the innermost call and its
                                # active argument, from the generated sympy_help.json. Also owns
                                # describe_callable()/generated_signatures(), which the generator
                                # and the runtime table test share (zero Qt/SymPy). See Code editing.
  symbol_docs.py                # documentation(name) -> the generated one-paragraph SymPy prose
                                # for a completion row, plus summarize() shared by the generator
                                # and the runtime table test (zero Qt/SymPy).
  hover.py                      # hover_at(text, position, scope, policy) -> HoverInfo for the name
                                # under the pointer: the same lexer boundary, generated signature/
                                # doc tables and stored-variable type labels as completion.
                                # character_at(text, x, y, position_at, cell_at, width) is the
                                # glyph hit test that turns a pointer into that character index
                                # (Qt's positionAt is only the nearest caret). Zero Qt/SymPy; a
                                # pointer move never reaches a worker. See Code editing.
  indent_rainbow.py             # (start, length, level) for each line's leading whitespace, so
                                # the highlighter can tint nesting depth. Zero Qt. See Code colouring.
  code_themes.py                # The colour families (a dark + a light member each), from VS Code's
                                # themes, GitHub's, Atom One and Catppuccin, plus
                                # VSCODE_BRACKET_COLORS (the bracket defaults VSCode registers for the
                                # kinds that name none). FAMILIES / DEFAULT_FAMILY / THEMES. Zero Qt.
  settings.py                   # Settings store: config dir resolution (portable data/ or the
                                # OS convention), atomic YAML read/write, validation. Zero Qt.
  localization.py               # Language codes, discovered .qm catalogues, system-locale
                                # resolution, and the prefix lookup that also finds our
                                # RinUI-string fragments. .qm only; .ts is a build input.
  rinui_bootstrap.py            # Makes our settings RinUI's only configuration and disables
                                # RinUI's own persistence; `prepare(ROOT)` hands `main.py` the
                                # window class. RinUI 0.5 no longer writes at import, so the
                                # old working-directory takeover is gone.
  window_icon.py                # Puts the app's .ico on the *window class* (Windows only): Qt does
                                # not put QApplication's icon on a window, so the class icon is what
                                # the shell falls back to while a window is still being built — see
                                # the icon bullet under Building.
  window_drag.py                # Replaces RinUI's WinEventManager with one whose title-bar drag
                                # is a real caption press, and flags the drag so RinUI's own
                                # onPositionChanged move is skipped; also keeps a fullscreen
                                # window's whole surface in the client area, so the top pixels
                                # (where the Zen strip lives) still get pointer events.
                                # Windows only.
  log_capture.py                # The bridge into the log viewmodel: a root `logging` handler
                                # (RinUI 0.5 logs there), Qt's messages re-emitted on the `Qt`
                                # logger, `sys.excepthook`, and warning capture — so diagnostics
                                # reach the Log page instead of a console a windowed build lacks.
  backend_worker.py             # The calculation backend's spawned child (zero Qt): a pickled
                                # request loop over a pipe, one Calculator, disposable by design.
                                # See Calculation backend.
  backend_entry.py              # The spawn target (zero imports): imports backend_worker inside
                                # the child, so the parent never loads SymPy for a worker.
  child_process.py              # One spawned child behind a pickled pipe (zero Qt): spawn,
                                # optional Job Object containment, terminate/reap, and the
                                # daemon-thread retirement. Both long-lived workers use it; the
                                # services keep their protocols and deadlines.
  names.py                      # The variable-name grammar (identifier + not a keyword) and
                                # the static SymPy constants/callables table from
                                # sympy_names.json (zero Qt/SymPy; shared by the lexer, model
                                # and Store worker). Regenerate with scripts/update_sympy_names.py.
                                # PLOTTING_NAMES lives here too, so the plot rule and the
                                # "you asked for it" warning cannot drift.
  parse_options.py              # The user-visible parser switches: core/exposed transformation
                                # names, defaults, and policy_from_options() -> ParsePolicy in
                                # canonical order (zero Qt/SymPy). Settings and the parser share
                                # this vocabulary.
  plot_programs.py              # attach qmlmathplot display programs to a result (worker side)
  plot_render.py                # Which qmlmathplot renderer this launch can use: gpu (compute
                                # shaders) on D3D11/Metal/Vulkan, cpu (QPainter) on OpenGL,
                                # software/null and Linux without an explicit Vulkan backend.
                                # SYMPLIFY_PLOT_RENDER_MODE overrides. See Plotting.
  printing.py                   # Format id -> SymPy printer (code/markup/text: C/C++/Fortran/Python/
                                # NumPy/LaTeX/MathML/Unicode/...), render/render_value -> PrintResult. Runs in
                                # the Compute worker; the UI only sees strings and metadata.
  result_payload.py             # Success|Failure + Variant -> ResultView/VariantView/PlotSpec;
                                # the one conversion at the Compute/UI boundary (no Qt).
  scope_cache.py                # The Compute worker's name -> (revision, object) cache (zero
                                # SymPy by injection): applies ScopeSnapshot/ScopeDelta, parses
                                # only the changed srepr entries, or adopts a legacy mapping.
  store_client.py               # Blocking client for the Store worker (zero Qt, zero SymPy):
                                # snapshot/commit/rename/delete/clear and a fresh-install
                                # bootstrap (the app passes no seeds). The Variables page
                                # and the composition root use it; the long work stays in
                                # the Compute worker.
  store_worker.py               # The variable Store's spawned child (zero Qt, zero SymPy):
                                # authoritative StoreEntry map, revision allocation, commit/
                                # rename/delete/clear, optional atomic JSON snapshot; answers with
                                # ScopeDelta/StoreReply. See "Protocol DTOs and the Store worker".
  worker_protocol.py            # UI/worker DTOs and scope sync (zero Qt, zero SymPy; the Store
                                # worker must be able to import it without the model package):
                                # StoreEntry, VariableView, ResultView, VariantView, PlotSpec,
                                # PrintExpression/PrintFormat/PrintRequest/PrintResult and
                                # PRINT_FORMATS,
                                # ScopeSnapshot/ScopeDelta + ScopeState, ParsePolicy. See
                                # "Protocol DTOs" and "Printing" under Calculation backend.
  viewmodel/                    # Qt bridge (QObject + models). The ONLY layer that imports Qt
                                # (besides main.py). State that must survive page switches lives here.
    input_mode.py               #   InputMode (CODE=0 / ASSIGN=1) — UI state, not model state
    calculation_backend.py      #   ProcessBackend (spawned worker, hard timeout, cancel/stale
                                #   request ids). Its worker target is backend_entry, so importing
                                #   the UI boundary does not load SymPy. See Calculation backend.
    inline_backend.py           #   InlineBackend (synchronous, legacy Success/Failure): tests
                                #   and headless only; imported lazily when no backend is given.
    main_viewmodel.py           #   Root VM; aggregates children; recalculate + sendResultTo
                                #   transfer signals and the session print draft.
    calculator_viewmodel.py      #   Result state, input persistence, clear_result, the `variants`
                                #   rows, and the qmlmathplot.Plot (curves, legend, theme, error)
    latex_service.py             #   LatexRenderService: one spawned renderer (sandboxed, with a
                                #   10 s request deadline) + LRU cache; result and history SVGs
                                #   arrive by token (inline without QCoreApplication)
    latex_jobs.py                #   LatexJobs: one consumer's token/pending/generation
                                #   bookkeeping over LatexRenderService — it hands a *target*
                                #   back with the artwork, so calculator and history never
                                #   juggle token strings.
    variables_viewmodel.py      #   VariablesModel (3-col: name/expr/type) with the ONE write
                                #   pipeline (add/update/rename/remove share parse, logging and
                                #   the reserved-name rule) + thin QML CRUD slots; the details
                                #   panel's artwork is `latexFor` here, not in the proxy.
                                #   In the app it reads StoreEntry strings and commits Compute
                                #   candidates; with no Store it keeps the VariableManager path
                                #   for tests/headless.
    history_viewmodel.py        #   HistoryModel (QAbstractListModel, newest first, lazy LaTeX
                                #   through LatexJobs; optional atomic history.json persistence) +
                                #   HistoryWindowModel, the row-limited proxy the History page's
                                #   Repeater is cut to
    search.py                   #   SearchFilterModel + Variables/HistoryFilterModel: the pages'
                                #   search boxes (proxies only filter and map rows)
    settings_viewmodel.py       #   Settings QObject: signals, properties, language, config path,
                                #   reset. The domain methods are the four mixins below; each
                                #   property notifies on its domain signal (appearanceChanged /
                                #   fontsChanged / windowChanged / keyboardChanged / configChanged)
                                #   while every setter also emits the catch-all `changed`.
    settings_appearance.py      #   AppearanceSettings: theme/backdrop/accent, code colours,
                                #   brackets and the result watermark
    settings_fonts.py           #   FontSettings: the three faces, sizes, chains and coverage
    settings_window.py          #   WindowSettings: remembered geometry and Zen-fullscreen
    settings_keyboard.py        #   KeyboardSettings: the custom keyboard folder/layout
    settings_parser.py          #   ParserSettings: the six exposed transformation switches and
                                #   parse_policy(); parser Settings are QML-facing booleans.
    log_viewmodel.py            #   LogViewModel (formattedLogs)
    highlighter.py              #   CodeHighlighter (QSyntaxHighlighter) for TextArea.textDocument;
                                #   paints code_style spans, knows nothing about the rules
    syntax_highlighter.py       #   SyntaxHighlighter (QSyntaxHighlighter) for the Printing page's
                                #   read-only code view; paints syntax.syntax_spans()
  accent.py                     # The accent shades Windows derives (Lab/HSL ramp), ported
                                # from windowsthemefinetuner; zero Qt
  system_accent.py              # The OS accent capture (QPalette Highlight/Accent under each
                                # scheme) and the per-scheme value Windows ships; Qt, no QObject
  font_report.py                # The installed-family chain and glyph-coverage report
                                # (QFontDatabase/QRawFont), cached per family list
  latex_render.py               # LatexStyle + render_data_url(latex, style) — theme-aware ziamath
  latex_render_worker.py        # The renderer process child (zero Qt): tokenized LaTeX -> SVG
  fonts.py                      # Font discovery: preference-list resolution, the
                                # MATH-capable fonts, .ttc extraction (zero Qt)
  sandbox.py                    # Worker containment: Job Object on Windows,
                                # rlimits on POSIX, environment minimization
  keyboard_config.py            # YAML keyboard layout -> tabs; each key is
                                # {label, latex, insert} (plain fallback, optional
                                # typeset keycap, what it types); optional
                                # shiftGrid adds a per-tab second layer; helpers
                                # for <config dir>/keyboards/ custom copies
  version.py                    # Runtime version copy (kept in sync with pyproject)
tests/
  test_model.py                 # Behaviour contract of the model + viewmodels
  test_printing.py              # Every registered representation: source/format, assignment, errors
  test_protocol.py              # Worker DTOs: JSON round trips, revision deltas, full recovery
  test_store.py                 # Store revisions, deltas, rename/delete/clear, JSON snapshot
  test_process.py               # Real backend/renderer process boundaries in child interpreters
  test_settings.py              # Settings store, config paths, RinUI bootstrap
  golden_accent_palettes.json   # 63 recorded accent ramps for the port (see README)
  __main__.py                   # `uv run python -m tests` runs every module
qml/
  MainWindow.qml                # FluentWindow + navigationItems (middle items + Log/Settings
                                # pinned bottom; do NOT give items position:Top — RinUI caps that
                                # section at 20% height and it scrolls/splits badly on short windows)
  pages/                        # Calculator / Variables / History / Printing / Log / Settings
  components/                   # Reusable pieces (+ qmldir, whose list is held to the
                                # directory by `test_the_components_directory_and_its_qmldir_agree`):
                                #   CodeSurface (a code input's box, in the code theme's colours),
                                #   CodeInputLook (that input's dressing as values — surface ink,
                                #     placeholder, code font and insets — shared by CodeField,
                                #     CodeArea and the calculator's code box),
                                #   CodeField / CodeArea (the two code inputs themselves — font,
                                #     surface, ink, and the highlighter on the area's document — so
                                #     the calculator's Assign row and the Variables editors cannot
                                #     drift apart; each page keeps its own keys), CodeScrollArea
                                #     (the Code input's own ScrollView + TextArea construction,
                                #     shared by Code mode, Assign's value and the Variables
                                #     details field),
                                #   CodeContextMenu (the app's context menu for a text input, and
                                #     the press that opens it: one line per field, and the field's
                                #     own Qt menu switched off with it — see the context-menu
                                #     bullet under the trap list),
                                #   OverlayPanel (shared code-intelligence overlay base:
                                #     reparent/detach to the window contentItem, page-lifetime
                                #     guard, enter/exit fade+scale, opened/closed),
                                #   CompletionPopup (the completion list: one window-overlay Item per code
                                #     input, floating over the page rather than inside the 110px box;
                                #     it owns request/selection/acceptance while the TextArea keeps
                                #     focus, the caret and the undo stack),
                                #   SignaturePopup (the selectable function-signature hint: the
                                #     same window-overlay surface, blocked while completion is open;
                                #     Python supplies escaped HTML with the active parameter bold),
                                #   CompletionDocsPane (the selectable/scrollable document
                                #     shared by the completion popup and HoverPopup: label,
                                #     signature and generated prose, its own RinUI
                                #     scroll bar, and a borderless selectable TextEdit),
                                #   HoverPopup (the documentation/diagnostic card under the
                                #     pointer: the editor's passive HoverHandler feeds it, a
                                #     short dwell debounces, the shared CompletionDocsPane
                                #     supplies selection and the RinUI scrollbar, and a stored
                                #     variable's current value is appended to its prose),
                                #   SelectionBar (the selected-item accent bar shared by the
                                #     History card and the completion list: caller-supplied
                                #     height/y and its own enter animation, no Indicator -23),
                                #   ExpanderRow (RinUI's SettingExpander with the fix that
                                #     keeps its content's text cursors; a plain Expander
                                #     would need the same one-liner),
                                #   PageScaffold (the frame every page shares: title, actions and
                                #     the floating bar they ride into; `inset` is the title/actions
                                #     margin, `contentInset` the body's) together with the two pieces
                                #     it assembles — PageHeader (the bar that fades in as the
                                #     content scrolls under it) and PageHeaderRow (the room the
                                #     actions need) — and PageBody (the body under it: the content
                                #     inset read back off the scaffold, the attached scroll bar, and
                                #     the height the page scrolls to),
                                #   Spacing (the one layout scale: header 24, content 16, pane 12,
                                #     control 8, tight 4; pages read it instead of choosing insets),
                                #   Motion (the one motion scale, WinUI 3's: fast 167 / normal
                                #     250 / faster 83 ms, the two Fluent splines enter/exit, and
                                #     the 40px Segmented slide; see Motion),
                                #   ZenChrome / TitleBarButtons (the window's Zen chrome: the
                                #     fullscreen hover strip with its window controls, and the
                                #     title-bar Zen/fullscreen slots; the window keeps the mode
                                #     state machine and the transitions),
                                #   MathStrip (the formula area: HScrollView + LatexImage + the
                                #     room its overlay bar needs — the one place that geometry
                                #     lives; HScrollView and LatexImage are its pieces),
                                #   VariantsCard (the Calculator's "other forms" card below that
                                #     strip: one expression + one MathStrip per variant, the
                                #     History card's right-click menu, Copy all; each variant
                                #     row is its own ordinary Tab stop — see Rendering),
                                #   ResultPane / PlotPane / InputPane (the Calculator's three
                                #     halves under its toolbar: the result surface — backend
                                #     state, outcome, formula, alternatives and watermark — the
                                #     plot with its header and square 1px border, and the Code/Assign
                                #     stage with both editors, the on-screen keyboard and the
                                #     focus/cursor helpers it drives. The page owns the split
                                #     geometry and sizes all three),
                                #   RadioSettingRow / RadioSettingGroup / SettingFieldRow (the
                                #     settings-row shapes RinUI's own SettingItem cannot express;
                                #     SettingRowBase is the SettingItem both rows are built on;
                                #     CheckboxSettingRow / CheckboxSettingGroup are the
                                #     multi-choice sibling used by the Calculation list),
                                #   KeyboardPanel (tab row scrolls by mouse wheel, gallery-style;
                                #     two NoFocus acrylic caret pills step it by one wheel notch and
                                #     hide at its ends — see HScrollView below), SearchBar, CommandBar (a row of
                                #     `Action`s that folds what does not fit into an overflow
                                #     menu; see the toolbar bullet under Rendering),
                                #   HistoryCard (one history card: the delegate the History page's
                                #     `Repeater` builds, one per entry — the page hands it `host`
                                #     and `scroller`; it is where the card's `= `-alignment, hover,
                                #     accent bar, focus ring, context menu and keys live),
                                #   CardMenu (the card context menu both HistoryCard and
                                #     VariantsCard declare items in: it owns the target and the
                                #     close-then-reopen rule a second gesture needs),
                                #   VariableCellEditor (the Variables table's inline cell editor:
                                #     the view opens it on the edited cell, and it feeds
                                #     `cellDelegate.pendingText` — the delegate does the write),
                                #   VariableDetailsPanel (the Variables page's details panel: the
                                #     selected variable, its two fields and the row's actions — the
                                #     page hands it `host`),
                                #   SettingsSection (the subtitle + sticky-bar values every
                                #     Settings section shares; the six sections below declare
                                #     their rows inside it),
                                #   Settings{Interface,Workspace,Parser,Language,File,About}Section
                                #     (the Settings page's six sections, one component each: a
                                #     section owns its state and its dialog, the page only its
                                #     frame and order),
                                #   MessageDialog / WarningDialog (the one message box, and that
                                #     plus the wiring to a viewmodel's `warningOccurred`),
                                #   Tip (a ToolTip with the app's delay and the control it is
                                #     shown for),
                                #   SegmentedItem/SelectorBarItem (focus-indicator shadows; the ring
                                #     itself is ProjectFocusIndicator),
                                #   CopyableLabel (the read-only, selectable text box both the
                                #     calculator's outcome and a history card's two lines use: a
                                #     bare QtQuick.TextEdit whose selection colour comes from the
                                #     theme and which forwards its right click and its click — see
                                #     the two text traps in the list below)
i18n/
  rinui_zh_Hans.ts              # Hand-maintained translations of the RinUI strings this UI
  rinui_zh_Hant.ts              # shows (CtrlBtn, ColorPicker, NavigationBar, Switch, InfoBar,
                                # TextInputMenu). Not generated by lupdate — their sources live
                                # in the dependency — and compiled to rinui_<code>.qm.
  symplify.ts                   # Qt Linguist source template (English source strings)
  symplify_zh_Hans.ts           # Simplified Chinese catalogue (script code, not zh_CN)
  symplify_zh_Hant.ts           # Traditional Chinese catalogue (script code, not zh_TW)
  symplify_<code>.qm            # BUILD ARTIFACT, git-ignored; generated by the translation script
docs/
  architecture.md               # Model-first walkthrough: the two requests, the data flow
                                # (sources in, sinks out), the backend boundary, the write path
                                # and the error kinds.
  printing-options.md           # Printing reference: Code/Markup/Text categories, format
                                # registry, DTOs, Fortran source forms and the limits.
  rinui-issues/issues.md        # The filtered list of RinUI 0.5.x defects we patch, each with the
                                # local workaround and the upstream fix it waits for.
icon/
  Symplify.svg                  # The application icon, authored (Illustrator): an original folded
                                # Σ ribbon, Python blue as the material with yellow speculars on the
                                # lit top-left and bottom-right folds. The only source, and the file
                                # the *running app* draws with (see the icon bullet under Building) -
                                # the .ico exists for the exe's own resources.
  Symplify.ico                  # BUILD ARTIFACT, committed: nine sizes (16/20/24/32/40/48/64/128/256)
                                # as PNG entries, ~35 KB. Nuitka embeds it into the exe; regenerate
                                # it with scripts/build_icon.py after any change to the SVG.
  Symplify_mono_light.svg      # BUILD ARTIFACT, committed, written by scripts/build_icon.py -
  Symplify_mono_dark.svg       # the master's unique paths, one copy each, all filled with one
                                # solid ink: #1b1b1b for the light side and #ffffff for the dark
                                # side (RinUI's textColor, which the LaTeX watermark uses too).
                                # The empty-result watermark selects one by theme; the app never
                                # substitutes a fill. See the watermark bullet under Calculator
                                # workspace.
  Sigma_regular.svg             # ICONFONT ARTWORK, committed: the Sigma glyph as a stroked outline,
                                # for future icon use. Shipped in the app's data files.
  Sigma_filled.svg              # ICONFONT ARTWORK, committed: the same glyph filled. Future use.
  python-logo-only.svg          # DESIGN REFERENCE ONLY (PSF Python logo): provenance for the
                                # gold/blue palette. Not shipped, not part of the app's licence.
  Sigma_v08_uniform-width_85982da.svg
                                # DESIGN REFERENCE ONLY: the original purple icon, used as the
                                # gradient/shadow reference. Not shipped.
  source/                       # DESIGN REFERENCE ONLY: the hand sketch, expected renders and
                                # the outline. Not shipped.
icons-png/                      # BUILD ARTIFACT, git-ignored, written by the same script: those
                                # nine sizes as loose 32-bit PNGs. Kept outside icon/ on purpose -
                                # build_windows.py includes only the files it names, and nothing
                                # in the app reads a loose PNG.
                                #   uv run python scripts/build_icon.py

scripts/
  build_icon.py                 # Regenerates icon/Symplify.ico + both single-ink watermark SVGs +
                                # icons-png/ from the SVG (Qt, so no external tool - see the
                                # icon bullet under Building)
  build_windows.py              # Nuitka standalone build; --data-only refreshes
                                # QML/i18n/icons/docs without recompiling
  release.py                    # SemVer bump (pyproject + python/version.py), optional tag,
                                # and the separable release stages: --package-only builds the
                                # portable zip and setup executable; --publish-only uploads
                                # existing assets without recompiling either (see Versioning)
  extract_themes.py             # Regenerates code_themes.THEMES from upstream (VS Code's five,
                                # GitHub's four, Atom One, Catppuccin — three source kinds, see the
                                # theme bullet under Rendering)
  update_translations.py        # lupdate the QML template and every symplify_*.ts, then
                                # lrelease those plus the hand-written rinui_*.ts fragments
  update_sympy_names.py         # Regenerates python/sympy_names.json and python/sympy_help.json
                                # from the installed SymPy; the UI lexer/completion/signature
                                # paths read the static tables (no SymPy import). Tests hold both
                                # to the runtime namespace, so an upgrade cannot drift silently.
  ruff_all.py                   # `ruff check` over every project .py file (tests/scripts included)
  cheat-sheet.md                # Human quick reference
installer/
  Symplify.iss                  # Inno Setup 7 script for the installed copy (system config
                                # location, Start Menu/desktop shortcuts, uninstaller). Compiled by
                                # scripts/release.py, which passes the version, the platform, the
                                # architecture and the Nuitka output directory in as /D defines —
                                # never edit a version into it. It installs the tree and must NOT
                                # create `data/` (see the packaging bullets under Versioning). The
                                # uninstaller removes the app dir and Qt's local cache, asks
                                # (interactively) about the config, and carries the app's own
                                # icon in Setup and Add/Remove (see the icon bullet under
                                # Versioning).
.github/workflows/build-windows.yml  # Builds on windows-latest for tags v* / manual runs
```

**Why the ICO container is packed by hand.** Qt could not be asked for one: it has no ICO writer
at all (`QImageWriter` has no `ico` format), and ImageMagick's is the one that must not be used - its
ICO *writer* stores every entry as an uncompressed BMP/DIB whatever you feed it (PNG input, ICO
input, and `-compress Zip` is silently ignored: upstream issues
[#2394](https://github.com/ImageMagick/ImageMagick/issues/2394),
[#8578](https://github.com/ImageMagick/ImageMagick/issues/8578)). That is the difference between
381 KB and 31 KB for the same pixels, so `pack_ico()` writes the 6-byte header, the 16-byte entries
and the payloads itself. A BMP/DIB payload would additionally need a hand-laid colour bitmap *plus* a
1 bpp AND mask to carry alpha - ImageMagick's own BMP writer cannot be reused for that either (it
drops alpha and writes `biHeight = height`, so readers take the entry for twice as tall as it is) -
and it only matters to a pre-Vista reader, so it is not written.

ImageMagick is still fine for *reading*: `magick identify icon/Symplify.ico` inspects what we write,
and it is the easiest way to look at `icons-png/`.

**Why Qt rasterises it.** ImageMagick would have to be installed before the icon can be rebuilt;
PySide6 is already a hard dependency, and it is the *same* renderer the app draws this SVG with
(`Icon.qml` renders it in the title bar), so the file and the title bar cannot disagree about how the
artwork looks. A 1024 px master is rendered once and each size resampled from it, which is what keeps
the small entries clean - checked against ImageMagick's own master-then-Lanczos pipeline, where the
two agree to a normalized RMSE of 0.4-2.1% (antialiased edge pixels).

**Alpha is the point of the artwork, so it is audited rather than assumed.** The script samples the
master's corners and centre and says so when the SVG turns out to be fully opaque, because an
opaque-white corner is exactly what a lost alpha channel looks like - the `.ico` this repo once
committed had lost it. A regenerated file can be checked the same way:
`magick identify -format '%[pixel:p{0,0}]' icon/Symplify.ico` reads `srgba(0,0,0,0)` for a
transparent corner, not `srgba(255,255,255,1)`.

## Core rules & invariants

1. **`python/model/` never imports Qt**, and it is the **only** place that decides what an input
   *means* (syntax, name resolution, failure kinds). Two requests exist — `evaluate` for a read and
   `assign(Assignment, ...)` for a write — both returning `Success | Failure`. Never assemble an
   expression string in a ViewModel (that is how `x += 1` used to become the self-referential
   `x = x + 1`), and never re-implement name rules outside `validate_name` / `is_sympy_name`.
   **Every result is simplified before it is answered.** The parser returns what
   sympy's constructors leave behind, which is not always the simplest form —
   `sin(x)**2 + cos(x)**2` stays as typed, `1/x + 1/y` stays two fractions — so
   `_parse` runs the value through `sympy.simplify` (`_simplified`). It runs
   **after** the transform origin is decided, because `simplify` returns a new
   expression and the origin is identity-based; `simplify` also evaluates some
   unevaluated forms (`Derivative(x**2, x)` answers `2*x`), which is the price of
   "simplest". Results that are not one sympy object — `solve`'s list of roots —
   are left alone: `simplify` raises on a list, and the roots are already simple.
   A `simplify` that throws answers the raw value; it is not a failed request.
   The expression language is **SymPy's, not Python's**, and the parser is a security boundary.
   SymPy's `parse_expr` is `eval` on generated code (`parse_expr("__import__('os')")` runs it), so
   `_parse` no longer uses it: `_safe_parse_expr` runs the same `stringify_expr` transformations,
   gates the generated code through `_validate_safe_ast`, then evals with an empty `__builtins__`.
   The gate allows arithmetic, comparisons, lists/tuples/dicts, subscripts, calls to **named** safe
   callables, calls to a whitelisted set of **SymPy methods** (`_SAFE_METHODS`: `subs`, `diff`,
   `det`, `inv`, `replace`, `rewrite`, matrix/eigen helpers, …), and reads of a small, read-only
   **property** set (`_SAFE_PROPERTIES`: `free_symbols`, `args`, `shape`, `T`, `H`, `is_real`, …).
   Bare attribute access otherwise stays forbidden — `x.func`, `x.__class__` and
   `x.subs.__globals__` are escapes, not syntax — and a method name must be in its set, so
   `x.func(1)` and `x.free_symbols.pop()` are refused. It also rejects lambdas, comprehensions,
   keyword expansion, dunder names and all `_UNSAFE_CALLS` (`S`, `sympify`, `parse_expr`,
   `lambdify`, code generators, plotters, printers). Strings are data only for
   `Symbol`/`Dummy`/`Wild`/`Function`, numeric `Float` and `symbols()`'s name list (a conservative
   identifier/separator regex, not eval); arbitrary string expressions are refused.
   This closes the `().__class__...__globals__['system'](...)` escape. Conditional expressions
   (`a if c else b`) and `and` / `or` / `not` remain a hard `SYNTAX` failure, and Python builtins
   (`sum`, `len`, `min`, …) are unknown functions by design. The method/property sets are the
   extension point: add a name only with a test that pins the value it returns; never widen the
   gate to general attribute access.
   **No ground-type accelerator is shipped, and this is the measurement that decided it.** sympy
   picks its arithmetic backend at import from what is installed (`SYMPY_GROUND_TYPES=python|gmpy|
   flint`; `auto` prefers flint, then gmpy2, then Python's own types), and that choice decides where
   the integers live: `Integer`/`Rational` stay on **Python's own ints** whatever is installed
   (`Integer(5).p` is an `int`, measured), `MPZ`/`MPQ` appear in `sympy/polys/domains/*` and a few
   `evalf` conversions, and the number-theory primitives bind straight to gmpy when it is there
   (`factorial = gmpy.fac`, `isqrt`, `gcd`, `is_square`; `primetest.py` has its own
   `if _gmpy is not None:` branch). Measured with gmpy2 installed against not (best of 3, ms;
   python → gmpy → flint), every case verified by its own output:
   * the `Poly` multiply/mod loop: 407 → 125 (3.2×) → 13.8 (29.5×) — the domain layer is where the
     ground types act. (An earlier version of this note called it 6.84 → 5.39: that loop reduced
     modulo the operand itself, collapsed to zero after one iteration and measured nothing.)
   * `isprime(2**1279-1)`: 4.34 → 0.98 (4.4×) → 4.28 — the one user-reachable win gmpy2 had.
   * **`factor` is where gmpy2 lost**: `factor(x**1000-1)` 107.5 → 319.2 → 69.2 and
     `factor(x**200-1)` 6.3 → 12.6 → 4.5 — the same output in all three, so pure overhead: the
     domain switches to `mpz`/`mpq` wrappers, which cost more than Python ints at the coefficient
     sizes a calculator produces (the same reason `Integer` avoids them).
   * everything else flat: `solve` 2.04 → 2.06, `integrate(sin**4)` 1.08 → 0.99, `apart` 2.9 → 3.2,
     `expand((x+1)**150)` 0.01, `evalf(sqrt(2), 20000)` 0.10 → 0.11, `factorint` of a ~10^14
     semiprime 6.6 → 6.9, ziamath's render 4.28 → 4.59, a 500-bit `Integer` multiply loop 11.2 →
     11.6, a 300-bit `Rational` add loop 12.0 → 12.1.
   So gmpy2 was 4.4× on `isprime` and 3.2× on domain arithmetic against a **2-3× regression on
   `factor`** — the operation a symbolic calculator's user reaches for more often — and it was
   removed for that. `python-flint` is the accelerator that wins *every* case above (`auto` prefers
   it over gmpy2), but its wins are milliseconds (107 → 69ms on a degree-1000 factor) and it is a
   second CAS (~24 MB, shipping its own copy of GMP/MPFR) with newer, less-tested ground types, so
   it is not shipped either: adopt it the day the app does real polynomial work (degree ≫ 10³,
   resultants, Gröbner). `SYMPY_GROUND_TYPES` still pins the choice for a measurement, and the whole
   suite passes under all three.
   **Python's 4300-digit cap on `int -> str` is raised process-wide** —
   `python/model/__init__.py` calls `sys.set_int_max_str_digits(0)` — because the input is the user's
   own. Without it `2**100000` evaluated to a Success whose 30103 digits raised ValueError in the
   viewmodel's `str(result.value)`, inside a Qt slot: the app computed an answer it could not
   display. What keeps a runaway result from stalling the UI is the *renderer's* cap, not this one
   (see Rendering).
2. **RinUI's NavigationView destroys & recreates pages on every navigation.**
   Anything that must survive switching pages lives in a ViewModel, not QML page state.
   The Calculator page pattern: VM is the single source of truth; the Segmented control
   initializes from the VM in `Component.onCompleted` and only writes back from user
   clicks (`onClicked`) — never from `onCurrentIndexChanged` during page init (that resets
   the mode). This has regressed twice; keep the pattern.
3. **Context properties** (registered in `main.py`): `vm`, `appVersion`, `rinuiVersion`, `qtVersion`,
   `calcVM`, `varsVM`, `variablesModel`, `variablesFilter`, `historyVM`, `historyFilter`, `logVM`,
   `settingsVM`. The active keyboard tabs are `vm.keyboardTabs`, not a context
   property, so switching a custom layout updates a live binding.
4. **Keyboard panel keys & its SelectorBar tabs use `focusPolicy: Qt.NoFocus`** so typing stays
   in the focused input. The tab row next to them is mouse/touch only: two acrylic caret
   `PillButton`s float over its ends and step the strip by one wheel notch (`notchStep`, no
   selection change), and those buttons are `NoFocus` too — no keyboard navigation, no focus
   ring. Each pill hides once the row has reached that side, so a row that fits shows neither.
   Everywhere else leave focus policy at defaults (focus ring + Ctrl+Tab).
5. **LaTeX is theme-aware, through one shared `LatexStyle`** (`python/latex_render.py`): the theme
   supplies the ink, the settings store the size and the font file, `MainViewModel` assembles both
   into one frozen value and hands it to every surface that renders LaTeX —
   `calcVM.set_latex_style` / `historyVM.set_latex_style` / `variablesFilter.set_latex_style`. The
   theme ink still arrives from QML (`MainWindow.applyLatexColors` → `vm.set_latex_color`) because
   a theme colour is translucent and has to be composited over the page background first, which only
   the QML side can do. Each surface keeps its own **cache policy** — the calculator holds one
   result, the history renders each entry once and drops the lot on a style change, the details
   panel renders one row and keeps nothing — but they all render the same artwork.
6. **Input persistence**: `calcVM.inputText / assignName / assignOperator / assignValue` persist
   across page switches.
7. **The Variables and History pages bind to search-filtered proxies** (`variablesFilter`,
   `historyFilter`) — `QSortFilterProxyModel`s over the shared models, so a query never disturbs the
   data the calculator writes into. Two consequences: every row index a page builds must come from
   **proxy** (the table's selection model, `beginEdit`, the cell delegate — a source index there
   silently edits the wrong row), and a count that gates an *action* rather than "nothing to show"
   (e.g. Clear history) must read the **source** model. The match modes' order is a contract: the
   mode menu passes its index straight through, so the enums in `search.py` and the `modeLabels`
   lists in the pages must stay in the same order (the tests assert the enums; they do not read the
   QML lists). And the query lives in the proxy, not in the box: `SearchBar` is handed the filter it
   drives (`filter: historyFilter`) and **adopts** what that filter still holds when the page is
   rebuilt — the page does not survive a navigation while the proxy does, so a box that started
   empty would otherwise show a list still filtered by a query the reader cannot see.
8. **Settings live in our own file, and only `settingsVM` writes them.** `python/settings.py` owns
   the location (portable `<root>/data/config.yaml` if that folder exists, else the OS config
   directory) and the YAML; `python/rinui_bootstrap.py` takes RinUI's own persistence over and
   **disables it** (wrapping `RinUI.core.launcher.init_config` so our values replace the ones it
   just loaded, then `RinConfig.save_config = noop`).
   Never re-enable RinUI's persistence and never write a settings file anywhere else. The window
   class must still come from `prepare()`: RinUI 0.5 no longer writes at import, so importing it
   early is harmless, but nothing configures it unless `prepare()` ran first.
9. **Calculation leaves the UI thread through the backend, and only through it.**
   `CalculatorViewModel.calculate/calculateAssign` submit `(kind, payload, scope)` and return.
   The result arrives as `finished(request_id, ResultView)`; the optional variant rows arrive
   later as `variantsReady(request_id, tuple[VariantView, ...])` (or a timeout/crash/empty list).
   `CalculatorViewModel` lazily imports the synchronous legacy `InlineBackend` only when no
   backend is given; tests/headless get it, while `main.py` passes a
   `ProcessBackend(10 s)` for the Calculator and **a second** `ProcessBackend(10 s)` for the
   Variables page (`variables_backend`), which spawns another `python/backend_entry.py` → zero Qt
   and terminates it at the deadline. **The result is applied before the variants are requested**,
   so the outcome text never waits for `doit`/`expand`/`factor`. The VM allocates request ids
   before submitting (so the synchronous and asynchronous backends share one path), ignores
   stale/cancelled ids, cancels the previous request when a new one is submitted, and cancels
   again on `clear_result`. A timeout becomes `Failure(ErrorKind.TIMEOUT)`, is recorded in History
   and Log, and must **not** mark an Assign-mode value invalid. The QML status sits in the result
   header (`backendStatus`: ready / calculating / timedout / failed).
   `multiprocessing.freeze_support()` is the first statement in `main()`; Nuitka's always-on
   multiprocessing plugin routes the spawned executable back to the worker. The Variables page's
   add/update writes go through `VariablesModel` onto its own backend; the in-process
   `Calculator` remains only for tests/headless (`backend=None`).
10. **The Store owns variables; history and log are UI state; the Compute cache is disposable.**
    In the application, `StoreClient` talks to `python/store_worker.py`, which holds the
    authoritative `StoreEntry` strings and revision; the Variables table and the Calculator's
    scope both read that snapshot, and a write commits a `StoreEntryCandidate` back to it.
    `VariableManager` remains only in the headless test path (`store=None`). The Compute worker
    keeps a `ScopeCache` between requests, but that is a performance cache, not authority: it is
    rebuilt from a `ScopeSnapshot` after a worker restart, and a stale/gapped `ScopeDelta` is
    refused rather than guessed. A timeout, crash or EOF can therefore discard a pending
    assignment but cannot erase existing Store variables or history. Variables **are persisted**
    in a versioned `variables.json` beside the settings file; history is persisted in
    `history.json` beside them (durable fields only; SVG artwork is regenerated lazily). The log
    remains UI-only and is not persisted. A snapshot written by another SymPy version is set aside rather than
    restored. Tests lock the failure-survival path in
    `test_backend_failure_keeps_existing_variables_history_and_log` and the Store-backed path in
    `test_store_backed_variables_and_assignments_share_one_source`.

## Calculation backend

`python/viewmodel/calculation_backend.py` is the only transport the Calculator page uses.

- **Contract.** `submit(request_id, kind, payload, scope)`, `cancel()`, `shutdown()`, and the
  signals `finished(int, object)`, `variantsReady(int, object)`, `timedOut(int)`,
  `failed(int, str)`, plus `printed(int, object)`, `printTimedOut(int)`,
  `printFailed(int, str)` and `printCancelled(int)` for the `"print"` kind. `payload` is the
  expression text (`evaluate`), an `Assignment` (`assign`) or a
  `PrintRequest` (`print`) or `PrintExpression` (`print_expression`) — never a display
  string assembled in the VM, and never a sympy
  object interpreted by QML. `shutdown()` is idempotent and must
  tolerate a QTimer whose C++ object Qt already deleted: closing with the Variables page active
  runs it from both `aboutToQuit` and `VariablesPage.onDestruction`, and the page's call can be
  the later one. `_stop_poll_timer` / `_start_poll_timer` are the guarded accessors; do not call
  the QTimer directly.
- **Protocol DTOs, the Store worker and the result boundary.** `python/worker_protocol.py`
  is the shared boundary for the Store/Compute split. It imports **neither Qt nor SymPy** —
  importing `python/model` would load SymPy, which is exactly what the Store worker must not do.
  `StoreEntry` is the Store's record (`srepr` for recovery, `display`/`type_label`/`latex`/
  `warning` for the UI, plus `revision`/`valid`); `StoreEntryCandidate` is the uncommitted shape
  the Compute worker returns, and `CommitRequest(expected_revision, candidate)` makes a stale
  editor a conflict instead of an overwrite. The UI receives `VariableView` (the display columns
  including `latex` and `warning`), `ResultView` (with `error_kind` so follow-up decisions never
  re-parse a message, the failure span for the editor, and `srepr` for printing) and
  `VariantView`, never a SymPy object.
  `PRINT_FORMATS`/`PrintFormat` are the zero-SymPy format catalogue the Printing page's
  language/version pickers (and the Advanced dialog's Fortran Fixed/Free choice) read;
  `PrintRequest` carries a restored-result `srepr` plus a format id and optional
  `assign_to`; `PrintExpression` carries editable input text plus the sparse native printer
  `settings` for the same worker to evaluate first; `PrintResult` is the source string or the
  printer's error. `ScopeDelta` carries the entries
  changed between two Store revisions and `ScopeSnapshot` is the full-recovery message; the pure
  `ScopeState` applies either one and raises `ScopeStaleError` (caller behind), `ScopeGapError`
  (changes missing) or `ScopeConflictError` (a name the scope cannot accept) **before mutating**,
  so a bad delta cannot leave the cache half-synced. `ParsePolicy` is the parser profile:
  `parse_options.policy_from_options` builds it from the Settings switches, and
  `Calculator.set_parse_policy` maps its allowlisted names to SymPy transformations. The
  Compute worker receives it with each request; existing Store entries are `srepr`-restored
  objects, so changing the policy never rewrites stored variables. `ParsePolicy.evaluate`
  remains reserved (`True` in this app).
  `python/store_worker.py` is the authoritative Store process: it holds `StoreEntry` values only,
  allocates the next revision on every accepted mutation, rejects a stale `expected_revision`,
  returns the `ScopeDelta` the Compute cache should apply, and writes a versioned JSON snapshot
  atomically (`variables.json` beside the settings file; a corrupt or SymPy-version-mismatched
  file is moved to `<name>.corrupt`, not overwritten). The envelope records
  `sympy_version` from the generated `python/names.py` table, so a build cannot silently restore
  `srepr` written by a different SymPy. Rename keeps the entry's position and `srepr` while
  clearing the name-dependent `latex`/`warning`; delete and clear emit tombstones.
  `python/names.py` owns the identifier rule so the Store can validate names without importing the
  model. `main.py` does spawn it.
  On the Compute side, `python/scope_cache.py` pairs a `ScopeState` with `name -> object` and
  accepts a `ScopeSnapshot` (parse every valid entry once, after a worker restart), a
  `ScopeDelta` (parse only the changed entries) or the legacy mapping of already-built SymPy
  objects. `python/model/srepr.py` is the one restore path: an AST-whitelisted `srepr` evaluation
  with no builtins. A stale/gapped/conflicting delta or a failed restore leaves both the revision
  and the object map untouched. `python/backend_entry.worker_main` is the zero-import spawn target;
  it imports `backend_worker.worker_main` inside the child, which keeps the cache per worker and
  passes its objects to `Calculator`.
  `tests/test_protocol.py`, `tests/test_store.py` and `tests/test_scope.py` lock JSON round trips,
  revision monotonicity, delta application, conflict/no-mutation paths, snapshot recovery,
  only-changed restoration, the srepr corpus/refusals and the no-Qt/no-SymPy import proof;
  `tests/test_printing.py` holds every registered format to a real printer and assignment policy;
  `tests/test_process.py` runs the Store in a real child process, exercises the Compute cache
  across a snapshot and a delta, sends a `print` request through the worker, and loads the Printing
  page in an offscreen QML engine.
- **`InlineBackend`** keeps the old behaviour for tests and headless callers: evaluate in this
  process, emit the legacy `Success | Failure`, then compute variants and emit them before
  `submit` returns. It has no timeout. It is the one backend path that still builds SymPy
  objects in the UI process; the application uses `ProcessBackend`.
- **`ProcessBackend`** starts `python/backend_worker.worker_main` with a `spawn` context and a
  duplex `Pipe`. The parent sends `(request_id, kind, payload, scope)`; `scope` may be the legacy
  mapping of SymPy objects, a `ScopeSnapshot`, or a `ScopeDelta`. The child keeps one `Calculator`
  and one `ScopeCache`, and sends two messages:
  `(request_id, "result", ResultView, ())`, then
  `(request_id, "variants", None, tuple[VariantView, ...])`. The result is sent before the optional
  work, so the UI can display it immediately. **No SymPy object crosses the pipe**:
  `python/result_payload.py` converts `Success | Failure` and `Variant` to string/plain-data DTOs
  inside the worker; `PlotSpec.program` is qmlmathplot's `Program.to_dict()`, which the UI turns
  back into a `Program` for the plot. **The variants are still computed in the worker**, not in
  the ViewModel: `doit()`, `expand`, `factor` and `N` are symbolic work and remain inside the
  request's timeout. The frontend only renders each row's LaTeX. The worker is disposable and must
  not import Qt.
- **Printing reuses the Calculator worker, not a third process.** There are two request
  kinds: `print` carries a `PrintRequest` with a `ResultView.srepr` and deliberately skips
  scope/policy (the restored value is the input); `print_expression` carries a
  `PrintExpression`, applies the current `ParsePolicy`, syncs the scope, runs
  `Calculator.evaluate`, and prints the resulting value. The second is what the editable
  Printing page uses; it never writes the Calculator's input, history or result. Both return a
  `PrintResult` and never execute the printed output.
  `python/printing.py` is the only id-to-printer map. `PrintFormat.kind` splits it into
  **code** (C89/C99/C11, C++11/C++17, Fortran 66/77/90/95/2003/2008 in fixed or free source form, Python,
  NumPy/SciPy/JAX/CuPy, Octave, R, Julia, Rust, JavaScript, GLSL, Mathematica, Maple, SMT-LIB,
  PyTorch, TensorFlow), **markup** (LaTeX, MathML Content/Presentation) and **text** (Unicode
  `pretty`, `sstr`/SymPy str, SymPy `srepr`). Aesara/Theano are deliberately absent: their printers need an
  optional runtime and are deprecated in SymPy 1.14. Code output is an expression or one
  assignment line; headers, program units and imports are not added. Markup/text output is the
  whole value. Nothing is executed. The UI never imports SymPy: it reads `PRINT_FORMATS` from
  `worker_protocol`.
  The **Printing page** (`qml/pages/PrintingPage.qml`) is the only print surface and has no
  counterpart button on Calculator/History. It uses the Calculator's page shape: the title,
  the one accent **Convert** button (also Ctrl+Return), then one flat language picker and its
  version picker. The list is flat: code languages, LaTeX, MathML, Unicode, SymPy str and
  SymPy srepr; `kind` is metadata, not another UI level. The **Advanced options** dialog shows
  only the selected printer's settings: Fortran's Fixed/Free source form, precision, assignment
  target, Python flags, LaTeX `mode`, Unicode `num_columns`, and the SMT-LIB/PyTorch switches.
  Formats with no options hide the button.
  Then a two-column workspace. The left side is a `CodeScrollArea` (the Calculator's editor)
  mirroring `CalculatorViewModel.inputText` until the user types; once the user edits it —
  including clearing it — the text is the page's own and the Calculator mirror is not
  reinserted. Its toolbar sits at the right pane's header height: **Clear** on the left (the
  same undoable `remove` as the Calculator), **Undo/Redo** on the right (the TextArea's own
  stacks), and the expression box below. The right side is a borderless, read-only output view
  with a ResultPane-style status/copy header; its copy action uses the clipboard-code icon.
  Conversion is explicit, not automatic. `currentInputText()` is a slot so the sync does not
  depend on QML binding order;
  `printReady`/`printFailed` fill the right side. A busy calculation, unfinished variants, or a
  second print produces a warning dialog instead of cancelling work; there is deliberately
  **no print queue** in this release. The page has no on-screen keyboard: it would consume the
  height the two panes need, and `KeyboardPanel` is still coupled to `InputPane`'s focus/insertion
  logic. One result's `srepr` is capped at 200 kB in `result_payload`.
- **Scope sync is revisioned.** `VariablesModel` mirrors the Store entries and revision locally
  (never a `store.snapshot()` IPC just to build a request) and retains the last
  `MAX_SCOPE_HISTORY` mutation deltas. `CalculatorViewModel` asks
  `scope_for(backend.generation, sent_revision)`: a new worker generation or no confirmed
  revision gets a `ScopeSnapshot`; otherwise the history is merged into one `ScopeDelta`.
  The Variables worker has its own `_write_scope_generation`/`_write_scope_revision`: its
  first write gets a snapshot, later writes send only the deltas committed since the
  revision it was sent, and a worker replacement (idle stop, timeout, crash) gets a fresh
  snapshot. `ProcessBackend.generation` changes on every worker replacement (including an idle
  worker found dead); a failed/timed-out/cancelled calculation resets the confirmed revision,
  so the next request falls back to a snapshot. `StoreClient` likewise stops and replaces its
  worker after a timeout or a mismatched reply, and records `last_error` / `timeout_count` for
  the log/status surface instead of leaving the pipe one answer behind.
- **One request at a time.** A new submission cancels the old worker, including a worker that is
  only waiting to deliver variants; `clear_result` does the same. The poll timer (2 ms) drains every
  ready message per tick (the renderer's queue is drained the same way), and a cancel that only
  abandons optional variant rows retires the worker on a daemon thread instead of joining it on the
  UI thread. The worker answers with two messages: the result first, then the matching variants. A
  reply for a cancelled id is ignored by the VM, and a late `variantsReady` is ignored unless its id
  is the result currently displayed. The old 20 ms interval was a fixed floor under every cheap
  calculation. `MainWindow` calls `calcVM.warmUpBackend()` after the first frame, so the worker's
  SymPy import overlaps startup instead of the user's first Enter.
- **Timeout.** The request deadline is `time.monotonic() + timeout_seconds` and includes worker
  startup. On expiry the process is `terminate()`d, joined, and replaced on the next request; the
  VM reports `Calculation timed out after N s.` and sets `backendStatus = "timedout"`. There is no
  partial result: a timeout clears the result, plot and variants like any failure.
  Variants have a separate **2 s** window measured from the result. If they miss it, or the worker
  dies while only they are pending, `variantsReady(id, ())` is emitted and the delivered result is
  left untouched — a slow optional form never turns the answer into a failure. The timed-out
  worker is retired on a daemon thread, so the UI does not wait for `terminate()`/`join()`; the
  next submission starts a fresh worker.
- **Crash.** `EOFError`/`OSError` from the pipe, or a failed process start/send, emits `failed`;
  the VM reports `Calculation backend failed: …`, sets status `"failed"` and keeps the original
  input in history. The next request starts a fresh worker. If the result was already delivered
  and only its variants were pending, the same failure emits `variantsReady(id, ())` instead: the
  answer on screen is authoritative and must not become an error.
- **The Variables page has its own backend and queue.** `main.py` creates a second
  `ProcessBackend` (`variables_backend`) so a variable edit never cancels a Calculator request.
  The worker starts on the first Variables write, not with the app or when the page opens; it is
  stopped after (`BACKEND_IDLE_MS`, 60 s) of no writes or when the page is left with nothing in
  flight, and the next edit restarts it. That keeps the extra SymPy process off the idle app.
  The table itself is fed by the **Store**: `StoreClient` (a blocking wrapper around
  `store_worker.worker_main`) is bootstrapped in `main.py` with `x`/`y` as `StoreEntryCandidate`
  strings, and `VariablesModel` reads `StoreEntry` values (`display`, `type_label`, `latex`).
  A write still goes through `variables_backend` as a `variable` assignment, but the worker's
  `ResultView.entry` is a string-only `StoreEntryCandidate` (built by
  `python/result_payload.assignment_candidate`); the model commits it with
  `CommitRequest(expected_revision, candidate)` and applies the returned `ScopeDelta`. A conflict
  reloads the Store snapshot. The expression cell shows a **pending draft** — the text just
  submitted — while the Store still holds the committed entry; `data()`/`cellAt()` answer that
  draft for the expression column, so the table never looks as if it ignored an edit.
  The page binds its spinner and abort button to `varsVM.busy`; aborting calls
  `VariablesModel.cancel_active()`, keeps the latest draft as **Invalid** (a committed
  `valid=False` Store entry), drops queued writes for that same name (so a later answer cannot
  overwrite it), and lets other names continue. That abort path deliberately differs from a
  timeout/backend failure: those keep the previous value for an update and create no row for an
  add, because transport trouble is not a statement about the expression. A newer edit of the
  same name supersedes older queued writes; an answer for an older request is ignored while the
  newer draft is pending. A late answer for a renamed/deleted name is discarded.
  A rename warns about **both ends**; the Store's rename clears the entry's
  name-dependent warning, so the new name must be asked through `_warn_reserved`
  explicitly — otherwise renaming `a` to `pi` silently shadows the constant.
  `CalculatorViewModel` uses the same Store snapshot as its calculation scope and commits an
  Assign's `ResultView.entry` through `VariablesModel.commit_candidate`, so a Calculator write and
  a Variables-page edit land in one authoritative place. With `store=None` (tests/headless) the
  model keeps the synchronous `VariableManager` path and `InlineBackend`. Tests:
  `test_store_backed_variables_and_assignments_share_one_source`,
  `test_pending_variable_update_shows_the_typed_text_and_abort_keeps_it_invalid`,
  `test_a_newer_pending_edit_wins_over_the_running_answer`,
  `test_abort_uses_the_latest_draft_and_drops_same_name_queue`, and
  `test_variables_viewmodel_busy_tracks_the_worker_queue`.
- **The entry module is re-imported in every spawned worker.** `multiprocessing`'s
  `spawn` loads `main.py` as `__mp_main__` before running the worker target. Keeping
  PySide6/qmlmathplot/SymPy imports at module level therefore made the "zero Qt"
  calculation and render workers pay for Qt anyway — measured **~140 MB** per worker
  instead of **~55 MB** (SymPy included). The UI imports live inside `main()`;
  `test_importing_the_entry_point_is_worker_safe` asserts that importing `main`
  loads neither PySide6, SymPy nor qmlmathplot. Do not move them back to module level.
- **Worker containment.** `python/sandbox.py` puts each spawned worker — the calculation backend,
  the Variables backend, the Store *and* the LaTeX renderer — in a Win32 Job Object on Windows
  (memory/CPU caps, one active process, UI/desktop isolation, kill-on-close) and applies POSIX
  `resource` limits on Linux/macOS (CPU, address space, file size, descriptors, core dumps). The
  children also shed non-system environment variables after their imports. `python/child_process.py`
  owns that spawn/contain/reap lifecycle for all four. This is *resource and process containment*,
  not a filesystem/network capability sandbox; the safe parser is the primary boundary. A true
  "no files, no network" worker needs AppContainer/Landlock/seccomp/sandbox-exec or WASM/WASI and
  is deliberately not faked here.
- **Status UI.** The result header shows `Backend: ready`, a spinner + `Backend: busy`,
  `Backend: timed out`, or `Backend: failed`; the timeout/failure states use the critical theme
  colour. The outcome box carries the detailed failure text. While a request is in flight the
  header also offers **Cancel**: it terminates the worker, keeps the previous result and its
  history, and writes only a log line — cancellation is not a failure card and does not modify
  variables.
- **Tests.** `tests/test_model.py` uses a `DeferredBackend` (the same signal contract, including
  `variantsReady`) to lock busy/timeout/cancel/clear, result-before-variants, stale variant ids
  and data survival without spawning anything. `tests/test_process.py` runs the real process
  boundaries in fresh interpreters: result-before-variants, variant timeout without failure,
  variable writes through their own worker, stale renderer generations, and renderer process SVG
  output.

## Known RinUI / Qt traps (learned the hard way)

- **RinUI's window frame is 7% translucent, and the window behind it is transparent.** The
  background's `border.color` is `windowBorderColor` (`Qt.alpha("#757575", 0.0698)`), painted
  straight on the transparent window surface — nothing opaque sits under the 1px stroke, so the
  desktop shows through it. That reads as an "unfilled" rim around the window: at 150%/200%
  scaling the 1px line is a **2px strip of the wallpaper** (measured `#12717171` in the window
  grab). Worse, Windows paints it *over* the client, so neither QML nor `DWMWA_BORDER_COLOR` can
  cover it later (attribute 34 is accepted and inert on this build; 37 returns E_INVALIDARG).
  `MainWindow.applyWindowFrame()` composites the stroke over `backgroundColor` with `Qt.tint`, so
  the frame is the same 1px line, solid. It is re-applied on every theme switch (RinUI rebuilds
  the theme object) — do not assign `background.border.color` anywhere else.
- **RinUI's `onVisibilityChanged` re-rounds the window *after* `showFullScreen()`.** It sets
  `radius = windowRadius; border.width = 1` from the base window, and the platform may deliver the
  fullscreen state change after `enterFullscreen()`'s own `Qt.callLater` reassert — more often on a
  scaled monitor, where the DPI change lands in the same turn. A once-only reassert is therefore a
  race: `MainWindow` watches `visibility`, `screen` and `devicePixelRatio` and also enforces the
  square surface on the background's own `radiusChanged`/`border.widthChanged`/`colorChanged`
  guards (`Connections` on the background and its border pen). The native side (square corners, no
  DWM border, no frame thickness) is re-asked from the same triggers, and it is also applied to the
  **maximized** state — `syncNativeFrame()` — because the app paints the frame there too.
- **The taskbar button's icon is a snapshot, and RinUI moves the ground under it.** The window's
  icon has to be in place when the shell *creates* the taskbar button. `app.setWindowIcon` is not
  enough: RinUI's `FluentWindowBase.Component.onCompleted` clears `FramelessWindowHint` after the
  window is already shown, and changing window flags makes Qt **recreate the native window**, so what
  the button took was the *class* icon Qt registers — `IDI_APPLICATION`, an empty square. `main.py`
  therefore calls `window.root_window.setIcon(icon)` again right after `load()`, which is what makes
  the button re-read it. Measured on the live HWND, which is the only way to tell the two apart:
  `WM_GETICON`'s `ICON_SMALL`/`ICON_BIG` hold our artwork (transparent corners, ~60% of the image
  see-through) while `GetClassLongPtr(GCLP_HICONSM)` holds a different, mostly-opaque icon. **Alt+Tab
  never showed the problem** — it reads the window's icon live, where the taskbar button caches — so
  "it works in Alt+Tab" is not evidence that the icon is fine. A quick probe: grab the desktop
  (`QScreen.grabWindow(0)`) and look at the button, rather than trusting `QWindow.icon()`.
- **A context menu declared inside a delegate is positioned relative to that delegate, and RinUI's
  `Menu` animates *towards* `posX`/`posY` — those two facts decide how to open it.** Four things, all
  measured on the history cards' menu:
  * `Menu.popup(x, y)` is not the tool: `posX`/`posY` are. RinUI's `enter` transition animates `x`,
    `y` and `height` towards values derived from `position`, so a point handed to `popup()` is
    overwritten by the animation — the reason a right-click "followed the mouse" to a place the mouse
    had never been. Setting `posX`/`posY` before `popup()` both places the menu and plays the unfold;
    `position: Position.None` looks like the fix and is not, because with it the transition's `from`
    and `to` are the same values and nothing animates at all.
  * **The point must be in the *parent's* coordinates.** `eventPoint.position` from a `TapHandler` on
    the delegate already is; a scene point (what the first attempt passed) lands a card's height
    further down, and further off the lower the card sits. A label inside the card maps its own point
    with `card.mapFromItem(label, x, y)`.
  * **An unqualified `mapFromItem` in a signal handler maps from the *handler's* object to itself.**
    `onRightClicked: openMenuAt(mapFromItem(label, …))` declared on a `CopyableLabel` resolves
    `mapFromItem` on the label — measured, the menu then landed a label's offset from the pointer
    (20 px off). Name the target item.
  * Where the pointer route wants `posX`/`posY` at the pointer, the keyboard routes want RinUI's own
    default — `(width - menu.width) / 2` and `height + 5`, i.e. centred below the item. Both go
    through `popup()` with no arguments; the difference is only which values `posX`/`posY` hold. (The
    menu key, `Shift+F10` and Enter all need the *card* to have focus, so a probe has to click one
    first — otherwise it looks like the handler is broken when nothing has focus at all.)
  * **A second gesture on an open menu needs a close first, and the re-open has to wait for it.**
    Every context menu in this app is opened per gesture — "a right-click always lands a menu at the
    pointer" — and `CardMenu` is the shape that gets there: one `openAt(target, point)` door, and
    if the menu is open it remembers the point, calls `close()`, and re-opens from its `onClosed`. Both halves are measured. Setting `posX`/`posY` on an *open* menu moves nothing (its
    `x`/`y` are driven by the `enter` transition, which has already run): a second right-click at a
    new point left the menu exactly where the first had put it, and a third one moved it to
    `x=864, y=-150` — off the window, which is the flash the History page used to show. And
    `popup()` *immediately* after `close()` is swallowed, because a QQC2 `Popup` keeps `visible`
    true until its exit transition has finished (measured: the menu stayed closed) — hence the
    `onClosed` hand-off rather than a one-line close-then-open. A probe that drives this needs the
    window active (`requestActivate()` + `QTest.qWaitForWindowActive`), calls the card's own
    `openMenuAt` (a synthetic right-click does not reach a QML `TapHandler`), and reads the popups
    out of `Item.data` rather than `children` — a `Popup` is not an `Item`, so a `children` walk
    never sees any menu at all.
- **A bare `QtQuick.TextEdit` is not a Control, so its selection colour is the OS's.** `QtQuick.Controls`
  exports no `TextEdit` at all, so `TextEdit` in a page is the plain Qt Quick item: no background, no
  padding, no chrome to strip — and no palette of its own to theme either. Qt paints its selection with
  the *application* palette's highlight, which is Windows' dark blue next to an accent-coloured app.
  Set `selectionColor` (and `selectedTextColor`) from the theme, which is what every RinUI text control
  does for exactly this reason (`TextArea`, `TextField` and `TextInput` all say
  `selectionColor: Theme.currentTheme.colors.primaryColor`).
  **And its selection has to be cancelled explicitly, because focus cannot do it.** A line on a history
  card never holds focus: the card takes it back the moment it becomes current
  (`onHighlightedChanged: forceActiveFocus()`, for its own key handlers), so `activeFocus` on a line is
  false before and after a drag across its text — measured — and neither `persistentSelection: false`
  nor an `onActiveFocusChanged` hook has anything to work with. (`persistentSelection: true` is worse
  in the other direction: it keeps the highlight *painted* after the focus goes, so a line goes on
  looking selected while the reader is elsewhere.) So every click that is not on a line says so
  explicitly — `page.clearSelections()` for the page and the flickable, the card's `onClicked` for its
  body, and each line's `clicked` for its sibling — and the card clears its lines when it stops being
  the current one. The page's handler cannot cover the scroll area on its own: a press that lands on
  the `Flickable` is consumed there and never reaches the page above it (measured: clicking the empty
  space below the cards left the selection standing), which is why there is one there too.
- **A pointer handler cannot watch a click on text, and a `HoverHandler` on a Control's `background`
  cannot see hover over its content.** Both were hit on the history page's cards, and both are about
  *where in the item chain* the pointer actually is:
  * The text control takes the press for its own selection, so a `TapHandler` on an item *above* the
    control never fires (measured: the page's `TapHandler` on a line saw nothing). Moving the handler
    *into* the label, on the `MouseArea` that already sits above the control, works for the click and
    silently stops drag-selection: the handler has to take the grab that selection needs (measured:
    `selectedText.length` 12 before, 0 after). The pattern that gives both is to recognise the click by
    its *effect* — `onCursorPositionChanged: if (selectedText.length === 0) ...` — because a click moves
    the caret and selects nothing, while a drag leaves a selection behind.
  * `background` is a **sibling** of `contentItem`, so a pointer over anything the card holds walks a
    chain that never includes the background and its `HoverHandler` never fires (measured with a real
    cursor: over a line's text `hovered` was false while the same pointer over the card's padding
    reported true — and note the padding is *outside* the card's rounded rect only by `cardInset`).
    An `Item` declared after the content, anchored to the same rect, is topmost and its handler is
    always in the chain; a plain `Item` accepts no button, so clicks and drags still reach the text.
  * Corollary for testing either of these: `QTest.mouseMove`/`mouseClick` do **not** produce the hover
    events a `HoverHandler` waits for, and `SetCursorPos` counts *physical* pixels while Qt's
    `mapToGlobal` is logical — on this 150% display every probe was off by a third of the screen until
    the `devicePixelRatio` was multiplied in. Use a real cursor move, and scale the coordinates.
- **Equal-sized cells in a `GridLayout` need the documented mechanism, not arithmetic.** Every key of
  a keyboard tab is the same size: it sets `Layout.preferredWidth/Height: 1` and the same
  `horizontal/verticalStretchFactor`. Two traps on the way there. A preferred (or minimum) size of
  **0 is not a size** — the item's implicit size is used instead, which is what its label makes it, so
  the columns come out as uneven as before. And computing the cell from the layout's own size
  (`parent.width / columns`) is the **cyclic dependency Qt's layouts overview warns about**: it
  showed, with the grid growing past the panel and the last column drawing outside the card. Extra
  space in a layout is shared by the *ratio* of the items' preferred sizes, so equal preferred sizes
  plus equal stretch factors are all it takes.

- **An `Action` cannot carry a property of its own.** `Action` is a registered Qt type, so
  `property bool accent: true` inside its declaration is silently accepted and never seen by
  anyone — the bar has to be told from the page instead (a `list<string>` on the component, keyed by
  the action's text). If a bar needs a per-action fact, it arrives as a property of the *bar*.
- RinUI's `Button` puts **`flat` ahead of `highlighted`** when it picks its colour
  (`backgroundColor: flat ? subtleSecondaryColor : highlighted ? primaryColor : controlColor`), so a
  flat accent is not an accent at all. An accent action is a `Button` next to the bar, not a member
  of it. RinUI's `ToolButton` also **ignores `display`**: it always draws its `text` beside the icon,
  so `action:` writes the label on the button and every one is as wide as its sentence (measured
  136/152/301/310 px against 44 icon-only). Bind the icon and put the label in the `ToolTip`.
- **`Menu.popup(x, y)` takes the item's coordinates and RinUI's `Menu` then moves the menu anyway.**
  Its `enter` transition animates `x`/`y` to `posX`/`posY`, which are derived from `position`
  (`Bottom` by default → centred under the parent), so a menu told to open at the pointer lands on
  its delegate instead — and a card far down a list reports a place it was never at.
  `position: Position.None` is the mode that defers to the caller (`posX`/`posY` then read `root.x`
  /`root.y`). What `popup()` wants is a point in **the coordinates of the item the menu is declared
  in**, so where the menu is declared is the whole question: a child of the anchor item gives that
  item's own coordinates (`HistoryCard`), a child of the attached `ContextMenu` object gives the
  *window's* (the bullet below). The scene-coordinate spellings this note used to recommend do not
  exist in this build's QML at all — `mouse.scenePosition`, `mouse.sceneX/sceneY`, `Item.window` and
  `mapToScene` are absent, and `mapToItem(null, …)` answers nothing (all measured) — so a
  `MouseArea` that needs the point maps it with `mapToItem(item, …)` or, better, declares the menu
  inside itself and passes `mouse.x`/`mouse.y` unchanged. A `TapHandler`'s `eventPoint.position` is
  the *item's own*, which is what the bug was. Passing a parent item (`popup(item, x, y)`) adds the
  item's position on top, so a plain two-number call is right for a context menu. Qt clamps the
  result into the window by itself (measured: a menu 181 wide asked for at window x=605 of a 760-wide
  window came back at 579).
- A plain `TextEdit` has **no right-click menu of its own** (RinUI attaches its `TextInputMenu` only
  from `TextArea.qml`), so nothing needs suppressing — what is left is to *forward* the right click,
  with a `MouseArea` that accepts the right button so the page's own handler does not also fire and
  open the menu twice. `MouseArea`, not `TapHandler`: it reports the press position on a click it
  claims, which a context menu needs. (A *text field* is the other case — Qt's style packs do give it
  a menu, at the caret: see the bullet below.)
- **Every Qt style pack gives a text field its own context menu, and for a *text input* that menu
  opens at the caret — so a right click is two menus until it is switched off.** `ContextMenu` is an
  attached type (a C++ `QQuickContextMenu` in `QtQuick.Templates`, since 6.9) that each style's
  `TextField.qml`/`TextArea.qml` points at a `TextEditingContextMenu`; on a request it maps the event
  position into the attachee item and pops that menu there. Two measured facts make it unusable here:
  the position it gets is the **cursor rectangle** (the Assign name field, text "xy": a right click at
  the field's far right opened the menu at x=25, the same click with the caret moved to 0 gave x=9,
  and moving the click itself changed nothing), and it arrives in the *attachee's* coordinates while
  the popup renders them in the *window's* (the field sits at scene (45, 88) and the menu opened at
  (25, 17) — the caret, shifted by the field's own position). `qml/components/CodeContextMenu.qml` is
  the app's answer, and one line of it is all a field needs — `CodeContextMenu { editor: thatControl }`:
  a `MouseArea` that claims the right button (`z: 1`, above the editor's `contentItem`, or the press
  never arrives — measured: without it nothing in the component runs), opens RinUI's `TextInputMenu`
  at the pointer in its *own* coordinates (the menu is declared inside the `MouseArea`), and re-opens
  it there on the next gesture — no hand-off and no fade, because of the exit animation it does not
  have.
  * **Switching Qt's menu off takes two lines, and both are Qt's contract.** `T.ContextMenu.menu: null`
    alone is not enough — the request then carries on to the next item with a menu and opens *that*
    one, which is the flash of an unthemed QQC2 menu in front of ours. `QQuickContextMenu::event()`
    accepts the request and stops it propagating only when the menu is null **and** `requested` is
    connected, so the component says both. That is what
    `T.ContextMenu.onRequested: (position) => {}` is doing there: an empty handler that is
    load-bearing, not a leftover.
  * **It is declared on our `MouseArea`, not on the field.** The request reaches the topmost item over
    the field first, and that item is ours. On a field the same `null` is not durable: the base style's
    `ContextMenu.menu: TextEditingContextMenu { … }` is a **deferred** property, and the attached
    object re-runs it the next time it reads the value — measured: a field-level `null` held for the
    first clicks and then handed the request to Qt's menu again. Our own `MouseArea` has no such value
    to come back.
  * **The menu has no exit animation, and that is what lets a re-open be a plain call.** RinUI's `Menu`
    fades out over 150 ms, and that fade plays *at the old point* before a new one fades in: measured
    across a second right click elsewhere in the field, opacity 0.96 → 0.0 over 100 ms at the first
    point, then the popup jumping and fading in — a blink where an open should be. With `exit: null`
    the gesture is indistinguishable from a first click (measured: a single 0 → 1 fade, already at the
    new point by the first 20 ms sample). Dismissing is unaffected — the popup hides either way, just
    without the fade, which is what a native menu does too — and because the close is then synchronous
    (measured: `popup()` straight after it takes), `place()` can close an open menu and re-open it in
    one call instead of the `onClosed` hand-off `HistoryCard` needs. That card's menu keeps its fade
    and keeps the hand-off; this one needs neither, and it is the exit animation that decides which
    shape a menu has. (`Shift+F10` while a menu is open reaches nothing either way: the popup holds
    the focus the shortcut is gated on.)
  * **The editor is not always ours, which is why this is a component and not three lines per page.**
    `CodeField`/`CodeArea` and RinUI's `TextField`s take the one line; the Calculator's Code box takes
    the same component as a *sibling* of the box (`editor: codeArea.textArea`, filling the same rect,
    `visible` with the box), because its editor lives inside `CodeScrollArea`'s own `ScrollView` and
    no page can reach the stock child. `editor` is what the menu's Cut/Copy/Paste act on, and it is
    `required`, so a field cannot be wired to nothing.
  * **How it was verified** (all measured, all five surfaces — Assign name/value, both search fields
    and the settings fields, the Code box): a right click opens exactly one `TextInputMenu` whose
    top-left is *at the pointer* — read off the rendered pixels (the changed-pixel box of a
    before/after grab starts 2px up-left, which is the menu's shadow), not from `x`/`y` alone; a
    second right click elsewhere in the field moves the menu there as a plain open — one fade-in, at
    the new point, sampled every 20 ms; a press *on* the open menu leaves it standing instead of
    summoning Qt's; and `Shift+F10` with the field focused opens one at RinUI's own place for a
    keyboard route (centred just under the field), which is what the attached menu used to cover.

- Import **unversioned** `QtQuick` (`import QtQuick`) where you need current API — `import QtQuick 2.15`
  version-gates newer members (e.g. `currentRow`, `itemAtCell` revisions).
- RinUI's `TableView` sets `acceptedButtons: Qt.NoButton`, which kills its built-in
  edit triggers; the Variables page overrides it back to `Qt.LeftButton` and wires real editing
  (`flags()` `ItemIsEditable` + `model.setData`). Its `itemAtCell(a, b)` is `(column, row)`.
  The page also brings its **own** `TableView.editDelegate` — now
  `qml/components/VariableCellEditor.qml`, which the page instantiates with
  `host: page` and `cellDelegate: cell` (`cellDelegate`, not `cell`: a property named `cell` fed
  `cell: cell` at the same site is the self-reference loop the guide warns about under
  *PageHeaderRow*) — because the base delegate's editor is a
  bare `QQC2.TextField` and a `TextField` has **no `textDocument`** — only `TextArea`/`TextEdit` do,
  which is what the code highlighter attaches to (the calculator's Assign value is a `TextArea` for
  the same reason). Five things about that slot, each measured:
  * The editing delegate is a child of the cell delegate, so it inherits its context: `model.display`
    reads *and writes* the cell (through the search proxy, so the page's proxy-index rule still
    applies), and `row`/`column`/`cell.editing` are in reach. Branching between two editors on
    `column` with `visible`/`focus: visible` is enough — no `Loader` needed.
  * **The commit rides the session ending, not a key — the view owns Return.** `editing = false`
    closes the session, and a `TextArea` never raises it (the base delegate's `TextField` had
    `editingFinished`; the framework used to end the edit with it). The tempting fix — handle Return
    in the editor, the way the calculator's inputs do — **does not work**, and it fails silently:
    pressing plain Return reaches the editor (an event filter sees the key arrive) but a `Keys`
    handler on it never runs, `onAccepted` never fires, and the session is closed *in C++* by the
    view (a JS stack from `onEditingChanged` has no QML frame). `Ctrl+Return` is not a gesture the
    view knows, so *that* one is reachable — which is exactly what made the bug look random.
    Worse, the editor is **destroyed** as the session ends, so anything written from inside it at
    that moment — a `Connections` on the delegate, `Component.onDestruction`, a commit called by the
    click that closed it — never runs, and the typed text is simply lost.
    The write therefore lives on the **delegate**, which survives the change and still has its model
    context: the editors feed `cell.pendingText` on `onTextChanged`, and `onEditingChanged` writes it
    when the session ends. Empty means "nothing to write", which is how Escape abandons an edit —
    spelled that way, the order between the key and the session ending stops mattering. `Shortcut`s
    inside the editor (`Return`/`Enter`/`Ctrl+Return`/`Ctrl+Enter` and `Escape`, `enabled: cell.editing`,
    `context: Qt.WindowShortcut`) give it the calculator's confirm gesture and are dispatched ahead
    of the key event, so they reach us where a `Keys` handler does not. The focus watch has to
    capture the delegate **by value**: its callback can outlive the id lookup and `cell` is then a
    `ReferenceError`.
  * Both fields are the shared components (`CodeField`, `CodeArea`), which is also where the
    highlighter comes from: one per edit session, on the editor's own document. (The page-level
    `vm.attachCodeHighlighting` for the Assign value is gone with it — two highlighters on one
    document would colour it twice and keep two theme listeners.)
  * **An editor floats in the cell — it must not be stretched to it.** `anchors.fill` on a 40px row
    gave a 40px box whose text sat at the top: RinUI's own fields are **30px** tall at the code font
    (a *bare* `QQC2.TextField` reports 40, because Qt's Basic style hardcodes that into its
    background — the number that made the old Assign row's name field tower over its value field).
    So the editors take their own height on the cell's centre line, inset 4px from the column edges,
    with equal vertical insets and `verticalAlignment: AlignVCenter`: the box reads as a field, and
    its text lands exactly where the read-only label's sits, so nothing jumps when it opens.
  * Clicking a cell commits. The editor registers itself on the page (`page.activeEditor`, cleared
    on destruction) and the delegate's `onClicked` calls `commitVisible()` before selecting — the
    click already selected the row (the view does that on press, and `selectionModel.select` writes
    the selection) while the commit is ours. A click *outside* the table commits too, but through
    the focus watch, which is why that watch stays even though clicking a cell is handled here.
- RinUI's `Indicator` (selected-item accent bar) lives in the `components/` dir, but the URI
  `RinUI.AdvancedComponents` **is not importable** (module URIs resolve by directory name here, so
  app code needs `import RinUI.components`; the root `RinUI` module does not export `Indicator`).
  Its geometry is hardcoded for ~38px rows (`currentItemHeight - 23`, centered). The History card
  and the completion list therefore share our `SelectionBar` for tall/variable cards and 26px rows
  (`barHeight: card.height - 40`, 20px inset; the completion list uses `rowHeight * 0.4`). The
  history card still uses `FocusIndicator` (root module) for the keyboard-focus ring. Reusing
  `Indicator` would re-derive every bar from RinUI's constant (a `height - 23` bar ≈ 11.5px inset),
  i.e. give up the tuned inset and the caller's height.
- `Item.visualFocus` / `Item.focusReason` **do not exist on plain `Item`** in Qt 6 (they live on
  `Control`). `FocusIndicator.control` MUST therefore be a Control (`ItemDelegate`, `Button`, …),
  not a plain `Item` — otherwise its `visible` binding throws `ReferenceError` and falls back to
  the default `visible: true`, so the focus ring shows **always**. The history card
  (`qml/components/HistoryCard.qml`) is an `ItemDelegate` (`import QtQuick.Controls.Basic 2.15 as
  QQC2`) with `FocusIndicator { control: card }`; it was the History page's inline delegate until the
  card moved out of the page (the page now hands it `host` and `scroller`).
- A History card renders as an **error card** when the model's `error` role is non-empty, and the
  only thing that changes is the result line: the failure text replaces the `= result` line, in
  `systemCriticalColor` and *wrapped* rather than elided (eliding hides the very reason the card
  exists). The input line, the background and the timestamp stay normal, there is no LaTeX strip
  (a failed request has no value), and the copy menu items are disabled. The role must be declared
  as `required property string error` on the card (`qml/components/HistoryCard.qml` — the delegate
  root, which is where roles land) — without that line the role lands nowhere,
  `card.error` is `undefined`, and `card.error !== ""` marks **every** card as an error (the only
  clue is `Unable to assign [undefined] to QString` in the console).
- **History has one recalculate intent and one result-send submenu.** The card action and the
  menu's *Recalculate* use `ResultView.canonical_input` (generated in the worker): syntax is
  made explicit (`2x` -> `2*x`, `x^2` -> `x**2`, `sin x` -> `sin(x)`) while calls such as
  `integrate` stay unevaluated. It returns to the original Code/Assign destination, preserving an
  assignment's name/operator; it is disabled when canonical input is empty.
  *Send result to* is one submenu — Calculator / Assign / Printing — dispatched
  through the single `sendResultTo` signal, so a future destination never adds another
  top-level History action.
  The Printing target writes the session `printDraft`; the page owns the draft from there.
  Copy original, copy result and copy LaTeX stay separate. This is the Win11 Send-to shape:
  one intent menu, not four parallel send actions.
- **A `ListView` has no `moveCurrentIndexUp/Down()`** — those methods belong to `GridView`; calling
  them on a ListView throws `TypeError: Property 'moveCurrentIndexDown' ... is not a function`. A
  ListView moves with `incrementCurrentIndex()` / `decrementCurrentIndex()`, which **clamp** at the
  ends (they do not wrap) and do **not** scroll, so the History page follows each move with
  `positionViewAtIndex(..., ListView.Contain)`. Selection and keyboard focus are deliberately one
  thing: `onActiveFocusChanged` makes the focused card current (Tab/click) and `onHighlightedChanged`
  → `forceActiveFocus()` makes the current card focused (arrows), so exactly one card carries both
  the accent bar and the focus ring.
- RinUI caps Top/Bottom nav sections at 20% height → keep main items unpositioned (middle) and at
  most pin a few to `Position.Bottom`.
- RinUI's `ToolTip`, `Menu`, `Dialog` are QQC2 subclasses used as **child elements** (not attached
  property syntax). Adding children of a RinUI control may fight its internal state overrides
  (e.g. disabled-state opacity) — prefer real child layout instead of `enabled` toggles.
- Merely *instantiating* `RinUI.Dialog` logs two `TypeError: Cannot read property
  'width'/'height' of null` warnings from RinUI's own `Dialog.qml` (lines 22/24 in 0.5.0) while it binds
  before being shown. Harmless and pre-existing — don't chase it; it is not a page bug.
  `Slider` does the same on construction. The settings page no longer instantiates a colour picker
  (`DropDownColorPicker` wraps `ColorPicker`, and drawing the colour inside a button that gets
  disabled in other modes was itself the problem — see the accent notes below), so that pair of
  warnings is gone with it.
- **RinUI owns a second settings store; ours must stay the only one.** Up to 0.4.x it wrote
  `<cwd>/RinUI/config/rin_ui.json` **at import time**. 0.5 moved that file under
  `QStandardPaths.AppLocalDataLocation` and defers both the location and the load to
  `init_config()`, which `RinUIWindow.__init__` calls before `ThemeManager` reads the values —
  importing RinUI is side-effect free now, and nothing is written to the project or install
  directory. `python/rinui_bootstrap.py` still has to own the *values*: it replaces the
  `init_config` name the launcher imported with a wrapper that loads RinUI's defaults and then
  overwrites `RinConfig.config` with our mapping, and it installs `RinConfig.save_config = noop`
  **before** that load (0.5's `load_config` saves the defaults when the file is missing).
  Read that module before touching it; `main.py` gets `RinUIWindow` from `prepare()`.
- **The settings rows size their input on purpose, not by content**, and there are three shapes.
  A `SettingItem` hands its action slot an implicit width, and the row then splits what is left
  between the label and the control *according to their content widths* — so a control whose size is
  not pinned resizes with its own text.
  * **A text field goes below its label, at the full width of the row**: `qml/components/
    SettingFieldRow.qml` (label and hint on top, the control under them). `SettingItem` caps the
    label column at 60% of the row, so a field beside it can only ever be a fraction — and a field
    holding a list of font names wants the whole width. Two numbers in that component are
    load-bearing: the column asks for `Layout.preferredWidth: root.width` (asking to *fill* is not
    enough — once the label column is collapsed, RinUI's filler `Item` has `fillWidth:
    leftContent.visible` = false and nothing else in the row absorbs the leftover, so the field
    would stay at its implicit width), and `Layout.leftMargin: -16` cancels the spacing that the
    zero-width filler still counts as a neighbour with, landing the label on the same x as every
    other row's title. Measured on the real page (1100 wide): a field spans 938 of the item's 1040
    — its content box exactly — at x=88, the same x as the rows above and below it, where `2 / 3`
    gave 693.
  * **A control under a radio row's label** goes in `RadioSettingRow`'s `field` slot, which aliases
    that component's own column: the column is what absorbs the leftover, so a control appended
    there is full width, where the same control in the right-hand slot would sit beside the radio at
    its implicit width. Give it `Layout.leftMargin: 28` (the hint's) to line up with the text above
    it. The bracket-colours field is the one instance. The alias needs the column to have an `id`.
  * **A short-choice control** (theme, backdrop, accent, language) keeps a fixed `150`. The LaTeX
    family `ComboBox` is the one control that is neither: it is right-aligned at the width Qt gives
    it (`Layout.alignment: Qt.AlignRight`, no preferred/minimum), because a combo already knows what
    its longest entry needs and pinning it to a fraction of the row only made it disagree with the
    control beside it. Match the kind of control when adding a row.
- **SettingCard / SettingExpander API quirks** (the published docs describe a newer version than the
  installed one): the icon is set with `icon.name:` — assigning `icon:` fails with "read-only
  property"; a `SettingCard`'s bare children land in its **right-hand** slot, while a
  `SettingExpander`'s bare children are its **collapsible content** and should be `SettingItem`s
  (`content:`/`action:` on it go to the header's right slot instead); `SettingItem` has **no**
  `content` property. RinUI *does* ship a themed `RadioButton`
  (`components/BasicInput/RadioButton.qml` — QQC2's, restyled), but like QQC2's it only unchecks its
  **siblings**: buttons in different parents are independent. A short list of choices is therefore
  `qml/components/RadioSettingRow.qml` — a `SettingItem` whose radio leads its own label, with the
  exclusivity driven by the caller's setting. It and `SettingFieldRow` (the label-over-full-width-
  control shape a text field needs) are both built on `qml/components/SettingRowBase.qml`, which owns
  the two `Binding`s below, the label/hint shape and the column; each subclass states only the three
  numbers it measures differently (`contentInset`, `contentSpacing`, `contentPreferredWidth`). Three
  things are load-bearing and easy to undo by accident:
  * The base's `title`/`description` are **pinned empty with a `Binding`** (not an expression, and with
    `restoreMode: Binding.RestoreNone`), so an instance cannot re-open the item's left label column:
    with that column visible the content moves to the *right-hand* slot and the radio trails the text
    — the one thing these rows exist to avoid.
  * Its `background` is **null on purpose** ("it is one row of a list, and the list owns the surface"),
    so a body of radio rows needs a surface — and it gets one of its own:
    `qml/components/RadioSettingGroup.qml`, a card in `cardColor` (the colour the header and every
    `SettingItem` paint), declared once per group. RinUI's `SettingExpander` leaves the body
    *transparent* because every `SettingItem` in it paints itself; put radio rows straight in and
    there is no surface at all, and putting a *different* one there (RinUI's `Expander` default,
    `cardSecondaryColor`) reads as a different card. Measured, per theme: `cardColor` = `#b3ffffff`
    (α 0.70 of white) / `#0dffffff` (α 0.051), `cardSecondaryColor` = `#80f6f6f6` / `#08ffffff` — so
    with the wrong one the radio rows came out *darker* than the header in light mode, while the
    `SettingItem`s' own translucent `cardColor` composited on top of it and came out *brighter* in
    dark mode. One cause, two faces.
    Painting the body `cardColor` and flattening every `SettingItem`'s background also fixes both, and
    was tried and measured (23/23 rows flattened, both themes correct). It was dropped anyway: it
    mutates a third party's internals, twice over (on completion and on expand, to catch lazily built
    content), to say what a group card says declaratively. A row is a row of one list; the list owns
    the surface.
  * The group card carries **no border**, and that has to be written as `border.width: 0`:
    `Rectangle`'s border *defaults* to 1px black, so dropping the two lines leaves a black outline
    rather than none. With a border it looked thicker on the left and right than the header's — the
    same colour and width, but the group's x lands on a fractional physical pixel (16px content inset +
    the expander body's 7px padding = 23 logical, ×1.5 = 34.5), and a rounded `Rectangle` draws its
    border antialiased along the straight edges too, so those two lines spread over two pixels. The
    surface colour already says where the group is, which is what Win11 does inside an expanded card.
  * The content column carries `Layout.leftMargin: -24`. `SettingItem`'s row has `spacing: 16`, and
    with the label column collapsed RinUI's zero-width filler `Item` still counts as a neighbour
    beside our content, so the item's own inset (58) plus that spacing (16) lands the circle at 74 —
    deeper than the expander header's title. Cancelling 24 of it puts the circle at 75 against the
    header title's 77 (measured, page coordinates): aligned, and the residual 2px is RinUI's own
    label-inset (58) versus header-title (52) mismatch.
  * It carries `background: null`, because the base is a `Frame` and Qt's Basic style paints its
    **own** 1px `palette.mid` border — `border.color: "transparent"`, which the base sets, does not
    reach it. With the divider off, that outline is what still reads as a separator between rows
    (measured on the real window: a hairline across every row boundary); a radio row sits on the
    expander body's own colour instead, like the rows in Windows' own settings.
  * A control that wants the row's whole width is handed in as `field`, which aliases the column
    below (the radio and its hint) — so the alias needs that column to have an `id`, and the control
    lands *inside* it, full width, instead of beside the radio in the right-hand slot. The same idea
    as `SettingFieldRow`, for a row whose label is a radio.
  * The click calls `selected()` **and** restores the `checked` binding
    (`checked = Qt.binding(() => root.checked)`), because Qt writes `checked` itself on the way
    through; the caller just writes its setting in `onSelected`.
  The rows go **directly** into the expander body, not behind another layout: `SettingItem` reads
  `parent.roundContentEdgeItems` for its corner rounding, so an extra `ColumnLayout` in between logs
  `Unable to assign [undefined] to bool` (SettingItem.qml:15) once per row. The two group components
  (`RadioSettingGroup` / `CheckboxSettingGroup`) are the deliberate exception: their rows sit behind
  the group's `ColumnLayout` because the group owns the surface, so that column states
  `roundContentEdgeItems: false` — the rows paint no background, so there is nothing to round — and
  the warning stays away. A `Repeater` dropped there
  is a layout child like any other and would spend `spacing` on itself before the first row, so it
  carries `visible: false`; its delegates are separate children and stay visible.
  `SettingExpander` itself also logs `QML RowLayout: ... Detected recursive rearrange` from its own
  header, **even with one plain `SettingItem` and none of these rows** (measured with a bare
  expander); that one is RinUI's header layout, not `SettingFieldRow.contentPreferredWidth`, so do
  not restructure the rows for it.
  `QtQuick.Controls` and `RinUI` both export `RadioButton`, so a page that uses RinUI's own controls
  unqualified must watch for the clash — `SettingsPage` imports `RinUI as Rin` for its `Rin.ScrollBar`
  and `RadioSettingRow` imports only `RinUI`, which keeps its `RadioButton` unambiguous; qmllint
  reports the page's other unqualified RinUI types as unresolved, an artifact of the paired imports
  (`HistoryPage` carries the same pair) rather than a runtime problem.
- **The History page deliberately does not use a `ListView`.** It is a `Flickable` + `Column` +
  `Repeater`, with the title row as an ordinary child of the content — the same shape as the Log and
  Settings pages — and that is a decision, not an accident. The list's `header` slot cost three
  separate traps: it is a `Component`, so an `id` declared in it is **invisible outside it** and the
  row has to be fetched back through `headerItem` (the tell is
  `ReferenceError: <id> is not defined`); the view does not size it, so a `RowLayout` there reports a
  height while laying every child out at width 0 until the header sets `width:` itself; and this view
  positions it *above the viewport by its own height* at rest — measured, `headerItem.y` was -64 with
  `contentY` at 0, whatever `headerPositioning` said — which leaves the page looking scrolled on
  load, title gone and the first card at the very top. What that bought was keeping delegates unbuilt
  until they scroll into view, and the lazy LaTeX behind it measures at **0.5-1.5 ms per entry**
  (cached), so the machinery is not worth it. The page now owns what the view used to:
  `currentIndex`, `keyboardNavigation`, and a `reveal(index)` standing in for
  `positionViewAtIndex`. The `headerItem`/`ListView.header` traps above remain true of any *other*
  list that wants a scrolling header — they are why this one does not.
- **A binding that names the property it defines loops.** QML resolves a bare identifier on the
  right-hand side against the object's *own* properties before the enclosing ids, so
  `PageHeaderRow { header: header }` — where the page header had `id: header` — was a self-reference:
  `Binding loop detected for property "header"`, with `PageHeader.inlineRow`'s binding looping
  alongside it. Name the ids for the role (`pageHeader`, `headerRow`) — and better, do not pass the
  object at all. The row takes `reservedWidth: frame.actionsWidth`, a *number*: the row lives inside
  the scrolling body and the actions outside it, so a reference is a loop across that boundary while
  a number keeps the dependency one-way.
- **`mapToItem` in a binding is a snapshot of where things are *now*, and it creates no dependency.**
  Two rounds were lost to this, in opposite directions:
  * **First, as a moving value.** The bar's row used to ride the content, positioned from
    `inlineRow.mapToItem(flickable, 0, 0).y`; that answers with the position *as it is on screen*,
    scroll included, so the scroll had to come back off (`.y + contentY`) or it was counted twice and
    the actions moved at twice the scroll rate. Clamping the scroll (`Math.max(0, contentY)`) hid the
    symptom without fixing the frame of reference.
  * **Then, as a stale one.** `barShown` — "has the content scrolled under the bar?" — asked where the
    inline row was, which on the first pass is *before the content has been laid out*: it read `0`, so
    every page that starts at its top opened with the backdrop already drawn, and the capsule only
    went away after the first scroll re-evaluated the binding. The fix is to measure something that
    *notifies*: `flickable.contentY > inset - margin`, which is the same question in stable
    coordinates (the reserve starts `inset` from the page's top, and the bar's top edge is `margin`).

  Generalise: if a binding must react to layout or scrolling, read properties that emit change signals
  (`contentY`, `y`, `width`), or make the snapshot recompute. A snapshot in a binding silently freezes
  the first frame it saw.
- **Overscroll and its bounce are the native ones; nothing here needs to manage them.** An earlier
  round set `boundsBehavior: Flickable.StopAtBounds` on every page body (and clamped `contentY` in
  `PageHeader`) to stop a list being dragged past its end. All of it is gone. The stretched state
  that prompted it was never the overscroll — it was the coordinate bug above, and what looked like
  "the content stays where I dragged it" was the actions parked at a double-counted offset.
  `Rin.ListView`'s own `updateAnimation` (which pulls `contentY` to -12 and back on every model
  change) is left alone too: it is part of the list's feel. Verified by measuring screenshots:
  idle, mid-drag and settled all put the toolbar 2px from the title, at the same absolute y.
- **Do not hand-roll a page scroll bar; attach RinUI's.** The History page once showed two bars,
  because the list's own attached bar and a hand-written page-level one were both drawn — and the
  hand-written one, built on `T.ScrollBar`, was broken in the two ways an attached bar is immune to:
  Qt sizes and places an *attached* bar's content item from `size`/`position` (a free-standing one
  must do it itself, and the first attempt drew a **full-height line that never moved** — a permanent
  stripe down the window edge of every page), and an attached bar's `active` is driven for it
  (deriving it here deadlocked: hiding on `!active` while `active` includes `hovered` means an item
  that is never visible and so can never be hovered). Note also that **nothing written through the
  `verticalScrollBar` alias removes an attached bar**: the assignment raises no warning and does
  nothing, because the bar binds `policy` itself — only declaring `ScrollBar.vertical: null` on the
  view drops it. The pages therefore keep what the view already had: `Rin.ListView` attaches RinUI's
  bar itself, and the four `Flickable` pages used to add `Rin.ScrollBar.vertical: Rin.ScrollBar {}`
  each — that line now lives once, in `qml/components/PageBody.qml`, which is also the one place the
  Flickable's `clip`/`contentWidth`/`contentHeight` choreography is written. The same rule
  decides the Variables table's *own* pair: the columns are computed from that view's width (they
  always fit) and it is given every row's height (the *page* scrolls), so both bars are inert — yet
  Qt drew both, `size == 1.000` and visible, as a full-width empty strip under the rows. Setting
  `policy` on the view did nothing; `ScrollBar.horizontal: null` / `ScrollBar.vertical: null` on the
  view is what removed them. One bar, at
  the right edge of the view that scrolls — which is why the History list is deliberately
  **full-bleed**: that puts its bar on the window edge, where the Microsoft Store keeps it, and the
  *cards* carry the inset instead: the content sits at `Spacing.content` (16) and the cards add
  `page.cardInset` (4px) on each side. Note the painted bar is tiny — RinUI's thumb is
  `scrollBarWidth` (6px) when hovered, 2px idle, inside a 12px interaction zone — so the cards'
  20px stand-off from the edge is plenty; nothing needs to give way for it. The real overlay fight
  is *inside* a strip that scrolls horizontally: RinUI's bar is an overlay along the bottom edge,
  ~16px tall in all (6px thumb plus the arrow `ToolButton`s, which overhang the 12px control), so a
  formula with only 8px under it has the arrows sitting on its feet. That clearance belongs to
  `MathStrip` (`barRoom`), not to each page — two hand-written copies of that arithmetic is what
  clipped the Calculator's formula.
- **A page loaded outside `MainWindow.qml` renders RinUI's control text and icons blank.** Driving
  a page from a test harness (`Loader { source: "pages/SettingsPage.qml" }`) skips `FluentWindow`,
  which is where RinUI's icon fonts and typography are set up: every `Button`, `RadioButton` and
  `SettingItem` label comes out invisible, which reads as a page bug and is not one. Load the page
  inside a `FluentWindow` root instead (`FluentWindow { Loader { anchors.fill: parent; source: … } }`)
  and the text renders — the code-font labels and rendered LaTeX are unaffected either way, so a
  geometry check can pass while every control looks empty.
- **A harness that drives the app must isolate the settings store, or it writes the developer's own
  config.** `SettingsStore` is portable only when **`<root>/data` exists**, so `prepare(tmp)` with
  `tmp` being a bare temp dir falls back to the OS config directory and the run reads *and writes*
  the real `%APPDATA%/Symplify/config.yaml` — a probe that clicks a radio silently changed
  `workspace.code_theme` once. Pass a temp directory that *contains* `data/`
  (`root = mkdtemp(); (root / "data").mkdir()`), and print `runtime.settings.path` at the start of
  the run so the isolation is visible rather than assumed.
- **Never call into QML synchronously from a Python frame while a Python Qt message handler is
  installed, and measure *pages*, not bare settings sections.** Creating
  `SettingsInterfaceSection`/`SettingsWorkspaceSection` as the direct child of a `Loader`, or
  pushing a page with `root.setProperty(…)`, blocked forever inside the QML call — a 45 s
  `faulthandler` dump puts the calling Python frame in `setProperty`/`Loader.source` and the QML
  thread with no Python frame. The same call returns in under a second **when no message handler is
  installed**, and installing one (even a handler that only appends to a list) makes it block again.
  That is a GIL deadlock: the calling Python frame holds the GIL for the whole synchronous QML call,
  while a warning emitted by the QML (compilation) thread runs the installed Python handler, which
  waits for that same GIL. The app is safe because QML drives navigation from its own event loop
  with no Python on the stack — which is why a nav click through the real UI never blocked. A probe
  that must push pages or set QML properties from Python should therefore not install a message
  handler first; if a section has to be timed, put it in a page (`PageScaffold` + `PageBody`) or
  time the page and bisect its file.
- **`findChildren` from Python does not see `Repeater`-created delegates.** Measured on the History
  cards and the settings rows: QML's `repeater.itemAt(0)` returns the created `ItemDelegate`, while
  `window.findChildren(QObject)` from PySide6 does not reach it (nor the `Image` inside its
  `MathStrip`). A harness that needs their geometry has to ask from QML — walk `children` and match
  on `objectName`, as `qml/components/…` hooks like `sendBtn` and `codeThemeRows` exist for.
- **A hover-claiming item above a subtree can silence hover for everything in it.** Measured while
  reworking the Zen strip: a `HoverHandler` declared at the root of `MainWindow.qml` (QML attaches it
  to the content area, an ancestor of every page) reported `hovered`, while the page's own
  `HoverHandler`, the outer/inner splitter hover handlers and the result copy button all stayed
  `false`; the ancestor's `blocking` was already `false` and changing it did nothing, but disabling
  the handler restored all of them. A minimal component with the same nesting did **not** reproduce
  it, so this is about *where* the claim sits (the window root of the derived `ApplicationWindow`),
  not about handlers in general. Practical rule: never put a hover-claiming surface (`HoverHandler`,
  hover-enabled `MouseArea`) on an ancestor of a page — give it its own sibling rectangle (the Zen
  strip is a 40px `MouseArea` at the top, with the chrome as its child). The same family as
  `Expander`'s `z: 999` blocker below and a clickable `SettingCard`'s `hoverable` frame: interaction
  surfaces above content. A `MouseArea` that *contains* its own children does keep their hover, which
  is why the strip is parented inside `zenTopZone`.
- **A `Dialog` and a `ToolTip` are not `QQuickItem`s.** They are `Popup`s, so a probe that filters
  `findChildren(QObject)` by `isinstance(…, QQuickItem)` finds neither — and the failure looks like
  "the dialog never opened" / "the field has no tip", which is how two of these probes were
  misread. Match on the class name (`"MessageDialog" in o.metaObject().className()`) and read the
  properties with `property()`; the dialog's own `body`/`title` are its contract, not the `Text`
  child inside it. Measured while checking the shared dialogs, together with the neighbouring fact
  that a `Tip` declared inside a `Control` is parented to the **control** and not to its
  `contentItem` (`codeFontField`'s tip's `parent` is the `TextField`), which is what makes
  `visible: parent.hovered` work inside a settings field too.
- **Never resize a RinUI window while it is being created and then maximize it.** The window fills
  the screen but its content stays drawn in the pre-resize rectangle, surrounded by a white border,
  and later resizes never repair it — while Qt reports the correct window state *and* content size,
  so the desync is purely in the presentation layer (Mica / DWM). Observed fixes and their reasons:
  the remembered **size** is set declaratively in `MainWindow.qml`
  (`width: settingsVM.startupWidth`), so the window is created at the right size and never resized;
  the **position** is applied after creation (a move is safe) — and even when the window starts
  maximized, because that x/y becomes the rect a restore-from-maximized returns to (left unset it is
  the screen's corner, where such a window then lands); and the **maximized** state uses
  `showMaximized()` once the window is visible, because maximizing before it is shown has the same
  stale effect (as does `setWindowState(WindowMaximized)` afterwards). Verified against RinUI 0.4.4.1–0.5.0
  on Windows 11 — when touching window geometry, check it visually, Qt values can look perfect.
- **A fullscreen window still has a non-client top edge unless the hit test says otherwise — and
  the Zen strip lives there.** RinUI's window is frameless but carries `WS_THICKFRAME`, and Windows
  answers `HTTOP` for the top resize border even while the window covers the screen — measured with
  `SendMessageW(hwnd, WM_NCHITTEST, …)`: the top **8 physical** pixels (0–5 logical at 150%), then
  `HTCLIENT`. Mouse moves on a non-client edge are not delivered to QML at all: no hover, no clicks.
  The fullscreen Zen strip is reached exactly there, which is why it appeared while the pointer
  crossed its lower part, vanished at the screen edge, and reappeared on the way back out — the
  "fake title bar appears and disappears" bug. `python/window_drag.py` installs a native event
  filter (`install_fullscreen_hit_test`; installed after RinUI's own in `window.load()`, and native
  filters run last-installed-first, so it is asked first) that answers `HTCLIENT` for every point of
  a window whose `visibility()` is `FullScreen`. That is the honest answer: a fullscreen surface has
  no frame to resize or drag. Windowed windows fall through to RinUI's filter unchanged. Verify with
  a `WM_NCHITTEST` probe, not by moving a synthetic pointer — `QTest`/`SendMessage` do not prove
  what the OS hit test returns.
- **RinUI's title bar moves the window twice: once natively, once by hand.** `TitleBar.qml`'s
  `onPressed` starts a *native* system move, but its `onPositionChanged` also runs
  `window.setX(window.x + delta.x)`. The guard meant to skip that on Windows tests
  `Qt.platform.os !== "windows"`, so it returns everywhere *except* Windows — and its other two
  disjuncts (`window.isMaximized`, `window.isFullScreen`) are never defined by RinUI at all, so the
  guard only ever saw `visibility`. The manual move stays invisible until the window is dragged out
  of fullscreen: the un-maximize shifts the title bar's local coordinates by half the width
  difference, so the first event after it computes a delta of roughly `-(width/2)` and teleports the
  window — measured from `(395, 277)` to `(0, 300)`, i.e. the drag's offset from the screen's
  top-left corner. Ordinary apps do not do this (Paint lands on `(256, 277)` and stays there).
  Fixed from our side: `python/window_drag.py` replaces the manager class (RinUI builds it with
  `from .window import WinEventManager` *inside* the constructor, so replacing the name is enough)
  to send `WM_NCLBUTTONDOWN`/`HTCAPTION` — a real caption press, which needs no cursor coordinates
  to get wrong — and to raise `dragInProgress` on the window for the whole gesture.
  `MainWindow.qml` folds that into `isMaximized`, which is what the guard reads, so the manual move
  is skipped. The zero-timer that clears the flag is deliberate: the mouse events the system move
  leaves queued are handled *after* `SendMessage` returns. Verified against RinUI 0.4.4.1; the
  title bar is unchanged in 0.5.0 —
  windowed drag, title-bar double-click, Aero Snap and the drag-out of a maximized window all
  behave like a native app.
- **A bare `QQuickView` can hang on components that touch the `Theme` singleton** — `Expander`
  (hence `SettingExpander`) spins forever during construction when the engine has no `ThemeManager`
  context property, instead of merely warning like the other singleton uses. The app is fine
  (`RinUIWindow` registers it, and can host the settings page); a throwaway probe must either
  register a `ThemeManager` or load the page through `RinUIWindow`.

- **A QQC2 `ScrollView` creates its scroll bars inside the style's own file, so the importing
  page cannot name them — but it can replace them.** Every style's `ScrollView.qml` does
  `ScrollBar.vertical: ScrollBar { … }` in its own context, where `ScrollBar` resolves to *that
  style*. A page that imports `QtQuick.Controls` therefore gets the style's groove-and-handle bar
  (a wide grey trough laid over the text) even though every other surface in the app uses RinUI's
  bars. The fix is to re-declare the bars on the instance —
  `ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }` — which is exactly what RinUI's
  own (unregistered) `components/ScrollView.qml` does. Two corollaries: the same override does
  nothing for a plain `Flickable` (it has no style-made bars to replace), and a page that imports
  `QtQuick.Controls` under a namespace must qualify the container too (`QQC2.ScrollView`) — a bare
  `ScrollView` there is a hard "is not a type" at load, which RinUI surfaces as its error page.
- **The Log is a RinUI `ScrollableTextArea`; `CodeScrollArea` is our own `ScrollView` + `TextArea`.**
  The Log still carries the wrapper's two known bugs: it logs `ReferenceError: defaultHeight is not
  defined` on every instance (harmless noise; don't chase it), and **it does not scroll** — an
  instrumented run with 80 log lines stayed on the oldest entry. Its tail-follow is one line
  (`onTextChanged: textArea.cursorPosition = textArea.length`), but whether the pane scrolls at all
  for overflowing content is still unverified. The `Flickable` + `TextEdit` version that preceded it
  **did** scroll; if the wrapper ever has to go, drive `contentY` imperatively from
  `onContentHeightChanged`, because a binding on `contentY` breaks the moment a Flickable writes
  that property itself.
  **The code input cannot use a stock `ScrollableTextArea`.** It gives its inner `TextArea` the
  *outer* width, so as soon as a vertical bar appears (or a long token stays unbroken) the content
  is wider than `availableWidth` and Qt adds a horizontal bar over the text. `CodeScrollArea` owns a
  `QQC2.ScrollView` + `QQC2.TextArea` instead: `contentWidth` and the `TextArea` width are pinned to
  `availableWidth`, and `QQC2.ScrollBar.horizontal.policy` is `AlwaysOff`. This is also why the
  component imports `QtQuick.Controls.Basic as QQC2` — a bare `ScrollView` would resolve to RinUI's
  type, not the one with the attached-bar contract this file uses.

- **Only `TextArea` / `TextEdit` expose `textDocument`, so only they can take a code highlighter.**
  QQC2's `TextField` does not — probed, not assumed: `typeof tf.textDocument === "undefined"`, against
  `"object"` for `TextArea`. That is why the Assign *value* field is a `TextArea` while the *name*
  field stays a `TextField` — there is no expression to colour in a name. The `TextArea` wears the
  field's manners explicitly: `textFormat: TextEdit.PlainText` (expressions hold `<` and `&`, which
  the rich-text auto-detection would swallow) and a `Keys.onPressed` that runs the calculation on
  Enter instead of inserting a newline — plus Backspace in an empty value, which focuses the name.
  It **wraps** (`wrapMode: TextEdit.Wrap`), so a long expression grows the row instead of scrolling
  sideways; the row's height is capped (`Math.min(240, Math.max(110, assignRow.implicitHeight + 8))`)
  so the input area adapts while staying bounded.
- **Two probe results worth keeping even though the value field no longer uses that design.** A
  `Flickable` does **not** keep the caret in view (with the caret at the end of a line wider than the
  viewport, `contentX` stayed `0`), so a `NoWrap` `TextArea` inside an `HScrollView` has to nudge
  `contentX` itself from `onCursorRectangleChanged`; and the box such a field sits in has to be
  *outside* the scroller, or the border stretches with the content and scrolls away with it, making
  the field look broken as soon as the expression is wider than its box. That shell-plus-`HScrollView`
  version was built and then reverted in favour of the wrapping field above; the backup is
  `build/CalculatorPage.qml.shell-backup` (gitignored) if it is ever wanted back.
- **`TextField` exposes no assignable `contentItem`** — unlike `Button` and `ItemDelegate`, where that
  override is routine (and routine in this repo, on `DropDownColorPicker`). QML refuses it outright:
  *"Cannot assign to non-existent property contentItem"*.

- **A `ScrollView` sizes its content to the viewport, and a rich text `TextArea` inside one never
  settles.** Changing the text area's width (a scroll bar appearing, a padding change) re-wraps the
  text, which changes its height, which asks for the bar again. Measured on the Log page: the
  flickable's `contentHeight` crawled 279 → 288 → 311 → 342 → 377 while the text itself reported
  6290 — a few hundred pixels of scrollable range against ~6000 of text, so the tail was
  unreachable, and binding `implicitHeight: contentHeight + paddings` on the text area did not
  change it. What works is the Settings page's arrangement: a `Flickable` that declares its own
  `contentHeight` from the content's real height. Reach for that whenever the content's size is
  known — it is also what makes the attached `ScrollBar` hug the window edge.
- **A QML `color` handed to Python is a `QColor`, and `str()` on it is not a colour.** `QColor.__str__`
  gives `PySide6.QtGui.QColor.fromRgbF(1.000000, …)`, so a rich-text string built from it fails with
  `QTextHtmlParser::applyAttributes: Unknown color name` and the text silently keeps the default
  colour. Convert where the value is still a colour (QML: `Qt.rgba(...).toString()`; Python:
  `QColor.name()`). And note the theme's roles are translucent (`Qt.alpha()`), so `name()` alone
  drops the alpha and the ink comes out too bright — composite over the background first.

- **A backdrop built by hand draws the sharp copy as well as the blurred one.** RinUI ships
  `AcrylicBrush` (root `RinUI` module, `components/Styles/`) for exactly this: assign `sourceItem` and
  it captures the band it covers, keeps its own capture item invisible, tints it with the theme's
  acrylic colour, and falls back to a tinted fill when the effect is unavailable. A header that
  instead kept a *visible* `ShaderEffectSource` and stacked a `MultiEffect` of it on top superimposed
  the two — a blur of sparse text is mostly transparent, so the sharp text showed through it,
  legible but with frayed edges. Use the material; and note that a hidden `ShaderEffectSource` still
  provides its texture, which is what makes the library's own arrangement work. One structural
  consequence follows for a *floating* bar: it is a sibling **above** the flickable while the scroll
  bar lives **inside** it, so nothing in the flickable can ever be drawn over the bar — which is why
  the header's scroll bar is a page-level sibling too (see the trap below) rather than the attached
  one, letting the bar's outer margin simply equal its corner radius.

- **A `ScrollBar` from `QtQuick.Controls` — or RinUI's (`components/ScrollBar.qml`), which is built
  on that type — cannot be used free-standing.** A plain instance logs two warnings:
  `Cannot specify top, bottom, and verticalCenter anchors at the same time` (the Controls type
  anchors itself) and `ScrollBar attached property must be attached to an object deriving from
  Flickable or ScrollView` (it declares that property). RinUI's own comment says it imports
  `QtQuick.Templates` for a related reason. Extending `T.ScrollBar` to get a free-standing one is
  possible — and is what a page-level bar here once did, badly enough to be worth avoiding (see the
  two-scroll-bars bullet above). Attaching RinUI's bar is what the pages do now; it also means the
  bar is not part of `PageScaffold`, which draws only what must not scroll.

- **RinUI's `Button` ignores `textColor` and `icon.color`.** The property exists
  (`components/BasicInput/Button.qml:11`) and is *never read*: its `contentItem` paints the label and
  the icon straight from the theme, at four places. So a `Button` cannot be tinted, and colouring one
  at all means replacing its `contentItem` — the details panel's Delete was written that way for a
  round (red label and icon, icon/gap/label centred by equal fillers) and then dropped: two ordinary
  buttons say what they do, and the destructive one is the second in a pair rather than the red one.
  `ToolButton` is the control that honours `icon.color`.
- **RinUI's `ToolButton` is not flat, and a flat button does not dim when disabled.** `flat: true`
  is *commented out* in `components/BasicInput/ToolButton.qml`, so the control keeps `Button`'s
  raised chrome; every toolbar button therefore says `flat: true` itself. And the icon colour
  resolves `highlighted ? flat ? enabled ? textAccentColor : textColor : … : textColor` — the flat,
  non-highlighted branch never looks at `enabled`, so a disabled toolbar button paints its normal
  ink and reads as clickable. Each one binds its own colour (`enabled ? textColor :
  textDisabledColor`), which is also why they all spell it out rather than inherit.
  **The convention for a toolbar: an icon-only flat button, its meaning in a `ToolTip`.** The
  title names the page, so a text button in the bar is a line the bar has to earn; the tooltip is
  what makes the icon discoverable, and it is the only place a disabled button can explain itself.
  The Calculator's result copies and plot reset/zoom live in pane headers, where width is scarce;
  result text and LaTeX still use different icons because they are different payloads.
- **A page toolbar is normally a `CommandBar` of `Action`s, and it folds what does not fit.** The
  Calculator is the exception: title, input mode, Calculate, Examples and Clear are one normal
  row, because folding the left-pane switch into a menu would hide the page's own structure.
  Result copies sit in the result pane header, plot reset/zoom in the plot pane header, and the
  Zen control in the title bar. For `CommandBar` rows, declare the action, not the button: one `Action` drives either the visible `ToolButton` or a `MenuItem` in the
  overflow menu, so the two can never disagree about what is enabled or what it does — the thing a
  hand-written "more" menu gets wrong the first time an action gains a condition. Four traps, all of
  them measured on the way in:
  * **The default property must be a `list`.** `default property alias actions: repeater.model`
    collects the declared children into a *single* value, so a bar with four actions reported one and
    never folded anything. `default property list<QtObject> actions` + `model: root.actions` is the
    working shape.
  * **`fitted` has to depend on the delegates existing.** A `Repeater` builds its items
    asynchronously, so the first evaluation sees `count` right and every item `null` — read as "only
    one fits". `onItemAdded`/`onItemRemoved` bump a revision the fit binding reads.
  * **Bind to the action, never assign it (`action: modelData`).** RinUI's `ToolButton` is a `Button`
    that always draws its `text` beside the icon — it never consults `display`, so `IconOnly` does
    nothing. Assigning the action writes the label onto the button and every one becomes as wide as
    its sentence (measured: 136, 152, 301, 310 px against 44 for the same buttons icon-only). The
    delegate binds `icon.name`/`enabled`/`onClicked: modelData.trigger()` and puts the label in a
    `ToolTip`.
  * **`MenuItem` is bound the same way, and not `checkable`.** RinUI's `MenuItem` reads
    `action.shortcut` into a `Text`, and an action without a shortcut hands it an undefined key
    sequence — a warning per item. Qt also writes `checked` itself on click, which would break a
    binding; nothing in these bars is checkable yet.
  * **The bar spans the row it is given, and that is what `contentAlignment` needs.** Three pages end
    their header row with the bar and expect the buttons at the right, which happens because the bar
    fills the row and its inner layout sits at `parent.width - width`. Sizing the bar to its buttons
    makes that difference zero (`AlignLeft`) — measured on the Variables, History and Log headers,
    whose actions all moved to the left edge. A page with something *after* the bar turns the fill
    width off instead: the calculator's examples button follows its bar, and a filling bar chased it
    to the far edge.
  The Variables bar's details toggle is the one action that never folds — it is a view switch, not one
  of the table's actions, and it sits after a `ToolSeparator` to say so.
- **Two errors that only exist at runtime, and how they hid.** Both were in `SearchBar`, both silent
  through a five-page load check whose filter did not name them:
  * `display: AbstractButton.IconOnly` — `AbstractButton` lives in `QtQuick.Controls` and RinUI does
    not re-export it, so the line is a `ReferenceError` (and on RinUI's `ToolButton` it does nothing
    anyway). Nothing needs it: that button has no `text`.
  * A `Repeater` delegate without `required property var modelData` gets no `modelData` at all — a
    `ReferenceError` per item, per rebuild.
  **Filter for `ReferenceError` when smoking a page**, and load the page directly rather than through
  `MainWindow` (which builds pages lazily, so a page you did not visit reports nothing at all).
- **A `Flickable`'s children are parented to its content item, whose size is the content's.** An
  empty-state `Text { anchors.centerIn: parent }` living inside a page's flickable was centring on
  that content item — with nothing loaded, a title row tall — so it appeared on the title instead of
  in the middle of the page. The Log page's empty state, declared beside the flickable on the page
  itself, was always right; History's now sits there too.
- **`QQuickTableView` puts `columnSpacing` between columns, and the provider has to pay for it.**
  The Variables page's columns summed to `width - 4` once — four pixels short of the view, you would
  think — but the view adds 4px between each of the three columns, so the content came out 4px
  *wider* than the view. The provider subtracts `columnSpacing * (columns - 1)` before it divides
  the remaining width, and its proportional widths now guarantee the sum is the view's width. Note the vertical bar *overlays* the content rather than taking room from
  it (RinUI's bars are overlays throughout), so the last column's right edge sits under it once the
  rows overflow — harmless for the left-aligned type text, and the price of a bar that never
  reflows the table.
- **`ItemSelectionModel.currentIndex` is the view's, not the selection's.** `selectionModel.select(…)`
  — the delegate's own click handler, `page.selectRow` — writes `selectedIndexes` (and every table
  highlight follows) while `currentIndex` keeps whatever the *view* last set, which in a headless
  harness is nothing at all. The Variables page read `selectedRow` off `currentIndex`, so every
  row-dependent toolbar action (delete, edit expression, rename) stayed disabled however the user
  clicked; it reads the first entry of `selectedIndexes` now. A real mouse click hides this, because
  the view acts on the press — one more reason the harness drives the model path and not the mouse.
- **Qt Quick's wheel step is `wheelScrollLines * 24` pixels, and that hint is the only global
  lever.** `qquickflickable.cpp`: `wheelScroll = -styleHints()->wheelScrollLines() * 24` — so the
  stock 3 moved 72px a notch, which reads as sluggish beside Windows' own apps. `main.py` sets 5
  (120px) right after building the `QApplication`; it applies to every `Flickable` in the process,
  RinUI's included, and it lives there because the hint only exists once a `QGuiApplication` does.
  It cannot be measured from Python: Qt Quick delivers wheel events through the platform layer, so
  a `QWheelEvent` handed to `QApplication.sendEvent` — window exposed, phases set, both tried —
  never reaches the item. The number comes from the source line above, not from a probe.

## Calculator workspace

The Calculator is a page-level toolbar over a horizontal **SplitView**: a
resizable input pane | the result/plot area. The input's preferred width is
400px and its minimum 340px; there is no separate sidebar-collapse state. Zen
mode hides the input and most chrome, and the window-level side of it lives in
`MainWindow.qml`.

- **The page is one surface, not a stack of cards.** The input pane, keyboard shell
  and plot card are transparent; the keyboard keys and the code box are the only
  raised pieces, matching the Windows Calculator reference. The title uses
  `Typography.Subtitle`, the same face as every `PageHeader` title, so switching
  pages never changes the heading's size or weight; only the toolbar's spacing
  tightens below 900px. The panes carry no outer margin of their own: the
  workspace's `Spacing.content` (16) is the edge, and the input/result/plot
  contents start there (the keyboard's 8px is internal to the key panel).
- **The toolbar is a normal row, not a `CommandBar`.** It starts with the title,
  then Code/Assign, Calculate, Examples and Clear. It carries no result or plot
  actions: the result pane header owns the copy buttons (status stays next to
  them) and the plot pane header owns reset/zoom, so neither overlays the
  drawing surface. Zen is the title-bar's control.
  Clear resets the whole workspace, not just the focused editor: both modes'
  fields are emptied through an undoable `remove(0, length)` (so the cleared
  expression remains the next Undo entry), the Assign operator returns to `=`,
  and `clear_result()` cancels any request and empties the outcome, formula,
  variants and plot. It then returns focus to the active editor so the keyboard
  Undo button targets it.
  Undo/Redo do **not** live here — they are normal buttons in `KeyboardPanel`,
  after the cursor pair and before Backspace. The vertical separators sit after
  Shift, after the cursor pair and after Undo/Redo; the completion toggle sits
  to the right of Redo. Examples stays a dropdown, not an action.
- **The input is the first `SplitView` item, not a sidebar card.** Its width is
  the splitter's; the handle is hidden with the pane in Zen. Normal mode always
  shows the input; there is no second collapse toggle competing with Zen. The
  page column keeps the header inset (24) on top and the content inset (16) on
  both sides, but **0 at the bottom**: the workspace is the page's floor, so the
  split handle, its hover band and the pane boundary reach the window's bottom
  edge. The 16px bottom margin this used to carry left them stopping short of
  the frame. The toolbar row carries the `header - content` difference as its
  own margins, so the title stays at 24 while the panes below sit at 16.
- **The editor does not grow; the spacer does.** `inputStage` keeps one fixed
  110px in both Code and Assign, and the keyboard stays at 282px; the Assign
  value box scrolls inside that fixed stage. Switching modes must not resize the
  workspace and move the keyboard/result. A `Layout.fillHeight: true` spacer
  after the keyboard absorbs the input pane's spare height, matching the mock-up.
  Do not put the spacer before the keyboard.
- **Assign is a two-line field.** The name is the flexible half of the first row
  (`Layout.fillWidth: true`, minimum 80), the operator takes its natural
  ComboBox width, and the value is a full-width `CodeScrollArea` on the second
  line; the name therefore grows with the input pane instead of leaving a dead
  spacer. Putting the value in the first row made it the narrow leftover between
  the fixed controls. The operator uses the standard RinUI `ComboBox`, imported
  explicitly as `Rin.ComboBox`: leaving it unqualified in `InputPane` resolves
  to a different ComboBox and its popup never gets the RinUI menu.
  The smart jumps between the Assign fields ignore key auto-repeat. An operator
  at the end of the name or Backspace at the start/empty value sets a
  `repeatGuard` while focus moves; repeated events are swallowed until a fresh
  key press, so holding a key cannot keep editing or jumping in the destination
  field.
- **The Variables expression editor is the same `CodeScrollArea` construction
  as the formula inputs.** The details panel's value field uses the scrollable
  construction, so its text is top-aligned like Code mode; the table's inline
  editor uses `CodeArea` because the row constrains its height. Both share the
  code ink/surface and highlighter. The Assign value field uses
  `CodeScrollArea` too, so all three follow the same scrollable construction.
- **The inactive editor is hidden except during a mode switch.** Both panes are
  visible while `inputStage` cross-fades them; after that, the pane for the
  other mode is `visible: false`. `beginModeTransition()` must run before the
  input-mode change from the user's segmented control / switch helpers, so both
  panes are visible when the fade starts. The motion is the Segmented one (see
  Motion): each pane nudges by `Motion.slide` in the direction of travel and
  cross-fades over `Motion.fast` with WinUI's entering spline — the same pair
  the Calculator's Result/Plot switch uses. The `Behavior`s stay gated on
  `slideReady`, so a page rebuilt in Assign mode does not animate in. The
  visibility gate is still needed: after the fade the hidden editor should
  neither take clicks nor stay in the tab chain. `inputPane` also clips.
- **Zen mode is a window-level view state.** `MainViewModel.zenMode` is toggled
  by the title-bar button immediately left of minimize (`Ctrl+Alt+M` also works;
  `Ctrl+Alt+Z` is swallowed by a system hotkey on at least one dev machine —
  verified with real keystrokes — so the letter is "minimal UI", not the mode's
  initial).
  The page hides its toolbar and input; it no longer owns a floating copy/exit
  strip — copies live in the result header and the exit control in the title bar.
  The page cannot hide the navigation bar or the custom title bar, so `MainWindow`
  owns that half; the title-bar control is hidden outside the Calculator page.
- **Zen windowed vs full screen.** Zen always hides the navigation bar, page
  toolbar and input. Windowed Zen keeps the window frame and the title-bar Zen
  control, which now reads Exit; that control is parented to the **title bar**
  itself (`titleBarHost.parent.parent`), right-aligned with the window controls'
  width plus a 4px gap (`4 + 48 × visible controls`, or 8px on macOS where the
  controls are native and on the left). It therefore occupies the same 32px slot
  as the full-screen strip's Exit Zen — the row is Exit Zen, a 4px spacer,
  minimize, windowed, close — and the control does not jump when Zen enters full
  screen. `titleBarHost` cannot be
  used for this: RinUI's title-bar layout ends that host one 48px spacing step
  before the window controls, and clips. Full-screen Zen hides the title bar: the
  top `zenChromeHeight` (40) pixels — the strip's own rectangle — are the way
  back. `zenTopZone` is that rectangle as a `MouseArea` (`hoverEnabled`,
  `acceptedButtons: Qt.NoButton`) and the strip is its **child**, so its
  `containsMouse` is the whole state: no reveal band, no hide timer, no
  per-control hover query. Resting on the strip's buttons keeps the child strip
  inside the zone, so the zone stays hovered without asking the controls
  separately. It must be a **sibling of the page, never an ancestor**: a
  `HoverHandler` declared at the window root (which attaches to the content area,
  an ancestor of every page) silenced hover for the entire page while the strip
  was hidden — the splitters' hover fills, the result copy button and the page's
  own handler all reported `false`, and disabling that handler restored them.
  Touching the top strip only blocks hover in those 40px. Touch and pen have no
  hover (a pen may, but not reliably), so a `TapHandler` limited to those devices
  on the same zone pins the strip (`zenChromePinned`, toggled by a tap); the
  mouse path consumes no clicks there. This works at the screen's own edge only because
  `python/window_drag.py` makes the whole fullscreen surface client area —
  without that hit test the top 8 physical pixels are `HTTOP` and deliver no
  pointer events at all (see the window traps).
  The strip slides/fades in and has no drag gesture, so a downward mouse move
  cannot open it. The exit instruction is a separate top `InfoBar` (closable,
  5s timeout), so the strip stays a control rather than a banner. The strip's
  controls match the normal title bar: Exit Zen, then the 48x40px `CtrlBtn`s for
  minimize, windowed (leaves fullscreen but keeps Zen), and close at the right
  edge. The windowed one overrides its glyph to
  `ic_fluent_arrow_minimize_20_regular` — the collapse arrow, because every
  control in the strip undoes what it entered (Zen leaves Zen, fullscreen leaves
  fullscreen). `CtrlBtn`'s `mode: 0` would otherwise draw the single-square
  maximize; the button leaves fullscreen (landing in a maximized window) but
  keeps Zen, so it is neither a plain maximize nor a plain minimize. In fullscreen, `Utils.windowDragArea` is set to
  0, RinUI's corner clip
  and app layer are disabled, the window background radius/border are squared,
  and DWM's rounded corners/border are suppressed; otherwise its 5px resize
  inset and rounded frame leave an edge residue around the page.
  `workspace.zen_fullscreen`
  (Settings → Workspace) makes Zen enter full screen; `F11` toggles full screen
  in any mode. Windowed Zen carries its own full-screen control immediately left
  of the Zen control (arrow-maximize, visible only in Zen): the full-screen strip
  can return to a window with a button, so the reverse direction gets one too.
  That full screen belongs to Zen — leaving Zen restores the window — whereas an
  `F11` fullscreen is the user's and survives leaving Zen. `Esc` is layered:
  full screen → windowed Zen, then windowed Zen → normal, and it also leaves a
  plain `F11` fullscreen (the title bar is hidden there too, so F11 must not be
  the only way back). The previous normal/maximized state and geometry are
  restored;
  `setGeometryTracking(false)` wraps the transition so the fullscreen rect is
  never written to the remembered window geometry. Leaving the Calculator page
  exits Zen.
- **The result/plot divider is a ratio, not two layouts.** A single
  `resultShare` (default **0.5**, so the two panes are 1:1) drives both a vertical
  and a horizontal binding; dragging the divider writes that property, and an
  orientation change reads it back. The custom 16px handle replaces a
  `SplitView` precisely so the ratio survives the flip. Result and plot
  minimums clamp the effective share; the plot and divider hide when
  `calcVM.hasPlot` is false. Both this divider and the outer SplitView handle
  are WinUI3-style ContentSizers: a 16px transparent hit band that gains a
  neutral hover fill (`subtleSecondaryColor` light, `controlTertiaryColor`
  dark), plus an opaque `systemNeutralColor` pill 4x24 (24x4 when horizontal).
  Those are logical pixels used directly — do not reintroduce the old
  physical-pixel division through `Utils.dpiScale`: that singleton can stay on
  the primary screen when the window moves to a monitor with a different
  scale. The pill does not resize or change
  colour on hover; it is hidden for the outer one in Zen and for the inner one
  while a layout flip is running. **The horizontal (result/plot) band runs
  through the page's right inset to the page edge**, and its pill stays centred
  on the content boundary (`splitArea.width / 2`), not on the wider band; that
  is why `resultArea` does not clip and `plotHandle.width` adds `page.pageInset`.
  The panes inside still clip their own scrollers.
- **A flip is a normalized progress animation, never pixel Behaviors.** On an
  orientation change, `layoutProgress` runs 0→1 and the result's width/height
  interpolate from the old orientation's *fractional* geometry to the new one,
  both measured in the **current** split area. The plot and handle derive their
  geometry as the complement. Animating the old pixel sizes across a window
  resize made the intermediate plot height negative and let the result overflow
  the split; normalized geometry cannot. Only the result's dimensions animate —
  the plot follows the same interpolation each frame, so the two never overlap.
  Start the tween from a 16ms timer, not the orientation-change handler, and
  keep `layoutPending` true until then: `targetHorizontal` stays on the *old*
  orientation. Each endpoint uses that orientation's **own clamped share**
  (`horizontalShare` / `verticalShare`), not the raw `resultShare`: a raw share
  below the result minimum (plot over half) made the plot overshoot and then
  snap back at the end of the tween. The pending frame and the p=0 frame both
  use the old orientation's clamped share, so the first frame still matches.
  Decide with `Window.height`, not `page.height` (the page is shorter
  than the window); skip the tween below 620px window height. qmlmathplot hangs
  when its plot is resized frame-by-frame in a short window, while the static
  1:1 layout is fine.
  **A plot's first appearance reuses the same layout tween.** When
  `calcVM.hasPlot` turns true, `plotAppearing` waits 50ms for the target
  width/ratio to settle, then starts the same `layoutProgress` animation from
  the no-plot state: the result starts full-area and the plot grows from zero
  into `plotBesideResult`. No opacity fade is involved. A page rebuilt with a
  plot already present starts settled (`plotWasVisible`). The tabbed small-window
  layout is the exception: `tabbedProgress` animates the result's geometry and
  the Result/Plot strip in one 220ms `OutCubic` tween. The plot keeps its split
  size and slides out inside a clipping drawer (the Plot tab takes the full pane
  in one step), so qmlmathplot is never resized frame by frame. This is what
  avoids the old fullscreen result-over-plot flash while still animating the
  appearance.
  When `hasPlot` turns false again, the same tween runs in reverse:
  `plotCollapsing` keeps the plot pane and its RHI loader alive while the result
  grows back to the full area; the pane is hidden only when `layoutProgress`
  reaches 1. There is no separate fade or width animation.
- **Orientation is chosen from usable width.** `plotBesideResult` is true only
  when `resultArea.width` can afford the readable result width (340), the plot's
  preferred width (340) and the handle, and the page is at least 1.2× as wide as
  it is tall. Otherwise the plot is below the result. Zen hides the input or the outer
  splitter widens `resultArea`, so the same rule may move the plot beside the
  result.
- **The plot is never inside `resultScroll`.** The scroller contains only the
  outcome, `MathStrip` and `VariantsCard`; the plot is a sibling. That keeps the
  wheel over the plot with the plot and stops a long formula from dragging the
  canvas away.
- **The backend status belongs above the result, not in the page toolbar.** The
  result pane's slim top row owns the progress ring and the ready/timed out/
  failed text. The copy actions sit beside that status because they act on the
  result; the page toolbar is for the page's global actions.
- **Small windows switch to Result/Plot tabs.** Below `620px` window height
  `page.tabbedPanes` is true while a plot exists; a small `Segmented` row names
  Result and Plot, only the selected pane is visible, and the divider is hidden.
  This is the static fallback that avoids squeezing both panes and the
  frame-by-frame plot resize qmlmathplot cannot take. The page's
  `smallPaneIndex` selects the pane; the tab row is not persisted.
  **The switch is animated**: `tabbedProgress` (0 split → 1 tabbed) drives the
  header height, the result pane's geometry and the Segmented/handle opacity in
  a 220ms `OutCubic` tween. The plot is a drawer: it keeps its split size and
  slides below the split area (inside a clipped wrapper) while Result is
  selected, so it neither flashes at full size nor resizes qmlmathplot's canvas
  frame by frame; the Plot tab switches it to the full pane in one step. The
  drawer's target is a live binding to the split area's *current* bottom, so
  growing the window while Result is selected cannot reveal the parked plot
  before the transition starts. Leaving the tabbed mode runs the same progress
  in reverse, sliding the plot back in at its split geometry — **but only when
  the window is doing the changing.** A plot that *arrives* in the tabbed pane
  (`tabbedPlotOpening`) has no split position on screen to slide from, and one
  that *goes away* there has no split to slide into: both are anchored at
  `tabbedPlotTargetY` (`tabbedPlotAnchored`), the first parked from its first
  frame, the second fading out where it stands over the pane's own
  `Motion.fast` opacity fade (`plotCollapseSettleTimer`, the same duration,
  ends the collapse, since no layout tween runs). Without that split, a new plot first rendered at split geometry and
  slid down across the bottom of the result for the whole 220ms entrance, and
  clearing (or calculating a non-plot result) faded the plot *up* to full
  opacity as it slid back in — both read as the plot flashing past. The short
  window also skips the split collapse tween entirely, which is what keeps
  qmlmathplot's canvas from being resized frame by frame on the way out.
  Switching between
  the Result and Plot tabs slides each pane `Motion.slide` (40px) horizontally
  while cross-fading, over `Motion.fast` with WinUI's entering spline — the
  same motion the Code/Assign stage uses (see Motion); the plot keeps the
  tabbed full size once its tab has been visited, so a switch never snaps
  through the split geometry.
- **The outer splitter width, result share and keyboard collapse persist.** The
  page binds `SettingsViewModel.inputPanelWidth` / `resultShare` /
  `keyboardCollapsed` (keys `workspace.input_width`, `workspace.result_share`,
  `workspace.keyboard_collapsed`). The Variables page's details panel has the
  same treatment through `variablesSidebarOpen` / `variablesSidebarWidth`
  (`workspace.variables_sidebar_open` / `workspace.variables_sidebar_width`);
  its width uses the same `Motion.normal` (250ms) write debounce. Input width and result share are written
  through 250ms debounce timers after drags/resizes, so a drag does not write
  YAML per frame. The keyboard's collapse button toggles the Calculator
  viewmodel immediately and writes the same setting; the panel animates its
  implicit height (54px toolbar ↔ 282px expanded, 180ms `OutCubic`) and
  `InputPane` follows it, while the tab row/key grid hide or appear. Changing
  keyboard tabs slides the new grid in from the direction of travel (160ms,
  28px offset); the tab strip's own scroll remains the eased `HScrollView` pan.
- **The empty result pane carries a watermark with two kinds**
  (`workspace.result_watermark`, a writable `SettingsViewModel.resultWatermark`
  property): `icon` (default) draws the app's Σ monogram, `random` picks one
  item per empty-ride from `workspace.result_watermark_pool` (a list of LaTeX or
  `\text(...)`, `resultWatermarkPool` is the writable setting property). Both
  kinds reach QML through one contract, `CalculatorViewModel.watermarkSvgUrl`:
  the icon kind selects `icon/Symplify_mono_light.svg` or
  `icon/Symplify_mono_dark.svg` (committed artefacts of `scripts/build_icon.py`)
  from `setPlotTheme`'s UI side, and the random kind is the rolled item rendered
  by the shared renderer. The monochrome files are **one solid ink each**: the
  master's unique paths filled with the light-side `textColor` (#1b1b1b) or the
  dark-side `textColor` (#ffffff), the same colour the LaTeX watermark renders
  in. Python only chooses the file, never substitutes a fill, so an icon is a
  plain `Image` + QtSvg with `sourceSize` at device pixels — deliberately *not*
  a `ColorOverlay` effect, so it stays crisp on HiDPI. The
  random kind still takes the theme's LaTeX ink.
  The random kind typesets at the fixed `WATERMARK_SIZE` (48 pt), not the
  result-size setting, and draws at the renderer's size — it is never stretched
  up to the pane; only an item larger than the pane shrinks (keeping its aspect,
  `randomScale` in QML). The icon kind keeps its pane cap
  (`min(pane width, pane height*0.6, 140)`), and both fade at 0.2 opacity the
  moment a result exists. A *failure* is not an empty visit either: the mark is
  hidden then (`resultText === "" && !isError`, the page's `watermark.empty`)
  and the viewmodel does not roll or render artwork behind it.
- **PySide property setters must emit their NOTIFY signal by hand.** A Python
  side write through a `Property(getter, setter, notify=…)`, e.g. the watermark
  settings, does *not* notify. Every setter ends with its domain signal
  (`appearanceChanged`, `fontsChanged`, `windowChanged`, `keyboardChanged`,
  `configChanged`) **and** the catch-all `changed`: QML binds a property to the
  domain signal, while `MainViewModel`/`resetToDefaults` and the tests use
  `changed` for "some setting moved". Adding a property means choosing its
  domain signal, not `changed`.

## Motion

`qml/components/Motion.qml` is the app's motion vocabulary, a `Spacing`-style
singleton. It carries WinUI 3's documented control durations
(`ControlFastAnimationDuration` 167, `ControlNormalAnimationDuration` 250,
`ControlFasterAnimationDuration` 83) and Microsoft's incoming curve from
"Timing and easing" — **Fast Out, Slow In** `cubic-bezier(0, 0, 0, 1)`, exposed
as `Motion.enter`. Qt has no named equivalent: `Easing.OutCubic` is slower off
the line and lands softer, so the same two controls written with it read as two
design languages. Write state changes with `easing.type: Easing.BezierSpline`
and `easing.bezierCurve: Motion.enter`, and take the duration from the singleton
as well. (WinUI's outgoing spline is the mirror image; these are property tweens
that run one curve in both directions, so only the entering one is exposed.)
`Motion.slide` is the one Segmented travel, 40px.

- **The two Segmented areas are one motion.** The Calculator's Code/Assign
  stage and its tabbed Result/Plot pane both nudge by `Motion.slide` and
  cross-fade over `Motion.fast` with `Motion.enter`. The Code/Assign panes are
  `Behavior`s on `x`/`opacity`; the tabbed offsets are two `NumberAnimation`s
  because they carry the direction of travel. Do not give one of them another
  curve or distance — the stage used to travel its full width with no fade while
  the tabs nudged 40px and cross-faded, and the two switches of the same control
  read as different interactions.
- **Splitters and the Variables sidebar.** All three ContentSizer hover bands
  (the Calculator's outer splitter, its result/plot divider, and the Variables
  details splitter) use `Motion.fast` + `Motion.enter`, so hovering any of them
  feels the same. **None of them animates a width while dragging**: a drag is
  direct manipulation and must track the pointer frame for frame (WinUI's
  `SplitView`/`ContentSizer` behave the same). The Variables details panel is
  the one width with an animation, and only for its open/close toggle:
  `Motion.normal` + `Motion.enter`; its `panelResizing` disables the `Behavior`
  while the splitter drags. So they are deliberately not the same thing: hover
  timing is common, widths animate only when the user is *not* dragging them,
  and the Calculator's panes have no toggle of their own to animate.
- **Layout tweens are not control motion.** `tabbedProgress` (220ms) and
  `layoutProgress` (the flip and plot appearance/collapse) animate geometry
  between two layouts, normalized so a resize cannot push a pane negative; they
  keep their own timing and `OutCubic`. The keyboard panel's height/grid
  animations are layout too. Do not replace those with the control vocabulary:
  a 167ms normalized geometry tween would read as a snap and would resize
  qmlmathplot's canvas faster than it can take.

## Rendering / display

- **LaTeX has separate source caps per consumer.** `MAX_LATEX_CHARS` stays **1000** for History
  and keyboard keycaps; `MAX_LATEX_CHARS_CALCULATOR` is **1500** for the live result and its
  variants. The Calculator has one result and a handful of variants; History may hold hundreds of
  cached SVGs. The cost is linear in the glyph count but the numbers are large: measured on this
  machine, ~57 ms and 0.84 MB at 1000 characters, and a `2**100000` result — 30103 digits — takes
  **3.9 s and produces 27 MB** (all in the renderer process; only the Variables details panel still
  typesets on the UI thread, and only while it is open).
  `LatexRenderService` checks the owner's cap before sending a job and emits
  `tooLong(token, length, cap)`; `LatexJobs` maps it to the target and the Calculator marks
  `resultLatexTooLong` / `variant.latexTooLong`. The result and variant surfaces show a caption
  saying the formula was left as text, instead of silently going blank. `latex_to_svg` still
  returns `''` above its supplied cap, the `('', 0, 0)` contract every surface leans on
  (`test_latex_style_renders_and_reports_empty`).

- LaTeX: `Success.latex` (`python/model/latex.py`'s `render_latex` / `render_latex_definition`, sympy) → **`render_data_url(latex, style)`**
  (`python/latex_render.py`) returns `(data URL, width, height)` — a percent-encoded SVG data URL
  plus the natural size `LatexImage` (qml/components) needs to render crisp by scaling `sourceSize`
  by `devicePixelRatio`. `('', 0, 0)` means "nothing to draw": that is the one contract every
  surface leans on, and it is why a page can fall back to plain text instead of showing a blank
  image.
  The style — ink, size, font file — is a `LatexStyle`, assembled by `MainViewModel` from the theme
  and the settings store and pushed to all three consumers at once. It used to be three fields
  copied into each viewmodel, three near-identical setters each, the data-URL prefix string written
  out three times, and the details panel taking the three values as call arguments; the caches were
  the only part that genuinely differed, so they are the only part that stayed separate.
  **The Calculator's result and variant artwork does not render on the UI thread.**
  `LatexRenderService` (`python/viewmodel/latex_service.py`) owns one spawned renderer process
  (sandboxed, with a 10 s request deadline) and a bounded `(latex, style)` cache. A `LatexJobs`
  (`python/viewmodel/latex_jobs.py`) owns one consumer's token counter, pending map and
  generation reset, and reports a *target* back with the artwork: the calculator's targets are
  `("result", -1)`, `("variant", row)` and `("watermark", -1)`; the history's target is the
  `HistoryItem` itself, because row indexes move. A new result or a style change calls `reset`,
  so a late SVG from the previous result cannot overwrite the current one. With no
  `QCoreApplication` (the headless model tests) the same service renders inline and emits
  synchronously. History requests the same service lazily per visible row.
- **`MathStrip` is the one place a rendered formula is laid out** — the Calculator's result area,
  the History card's strip, and (when the Variables page grows one) any third caller. It is an
  `HScrollView` whose content is a single `LatexImage` at natural size, and it owns both pieces of
  arithmetic that used to be hand-written per page: the height (`natural + paddingTop + padding +
  barRoom`) and the image's `y` (`paddingTop`). `paddingTop` defaults to `padding`; the Calculator
  sets it to 0, because its outcome line *is* the gap and a second one read as the formula's own
  top margin. That page also stopped reserving 4.2 lines for the outcome box, which was where most
  of the apparent margin came from — the box's height now follows its text. Those two numbers in two coordinate systems is
  exactly what broke: both pages carried `y: (parent.height - height - 16) / 2`, the image's parent
  was the strip on one page and an inner content `Item` on the other, and on the Calculator that
  resolved to -8 — the formula's top was clipped. It takes `naturalWidth/naturalHeight/source` and
  collapses to zero height when there is no artwork; it carries **no** empty-state text of its own —
  what the area shows is the viewmodel's decision (`CalculatorViewModel._refresh_strip`), which is
  either the result's artwork or nothing at all. The Calculator's empty state is *not* here: the
  outcome box above the strip carries every piece of text the area has to report — the placeholder, a
  failure's prose and the value itself — so the formula area is the LaTeX's alone, and a state with no
  formula collapses it (which also keeps the plot area below from jumping between states).
  `barRoom` (16) is the height of RinUI's overlay bar along the strip's bottom edge — a 6px
  thumb inside a 12px control, plus the 16px arrow `ToolButton`s that overhang it — and is
  deliberately hardcoded against a third party's internals, in this one place.
  `HScrollView` itself has a `wheelScroll` mode taken from the RinUI Gallery's home page: the
  wheel pans the row (Qt's `Flickable` ignores a vertical wheel for a horizontal view, so the delta
  is mapped to `contentX`), eased by a 200 ms `NumberAnimation` — *not* a `Behavior on contentX`,
  which would lag a drag behind the pointer — and no bar is shown, because the clipped edge already
  says the row continues. The bar is hidden with `opacity: 0` + `enabled: false`, **not** with
  `policy: ScrollBar.AlwaysOff`: measured, the attached bar's `visible` never followed the policy at
  all (always off and always on both left it visible), and wrapping it in a `Loader` broke its
  parenting — the attached machinery positions the bar as a child of the flickable. The
  `KeyboardPanel`'s tab row uses the mode; the formula strip keeps the native behaviour and its bar.
  The same component owns `revealTab(item)`: an eased pan that brings one content item fully into
  view (with 8 px of air on the side it travelled towards, clamped to the row), using the *same*
  `scrollAnimation` as the wheel so a notch and a button click feel identical. The tab row calls
  it whenever `SelectorBar.currentIndex` changes (a tab click), and the same animation backs
  `scrollBy(delta)` / `scrollTo(target)` — the wheel and the row's two overlay pills.
  Those pills are SwipeView-style movement for mouse/touch: 28 px `PillButton`s with only
  `ic_fluent_caret_{left,right}_20_regular`, anchored 4 px above the row's vertical centre and
  over its ends, `NoFocus`, and `checkable: false` (the base pill is a toggle). Their
  `background` is RinUI's `AcrylicBrush` (sourced from the strip, so it frosts the tabs it
  covers) with the app's card border and a hover wash. A click is a **step**, not a jump to the
  end: it moves `notchStep` (240 px — one wheel notch, the value the row has always used) and
  only the final click clamps to the strip's end. The wheel and the pills therefore share both
  the distance and the 200 ms animation.
  `canScrollLeft`/`canScrollRight` (0.5 px of slack) decide which pill is shown — the one on a
  side that has reached its end disappears, so a row with no overflow shows neither. Only the
  current tab's `GridLayout` exists: `KeyboardPanel` binds one grid to
  `vm.keyboardTabs[root.currentTabIndex]`, so switching tabs rebuilds one handful of keys instead
  of keeping a complete `Rin.Button` tree per tab alive (the old `StackLayout` did the latter;
  this was the one measured startup-memory win in the QML audit, ≈54 MB private).
- **Keyboard math symbols are LaTeX-rendered, but the keyboard stays one font.**
  `keyboard_config.yaml` keys carry `{label, latex, insert}`: `label` is still the plain
  fallback/accessibility text, `insert` is what the key types, and `latex` is optional artwork.
  `KeyboardPanel` asks `vm.latexKeycap(latex, vm.keyboardRevision)` for the current tab's keys, so
  switching tabs requests that tab's handful of symbols. The render is **asynchronous**: the first
  call registers the key with the shared renderer and answers `{}`, QML draws the plain `label`,
  and `vm.keycapArtRevision` re-evaluates the binding once a batch of artwork lands (completions
  are coalesced into one bump per 16 ms).
  This used to be a synchronous ziamath layout per key (~1.9 ms × 20+ keys) inside a QML binding,
  which froze a tab switch; the headless tests still get artwork on the first call because the
  inline renderer fills the cache before the method returns. `MainViewModel` caches
  `{url, width, height}` per revision, and a theme/font/size change bumps `keyboardRevision`,
  resets the keycap jobs' generation and clears the cache. Keycap style = **theme ink + LaTeX font
  (`latexFontPath`) + keyboard size (`keyboardSize`)** — deliberately *not* `latexSize`, because
  resizing results must not resize the keyboard. The `Image` uses `PreserveAspectFit` at natural
  size, shrinking only when the key is smaller, and `sourceSize × devicePixelRatio` keeps the SVG
  crisp. An empty `url` (ziamath refused the source) falls back to the plain `label`, so a bad
  hand-edited `latex` cannot leave a blank key. The settings copy says which font/size each part
  uses: text keys use the keyboard font, LaTeX keys use the LaTeX font at the keyboard size.
  Shipped pages are grouped by category: Basic is the convenience page and mixes the
  arithmetic/variable keys users reach for most; Symbols (5×4) holds values, variables, constants
  and operators; Functions (6×4), Algebra (4×4) and Calculus (4×3) hold only functions. Alphabet
  and Greek keep their deliberately staggered QWERTY rows. Every `insert` is parser input: `Abs`
  rather than Python's `abs`, no non-existent `log10`, no grammar-rejected `=`/`|`, and the `∞`
  keys insert real infinity (`oo`/`-oo`), not `zoo`.
  Text labels longer than two characters use `Text.Fit` with an 8px floor, because
  `workspace.keyboard_size` reaches 72px and a fixed size elided labels such as `Derivative` or
  `integrate`. One- and two-character labels keep the configured size (`Text.FixedSize`), so the
  letter pages do not shrink unevenly. LaTeX keycaps already fit as images. Key buttons override
  RinUI's 6px/5px/7px padding with 2px, and the grid uses 4px gaps, because the six-column pages
  would otherwise spend most of a narrow key on whitespace. A custom layout inherits the same fit
  and padding.
  The Greek tab follows GeoGebra's layout: every key **shows the Greek glyph** (`φ`, `ς`, …;
  uppercase in `shiftGrid`) as plain keyboard-font text — the serif chain covers Greek, so there
  is no `latex` keycap and switching to the tab costs no ziamath renders — and **types the ASCII
  name** (`varphi`, `varsigma`, `Alpha`, …), which sympy turns into `\varphi`, `\varsigma`,
  `\mathrm{A}` by itself. The names are ordinary variables unless sympy already defines them
  (`beta`, `gamma`, `zeta`, `pi`, `Chi`, `Lambda`); defining that name in the variable list
  shadows the built-in. `lambda` is a Python keyword, so that key types `lambda_` (a valid
  identifier; sympy spells it `\lambda_{}`). Duplicated phi positions and the final sigma are the
  reference layout's; `test_the_greek_tab_displays_greek_and_inserts_english_names` pins it.
- **The on-screen keyboard types into the focused editor, or the current mode's.** `InputPane.keyboardTarget()`
  reads `Window.activeFocusItem` and accepts it only when the parent chain reaches the pane
  (`belongsToPane`, a handful of steps — `isAncestorOf` is C++-only) and it is a template
  `T.TextArea` / `T.TextField` / `QtQuick.TextInput`. The template bases matter: RinUI's `TextArea`
  derives from `Controls.Basic`, while `CodeField`/`CodeArea` use Basic directly, so checking the
  shadowed style names made a Basic field fail the test and the keyboard fall back to the other
  editor. This replaced a recursive scan of every child — the 200+ on-screen keys included — on
  every virtual key press. `test_the_keyboard_target_uses_the_windows_active_focus_item` drives it
  in a real offscreen window (focus works there): focused name field → outside field → mode
  fallback.
- **The keyboard's Shift is a per-tab layer, not an Alphabet special case.** A tab in
  `keyboard_config.yaml` may carry an optional `shiftGrid`; `load_keyboard_tabs()` exposes it as
  `shiftKeys`/`shiftColumns`, and `KeyboardPanel` picks `activeKeys` while `shiftActive` is on.
  Tabs without a shift grid keep their base keys, so the toggle is always available but only
  changes the pages that opted in — adding Greek or a custom alphabet with uppercase needs YAML,
  not QML. `label_glyphs()` merges both layers. The keyboard's toolbar is a separate row **above**
  the tab strip inside the same card, not part of the tab strip: Shift is a real `ToggleButton`
  (flat while off, accent background while locked, a lock across tab switches), cursor-left/right
  are transparent auto-repeating buttons immediately to its right, and Backspace is transparent at
  the far right. Undo/Redo follow the cursor pair; a separator then the completion toggle
  (`ic_fluent_text_bullet_list_square_sparkle_20_regular`) sit after them.
  The toolbar grew the card from 240 to 282px so the key rows keep their old height. Cursor buttons
  move one character, collapse a selection to its edge, and refocus the editor; there is no Del
  because mobile keyboards omit it. Typing over a selection now removes it first
  (`insertToInput`/`removeSelection`).
- **A soft key uses the same editing rules as a physical one.** A one-character bracket/quote from
  the keyboard goes through `vm.editCode`, so `(` inserts `()`, a closer steps over an existing
  partner, a selection is wrapped, and quotes close/step over inside strings. Soft Backspace first
  asks `editCode("backspace")` to delete an empty pair or one indentation level; only when that
  answers `false` does it remove the selection or the character behind the caret. Plain text and
  multi-character function keys keep the old `insert()` path. Both paths change the document, so
  completion/heighlighting sees them as one edit.
- **Plot setup follows the result, it does not precede it.** `_apply_result` applies the text and
  LaTeX source, emits `resultChanged`, then schedules `_apply_plot(result, token)` with
  `QTimer.singleShot(0, …)` (headless tests call it immediately). `_plot_token` invalidates a
  scheduled plot when a newer result or `clear_result` arrives. Since qmlmathplot 0.7 the
  **worker** builds the plot payload: `python/plot_programs.py` turns each `plot_series` item into
  a plain `qmlmathplot.Program` (GLSL + math/numpy source) and stores it in `Success.plot`.
  The UI only calls `plot.add_program(program)`; it imports neither SymPy nor qmlmathplot's
  calculator for the plot. The point of the split is that curve reconciliation and shader
  preparation no longer sit between the reply and the visible result.
- **The plot renderer is chosen before the first curve.** qmlmathplot's GPU path is a compute
  pipeline whose baked shaders carry SPIR-V/HLSL/MSL, not GLSL. Qt Quick's default Linux backend is
  OpenGL, so the pipeline cannot be created there (`cannot create the path compute pipeline`); WSL
  hits the same path. `python/plot_render.py` therefore selects `cpu` (qmlmathplot's QPainter
  fallback) for OpenGL/software/null and for Linux without an explicit Vulkan backend, and `gpu` on
  Windows (D3D11), macOS (Metal) and explicit Vulkan. `SYMPLIFY_PLOT_RENDER_MODE=gpu|cpu` overrides it;
  a WSL user who has fixed `/dev/dri` permissions and has a Vulkan ICD can force `gpu` with
  `QSG_RHI_BACKEND=vulkan`.
- **Unevaluated symbolic forms are skipped, but special functions are not.** `plot_series` still
  rejects expressions containing an `Integral`, `Derivative`, `Sum`, `Product` or `Limit` atom;
  those are not numeric curves. Everything else goes to qmlmathplot's `build_program` in the
  worker. A special function such as `fresnels` now has a CPU `adaptive` program as well as the
  GLSL path, so `integrate(sin(x**2), x)` draws the integrand **and** the Fresnel result via the
  CPU fallback; the old ViewModel `_supported_series`/`func_glsl` guard is gone. A Program that
  still fails is dropped by the worker with no result failure — `plot_series` is the model's
  "meaningful and plottable" decision; qmlmathplot prints and reports shader errors.
- **The Calculator's "other forms" are one card under the formula strip.** The model
  (`python/model/variants.py`) decides what is worth showing, with no Qt: `simplify(value)`
  only when it spells something different (normally it does not — every result is already
  simplified, so that row is the exception the "if any" allows); `value.doit()` when the
  result contains an unevaluated `Integral`, `Derivative`, `Sum`, `Product` or `Limit`
  (the parser keeps those as typed, so this is the "what does it become" row — even when the
  answer needs special functions, e.g. `Integral(sin(x**2), x)` → Fresnel/gamma);
  `N(value)` only for number-valued results that are neither `Integer` nor already `Float`;
  and `expand`/`factor` only for polynomials in plain `Symbol` generators whose total degree
  is at most 12 (`(x + 1)**1000` is deliberately not expanded). Candidates are deduped by
  their plain string against the answer, non-`Expr` results (`solve`'s list, matrices) are
  skipped, and any candidate that raises is simply not offered.
  The **backend** computes these rows (see Calculation backend), so `doit()` and the other
  symbolic candidates share the request's timeout. They arrive after the result on
  `variantsReady`; `CalculatorViewModel` exposes the rows immediately as a `QVariantList` of
  `{kind, expression, latex, latexUrl, naturalWidth, naturalHeight}` and fills each `latexUrl`
  through `LatexRenderService` (re-requested from `set_latex_style`). A slow optional form cannot
  delay the result text; failures and `clear_result()` empty the card. `VariantsCard` reuses the
  History card's pieces rather than its delegate: a `CopyableLabel` per expression, a `MathStrip`
  per formula, the hover tint, and
  the same close-then-reopen right-click menu (a QQC2 popup stays visible through its exit
  transition). Rows are separated by spacing, not divider lines. **Each variant row** is the
  ordinary Tab stop: every row is its own `Control` (`focusPolicy: Qt.StrongFocus`) with the
  app's standard `ProjectFocusIndicator` ring — no History-style selection, current index or
  accent bar, and no arrow-key list navigation. Enter, Space, the Menu key and Shift+F10 open
  that row's menu at the History card's default place; once open, Qt's menu owns arrows,
  Enter and Escape. The card itself is `NoFocus`; there is no card-level focus target. It has
  no timestamp and no send-to-input button: it is one result's reference card, not a list.
  The row menu copies that row's expression or LaTeX source; **Copy all** copies every row as
  `Label: expression` lines.
- **The Calculator's Code/Assign panes cross-fade, they do not swap.** Both inputs are siblings of
  one clipped `Item` (`inputStage`): each `x` is bound to its side (`0` / `-Motion.slide` and
  `Motion.slide` / `0`) with a matching opacity (`1` / `0`), and both properties animate over
  `Motion.fast` with WinUI's entering spline. The `Behavior`s are disabled until
  `Component.onCompleted`, because a page rebuilt while the VM is in Assign mode would otherwise
  animate its first layout from the Code position. The two panes are *disabled* while off-stage,
  and the hidden one is `visible: false` once the fade ends; keeping it visible during the fade is
  what makes the cross-fade possible. The stage's `Layout.preferredHeight` still follows the mode,
  and the stage clips the pane that is crossing its edge.
- History renders each entry's LaTeX **lazily, per row, on approach**, and the pieces of that are
  worth stating because two obvious implementations do not work. Reading the `latexUrl` role used to
  render (the model's `_svg_url` caches the SVG on the entry and emits `dataChanged` for the
  LaTeX/natural-size roles). That made *reading* the role the cost, so the read had to be deferred —
  but a role can only be read where it is *injected*, which is the delegate root, so neither
  `model.latexUrl` (there is no `model` object in a `Repeater` delegate) nor a `Loader`-wrapped
  sub-component (a `Component` inside a delegate does not inherit the model context, and every
  `required property` comes back uninitialised) can defer it. The render moved out of the read
  instead: `data()` now only looks the SVG up, and the view calls
  `historyFilter.requestLatex(index)` (the filter maps the card's proxy row to the source row) while
  the card is near the viewport (`nearView`, one screen of slack) — and again when the cache was
  dropped under it by a theme change, which shows up as the role going back to empty.
- **The page loads a window, not the whole history.** Only the revealed rows exist: the page wraps
  the search proxy in `HistoryWindowModel`, a row-limited `QAbstractProxyModel` whose `limit` is
  bound to `page.loaded` (12 to start), and the `Repeater` builds one card per model row. A plain
  `QSortFilterProxyModel` cannot do this job: changing a filter that depends on a property made it
  emit only `layoutChanged`, and the `Repeater` built no cards at all (measured). The window emits
  `rowsInserted`/`rowsRemoved` when the limit moves and a reset when the search re-filters, so the
  card count tracks the batch. `maybeLoadMore()` raises `loaded` by another batch when the reader
  is within 320px of the loaded bottom. It is a *single* step that re-queues itself with
  `Qt.callLater` after the new cards' layout, not a loop (a loop reads a stale `contentHeight` and
  pours everything in) and not a `contentHeightChanged` handler (Qt swallows the re-entrant emission,
  stalling the chain one batch after a resize). Beyond `onContentYChanged` it also runs on page
  completion and on flickable height changes, because a window too tall for one batch has nothing
  to scroll — without those, the rest of the history is unreachable. `cardCount` stays the *filtered*
  count (`historyFilter.rowCount()`), so the cards' arrow keys can reach an entry that has not been
  revealed yet; `reveal` grows `loaded` and looks again on the next turn.
- **The source list itself is bounded.** `HistoryModel.MAX_HISTORY_ENTRIES` is 500; adding past
  the cap removes the oldest row before inserting the new one, so that entry's `HistoryItem` and
  its cached SVG data URL are released. The cards' window above limits construction, not the
  stored list; without this cap a stress session of repeated examples retained every SVG and
  accounted for ~150 MB. The optional `history.json` beside the config stores only the durable
  fields and is written atomically after each add/clear; loaded SVGs are always regenerated lazily.
  `test_history_is_bounded_and_evicts_the_oldest_entry` locks eviction/count changes, and the
  persistence tests cover reload, clear and a corrupt file (`history.json.corrupt`).
- **Set the LaTeX colour before any page is built.** The pages used to do it in their own
  `Component.onCompleted`, which runs after their delegates exist: every entry rendered once in the
  default black, then the colour arrived, dropped the whole cache, and every entry rendered again.
  `MainWindow` sets it with the log colours now (`applyLatexColors`), and the log — mirrored to the
  terminal — is what made the doubling obvious.
- Long results/text use `elide: ElideRight` (mono lines in history align the result `=` under the
  assignment operator via `" ".repeat(name.length + 1)`).

## Code editing

The editor mechanics are decisions, not QML: `python/editing.py` answers one key with one
`Edit(replace_start, replace_end, text, selection_start, selection_end)`; `None` means the
control's own handling is right. `MainViewModel.editCode(editor, start, end, action)` is the QML
door: it applies that replacement to the editor's `QTextDocument` inside one
`QTextCursor.beginEditBlock()` and moves the control with its invokable `select()`. That is why a
wrapped selection or a multi-line indent is **one** Ctrl+Z, where QML's `remove` + `insert` would
be two; a pure caret move (stepping over a closer) skips the document edit entirely, so it pushes
no empty undo block.

Wiring:

- `CodeScrollArea` owns the keys for the Calculator's Code box, the Assign value and the Variables
  expression editor. Its `Keys.onPressed` asks `editingAction(event)` first; Return is an
  auto-indent only when the caller has not given Return a meaning (`!submitOnEnter`). The
  empty-field Backspace jump still runs after the pair delete declines.
- `CodeArea` exposes `handleKey(event)` instead of installing a handler: it is the Variables table's
  inline editor, whose own handler must keep Escape and let Return reach the view.
  `VariableCellEditor` forwards the key there first; Return is deliberately not an editor action in
  a cell.
- `CodeField` has none: it edits identifiers, where brackets and quotes are not part of the language.

**First keystrokes need first focus.** `Component.onCompleted` in `InputPane` calls
`codeInput.forceActiveFocus()` before the window is shown, but RinUI then removes
`FramelessWindowHint` and recreates the native window, silently dropping that focus on a cold
launch. Nothing reaches the editor, so both bracket pairing and completion look broken until the
reader clicks the box. `InputPane.tryStartupFocus()` (a 100ms retry timer, at most 20 tries, plus the
window's `activeChanged`) re-asserts focus on the current mode's editor until it actually owns
`activeFocus`; the retry stops as soon as it does, so it never steals focus from a reader who
tabbed/clicked elsewhere. A cold QML cache or a slow first compile makes the drop more likely,
which is why it showed up as a first-run-only failure.

What the rules are:

- An opening bracket or quote pairs itself (`()`) or wraps the selection; a closing bracket next to
  the caret is stepped over; Backspace deletes an empty pair as one pair. In leading whitespace it
  deletes one **indentation level**, following tab stops: Tab then Backspace leaves the line
  unindented, a hand-typed six-space indent backs up to the four-column stop, and a tab is one
  character.
- Quotes and brackets inside a `STRING` are data (`Symbol("(")`), and a quote at an unterminated
  literal's end closes it rather than opening an empty pair.
- Tab inserts four spaces; a selection indents every line it touches (a selection ending exactly at
  a line start does not touch that line); Shift+Tab removes one level. A selection that starts at a
  line start grows to include the new indent, while a bare caret moves past it.
- Return keeps the line's leading whitespace, adds one level after an opening bracket, and between
  `(|)` produces the three-line block with the caret on the middle line.

Positions are Python string indices, the same ones the lexer uses. QML text positions are UTF-16
code units, so an astral character inside a string literal would offset the two; expressions are
BMP in practice, and the lexer already shares this boundary.

**Completion reads the same token boundary.** `python/completion.py` is a pure function —
`completion_at(text, caret, scope, policy)` — and `MainViewModel.completions(text, caret,
allow_empty)` is its QML door. It uses `lexer.tokenize`, so `STRING` contents, numbers and attribute
access are not name positions, and `split_symbols` does not split the token at the lexical layer.
The whole name token is the replacement range, not just the prefix before the caret; a caret in
`si|n` must not leave the old suffix behind. **Every candidate inserts its bare name**, never a
call shape: the expression language also writes function application without parentheses
(`sin^2 x`, `sin x`), so forcing `sin()` would make the list wrong for a legal spelling. The reader
types `(` when they want a call. Variables come from the Store's **local mirror** (valid entries only),
never a blocking `store.snapshot()`, and the static table is `names.EXPRESSION_CALLABLES` — the
SymPy callables minus the parser's own refusals (`plot`, `sympify`, `print_*`), a filter shared with
`Calculator` so completion cannot offer a name the parser rejects. An empty prefix is the explicit
Ctrl+Space path; automatic triggers require a prefix and a focused, armed editor. `applyCompletion`
is the same `QTextCursor.beginEditBlock` shape as `editCode`, so accepting is one undo step.

The completion rows also carry `documentation` and `signature`. `symbol_docs.py` reads
`python/sympy_docs.json` (generated prose for constants/callables), while variables get a short
"Stored variable of type …" line from the scope's type label. `CompletionDocsPane` lives **inside**
`CompletionPopup`, to the right of the list (the popup widens while it is shown), following
`currentIndex`/`items`. It shows the label, the signature and the prose. The prose is a bare read-only
`TextEdit` in a `Flickable` with RinUI's own `ScrollBar` attached (`Rin.ScrollBar.vertical`, the same
arrangement as `PageBody`): no border/background of its own, but selectable and copyable with the
app's accent selection colours and keyboard copy. The `Flickable` fills the pane (no right margin),
so the attached bar sits on the pane edge; the content keeps the 6px inset on the other three sides
and leaves a 12px lane on the right so text never runs under the thumb. `interactive: false` keeps
mouse drags for selection, but also turns off Flickable's own wheel handling (measured: contentY
stays 0), so a `WheelHandler` drives the wheel: the target accumulates on the flickable, a
`NumberAnimation` (`Motion.fast`, OutQuint) eases to it, and past either end the distance is damped
(×0.35, capped at 24–64px) before a 140ms idle `SpringAnimation` settles back to the edge. The
attached bar stays independently draggable. The list's `boundsBehavior` is
`Flickable.DragAndOvershootBounds`, which is also Qt's default flag (measured 3) and what RinUI's
ListView leaves in place, so the two bounces are the same. The pane lives in the same window-overlay card instead of a second `Popup`, so a selectable
document cannot compete with the list for focus. Clicking the document moves focus into the pane;
the outside-press catcher, not a focus change, closes the card, and its caret handler ignores
events while the editor is unfocused, so selecting the document neither closes nor reloads the
list. A pending 90 ms refresh from the last keystroke is
the exception that used to close it: `CompletionDocsPane.textFocused` feeds
`CompletionPopup.docsFocused`, and while that is true an automatic `request(false)` is dropped
(not turned into `close()`) and `textChanged` is ignored. Focus in the document is not the reader
leaving the input; the list refreshes on the next editor keystroke or Ctrl+Space instead. A
passive `HoverHandler` over the popup content (`pointerInside`) extends the same rule to a drag that
has not moved focus into the document yet: while the editor is unfocused, a request or text change
with the pointer inside the popup is dropped instead of closing. `docsPane.selecting`
(`selectedText` non-empty) keeps the same protection once a drag has actually selected something,
even if focus wanders mid-drag. The body also sets
`persistentSelection: true`, because Qt otherwise clears the painted highlight as soon as focus
flickers during a drag (unlike `CopyableLabel`, this document is read-only and the popup disappears
on the outside press, so a lingering highlight is never left behind). The
`contentInset` (6) plus the popup padding (4) puts the document's title, signature and body on the same
10px line as the list row text. The popup width grows by the pane's 340px (plus a divider) only when
the selected row has documentation; the list keeps its 272px width and row height.

**Hover answers the same question for the pointer.** `python/hover.py` is another pure function,
`hover_at(text, position, scope, policy)`; `MainViewModel.hover(text, position)` is its data door.
It uses the lexer's shared `name_token_at` (the token under the pointer, not the caret), the same
scope mapping completion receives, and the same generated `sympy_help.json`/`sympy_docs.json`; a
stored variable wins over a SymPy name and reports its type label. Whitespace, numbers, strings,
attribute access (`x.sin`) and names the parser refuses (`plot`) answer `{}`. `CodeArea` and
`CodeScrollArea` each declare a passive `HoverHandler` on their inner `TextArea`; after a 350 ms
dwell (restarted on every move, withdrawn while the pointer moves or a key is pressed) it hands
`point.position` to `MainViewModel.hoverAt(editor, x, y)`. `hover`/`hoverAt` first look for the
worker's semantic span (only while the editor still holds the failing text), then the local lexical
diagnostics, and only then the name documentation; the same card labels a diagnostic **Error** or
**Warning** and shows its message, so pointing at a red wave explains it. `HoverPopup` places the
card below-right of the pointer and flips/clamps it inside the **window** (`viewport()`), not the
input box.
Completion still owns the pointer's space. Signature help remains the caret hint and is not
suppressed by the pointer merely entering the editor; it is blocked only while a hover card is
`pending` or visible, closes for that hand-off, and refreshes again when the pointer leaves. Thus a
click cannot leave the signature popup permanently suppressing the card, and the two flyouts never
share the surface. The card is interactive: `leaveEditor()` arms a 350 ms grace timer and an
80 ms poll compares `QCursor.pos()` with the card's global `mapToGlobal` rectangle while the
card is reparented into the window contentItem; hover events alone are not reliable across the
editor/card boundary. Entering the card cancels the timer; moving away lets
it close. The body is the same `CompletionDocsPane` as the completion document (selectable
read-only `TextEdit`, persistent selection, RinUI scrollbar, wheel/overshoot), with a separate
syntax-highlighted `name = value` row for stored variables. A text/caret/page change clears the
card; focus moving into the document does not.

**The trigger must not swallow its own card.** Two measured failures made the card blink or vanish.
(1) The window system re-sends a hover move at the coordinates already stored when a window appears
under the pointer — the card itself does — and `notePointer` treated that as a move: it closed the
just-opened card, restarted the 350 ms dwell, and opened it again, a flicker loop (measured: every
open followed by one same-point event and a close). A same-coordinate event is now ignored; only a
real move closes and restarts. (2) The placement was clamped to the input box, which is 110px high
and narrower than the 380px card, so the flip/clamp pinned the card at the box's top-left corner —
covering the pointer; the card's own window then sent the editor a hover leave, `dismiss()` closed
it, and the reader saw one flash. Placement is clamped to the window (`viewport()`, the same helper
pattern as `CompletionPopup`). The popup test drives the dwell, re-sends the same point (the card
must stay), moves for real (it must close), and asserts the card is placed off the box's corner.

**The pointer-to-character rule is a glyph hit test, not `positionAt`.** Qt's `positionAt` answers
the *nearest caret*: measured on a real `TextArea`, each glyph splits at its midpoint, so the right
half of `sin`'s `n` returns 3 — the insertion point after the name, which resolves to nothing —
while padding and the blank space below the line snap in to the nearest text and opened a card
where no glyph was. `hover.character_at(text, x, y, position_at, cell_at, width)` therefore uses
`positionAt` only to nominate the characters on either side; the glyph cell decides, from
`positionToRectangle`: the pointer is over `c` when `y` is inside its line and `x` is inside
`[caretX(c), caretX(c + 1))`. At a soft wrap the next caret is on the following line, so the
editor's width bounds the last glyph. The rule is Python (zero Qt) because it is a decision; the
VM door adapts the editor's two invokables (`positionAt`, `positionToRectangle`) to it, and
`HoverPopup.showAt` is the one-line QML call. `showTextPosition` stays as the data-only path
(`vm.hover` -> card). `tests/test_hover.py` locks the token, kind and refusal rules plus the
nearest-caret/padding/blank/wrap cases against a fake oracle; `tests/test_process` drives a real
`TextArea` layout through `vm.hoverAt` (asserting `positionAt` really answers `n + 1` for the
right half) and the popup's `showAt` with a stub editor — RinUI's theme singleton zeroes text
metrics under the offscreen platform, so the popup test supplies fixed cells while the layout test
stays RinUI-free.

`CompletionPopup` owns the card and the key contract. It is an Item reparented into
`Window.contentItem` (not a layout row) so eight rows can float over the page; its x/y are window
coordinates. A transparent window-level `MouseArea` behind the card closes it on an outside press,
replacing the old `Popup.CloseOnPressOutside` behaviour. The `armed` gate is not decided only by the startup `Qt.callLater`: a cold QML
recompile can run that callback before the editor's focus lands, leaving automatic completion off
for the first session. `CodeScrollArea`'s `Keys.onPressed`/virtual-keyboard path and `CodeArea`'s
`handleKey` set `armed` on the first user key as well, and `onActiveFocusChanged` still arms on
focus. Besides the explicit `request`/resize updates, `editor.cursorRectangleChanged`
schedules `updatePosition` after the edit's layout pass, so the list stays under the caret while
typing at a line end, after a newline, or while the editor scrolls. The clamp is the **window**
(`Window.window.contentItem`, mapped into the popup's parent), not the input box: once the
documentation pane opens, the popup (621px) is wider than the input (340–400px), and clamping to
the box pinned x at 0 so it could not follow the caret horizontally. The surface is opaque (`backgroundAcrylicColor`, not the translucent `cardColor`)
with RinUI's `flyout` `Shadow` and border, its row selection copies `TableView` (`subtleTertiaryColor`
plus `SelectionBar` and the `subtleSecondaryColor` fade), and opening replays TableView's
`updateAnimation` (a small contentY shift plus fade). A keystroke refreshes the rows in place:
the ListModel is updated row-by-row instead of reassigning `items` (which would reset `contentY`),
and the selected label is preserved when still offered, so typing does not replay the drop-in or
throw the list back to the top. `SelectionBar` is our own component, shared with
the History card: the caller gives it `barHeight`/`barY` instead of borrowing `Indicator`'s
`currentItemHeight - 23` geometry, and its `visible` toggle replays the same opacity/height/y enter
animation. Here `barHeight` is `max(4, rowHeight * 0.4)` and `barY` defaults to centred. Holding
Down/PageDown moves `contentY` with a `NumberAnimation` instead of `positionViewAtIndex`'s instant
jump, so auto-repeat chases the selection smoothly. Each row carries a VSCode-like category icon:
braces for a variable, a formula for a function, a number symbol for a constant. The editor keeps
focus, so the list must never take it: `CodeScrollArea`/`CodeArea` call
`completion.handleKey(event)` before their editing mechanics, and while the list is visible
Up/Down/PageUp/PageDown move, Enter/Tab accept and Escape closes. The document body is a second
focus owner: after a drag-select it keeps `activeFocus`, so `CompletionDocsPane.keyPressed` forwards
Up/Down/Page/Enter/Tab/Escape to the same `handleKey`, accepts the event (the read-only selection
does not also move), and accepting/Escape returns focus to the editor. The editor's own `textChanged`
drives automatic requests (the on-screen keyboard edits through `insert()` for plain text and
`editCode` for brackets/quotes, and both reach the same `textChanged` path), while a `Qt.callLater`
arming flag keeps page-construction text from opening a list. The
same debounce is cancelled by a **caret move that is not the tail of an edit**: `textEditInProgress`
is set by a *real* text change and cleared on the next turn, so an arrow/click before the 90ms fires
stops the timer instead of opening a list the reader just navigated away from. Crucially,
`TextEdit.textChanged` is **not** a typing signal: the highlighter's format updates and
selection/caret moves emit it too. `CompletionPopup` therefore compares the actual string against
`lastText` and treats only a different string as an edit; otherwise Left/Right restarted the
debounce and a closed list alternated open/closed on successive caret moves.
`onCursorPositionChanged` closes a list computed for a different caret; typing reopens it after the
90ms debounce. There is deliberately no master code-intelligence toggle in the toolbar: VSCode
has no equivalent switch. Automatic suggestions are always available; Ctrl+Space asks explicitly
(including for an empty prefix), and Esc dismisses the current completion/signature/hover card
without disabling the feature. A running calculation temporarily closes all cards and hides the
highlighter's diagnostic marks; typing, hovering or Ctrl+Space after it finishes brings the
relevant surface back.
`items` are `CompletionItem.to_dict()` rows (camelCase for QML). When the on-screen
keyboard is the source, `CodeScrollArea.noteVirtualKeyboardInput()` (called by `InputPane` before
inserting/backspacing) turns `besideInput` on: the list then sits outside the input box, to its
right, rather than under the caret, so it cannot cover the keyboard; a physical key clears the flag.

The popup's 90 ms debounce is stopped in `Component.onDestruction`, and every delayed focus callback
checks that `editor` is still live (`root.editor ? … : false`, `typeof root.request === "function"`,
the same in `SignaturePopup`/`HoverPopup`). A page that is replaced during startup otherwise fires a
pending timer or a `Qt.callLater` at a half-destroyed popup, which is what produced
`Property 'request' … is not a function` and `activeFocus of undefined` in the Log.

`tests/test_completion.py` locks the token boundary, ranking, bare-name insertion, docs/signatures and
the parser's refusals; `tests/test_hover.py` the pointer's token and the variable/constant/function
resolution; `tests/test_diagnostics.py` the lexical diagnostic ranges and parser switches;
`tests/test_model.py` locks both VM doors, diagnostic-aware hover, and the one-undo-step acceptance;
the QML path is a process test (request rows, move, accept one, focus/select the document, survive a
pending refresh while the document is focused, show a hover card, explain a semantic mark, keep the
card open while the pointer crosses onto it, and expose its scrollbar/selectable body).
Type `(`, Tab/Shift+Tab a selection, Backspace an empty pair, and undo each with one Ctrl+Z.

**Signature help** reuses the same token scan. `python/signatures.py` finds the innermost unmatched
`(` before the caret, the identifier immediately before it, and the number of top-level commas
between them; nested calls/strings are masked exactly as the highlighter does. Only an explicit call
triggers help (`sin(`, `integrate(x,`) — `sin x` and `sin^2 x` have no parameter index. The static
`python/sympy_help.json` is generated by the same script from `inspect.signature` for every
`EXPRESSION_CALLABLES` name, with `SIGNATURE_OVERRIDES` for signatures `inspect` reports as generic
`*args` (currently `integrate`, `product`). The generator and the runtime test share
`describe_callable()`/`generated_signatures()`, so the JSON cannot drift from the installed SymPy.
`MainViewModel.signatureHelp(text, caret)` returns a QVariantMap (`name`, `display`, `html`,
`activeParameter`) or `{}`; `SignaturePopup` renders the escaped HTML with the active parameter in
bold in a read-only selectable TextEdit, is blocked while `CompletionPopup` is visible, and follows
the same beside-input placement for
on-screen keyboard input. A variadic parameter stays active for later arguments rather than walking
into `**kwargs`.

**Lexical diagnostics** are the local half of inline diagnostics. `python/diagnostics.py` turns
the lexer's `Token.invalid` flags, unexpected characters and `brackets.spans()`'s unmatched
brackets into absolute `Diagnostic(start, length, message, code)` rows: an unterminated string, a
disabled juxtaposition, a disabled `!`, an unknown character, or an unmatched/unclosed bracket.
A disabled juxtaposition marks the **whole pair** - previous significant token through the right
operand, so `2x` and `2 x` are fully underlined, while `f(x)y` marks the `)y` junction.
`CodeHighlighter._recompute` paints each diagnostic as one **wave underline in the error ink**,
after the syntax spans and the indent tint, so the mark cannot be erased by a later background
and the whole `2x` range (foreground and squiggle) reads as one error instead of inheriting
`2`'s number colour and `x`'s invalid-name colour. This layer never asks the Compute worker.

**Semantic diagnostics** are the worker's half of the same feature. `Failure` carries `code`
(a stable `worker_protocol.ERROR_*` id), `source` (the user's text the offsets index) and
`start`/`length`; `ResultView` transports them as `error_code`/`error_source`/`error_start`/
`error_length`. The parser reports a *name*, never an offset — it sees generated code whose
positions do not map back — so the model finds the rejected spelling in the original text:
`_call_span` uses the same `_CALL_RE` as `unknown_calls` (so `foo + foo(2)` marks the call,
not the free name), and `_attribute_span` requires the dot (so `foo + x.nope()` marks `nope`).
Today the span-carrying rules are an unresolved call, a call the AST gate refuses, a refused
attribute read, and a best-effort grammar position for `_SyntaxProblem`/`SyntaxError`/
`TokenError`/`IndexError`. SymPy reports offsets in generated Python, so those errors first
reuse an exact lexical diagnostic when one exists, then mark an operator following an operator,
a trailing operator, or the final token. `Calculator.assign` keeps the value field's span while
it rewraps the failure as the `name op value` request, because that value field is the editor
showing the failing characters.

The UI compares, it does not guess: `diagnostics.semantic_diagnostic(view, text)` answers only
when `error_source` equals the editor's current text, so a mark disappears with the characters
it described (and an assignment does not mark the Code box that happens to hold the same
string). `CalculatorViewModel.error_diagnostic` is the door over the displayed outcome;
`MainViewModel` passes it to `attachCodeHighlighting` as the highlighter's `semantic_provider`
and re-`refresh`es every attached highlighter from `CalculatorViewModel.resultChanged` (a new
outcome does not touch the document, so no `contentsChanged` fires). The highlighter paints it
last, as VS Code's red wave (`brackets.ERROR_COLOR`) with no foreground override — a lexical
diagnostic underlines in the token's own colour because it is about that spelling, while a
semantic failure is about the range's meaning. The result pane keeps the message and hint;
nothing here adds a second copy of the prose. A `Diagnostic` also carries the worker's `hint`
and a tuple of `QuickFix(title, start, end, text)` rows; lexical and semantic producers fill them
for conservative cases (insert `*`, close/remove a bracket, use a `did you mean` name). The
highlighter's diagnostic card shows flat **Fix** and **Fix all** buttons; `MainViewModel.
applyQuickFixAt` is the `Ctrl+.` door, and `applyAllQuickFixes` applies the first non-overlapping
fix from every current diagnostic in one undo block. `tests/test_diagnostics` locks the range,
code, edited-text refusal and fix rows; `tests/test_process` locks the two card buttons and the
all-fixes edit;
`tests/test_model` locks the model's spans, the red wave reaching `QTextDocument`, and a
`Ctrl+.` fix end-to-end.

**After a SymPy upgrade**, regenerate the static tables instead of editing them by hand:
`uv run python scripts/update_sympy_names.py` writes `python/sympy_names.json` (version, constants,
callables), `python/sympy_help.json` (signatures) and `python/sympy_docs.json` (completion prose);
`names.EXPRESSION_CALLABLES` filters the name table with `UNSAFE_CALLS`. Run
`tests.test_completion` and `tests.test_model`; `test_the_static_sympy_name_table_matches_the_runtime`
fails if the JSON and the installed SymPy drift. If the upgrade adds a parse/compile/print/plot
helper, add it to `UNSAFE_CALLS` in `names.py` in the same change — safety is app policy, not
something the generator can infer. The UI reads only the JSON, so the completion, signature and hover
paths never import SymPy. The static name/signature/doc tables are all regenerated by that one script
and each is held to the runtime by its own test.

## Code colouring

One lexer, one span list, two renderers. Anything that colours code contributes spans to
`code_style.spans(text, scope, policy)`, and nothing paints on its own.

- **The lexical truth is `lexer.py`** (top level, zero Qt/zero SymPy) — a tokenizer, not a parser and not a judge. It says
  what each run of characters *is*; whether the expression is valid stays with `Calculator.evaluate`
  (`Success` / `Failure`). That split is the point: `implicit_multiplication` turns `foo(1)` into
  `f*o**2`, so a highlighter deciding for itself would call it a function call while
  `unknown_calls` reports it as an unknown one.
- **The lexer reads exactly two pieces of policy, both for Python-grammar violations.** A
  standalone `!` is only an operator while `factorial_notation` is on (`!=` is matched first and
  stays one either way); with the switch off it is `UNKNOWN`, which paints as the language having
  no use for it. With `implicit_multiplication` off, the operand on the *right* of a juxtaposition
  (the `x` in `2x`, the `(` in `2(x+1)` and `(x+1)(x-1)`) gets `Token.invalid` — its kind is kept
  (a stored `x` is still `VARIABLE`, and a quick fix inserts the `*` before that span), and
  `code_style.spans` paints it `UNKNOWN` and drops the bracket span at the same position, because
  the highlighter applies spans in order and a rainbow bracket would otherwise win. Whitespace does
  not hide the juxtaposition (`2 x` is the same text to the parser); `sin(x)` is a Python call and
  `sin x` belongs to `implicit_application`, so neither is marked.
- **Everything else stays policy-independent deliberately.** Most transformations change meaning,
  not token boundaries: `sin x`, `sin^2(x)`, `x^2` and `integrate(...)` tokenize the same under
  every policy. `split_symbols` can turn one `NAME` (`xy`) into two symbols only at parse time, so
  highlighting the whole name is correct at the lexical layer; a highlighter that split it would be
  re-implementing the parser. A disabled construct that is not a Python-grammar violation (`^` with
  `convert_xor` off, `sin x` with `implicit_application` off) is still reported by
  `Calculator.evaluate`, not by inventing lexical tokens for it.
- **The highlighter asks for the policy, it is not handed a snapshot.** `attach`/`CodeHighlighter`
  take a `policy_provider` beside the scope provider, so switching a parser switch while an editor
  is alive recolours it through `MainViewModel._apply_parse_policy` (which also clears the read-only
  markup memo). `refreshCodeHighlighting` recolours the palette and calls `refresh()` when the
  palette did not change, so a policy-only change still recomputes.
- **Parser conveniences are user settings, but stored values are not.** `parse_options.py` exposes
  only the syntax switches that have a meaningful choice: `factorial_notation`, `split_symbols`,
  `implicit_multiplication`, `convert_xor`, `implicit_application`, `function_exponentiation`;
  tokenizer primitives (`auto_symbol`, `auto_number`, …) stay fixed. `MainViewModel` turns the six
  booleans into one `ParsePolicy` and pushes it to both Compute backends before each request. A
  disabled `convert_xor` makes bare `^` fail rather than mean XOR (the AST gate rejects BitXor), and
  a disabled `implicit_multiplication` makes `2x` fail. Existing variables are unaffected: the Store
  holds `srepr`, and the Compute cache restores objects, so a policy change only affects new text.
  History keeps the original text, a *Send result* fallback, and a worker-generated normalized
  input (explicit `*`/`**`/calls, no evaluation) for continuing an expression after a policy change.
  `implicit_multiplication` works across spaces but **not across a newline**; `integrate(\n x^2\n
  (x, 0, 1))` therefore becomes a call on `x**2`, not a product (SymPy's tokenizer sees `NL`). That
  is the user's missing comma, not an escape attempt: the AST gate raises `_SyntaxProblem("a call
  must name a function", hint)` so the UI says so, while blocked names/methods stay
  `_UnsafeExpression`. A tuple multiplied by an expression (`f(x^2 (x, 0, 1))`) is caught the same
  way, instead of surfacing SymPy's `TypeError` as `INTERNAL`. Both are still `ErrorKind.SYNTAX` and
  still fail closed.
- Character classes come from Python itself (`str.isidentifier` to continue a name, **`isdecimal`**
  for digits — never `isalnum`/`isdigit`, which accept superscripts). The parser tokenizes with
  Python's tokenizer, so this agrees with it for free.
- **No AST for source positions — and don't write one.** The model now has one security AST gate
  before its evaluator (see the parser invariant above), but highlighting still works off tokens:
  positions are what a tokenizer gives, and hover, completion and error ranges need no second tree.
- **Brackets** (`brackets.py`, ported from the v1 app) are paired over the *whole document*, not per
  block, so a bracket closed on the next line keeps its partner's colour. A stray bracket gets no
  layer, so it cannot shift the colours of the pairs around it. An unmatched bracket is painted with
  VS Code's `editorBracketHighlight.unexpectedBracket.foreground` (`code_themes.VSCODE_UNMATCHED_BRACKET`,
  `#ff1212` in every theme kind), not with the generic `unknown` red — a theme that names its own wins
  through the `unmatched` style key.
- **Strings are one `STRING` token and their contents are data.** The language supports
  `Symbol("x")`/`symbols("x y")`, so the lexer scans both quote styles and their triple-quoted forms,
  honouring escapes; an unterminated string is `invalid` and paints as wrong. Nothing inside is a
  token: a disabled `!` in `Symbol("x!")` is not an error, and `code_style.spans` blanks the string
  ranges before pairing brackets, so a `(` in the argument neither paints as unclosed nor steals the
  partner of the call's own paren. The colour is the theme's `string` entry, extracted through a
  concrete `string.quoted.double.python` scope (a bare `string` target would let Light+’s
  `string.quoted.double.xml` blue win over its own `#a31515` string colour); a theme that names no
  string scope leaves it to the control's ink.
- **The active bracket pair is a fill in its own rainbow colour.** `brackets.pair_at(masked, caret)`
  finds the pair next to the caret (it tries the character before the caret first, so a closing
  bracket just typed is the one highlighted; nesting is checked across all bracket kinds, so
  `([)]` is not a pair). The highlighter keeps the caret, and `MainViewModel.refreshBracketMatch`
  is fed by QML's `cursorPositionChanged`/`activeFocusChanged`; an unfocused editor clears its box,
  so two panes cannot both claim the active pair. The two spans keep their foreground and get a
  background of that same bracket colour at `BRACKET_MATCH_ALPHA` (0.18). `QTextCharFormat` has no
  border, so this is VS Code's `editorBracketMatch.background` fill, not its 1px border.
- **Indent rainbow is whitespace tint, not an indent guide.** `indent_rainbow.spans` splits each
  line's leading whitespace into units (a tab is one level; a short hand-typed group is a level of
  its own), and the highlighter paints each unit's background in the bracket colour for that level
  at `INDENT_ALPHA` (0.10). A line made only of whitespace keeps its level too — in a Lisp-style
  block that line is still at that depth — while a line inside a triple-quoted string is filtered
  out by the highlighter (the span producer scans the real text, not the masked one, so string
  content is not mistaken for an indented blank line). `workspace.indent_rainbow`
  (Settings → Workspace, on by default) is read when a highlighter is attached and re-applied by
  `refreshCodeHighlighting`. There are **no indent guides and no bracket connector lines**: both
  need a QML overlay synchronised with scrolling and wrapping, which is not worth it on an
  expression box, whereas colouring the whitespace and the pair is the same highlighter pass.
- **Renderers**: `viewmodel/highlighter.py` (`QSyntaxHighlighter`, attached to the editable input's
  `textArea.textDocument`) and `code_style.to_rich_text` (markup, for read-only `Text` items). A
  second painter would lose — `setFormat` is last-write-wins, so two highlighters on one document
  erase each other. The expression editor and its rich-text labels share `code_style.spans`;
  printed output uses a second *span producer*, `syntax.syntax_spans`, because it is a
  different grammar. Both feed the same `CodeSpan`/`Style` renderer contract, never a second
  painter on one document. The read-only labels use the
  second renderer: `vm.highlighted(text, dark)` returns the markup and the pages
  bind it into a `Text` with `textFormat: Text.RichText` — the Calculator's outcome
  line (the value, or a failure), the History card's two lines, and the
  Variables table's cells (the last two inside delegate bindings, so only the rows
  a view actually has out are rendered, and a theme change re-evaluates them).
  The formula area itself is not one of these: it is an image (`MathStrip`).
  Two things come with that, both learned the hard way: `to_rich_text` takes the
  scope as a **mapping** where `attach` takes the **provider** (the highlighter
  re-asks on every keystroke; a one-shot render cannot), and handing the provider
  to both raises `argument of type 'method' is not iterable` *inside the QML
  binding* — invisible on an expression of digits and brackets, and every label
  holding a name blank or stale. And rich text collapses runs of spaces, so the
  History card's `=`-alignment padding is `&nbsp;` — the one place the markup leaks
  into the surrounding text.
- **Printed output is its own Pygments producer.** `python/syntax.py` maps the exact
  `PrintFormat` id — not the display language — to a Pygments lexer: NumPy/SciPy/JAX/CuPy/PyTorch/
  TensorFlow are Python, Fortran fixed form is `fortranfixed` while free form is `fortran`, and
  C++/C share `cpp`/`c`. Pygments has Mathematica (`mma`), Maple and GLSL lexers; it has **no
  SMT-LIB lexer**, so `python/smt_lexer.py` supplies one for the forms `smtlib_code` emits
  (commands, sorts, attributes, quoted symbols, strings, comments and word operators), with the
  command/keyword/sort split cross-checked against the SMT-LIB organisation's
  `SMT-LIB/vscode-smt` TextMate grammar. An unknown
  format or a Pygments failure returns no spans, leaving the control's ink; it never breaks the
  conversion. Pygments is imported lazily inside `syntax.py`, so page construction and app startup
  do not pay for it, and the SMT lexer is imported only for an SMT-LIB preview.
  `viewmodel/syntax_highlighter.py` is the matching `QSyntaxHighlighter`; it attaches to the Printing
  page's `codeText.textDocument`, paints the same `CodeSpan`/`Style` contract, and overlays the
  rainbow bracket pass after masking Pygments' strings and comments. The Printing page attaches it at
  `Component.onCompleted` with the selected format, and `printReady` calls
  `vm.setCodeSyntaxLanguage(codeText, formatId)` because the result (unlike the document) does not
  exist at page build. It has its own `_syntax_highlighters` registry and document token, and
  `MainViewModel.refreshCodeHighlighting` recolours it in place too; otherwise a live OS theme
  switch would leave generated code on the old palette. `scripts/build_windows.py` includes
  `pygments.lexers` because Pygments imports lexer modules dynamically by registry name.
  LaTeX commands are Pygments `Keyword` (now the theme's real keyword colour, not a BUILTIN
  workaround); XML tags and attributes are TAG/ATTRIBUTE; `sstr`/`srepr` use the Python lexer.
  The theme extractor pulls the generated-code scopes too: `comment`,
  `keyword.control`/`keyword.other`, `storage.type` (STORAGE), `entity.name.type`/`entity.name.class`
  (TYPE), `support.function`/`support.class`, `entity.name.tag` (TAG) and
  `entity.other.attribute-name` (ATTRIBUTE). Pygments has no single standard mapping to TextMate
  scopes, so `code_style.Style` names the concepts explicitly: `Name.Tag`/`Name.Attribute` map to
  TAG/ATTRIBUTE, `Keyword.Type` to STORAGE, and a class name to TYPE. `Name` followed by `(` is the
  one heuristic (capitalised -> TYPE, otherwise CALLABLE), because Pygments' Python lexer does not
  distinguish a call from a variable. `code_style._alias_syntax_styles` remains the fallback for a
  family that names none of one (comments then use the family's placeholder, the other kinds the
  nearest expression colour), so a partial extraction cannot leave a kind unpainted.
  `scripts/extract_themes.resolve()` matches selectors that are equal to or a **prefix of** the
  target scope, which is TextMate's rule. It used to match in both directions; that let a
  language-specific selector such as `keyword.control.as.js` overwrite the base `keyword` colour
  with the theme's foreground (and `variable.other.readwrite.js` did the same to `variable`). The
  generated table was corrected by fixing that resolver and re-running
  `scripts/extract_themes.py --write`.
- **`Text.elide` is silently ignored for `Text.RichText`** — probed on Qt 6.11:
  plain and styled text truncate, rich text paints at its full painted width and
  bleeds over whatever sits beside it (that was the overflow on the Calculator's
  outcome box, the History card's two lines and the Variables cells). The
  escape hatch, `Text.StyledText`, is not one: it parses `<span style="color:…">`
  but renders `&nbsp;` and even `&lt;` **literally**, so switching would break
  the escaping and the `=`-alignment padding. The elision therefore happens on
  the plain string, in `vm.highlightedElided(text, width, dark)` — the code
  font's `QFontMetricsF.elidedText` runs *before* the span list, and the elision
  mark is just another character to the highlighter. The markup goes through the
  same memo as `highlighted` (`_markup`, keyed by the plain text, theme side and
  variable-scope revision) and the `QFontMetricsF` is built once per font change:
  a Variables cell re-evaluates this on every resize frame while the details
  panel animates, and both used to be rebuilt per cell per frame. Callers pass their label's
  own `width` (minus a measured prefix where one exists — `TextMetrics` with a
  no-break space, which advances like a plain one). Two consequences to keep:
  those labels sit in layouts, whose default minimum width is the item's
  implicit — for rich text the *full* text's width, so the row would grow past
  the panel instead of squeezing the label; every code label in a `RowLayout`
  carries `Layout.minimumWidth: 0` for that. And the label's `text` binding now
  depends on its `width` — safe from loops because the layout width no longer
  reads the implicit width.
- **The colours come from a theme *family*, not from a single theme.** `python/code_themes.py` holds
  one entry per family — Atom One, VS Code Default, VS Code Modern, VS Code 2026, Visual Studio,
  Solarized, High Contrast, GitHub (together with its Default, Colorblind and High Contrast
  variants), Catppuccin and Ayu — and **every
  family listed in `FAMILIES` has a dark and a light member**, so
  `code_style.theme(family, dark)` always answers: it returns `(styles, bracket_colors)` for the
  half that matches the UI. `workspace.code_theme` names the family and the *page* passes
  `Theme.isDark()`, so the two compose — the family says which colours, the UI theme says which half
  of it. A family that could answer for only one side would leave the code bare the moment the UI
  flipped, which is the point of pairing them.
  **A label names the family, not its two halves** — the family *is* a dark member and a light one,
  so upstream's pair spelling is noise in a list of families: "Dark+ / Light+" is VS Code's default
  pair, "Dark Modern / Light Modern" its modern one, and "GitHub Dark Default / Light Default" is
  simply GitHub Default. No slashes, and no word the family already implies; the ids are the store's
  contract and the labels are what the page shows.
  The data is **baked into the repository** — the app reads neither a VS Code install nor the network
  at run time. `scripts/extract_themes.py` regenerates **every** family, each side pinned to what
  upstream actually offers, and it knows **three kinds of source** because upstreams differ in what
  they commit: `("raw", repo, ref, path)` for a theme file committed in a repository — VS Code's six
  paired themes from `microsoft/vscode` at `VSCODE_REF` (the two `theme-defaults` pairs, the 2026
  pair, `dark_vs`/`light_vs` — the pair it names after Visual Studio — Solarized and High Contrast),
  Atom One Dark/Light from the two `akamud` repositories, and ayu's **Mirage/Light** from
  `ayu-theme/vscode-ayu` at `AYU_REF` — the family pairs upstream's middle flavour with Ayu Light on
  purpose, so `ayu-dark.json` is not in any family at all: the table holds only what the app can
  select, and the settings page's own blurb ("its beauty is like a mirage") names the choice.
  Then `("npm", package, version, path)` for Catppuccin, whose theme
  files are build
  artifacts published in `@catppuccin/vscode` (jsDelivr serves a package file as plain text, so this
  needs no unpacking); and `("vsix", publisher, extension, version, member)` for GitHub's, whose
  repository commits only the generator, whose npm package carries no themes and whose releases carry
  no assets — the published extension archive is the only pinnable form of the built JSON, so that
  one source is a zip the script reads with the stdlib (one download per version, cached for the
  run). Pinning is what makes it reproducible — the same ref always yields the same table, and a
  re-extraction reproduces the committed one family by family, `--write` splicing it into the file
  rather than printing four hundred lines to paste. That splice is why `render()` emits the file's
  own *shape* (one style per line, and the note on the one colour the app overrides) instead of
  `repr`-dumping the dicts: the committed table was hand-shaped once, and a writer that reformatted
  it would lose the note and churn every line on the next run, which is exactly what a reviewer has
  to be able to trust it not to do. Two things come with reading upstream files rather than an
  installed editor: they are **JSONC** (`//` comments and trailing commas, which VS Code's own build
  strips from the copies it ships), and their `include` chains have to be followed by hand (only
  `raw` sources can include others). Both are handled in the script; a fetch that cannot reach the
  network fails loudly, and the committed data is unaffected.
  The table also carries three entries that are **unused material** — `githubdimmed`,
  `catppuccinfrappe` and `catppuccinmacchiato` — flavours that exist on one side only (each has a
  `dark` layer and no `light` one), kept for later and deliberately left out of `FAMILIES`, which is
  both the list the page offers and the one the store validates against, so nothing can select
  them.
  `OVERRIDES` there records the one place the app does not take a theme's word for it: Atom One names
  the literal colour `white` for `invalid`, invisible on its own light background and
  indistinguishable from text on its dark one.
  Scopes map onto our kinds — `constant.numeric` for numbers, `constant.language`/`variable.language`
  for SymPy constants, `entity.name.function`/`support.function` for callables, `variable.other` for
  stored variables, `keyword.operator` for operators, `storage.type` for storage types (STORAGE),
  `entity.name.type`/`class` for type names (TYPE), `entity.name.tag` for TAG,
  `entity.other.attribute-name` for ATTRIBUTE, and `comment`/`keyword.control` for the rest.
  **Selectors match when they are equal to or a prefix of the target token**, which is how TextMate
  and VS Code read them: a theme selector `constant` selects our `constant.numeric`, while a selector
  more specific than the token (`constant.numeric.decimal`) does not. Specificity is the selector's
  own segment count with later entries winning ties. Matching in the reverse direction was the old
  bug: it let language-specific selectors such as `keyword.control.as.js` overwrite the base
  `keyword` colour with the theme's foreground (and `variable.other.readwrite.js` do the same to
  `variable`). A style a family omits is simply not painted; a free symbol is never coloured.
  `DEFAULT_STYLES` is the fallback when the family is
  unknown (a config naming one this build no longer has): `theme()` returns it rather than raising.
- **The page passes `Theme.isDark()` along with the document.** RinUI resolves `Auto` against the
  OS, so the *effective* theme decides, not the setting. `attachCodeHighlighting` reads the family
  from the settings at that moment, and `highlighter.attach` parents the highlighter to the document
  — so a changed family, or a flipped UI theme, lands when the page is next built, which RinUI's
  rebuild on navigation is what causes. Verified from the rendered pixels, no restart: the same
  expression gives `#b5cea8` digits under Dark+ (dark), `#098658` and `#ee0000` under Light+ once the
  UI is switched to Light, and `#d33682` under Solarized.
  **A live theme change does not rebuild the page, so the highlighter is recoloured in place.**
  `attachCodeHighlighting` gives each highlighter a token, stores it in
  `MainViewModel._code_highlighters`, and puts the token on the `QTextDocument` as a dynamic
  property (the document owns the highlighter; the highlighter's `destroyed` signal drops the
  entry). **Do not key that registry by the document wrapper**: PySide creates a new wrapper for
  the same C++ document, so a later lookup misses, and hashing the wrapper after deletion raises
  and leaves stale entries. The token is how `refreshBracketMatch` finds a highlighter. `CodeHighlighter.set_palette` swaps the styles/bracket colours, clears the
  colour-keyed format cache and recomputes; `MainViewModel.refreshCodeHighlighting(dark)` calls it
  for every registered document. `MainWindow` invokes that slot from
  `Theme.currentThemeChanged` (the OS scheme path **and** the Settings path) and from
  `settingsVM.changed` (a family/bracket change). This is the bug the Settings path used to hide:
  changing the theme there means navigating to Settings, which destroys and rebuilds the Calculator
  page on return, so a fresh highlighter was attached; an OS scheme change leaves the live document
  (and its old fixed palette) in place. `test_a_live_theme_change_recolours_attached_highlighters`
  covers the recolor seam; the QML wiring was measured with both light→dark and dark→light while the
  Calculator page stayed alive — both attached highlighters' styles and bracket colours matched the
  new palette.
- **`MainViewModel._settings` is the settings *viewmodel*, not the store.** Read settings through its
  properties (`self._settings.codeTheme`, like `latexSize` beside it). A store call on it
  (`self._settings.get("workspace.code_theme")`) raises *inside the QML slot*, where it is a line in
  the log and the feature quietly does nothing — which is how the code colouring once broke with
  every palette test still green. `test_attaching_the_colouring_paints_the_named_family` covers that
  seam: it fails with the store call and passes with the property.
- **Bracket colours have two modes, and both follow VS Code's rule rather than one of ours.**
  `workspace.bracket_mode` is `theme` (the default) or `custom`; `workspace.bracket_colors` is the
  custom list, comma-separated `#rrggbb`, one per nesting level and cycled. `MainViewModel._palette`
  is the only place the choice is made, and all three renderers (the highlighter, `highlighted`,
  `highlightedElided`) go through it. The precedence is: a *usable* custom list when the mode asks
  for one, otherwise the code theme.
  Following the theme means, exactly as in VS Code: the family's own
  `editorBracketHighlight.foreground1..6` when it states any (Solarized, Catppuccin and all four
  GitHub families do; the rest do not), and otherwise **VS Code's registered defaults** for the kind —
  `code_themes.VSCODE_BRACKET_COLORS`, dark `#ffd700`/`#da70d6`/`#179fff`, light
  `#0431fa`/`#319331`/`#7b3814`, which is where VS Code registers those three (its `4..6` are
  registered transparent). The nesting levels cycle through whatever the list holds
  (`colorValues[level % colorValues.length]`, up to 30 levels, in VS Code's
  `colorizedBracketPairsDecorationProvider.ts`), which is the modulo our `color_for` already does —
  so a family that names nothing keeps colourising brackets, the way it does in the editor.
  A custom list is read by `brackets.parse_colors`: entries that are not `#rrggbb` are **dropped**,
  not rejected (a list someone is still typing keeps what is usable), and the store keeps the
  normalised string, which the text field binds back to — so the field shows exactly what will be
  painted. The list's **default and repair value is the v1 rainbow**
  (`brackets.DEFAULT_COLORS`, joined), so picking Custom paints the palette the app used before this
  setting existed and clearing the field returns to it; a list that keeps nothing is repaired to it
  rather than stored as `""`, because an empty custom palette has no meaning — Custom never silently
  turns into "follow the theme". The tuple is kept in the canonical spelling `parse_colors` produces
  (lower-case hex), so the settings default, the stored string and the palette are the same value
  rather than three spellings of it.
  `color_for` keeps its own last-resort palette for a caller that passes none at all, which is the
  seam `test_the_renderers_still_supply_a_palette_that_is_passed_none` guards — reading an empty
  sequence as "a palette of zero colours" is what once divided by zero there, and because it blew up
  inside the highlighter's recompute — *before* `rehighlight()` — the input kept the **previous**
  text's formats: left brackets underlined as unmatched, right ones bare, and every later refresh
  (typing, pasting, a theme switch) dying the same way. `to_rich_text` was a live trap too: it is
  what the History cards use, and it asks the same function.
- **The input's surface is the family's too.** `code_style.surface(family, dark)` answers
  `(background, ink)` — the theme's `editor.background` and `editor.foreground` — and
  `settingsVM.codeSurface(dark)` hands QML the `{background, ink}` map the page binds to.
  `qml/components/CodeSurface.qml` replaces the text area's `background:` (RinUI's chrome redrawn in
  that colour: rounded to `buttonRadius`, bordered, accent underline while focused, clipped to the
  rounding through an OpacityMask). The whole dressing — font, surface, ink, placeholder colour, and
  for the area the highlighter on its own document — is `qml/components/CodeField.qml` (a
  `TextField`; nothing highlights a name) and `qml/components/CodeArea.qml` (a `TextArea`; a
  `TextField` has no `textDocument` to attach a highlighter to). Both pages build their code inputs
  from those two, and the page paints the control's `color` with the ink so text
  the palette leaves unpainted stays legible on it — with the prefix-matching fix above, the only
  kind any family leaves unpainted is Catppuccin's `invalid`. The **placeholder** is the theme's too:
  `input.placeholderForeground` where the theme names one (Solarized's carry an
  alpha), and otherwise VSCode's own derivation of it — `transparent(foreground,
  0.5)`, `0.7` in high contrast, with VSCode's default `foreground` when the theme
  leaves that unset as well (Atom One and High Contrast do). The extractor resolves
  that alpha against the background, because these inputs have exactly one surface;
  it also keeps `#RRGGBBAA` out of QML, where eight digits would mean *AARRGGBB*.
  A family that names no background gets no placeholder either — its surface is not
  the theme's, so neither is what is written faintly on it.
  **Only the code inputs get it** — the Code box, the Assign value
  and the Assign *name* field, each by replacing its own `background:` (RinUI's `TextArea` and
  `TextField` carry the same chrome; `contentItem` is the one a `TextField` will not give up —
  `background` it will). An editor differs from its panels, so the operator dropdown, the result
  line, the history cards and the tables keep the UI theme. The name field takes the ink too: it is
  plain text — nothing highlights a name — but it sits on the same surface as the expressions beside
  it, so it reads in the same colour. The inner area's
  background has to be nulled, or RinUI's opaque `controlColor` covers the replacement. An empty
  value is "no opinion" — High Contrast Light states neither colour — and the UI theme's own colours
  stand in, the same rule the bracket palette follows.
  Verified from the rendered pixels: Solarized on a dark UI gives the box `#002b36` with `#839496`
  text and `#cdcdcd` brackets, and on a light UI `#fdf6e3` (its cream) with the rainbow brackets,
  since that half states no `editorBracketHighlight` (which now means it follows VS Code's
  registered bracket defaults — see the bracket bullet above).
- **Cost**: the whole document is re-scanned and rehighlighted on every change, because pairing
  spans lines. Fine for an input of a few hundred characters; do **not** attach it to the Log
  (appended to constantly, grows without bound) or to anything long that changes often. Markup for a
  read-only display belongs in the entry's own data, computed once — never inside `data()`, which
  runs on every repaint.

## Log

The Log page shows one stream, arriving from two directions, and it is the app's only window into
its own health.

**Into the page: `logging` is the transport, the viewmodel the sink.** `python/log_capture.py`
installs one handler on the **root logger** and hands every record to `LogViewModel`; Qt's messages
are re-emitted as records on the `Qt` logger (so both streams share one formatting and one
destination), an uncaught exception is an `ERROR` record on `Python`, and `logging.captureWarnings`
turns `warnings.warn` into `py.warnings` records. Three reasons this is the shape:

* **RinUI 0.5 logs through `logging`** (`RinUI.core.logger`, silent until a handler is attached), and
  the root handler is what makes its warnings reach the page. Libraries that log (ziamath,
  fontTools, SymPy) come along for free.
* `logging` levels map onto the page's four levels in one place; the app's own **events** keep using
  `LogViewModel.add_info/add_warning/add_error` with their explicit source names — those are user-visible
  domain events, not diagnostics, and must not depend on logger configuration.
* A record can be emitted from any thread (Qt calls its message handler from the QML compilation
  thread too). The handler therefore **queues** `LogViewModel.add_record` onto the GUI thread with
  `QMetaObject.invokeMethod(…, Qt.QueuedConnection)`, which is also why it never re-enters the Qt
  handler.

  A module that needs diagnostics should use `logging.getLogger(__name__)`: the root logger stays at
  its default `WARNING`, so warnings and errors land in the page and info/debug stay quiet unless
  that logger is raised. Do not call `RinUI.core.logger.configure_logging` — it sets
  `propagate = False` on the `RinUI` logger and would cut RinUI out of this sink.

Two details are load-bearing. **One RinUI record is dropped**: RinUI logs each QML warning itself as
`QML: …`, and the same warning also arrives through Qt, so the bridge filters the `QML:` copy — one
warning, one line. And the `Qt` logger is pinned to `DEBUG`, because Qt decides what is worth
reporting and its info/debug messages were visible before the bridge existed.

The warning capture earns its place the hard way: a library that catches its own exception and warns —
`latex_to_svg` does exactly that when ziamath cannot typeset a source — is otherwise invisible in a
frozen build, which is how a broken LaTeX renderer shipped in 0.5.1 looking like a blank result pane
and nothing else. Before it, Qt's warnings went to a console a packaged build does not have
(`--windows-console-mode=disable` leaves `sys.stdout` as `None`), and an uncaught exception went
nowhere the user could look. What that stream carries is not academic: RinUI emits
`ScrollableTextArea.qml:20 … ReferenceError: defaultHeight is not defined` when the Log page
builds, and `Dialog.qml:22/24 … TypeError: Cannot read property 'width'/'height' of null` — all of them
visible in the page now, invisible before.

**And it has to survive shutdown.** Qt keeps printing while the interpreter tears its modules down —
RinUI's native event filter is still running when `__moduleShutdown` reaches it — and the log
viewmodel is destroyed in the same sweep. A message handled at that point was routed into that
deleted QObject, and the `RuntimeError` came back out *through Qt's own event filter*, which reports
it as a nest of "Error calling Python override" frames; on Python 3.14 the whole wall is printed
where earlier interpreters showed nothing at all. Two things close it: `aboutToQuit` detaches the
bridge (removes the logging handler, `qInstallMessageHandler(None)`, stops warning capture, restores
the previous excepthook — so anything later is ordinary output, not the app's to route), and every
entry point drops whatever raises underneath it. The pages guard the same moment on their side (`vm ? vm.highlightedElided(…)
: ""`): Qt evaluates a binding once more while the context properties are being torn down, and
without the guard the last evaluation raises "of null" out of a deleted QML object.
A throwaway probe reproduces the whole thing — it runs the composition root, quits, and prints
whatever comes out of shutdown (smoke scripts are not kept in git).

**Everything also goes to the terminal**, through `LogViewModel.entryAdded` — one signal, so the page
and the terminal cannot drift apart. Levels are routed: DEBUG/INFO to stdout, WARNING/ERROR to
stderr, written through `sys.__stdout__`/`sys.__stderr__` (the streams the interpreter started with)
and flushed, because a redirected stream is block-buffered and a developer watching a file wants the
line now. This is deliberate and it is what the earlier version of this file refused to do: without
it, a headless run — or any run where nobody is looking at the window — leaves every message in a
page nobody can read, and the app's own probes (a temporary `print`) simply vanish. The excepthook
therefore no longer chains to Python's own: the entry *is* the traceback, and mirroring it prints it
once.

**Entries.** Consecutive identical entries collapse into one line with an `(xN)` count (that RinUI
warning arrives once per instantiation), and the list is capped at `MAX_ENTRIES = 1000`.

**Rich rendering is batched and page-owned.** Appending a new unique entry extends the plain and
rich strings in place; a repeat marks the tail dirty. The two property signals are coalesced through
a 16 ms single-shot timer, so a page-construction burst (Settings alone emits dozens of RinUI/Qt
warnings) produces one `TextEdit` layout instead of one per message. `LogViewModel.setDisplayActive()`
is driven by `LogPage.visible`: while the page is away, new entries still extend `formattedLogs`
(for Copy log) but the rich text is neither rebuilt nor signalled. Activating the page renders it
once. This is what removed the long-standing "Log → Settings blocks" delay — with a full 1000-entry
log, Settings page build measured the same as with an empty log; the remaining ~0.44 s is the first
Settings build itself (font scan + QML warm-up), not the log.

**Colours come from QML**, not from Python: they are RinUI's status roles — `systemAttentionColor`
for INFO, `systemCautionColor` for WARNING, `systemCriticalColor` for ERROR, `textTertialyColor` for
DEBUG — and the theme lives on that side. `MainWindow.qml` pushes them with `logVM.colors = {…}`,
and it has to convert on the way: a `color` handed to Python arrives as a `QColor` whose `str()` is
`PySide6.QtGui.QColor.fromRgbF(…)`, which Qt's rich-text parser rejects with `Unknown color name`.
The values are composited over the page background (theme roles are translucent) and emitted as
opaque `#rrggbb`.

**The page** (`qml/pages/LogPage.qml`) is a borderless `Flickable` + read-only rich `TextEdit`,
deliberately not a `ScrollView` — see the trap below. The `TextEdit` is sized to its
`contentHeight`, so it never scrolls itself and touch drags stay with the Flickable;
`selectByMouse` is the mouse-only drag-selection path, while touch selection is Qt's long-press;
`selectionColor` comes from the theme accent because a bare `TextEdit` has no Control palette.
The toolbar carries **Select all**, **Copy selection** (`TextEdit.copy`, so the selection survives
focus leaving via `persistentSelection`) and **Copy log**; the first two are the touch-safe path
when a precise long-press is awkward. It follows the tail unless the reader has scrolled away, and it
distinguishes "not laid out yet" from "scrolled up"; conflating the two is what left the page
opening on its oldest line. Its header is the two-part arrangement the Microsoft Store uses — the
title, the actions and the bar in `qml/components/PageHeader.qml`, the inline row in
`PageHeaderRow.qml`, and both assembled for every page by `PageScaffold.qml`; the scroll bar is not
part of this at all — it belongs to the body, which attaches RinUI's (see the trap above). The title
is content — the first thing in the column, on the
ordinary page background — and scrolls away with everything else, while the *actions* are not
content. There is exactly one copy of the actions, owned by that component, and they travel: their
`y` tracks the inline row up the page and stops, centred, at the bar's resting place, so they ride
the content and then stick under a rounded acrylic bar. (One copy is also what stops a
scrolled-away set from still being clickable, which a second, hidden instance would be.) The bar's
backdrop floats up from 10px below while fading in, and carries the page's own title as it does.

## Settings & config

- One YAML file, written **only** by `SettingsViewModel` (invariant 8). The schema, defaults and
  validation live in `python/settings.py` (`DEFAULTS`): unknown keys survive a rewrite, invalid
  values fall back or clamp, writes are atomic (temp file + `os.replace`), and a read-only location
  degrades to in-memory values with a warning the page displays. Keys:
  `appearance.theme|language|backdrop|accent|accent_mode|accent_shading|accent_os_shading`,
  `workspace.code_theme|bracket_mode|bracket_colors|code_family|code_size|keyboard_family|keyboard_size|latex_font|latex_size|keyboard_layout|zen_fullscreen|input_width|result_share|keyboard_collapsed|variables_sidebar_open|variables_sidebar_width`,
  `parser.factorial_notation|split_symbols|implicit_multiplication|convert_xor|implicit_application|function_exponentiation`,
  `window.remember|width|height|x|y|maximized`. The page groups them under the subtitles
  **Language / Interface / Workspace / Calculation / Settings file / About**, and a group is its
  section's: the code theme and the bracket colours moved into `workspace` when their rows moved
  out of Interface (they had lived in `appearance`). The parser toggles are booleans; a missing
  key takes the historical default, and a non-bool is coerced at the store boundary.
- **The workspace-layout reset is deliberately scoped.** `SettingsViewModel.resetWorkspaceLayout()`
  writes only `input_width`, `result_share`, `keyboard_collapsed`,
  `variables_sidebar_open`, and `variables_sidebar_width` back to their defaults; code theme,
  fonts, keyboard layout, watermark, Zen and window geometry are untouched. The Workspace card
  says that in its description. The separate window reset is now titled **Reset window geometry**
  (it only forgets the saved window rect), so the two reset actions cannot be confused.
- **The size spin boxes are live, but their file write and their re-render are coalesced.** The
  three sizes go through `SettingsStore.stage` (validated, in memory) and `SettingsViewModel._stage_size`:
  the first change of a burst is saved at once (a single setter still lands on disk immediately),
  steps inside the 300 ms cooldown are saved once at its end, and `aboutToQuit` flushes. The
  `LatexStyle` object moves immediately, but the result/history artwork re-renders on the first
  change and once when the burst ends (`MainViewModel._on_fonts_changed` / `_flush_latex_style`,
  180 ms) — a code-font change returns `False` and re-renders nothing, because no formula uses that
  face. A drag therefore no longer dumps YAML and redraws every surface per step, while
  `settingsVM.latexSize` etc. still read live. Layout follows RinUI's own gallery
  (`examples/pages/Settings.qml`): a section is a `ColumnLayout { spacing: 3 }` holding a
  **`Typography.BodyStrong`** subtitle and then one card per row, and the sections are separated by
  the outer column's spacing. **Each section is its own component**
  (`qml/components/Settings{Interface,Workspace,Parser,Language,File,About}Section.qml`), which is all the
  page ever was: it keeps the frame (`PageBody` + `PageScaffold`) and the order, and a section keeps
  its own state — the label/value pairs its combos pass their index through, `indexOf` (three lines,
  and the one duplication left: Interface and Workspace each have a copy) and its own dialog (the
  font refusal lives with the LaTeX row, the reset confirmation with the row that opens it). The
  code-theme family list moved into the Workspace section with everything else, which is why
  `test_the_settings_page_offers_exactly_the_families_the_data_has` reads *that* file.
  **The bar's label sticks to the section.** `PageHeader` takes `sections` (the page's section
  items, each exposing `sectionTitle` and `subtitleOffset` — where its subtitle sits inside the
  scrolling column). It shows the *last* section whose subtitle has reached the bar's bottom edge,
  and the page title before the first one does; when the label changes, the outgoing one leaves
  in the reader's scroll direction and the incoming one arrives from the opposite side — scrolling
  down sends it up and brings the new title in from below; scrolling up sends it down and brings
  the new title in from above. `PageHeader.scrollDirection` is taken from `contentY` changes and
  captured in `swapDirection` when a swap starts, so further scrolling cannot reverse it midway.
  This announces each section at the top instead of leaving the page title stuck there. The
  arithmetic is in
  *content* coordinates (`inset + section.y + subtitleOffset - contentY`), never `mapToItem`: the
  snapshot problem in the `barShown` note above applies here too. Two layout traps cost a round of
  debugging here: (a) reading `titleLabel.implicitWidth` for the slot's maximum width self-locks at
  the clamped width (a label that starts empty stays a few pixels wide), so the measurement comes
  from a hidden `titleMeasure` that is never width-constrained; (b) a bare `Item` in the row
  reports `implicitWidth == 0`, so a page *with* actions (Log's `CommandBar`) let the actions claim
  all the slack and squeezed the title to nothing — the slot must also set
  `Layout.preferredWidth: titleMeasure.implicitWidth`.
  The Workspace rows read top-down as *colour the code → the faces → the empty result → the
  window*: code theme, bracket colouring, indent rainbow, code font, custom keyboard, keyboard
  font, LaTeX font, empty-result watermark, full screen in Zen. Indent rainbow is a
  `SettingCard` + `Switch`, the same shape as Full screen in Zen, not a `CheckboxSettingRow`. The watermark row is the one expander whose header
  control is the *kind* (icon / random maths) and whose body is the random pool: a `TextArea` of one
  LaTeX snippet per line in the code font, committed on focus loss / destruction (every commit
  re-rolls and redraws the watermark, so per keystroke would be wasteful). Blank lines are dropped
  by the store; an empty list restores the shipped pool.
  Subtitle size is the gallery's, not a guess — `BodyStrong` renders at
  the theme's `bodyStrongSize` (14 pt, weight 600), i.e. *the same size as a card title but bolder*;
  `Typography.Subtitle` (20 pt) is one size too large and reads as a second page heading. Most rows
  are `SettingCard`s; a `SettingExpander` is used for a list (the code theme and Calculation) or
  where a row carries a second row of its own (accent and About groups). The code theme's body is
  a `RadioSettingGroup` of `RadioSettingRow`s, one per family. The Calculation section is the one
  *multi-choice* list: one `ExpanderRow` whose header reports `%1 of %2 enabled` and whose body is a
  `CheckboxSettingGroup` of six `CheckboxSettingRow`s, one per independent parser transformation.
  They are checkboxes rather than radios because turning on implicit multiplication must not turn
  off caret-as-power; the rows still use the same title/hint column as the radio list.
  `load()` migrates both older shapes of the keys the Workspace group owns: `workspace.*` was
  `fonts.*` (and `latex_size` before that `rendering.latex_size`), and
  the code theme and the bracket colours were `appearance.*`. A key the new group already has wins,
  and the nearer of the two old homes wins when a file has both — `SettingsStore._migrate_workspace`.
  `version` (2 now) is a marker the store writes and never reads.
- **Language**: `appearance.language` defaults to `system` and is resolved through
  `QLocale.system()`; an explicit code selects `i18n/symplify_<code>.qm`. `SettingsViewModel`
  installs/removes the QTranslator and `main.py` calls `window.engine.retranslate()` on
  `languageChanged`, because QML does not re-evaluate existing `qsTr` bindings on its own.
  The picker (`SettingsLanguageSection.qml`) is a `ListModel` updated in place, **not a JS array**:
  its label contains `qsTr`, so an array bound in QML is rebuilt by `engine.retranslate()`, and
  assigning a new model resets `currentIndex` to 0 — the selection snapped back to "System default"
  after every switch until the page was rebuilt. Its system row reads
  `System default (<native name>)` (`settingsVM.systemLanguageName`, resolved from
  `QLocale.system()`), so the row says what picking it will do; only the label is translated — the
  language name stays native, like every other row. The
  source template is `i18n/symplify.ts`; translators edit it in Qt Linguist and run
  `uv run python scripts/update_translations.py` (`pyside6-lupdate` + `pyside6-lrelease`).
  To start a language:
  `uv run pyside6-lupdate qml -extensions qml -target-language zh_Hans -ts i18n/symplify_zh_Hans.ts`,
  then open that file in `pyside6-linguist`. `i18n/*.qm` is generated/ignored;
  `scripts/build_windows.py` compiles every `symplify_*.ts` before Nuitka and includes the directory. There is
  **no runtime .ts compiler, bundled lrelease, or .qm cache** — user-contributed translations are
  compiled at build time, not by the app. QML strings are extracted today; Python-side user-facing
  strings still need `tr()` before they can be translated. **A reserved-name warning is derived from
  the name, not the persisted sentence**: `python/names.reserved_name_kind` (zero Qt/SymPy) answers
  `builtin`/`plotting`, and `python/viewmodel/warnings.py` translates the matching template with
  `QCoreApplication.translate("WarningDialog", …)`. The Store's `warning` string is only a legacy
  fallback, so changing the source sentence cannot orphan old entries. The `qsTr` sources are
  unused properties in `WarningDialog.qml` because `update_translations.py` runs lupdate over
  **QML only**; keep them there, or lupdate will mark the catalogue entries obsolete.
  **English copy can be centralized optionally**: create `i18n/symplify_en.ts` with
  `-target-language en` and edit its `<translation>` values; the loader now installs
  `symplify_en.qm` for `en`/system-English too. The QML `qsTr` sources remain the canonical
  fallback and still have to be updated when the meaning changes; `lupdate` marks the old English
  translation obsolete otherwise. Catalogue lookup tries the exact code, a
  Chinese script mapping (`zh_CN`/`zh_SG` → `zh_Hans`, `zh_TW`/`zh_HK`/`zh_MO`
  → `zh_Hant`), then the language part; non-Chinese languages may use a single
  same-language file. Hans and Hant never fall back to each other. If a
  Traditional catalogue does not exist, a Traditional OS gets the source
  language rather than Simplified Chinese; the user can still select 简体中文.
  **Completeness is part of the contract.** Every catalogue is expected to leave `lrelease` with
  zero unfinished entries — it prints `N translation(s) (M finished and K unfinished)` per file, and
  `K` is the number to drive to 0. Undo/Redo once sat `type="unfinished"` with their text already
  filled; the flag is what `lrelease` counts, so clearing it belongs to any localisation pass.
  Label arrays are the usual leak: `backdropLabels` was a plain `["Mica", …]` array and never
  translated (the row showed English "None" in a Chinese UI); the labels now sit inline as
  `qsTr(...)` next to the stable value tokens, like Theme mode.
  **RinUI's own strings are ours, not its files.** Its control tooltips and
  component labels are `qsTr` strings, but the library only *ships*
  `en_US`/`zh_CN` catalogues and never installs them. Loading those would give
  `zh_Hant` users English (there is no Traditional catalogue) and tie us to its
  package layout, so `i18n/rinui_<code>.ts` are **hand-maintained fragments**
  covering the contexts this UI actually displays: `CtrlBtn` (window-control
  tooltips), `ColorPicker` (the accent flyout), `NavigationBar`, `Switch`,
  `InfoBar` and `TextInputMenu` (the code fields' context menu). They are
  compiled to `rinui_<code>.qm` by `scripts/update_translations.py` (lrelease
  only — lupdate would mark every entry obsolete because the sources live in
  RinUI) and selected by the same script/region lookup as the app catalogues,
  under the `rinui` prefix. `SettingsViewModel._apply_rinui_language` installs
  and swaps them with the language; a string a fragment does not cover falls back
  to RinUI's English source, so degradation is per string and the app reads no
  RinUI file at runtime. `RinUITranslator` is deliberately **not** used: it only
  loads those two shipped files and calls `QLocale.setDefault()` as a side effect,
  which would fight our own locale resolution.
  One caveat: `CtrlBtn` hard-codes its tooltip by *mode*, so the full-screen
  strip's restore button reads "Maximize"/“最大化” even though it leaves
  fullscreen; fixing that needs an upstream `CtrlBtn` change or a local cell.
- **Location**: `<root>/data/config.yaml` when a `data` folder sits next to the app (portable mode;
  `root` is the exe directory when frozen and the repository root in dev), otherwise the OS
  convention — `%APPDATA%\Symplify\` (Windows, falls back to `%LOCALAPPDATA%`),
  `$XDG_CONFIG_HOME/symplify/` (Linux, falls back to `~/.config/symplify/`),
  `~/Library/Application Support/Symplify/` (macOS). The settings page shows the resolved path and
  mode, and clicking that row opens the folder. The **portable download is what ships that empty
  `data/`** and the installer is what must not (see the packaging bullets under Versioning) — this
  one `is_dir()` test is the whole of the switch.
- **Custom keyboards live in `<config dir>/keyboards/`**, beside `config.yaml`
  (`workspace.keyboard_layout` stores a bare filename; `""` is the shipped layout).
  `SettingsViewModel.newKeyboardLayout(name, source)` copies the selected source
  (the packaged default or a file already in the folder) under the user's name
  and selects it; the Workspace row's plus opens a Flyout with a suggested
  `myboard-N` name (the variable counter rule) and a source combo, and does not
  steal focus into the name field. The refresh button beside it re-lists the
  folder and asks `MainViewModel.reloadKeyboardLayouts()` to re-read the active
  file. `openKeyboardFolder()` backs the full-row Open directory card.
  `MainViewModel.keyboardTabs` reloads when the setting changes, and `KeyboardPanel`
  binds to that property (the old `keyboardTabs` context property is gone, so the
  binding is live). The default is **not** duplicated in Python: one YAML file stays
  canonical, and `new_keyboard_file()` validates it before writing. A selected file
  that is missing or malformed falls back to the shipped default; only a damaged
  installation reaches the numeric keypad. `load_keyboard_layout()` returns the
  fallback message; `MainViewModel.keyboardLoadError` publishes it once to the
  `LogViewModel`, the MainWindow message dialog, and a yellow warning icon to the
  left of the Settings selector (tooltip carries the text; no red caption).
  `SettingsViewModel` lists the folder afresh for the Workspace row's combo box,
  so a new copy appears immediately.
- Appearance is applied through RinUI's `ThemeManager` (the QML `Theme` singleton wraps it), injected
  before the window exists so the first frame is already themed. Theme and backdrop apply fine
  through the Python slots.
- **The accent has three modes, and the mode — not the stored colour — decides what is applied**
  (`appearance.accent_mode`): `default` is RinUI's own `#605ed2` (also `DEFAULTS["appearance"]["accent"]`),
  `system` is `QPalette.Highlight` (the OS accent colour), `custom` is the picked
  `appearance.accent`. `SettingsViewModel` resolves the mode: `accent` is a **read-only** property
  returning the colour in effect, `customAccent` is the stored pick, and `accentChanged` announces
  the result. Consequences worth keeping:
  - RinUI's Python `set_theme_color` only persists the value; what re-colours the controls is
    `Utils.primaryColor`, which its QML `Theme.setThemeColor` sets as well. So **only QML applies
    the accent**, and `MainWindow.qml` is its **single owner** (`applyAccent()`): the window
    outlives the pages, and applying it has to happen at startup, on every change, *and* after every
    theme switch, which a page cannot do. Pages must not touch it. **A mode switch is a change**:
    `_set_accent_mode` emits `accentChanged` itself (the picker is not the only producer), and
    `MainWindow.onAccentChanged` also calls `applyLogColors()` — the log's info colour is pushed
    into the viewmodel, not bound to `systemAttentionColor`.
  - **The accent's variants are the shades Windows itself derives** (`python/accent.py`, ported
    from `windowsthemefinetuner`, the author's own reconstruction of that behaviour — the full
    484-vector corpus and live comparator live there; `tests/golden_accent_palettes.json` is the
    63-vector sample this suite checks offline. The behaviour was characterised observationally
    through the shell's accent preference and the ramp it publishes in
    `HKCU\...\Explorer\Accent!AccentPalette`; **no Microsoft source code, binary or resource is
    reproduced or redistributed**. The arithmetic is published standards — sRGB per IEC 61966-2-1,
    CIELAB per CIE 15 under D65 — plus numeric parameters that are observed interface behaviour).
    Windows turns the accent into a
    seven-entry ramp — `light3 … light1`, the accent, `dark1 … dark3` — and paints **light mode with
    `dark1`, dark mode with `light2`**, so the shape is still "darker on light, lighter on dark" but
    the values are the shell's own rather than an approximation.
    Two pipelines exist and the shell picks per colour: **Lab** where `HSL L` is inside `0.25..0.75`
    and saturation at least `0.15` (`L*` clamped into `49..50` for the base, three sRGB lerps up to
    the `L* = 100` anchor and three down to `L* = 0`, each rebuilt through HSL with the base's
    saturation as a floor), **HSL** otherwise (hue and saturation verbatim, `L` moved by
    `0.68 / 0.40 / 0.20` of its distance from mid-grey). **The two paths quantise differently** —
    the Lab path rounds halves up, the HSL path truncates — and that is the shell's behaviour, not a
    tidy-up waiting to happen: truncating reproduces 99 of its 161 recorded HSL ramps, rounding 88.
    Fidelity as measured in the reference project: the Lab path byte-exact (624/624 live), the HSL
    path within one unit, and roughly one channel in 1700 lands within an ulp of a `.5` boundary —
    which is why the vector test carries a one-unit budget for the Lab path instead of plain
    equality, and a hard `<= 1` for the HSL path.
    This replaces a port of I-Synergy's `ThemeColorCalculator`: its 25% blend towards black or white
    scored a **combined CIE-Lab distance of 51.7** against Windows over two accents, and the
    observations that killed it are now the description of the real rule — Windows **preserves HSL
    saturation exactly** (teal `59.6 → 59.6`) where a blend towards white desaturates it (33.1),
    and its dark accent sits at a fixed lightness (`(max+min)/2 ≈ 65%`).
  - **What `accentForScheme(dark)` applies**, with shading on:

    | mode | accent |
    |---|---|
    | `default`, `custom` | the ramp's shade for that scheme — light takes `dark1`, dark `light2` |
    | `system`, Windows | **the OS's own accent for that scheme**, straight from the palette |
    | `system`, elsewhere | the same ramp, like the other modes |

    With shading off every mode uses its base verbatim in both schemes. The bases are:

    | mode | base |
    |---|---|
    | `system` | the OS *base* accent |
    | `custom` | the stored colour |
    | `default` | RinUI's own `#605ed2` |
  - **`system` can use the OS's tuned accents on Windows, and that is an option**
    (`appearance.accent_os_shading`, default on). Our derivation reproduces them to within the
    measured tolerance, and Windows is still the authority on its own ramp — it is the thing that
    wrote the values — so the shell's own wins when that option is on. `_system_scheme_accent` is gated on `sys.platform == "win32"` rather than on
    "the palette provided something": elsewhere the palette's accent is not scheme-specific, or is
    not the user's theme colour at all. `default`/`custom` always blend — those are colours the OS
    knows nothing about. Three properties drive the settings row and are worth keeping in step:
    `accentOsShadingSupported` (this platform has OS accents at all — the row is **hidden**
    elsewhere, since it could never be turned on), `accentOsShadingAvailable` (it would take effect
    *now*: Windows **and** the system accent **and** shading on **and** both OS values captured —
    the row is disabled otherwise, and its description states the condition rather than leaving a
    dead switch looking broken), and `accentOsShading` itself (the stored preference, independent of
    availability).
  - **The `system` base is the OS *base* accent, not a scheme's variant** — deriving both variants
    from a colour already tuned for a scheme would tune it twice. `QPalette.Highlight` under the
    **dark** scheme is the base: verified against the OS on two accents, where it matched
    `DWM\AccentColor` (`0xAABBGGRR`) and differed from `Accent`, which carries the per-scheme value
    (`#1d6978` light / `#71d4db` dark for a teal base; `#0067c0` / `#4cc2ff` for blue).
    `_capture_system_accents()` reads all three values once at construction (dark scheme for
    `base` + `dark`, light scheme for `light`), then restores the scheme; it runs before the QML tree
    is loaded, so those switches are never visible.
    Falls back to the live palette when the platform cannot switch schemes, and to RinUI's colour
    when there is no palette at all (headless tests). `Explorer\Accent\AccentPalette` is *not* a
    source for the *app*: it is where the shell keeps the ramp, and the reference project reads it
    to record vectors, but this app reads Qt's palette instead — the model layer takes no Win32
    dependency for a value Qt already exposes, and the two entries the schemes paint with agree
    either way. (An earlier round here called that registry key unusable outright; it holds eight
    quads of which the last is unrelated to the ramp, and the shell only rewrites it when the accent
    changes — read without setting one first, it says nothing about the accent in front of you.)
  - **A note on the ramp's own numbers**, since they are easy to over-read: the pipeline choice is
    per colour, so a colour already outside the lightness window (white, black, a near-neutral) is
    clamped into it first and neither of its shades can come back unchanged — `#ffffff` yields
    `#b2b2b2` / `#d8d8d8`. And a colour the OS itself already tuned is not a reproduction target:
    pushing `#0078d4` through the derivation gives `#005fb7` / `#60cdff`, one step further down the
    same ramp, because that colour is itself a derived shade rather than a base accent. The recorded
    vectors (`tests/golden_accent_palettes.json`) are what the port is held to, not remembered pairs.
  - **That capture is re-entrant**: `setColorScheme` itself emits `paletteChanged`, which is what
    calls it back, so `_capturing_accents` guards it. `_on_palette_changed` re-captures (the OS
    accent can change at any time) and then emits `accentChanged`.
  - `appearance.accent_shading` (default **on**) is the switch, and it lives as a row *inside* the
    accent `SettingExpander` (`Shade per theme`, no icon) rather than as a card of its own: it only
    affects the accent. The row below it is the OS-finetuning option described above. Its setter emits `accentChanged` as well as `changed`, because turning it off
    changes the applied colour — that is what makes the window re-apply without a theme switch.
  - **Never ask an opt-out whether the option it opts out of is available.** `accentOsShadingAvailable`
    (which is the settings row's `enabled`) first asked `_system_scheme_accent` whether the OS had
    reported both accents — but that method answers `""` while `appearance.accent_os_shading` is
    *off*, since it is exactly where the opt-out lives. Availability therefore depended on the switch
    already being on: turning `Use Windows accent finetuning` off disabled its own row, and the
    option was one-way (the row read `enabled=false`, so a click on the disabled switch did nothing
    and there was no way back on). It reads the captured values off `_system_accents` directly now.
    The three stated conditions — Windows, `system` accent, shading on — plus "Windows reported both
    accents at startup" are what enable the row; the test walks the round trip, because the failure
    mode is invisible to a test that only checks the conditions with the option left on.
  - **The picked colour is written lazily.** A `ColorPicker` drag emits a change per mouse move, so
    `_set_custom_accent` stores the value in `_pending_accent` and restarts a 400 ms timer instead of
    writing the config each time; `_get_custom_accent` returns the pending value first, because
    reading straight from the store would show the last *persisted* colour and the swatch would snap
    back mid-drag. The accent still applies live — only the disk write waits. `_flush_pending_accent`
    is idempotent and runs on the timer. (A `QTimer` does not activate without an application, so the
    unit test asserts the pending value and calls the flush directly; that the timer really fires and
    coalesces is verified in the app — five rapid changes produced exactly one write.)
  - **The palette has exactly one consumer: the preview strip on the settings page.** RinUI exposes
    no accent-shade roles at all (no `Light1`/`Dark1` in either theme) and its controls draw
    hover/pressed states with `opacity` (`0.875` hover, `0.65`/`0.7` pressed on `Button`), so
    nothing else could read the variants. `accentPreview` hands the row either the trio (shading on
    — the OS's own light/base/dark in `system` mode on Windows, our blended trio otherwise) or the
    single flat colour (off) — which is precisely what the switch changes — and it
    follows the accent *in use*, not the stored custom colour the picker beside it edits.
  - The **preview strip** is **one fixed 84×26 rounded rectangle** beside the picker button, and
    deliberately **not a control**: no `TapHandler`, no tooltip. With shading on it is drawn as three
    segments, with shading off as a single field — the `Repeater` gives each segment `width / count`
    and rounds only the *outer* corners (`topLeftRadius` …), leaving the inner ones square so the
    segments read as one shape rather than three chips; the outline is a transparent `Rectangle` on
    top. Tokens rather than literals: `appearance.buttonRadius` (5) and `appearance.borderWidth` (1)
    with `controlBorderAccentColor`, so it reads as the surface of an accent-styled `Button`
    (`Button { highlighted: true }` in RinUI's gallery, the "Accent Style Button"). Per-corner radii
    need Qt 6.7+; they are also what avoids a `layer`/`OpacityMask` mask, which the HiDPI note warns
    about.
  - **The colour picker keeps its flyout but wears an icon.** `DropDownColorPicker` is wanted — it
    accepts any colour, which a preset list cannot — but its stock button draws the colour *inside
    itself*, so in the other accent modes (where it is disabled) the face would dim and recolour the
    very thing being previewed. Overriding its `contentItem` with an `Icon` keeps the flyout and the
    `color` aliases while leaving the colour to the strip beside it. Its `implicitWidth` binding reads
    an id inside that replaced contentItem, so the instance sets `implicitWidth` explicitly.
- The settings page's content lives in `PageBody` (a `Flickable` with an AsNeeded attached scroll
  bar) because the page is taller than a short window. Keep new rows inside that content column —
  giving the content `anchors.fill: parent` again would silently disable scrolling, and the numbers
  to watch are `contentHeight` vs the viewport height. `PageBody` lays the content at the
  scaffold's `contentInset` (`Spacing.content`, 16) while the title bar keeps `Spacing.header` (24);
  the bar hugs the body's right edge, so do not put margins on the Flickable — margins there strand
  the bar in the page gutter instead. `contentHeight` carries one extra inset
  (`+ frame.inset * 2`) so the last card clears the bottom edge. **The inset is read back, not
  restated**: every page used to write `x: 24` / `y: 24` / `width: scroll.width - 48` by hand next
  to the `inset` it passed the scaffold, so moving an inset meant finding four or five literals —
  and Variables, whose body used to be 12, had its own set. That arithmetic now lives in
  `qml/components/PageBody.qml`, which takes the scaffold (`frame:`) and reads `contentInset` off
  it, so a page cannot disagree with the frame it hands the title bar to; the page's own content is
  one child of the body's inset box. A page that maps something's `y` into the viewport (History's
  cards, the Variables table's rows) asks `contentBox.y` for the content's origin in the scroller
  rather than restating the inset — the Variables `reveal` used to leave it out and scrolled one
  row 12px short, where History had always counted it. The section subtitles add the
  `header - content` difference back as their own left margin, so a settings heading still lines up
  with the page title while the cards use the wider content area.
- **The Workspace group** (`workspace.*`) is what the section of the same name owns — how code is
  coloured, how brackets are coloured, the three faces, and whether Zen mode enters full screen.
  The faces, all applied live:
  - **Code** (`code_family`/`code_size`): the expression surfaces — the calculator's two inputs
    and its outcome line, the Variables table cells, the History card lines
    and the Log pane. Size defaults to 14.
  - **Keyboard** (`keyboard_family`/`keyboard_size`): the on-screen keys; 16 by default, because the
    math glyphs (∞ √ ∛ ≤ ≥) are the content there. A serif face is recommended and is the default:
    Cambria covers every glyph the shipped layout uses, where Georgia and Times New Roman lack `∛`.
  - **LaTeX** (`latex_font`/`latex_size`): rendered results. `latex_size` defaults to ziamath's own
    24 pt.
  - Each row is a **`SettingExpander`, not a `SettingCard`**: the size `SpinBox` sits in the header
    (compact, always visible, like the accent row's mode combo) and the family control lives in the
    collapsible body with the full card width — a preference list and a spinner side by side left the
    list showing only its tail. The body's `SettingItem` description also reports what the chain
    resolves to ("Starts with X, then N fallback(s)") and any glyph no family in it can draw, neither
    of which is visible from the candidate list.
- **A config that names a font ziamath cannot read still renders — and picking one is refused.** The
  dropdown's scan is cheap on purpose (`_math_families` asks whether a `MATH` table is *present*, a
  directory lookup `TTFont(lazy=True)` answers without parsing anything), so a font whose MATH table
  fontTools can find but ziafont cannot *read* is in the list: `UnifontEX-Regular·latin.ttf` reports
  coverage format 20 and ziafont's parser (`ziafont/tables.py:47`) knows 1 and 2, so it fails at
  layout time with `ValueError: Bad coverage table format 20`. Two defences, because the cost of
  proving it is a real layout:
  * **On selection** (`settingsVM.trySetLatexFont`, wired to the ComboBox's `onActivated`): the one
    font the user picked is trial-rendered (`fonts.math_font_typesets`), and a refusal leaves the
    setting untouched, puts the box back and opens a dialog naming the font. Keeping this out of the
    scan is why the dropdown still opens in ~0.3 s rather than ~1.3 s. A *successful* pick assigns
    `latexFont`, and that property's setter is what emits `changed` — the notify `MainViewModel`
    re-assembles the shared `LatexStyle` on, i.e. what actually re-renders every LaTeX surface and
    refreshes the row's own "In use: …". An emit inside `trySetLatexFont` (after its `return True`)
    never ran, so the family was persisted while every surface kept rendering the previous font until
    some unrelated setting moved: the emit belongs in the setter, where every writer gets it.
  * **On render** (`latex_to_svg`): a font that slips through anyway — an older config, a font that
    breaks after a system update — is retried without it, so the feature survives and the Log says
    which file and why.
- **Font fallback is a real Qt feature, and the app uses it — but not through QML's `font` group.**
  Qt resolves each character against an ordered family list (`QFont.setFamilies`), so a glyph the
  first face lacks is drawn from the next one that has it. Two consequences shape the code:
  - **QML cannot express that list.** Its `font` value type has only a single `family` (there is no
    `families`), and assigning `"Arial, NoSuchFont"` to `font.family` is treated as *one literal
    name* — it silently renders in the default font. So `SettingsViewModel` builds the font in
    Python and exposes it as a `QFont` property: pages bind `font: settingsVM.codeFont` /
    `settingsVM.keyboardFont` and get real per-character fallback. Verified by rasterising the same
    glyph two ways: `∛` under `["Consolas","Cambria"]` is pixel-identical to `["Cambria"]`, while
    `∞` (which Consolas has) stays Consolas.
  - **The row stores a preference list, and it is passed through in full.** `workspace.code_family` /
    `workspace.keyboard_family` are comma-separated; generic keywords (`serif`, `monospace`,
    `sans-serif`) are first expanded into real family names, because `"monospace"` is not something
    Qt can look up. Names are de-duplicated but never reordered or dropped: an uninstalled name is
    simply skipped during lookup, and an earlier face is *not* replaced by a later one that draws
    more — the list is the user's stated order.
  - **Coverage is reported per chain, not per family.** A glyph is only a problem when *no* family
    in the list can draw it, which is the case Qt cannot rescue; that is what
    `codeMissingGlyphs` / `keyboardMissingGlyphs` show, alongside `*FallbackCount` ("then 2
    fallbacks"). The measurement uses `QRawFont.glyphIndexesForString` (glyph 0 = `.notdef`), asked
    **once per family for the whole glyph set** — the per-family answer *is* that set's missing
    subset, so asking it one character at a time throws that away and rebuilds the `QRawFont` for
    every (family, character) pair. That is what the `lru_cache` on it is for, and what it cost:
    measured against the code chain (3 families, `CODE_GLYPHS`, i.e. 96 pairs) **216 ms** that way
    and **9 ms** batched, for a chain that reports nothing missing either way. The obvious
    `QFontMetrics.inFont()` is **unusable**: it answers `True` for every
    character of every family (Qt's substitution hides the gap), so it would report full coverage
    for a face that draws tofu. `python/fonts.py` holds only the *file-level* truth (fontTools, for
    ziamath); the Qt-side check lives in the viewmodel, keeping the model layer Qt-free.
  - **The Settings page's collapsible font/theme bodies are lazy-loaded.** The code-theme rows,
    code/keyboard font fields and LaTeX font dropdown live inside `Loader`s bound to their
    `ExpanderRow.expanded`; the MATH-font scan and glyph-coverage hints are therefore paid on the
    expand, not on page creation. Measured first build after this change: **~0.24 s** (was ~0.44 s
    with the same warm process); a second build is ~0.17 s. Per-property, first read in a fresh
    process: `codeMissingGlyphs` 216 ms (of which ~90 ms is the one-time `QFontDatabase.families()`
    population and ~125 ms the font builds), `mathFonts` 158 ms (the MATH-table scan, cached per
    process in `fonts.py`), `keyboardMissingGlyphs` 9 ms — later reads are ~0.003 ms because
    `label_glyphs()` caches by layout path, mtime and size (an edited layout or a different selected
    file changes the key and re-reads). `load_keyboard_tabs` itself still parses on a switch, but
    `MainViewModel.keyboardTabs` holds the active tabs. Those costs land when the corresponding row
    is opened.
  - **A font that claims coverage gets no fallback.** Qt falls back only when the earlier face
    *reports* it lacks the glyph. A broken or odd font can therefore defeat the chain: the installed
    `Fixedsys` is a bitmap face DirectWrite refuses to load (`CreateFontFaceFromHDC() failed`), yet
    Qt reports `QFontInfo(...).exactMatch() is True` and returns non-zero glyph indices for
    practically every character — so `Fixedsys, Cambria` renders in the mangled Fixedsys stand-in and
    never reaches Cambria, while `Consolas, Cambria` does fall back for `∛`. There is no reliable
    signal to detect this from the app side (the substitution looks successful), so the honest
    behaviour is to pass the list through and let Qt decide; the fix for such a case is to order the
    list differently (put the working font first) rather than to trust the first name.
  - `QFontInfo(font).exactMatch()` is False (and `family()` becomes the substitute, e.g. `Tahoma`)
    when Qt *cannot* resolve a family at all — the case that is detectable.
  - The required glyph set is **derived from the layout** (`keyboard_config.label_glyphs`) and from
    `fonts.CODE_GLYPHS`, so adding a key with a new glyph automatically adds it to the requirement.
  - `QFontDatabase.families()` **aborts the process** when there is no `QGuiApplication` (it does not
    raise), so the display-name resolution returns the first name unchanged when
    `QGuiApplication.instance()` is None — that is what keeps the settings viewmodel usable headless
    in tests. The coverage rules themselves need a real application, so they are tested in a
    subprocess.
- **Text cursors: the blocker is RinUI's `Expander`, not the controls.** Everything inside a
  `SettingExpander` shows an arrow no matter what the control does, because `Expander.qml` lays this
  over the whole expander:

  ```qml
  MouseArea { z: 999; anchors.fill: parent; enabled: !root.enabled
              hoverEnabled: false; preventStealing: true; onClicked: {} }
  ```

  It declares **no `cursorShape`**, so it resolves to Arrow, and at `z: 999` it is the topmost
  cursor-bearing item under the pointer — Qt takes the cursor from *that*, not from the control
  below. The control still receives hover (`containsMouse` is true, tooltips work); only the cursor
  is lost, which is what makes this so easy to misdiagnose. `SettingsPage` fixes it by showing the
  blocker only while it actually blocks (`visible: blocker.enabled`, i.e. only when the expander is
  disabled — its `enabled` is `!expander.enabled`), which leaves that behaviour intact and lets the
  controls' own cursors through. That fix lives in the component that wraps the base
  (**`ExpanderRow`** for `SettingExpander` — what settings rows must use): it is applied by each
  instance as it is created, so it also covers expanders built at runtime and expanders on any
  page — a page-level sweep would miss both (verified: an `ExpanderRow` and a RinUI
  `SettingExpander` created side by side after load differ, text cursor vs arrow).
  **Do not "fix" this per control**: adding `cursorShape` MouseAreas
  over the fields does nothing while the blocker is up, and once it is gone they are dead weight —
  RinUI's `TextField`/`TextArea`/`SpinBox` already carry the right cursors (the text areas say
  `IBeamCursor`, the SpinBox's steppers stay Arrow), and Qt resolves item cursors **without** needing
  `hoverEnabled` on them.
  - Verified with the real OS cursor (`GetCursorInfo`), not with a QML model of the hit test:
    `Window.cursor()` does **not** track item cursors in a RinUI window, so reading it proves
    nothing. A `Item.childAt` descent is likewise misleading. The reliable recipe is: raise the
    window and confirm it is *the foreground window* (`GetForegroundWindow` after `AttachThreadInput`,
    since Windows' foreground lock refuses a plain `SetForegroundWindow`), park the mouse with
    `QCursor.setPos`, and compare against controls of known cursor. Without the foreground check
    every reading comes back Arrow and looks like a real failure.
- **Only some rows can be restyled by assigning `font.*`.** RinUI draws several labels with its own
  hardcoded `typography: Typography.Body` (whose family is `Utils.fontFamily`), so a `font.family`
  on the control never reaches the glyphs — the rendered text keeps the UI font while the *control*
  reports the new one, which is easy to mistake for "it worked". The keyboard keys and the Variables
  table cells therefore **replace `contentItem`** with a `Text` carrying the code/keyboard font. When
  overriding a RinUI delegate's `contentItem`, keep `visible: !<delegate>.editing` (otherwise the
  label draws on top of the open inline editor) and mirror the original margins. The Variables
  *inline editor* itself still uses QQC2's default edit delegate, so it edits in the UI font.
- **ziamath takes a font FILE with an OpenType `MATH` table, not a family** — and it fails outright
  rather than substituting: a font without one raises `ValueError: Font has no MATH table!`, and a
  collection (`.ttc`) raises `UnicodeDecodeError` because ziafont parses the file as a single font.
  Hence the LaTeX font row is a **dropdown of what can actually render**, not a text box:
  `python/fonts.py` scans the platform font directories, keeps only fonts with a MATH table (via
  fontTools' table directory), caches the result, and extracts the subfont of a `.ttc` into a scratch
  `.ttf` on first use — without that, Windows' only system math font (Cambria Math, shipped inside
  `cambria.ttc`) would be unusable and the list would hold nothing but the default. Choice 0 is
  always `""` = ziamath's bundled STIX Two Math, which needs no system font; `math_font_path()`
  returns None for it and for any unknown name. Scanning is lazy: with the default (no system font
  chosen) nothing is scanned. The resolved path reaches the renderers via
  `LatexStyle.font`, and `MainViewModel` re-applies the style on every `changed` (a path is not a
  family name, so the family changing is not the only way it can move).
- `fonts.latex_size` is `LatexStyle.size`; both it and the font ride the same `_apply_latex_style`,
  which also runs at startup so nothing renders before the settings are in.
- Window geometry is remembered when `window.remember` is on: the **size** is supplied declaratively
  by `MainWindow.qml` (`settingsVM.startupWidth`/`startupHeight`, clamped to the primary screen), the
  **position** is applied by the viewmodel only if it still falls on a connected screen — and not at
  all when the remembered state is maximized, where the platform places the window so that dragging
  it out of fullscreen lands where the system put it — and the **maximized** state is applied once the
  window is shown. Changes are debounced (500 ms) and flushed on close. Never resize the window from
  the viewmodel at startup — see the trap list.

## Building (Windows, Nuitka)

`uv run python scripts/build_windows.py` → `build/main.dist/symplify.exe`
(standalone dir, MSVC, no console window). Needs Visual Studio Build Tools locally; CI runs it.
The script is two steps: the Nuitka run, then `prune_qt`. Nuitka's PySide6 plugin bundles *every* Qt
module it can find, where the app loads 23 of them — QtWebEngineCore alone was 205 MB of the 513 MB
dist. `--prune-only` re-runs just the second step against an existing `build/main.dist/` (no
rebuild), which is how a wrong list gets corrected without a second compile.

`--data-only` is the fast path for QML, translations, icons and the generated SymPy JSON: it
copies those runtime files into the existing `build/main.dist/` and re-runs the prune/style stage,
without Nuitka. Use it for UI iteration; a Python source change still needs a normal build (or
`uv run python main.py` for a source smoke). Nuitka has no production incremental mode, but its
inline `clcache` is real: a no-change warm build measured 1472 cache hits / 0 misses in about
7m41s, and a data-only refresh was sub-second.

**Both Qt lists are evidence-backed — keep them that way when you touch them:**

- `KEEP_QT_DLLS` is exactly what a started `build/main.dist/symplify.exe` has mapped
  (`(Get-Process symplify).Modules`). Counter-intuitive but real: `qt6pdf.dll` and
  `qt6shadertools.dll` *are* loaded (the Qt Quick Controls stack pulls them in), and the Basic style
  runs alongside `qt6quickcontrols2fusion.dll` + `…windowsstyleimpl.dll`.
  **Qt 6.12 added two names that the 6.11 measurement did not have**: the Windows style plugin
  needs `qt6quickcontrols2windows.dll`, and the NativeStyle plugin it imports needs
  `qt6quickenativestyle.dll`. 0.7.0 pruned both; the packaged exe failed QML load
  (`qtquickcontrols2windowsstyleplugin.dll: module not found`) and then aborted in Qt's
  `QThread` cleanup. A console build with the DLLs copied back loads the window. The second
  name is also **not reliably discovered by Nuitka** (it is opened by a QML plugin, not
  imported by Python): an explicit `--include-data-files` entry was logged as included and
  still did not land in `main.dist`. `scripts/build_windows.py` therefore copies both DLLs
  into the dist **after** `prune_qt` (`_style_dlls`); `KEEP_QT_DLLS` only documents them and
  protects against a prune before the copy. 0.7.1 lacked the file; 0.7.2 is the first asset
  built with the post-prune copy.
  On every Qt bump, map the modules of a running build again, and **start the pruned dist
  once** before shipping: the source run and the build succeed either way, so only the pruned
  startup catches this.
  The two lists are measured on **one Qt** — `QT_VERIFIED = (6, 12)` in
  `scripts/build_windows.py`, which every build prints. When the installed Qt's major.minor
  differs, the script prints a warning naming the four steps above instead of trusting the
  whitelist; that is the prompt, because the docs cannot notice a `uv lock --upgrade`. Bump
  `QT_VERIFIED` only after the measurement, never together with the dependency.
- `PRUNE_QML_DIRS` is the QML nothing reaches, checked with the `import` closure of the app's and
  RinUI's files. Two edges worth remembering: `QtQuick/NativeStyle` is **kept** although no app QML
  names it (QtQuick/Controls/Windows — 38 files — imports it), and `QtMultimedia` /
  `Qt.labs.folderlistmodel` are reached *only* from QtQuick/VirtualKeyboard and QtQuick/Dialogs,
  which are themselves pruned.
- After a prune, re-check that every `import` in every remaining `.qml` resolves to a directory that
  still exists — that is what catches a style variant referencing a pruned style (QtQuick/Pdf's
  `+Material`/`+Universal` variants were doing exactly that).
- The DLLs come from the venv (`.venv/Lib/site-packages/PySide6/Qt6*.dll`), so a wrongly pruned one
  can be copied back and `--prune-only` re-run — no rebuild.

`--lto=no`: the `/GL` + `/LTCG` link is single-threaded and a large slice of the build for no
measurable runtime gain in a calculator. Measured on the dev machine: ~11 min per build, dist 266 MB
(was 513 MB).

Data-file pitfalls for frozen builds (update this list when you add data-reading deps):

- `ziamath` / `ziafont` fonts, `latex2mathml/unimathsymbols.txt`, RinUI's whole QML tree,
  `python/keyboard_config.yaml`, **`icon/`,** and `fontTools` (read by `python/fonts.py` to inspect
  installed fonts) must be included via the `--include-*` flags in `scripts/build_windows.py`.
- **qmlmathplot needs two things Nuitka does not find by itself**, and neither failure is visible
  until something is plotted: its QML module + `.mplstyle` sheets (`--include-package-data`) and
  Qt's `qsb.exe`, which it runs *at runtime* to bake each expression's GLSL (shipped as
  `PySide6/qsb.exe` via `--include-data-files`, because that is where `qmlmathplot.qsb` looks for
  it). The build script refuses to run without the `qsb` it is about to ship — see Plotting.
- **The icon reaches the window and the watermark through separately shipped files.**
  `--windows-icon-from-ico=icon/Symplify.ico` embeds the `.ico` in the exe (Explorer, the shortcut,
  the pinned taskbar entry), while the explicit `--include-data-files` entries ship
  `Symplify.svg`, `Symplify.ico`, the two pre-toned monograms and the two Sigma iconfont files for
  the *running* app: `main.py` sets the window icon from `Symplify.svg` — the vector, so every size
  is drawn rather than resampled — with the `.ico` behind it as a fallback, and `MainWindow.qml`
  hands the same SVG to RinUI's title bar (`icon:`, which reaches `Icon.qml`'s `Image`). The Python
  logo and `icon/source/` beside them are design references and are deliberately not in the data
  files. Regenerate the committed artefacts with `uv run python scripts/build_icon.py` after any
  change to the SVG (see Source layout).
  Two things this needs that a Qt prune can silently take away, so keep them in mind when editing
  the lists above: `qt6svg.dll` (in `KEEP_QT_DLLS`) and the two plugins under
  `PySide6/qt-plugins/` that Qt only loads by name — `imageformats/qsvg.dll` for QML's `Image` and
  `iconengines/qsvgicon.dll` for `QIcon`. `prune_qt` touches neither the plugin directories nor
  anything but `qt6*.dll`, which is why they survive today.
  **The window class carries the icon too, and that is what covers the start-up.** Qt does not put
  `QApplication`'s icon on a window — measured on the live HWND, `WM_GETICON` holds nothing until
  something calls `QWindow.setIcon` — so what the shell shows while a window is still being built is
  the *class* icon Qt registered, `IDI_APPLICATION`: the blank square that appeared "until the UI
  finished rendering", and sometimes for good. `python/window_icon.py` makes both class icons ours
  with `LoadImageW` + `SetClassLongPtrW`, after which even that fallback is right (measured: the
  class icon's transparency went from ~16% to ~59%, matching the icon).
  Verify a runtime icon by grabbing the desktop and looking at the taskbar button — not by asking
  `QApplication.windowIcon()`, which is non-null even when the button shows the wrong thing (see the
  taskbar-icon trap in the list above). Nuitka makes `ROOT` the exe's directory, so a missing file is
  a null icon and not an error.
- Packages whose data is loaded through `importlib.resources` by name
  (e.g. `ziamath.fonts`) need `--include-module=<subpackage>` — Nuitka can't follow string refs.
- **Include the subpackage you import, not the whole distribution.** `fontTools` was included as a
  package because `python/fonts.py` imports it lazily; that also compiled
  `fontTools.pens.momentsPen`, whose generated C file runs to ~30k lines and made MSVC's second pass
  die with `fatal error C1002: ran out of heap space` — the local build stopped there, while CI
  (same options, more headroom) had built the same tree fine. `import fontTools.ttLib` is the whole of
  our usage (`TTCollection`, `TTFont`) and it pulls in `fontTools.pens` — base, filter, point,
  recording and transform pens, measured — and nothing else, so `--include-package=fontTools.ttLib`
  is both correct and smaller. `--prefer-source-code` is *not* the lever here: it picks `.py` over
  `.pyc` and changes nothing about how much C a module generates. `--low-memory` is set for that
  reason: sympy's `polys.rootisolation` and `polys.polyquinticconst` generate C big enough to exhaust
  MSVC's second pass *on the CI runner* while compiling fine locally (measured: same commit, CI
  `C1002`, local build clean), so the flag trades build time for a compiler that has the memory.
- **`--jobs=1` is added on CI only** (`CI_JOBS` in `scripts/build_windows.py`, keyed off the `CI` /
  `GITHUB_ACTIONS` environment). `--low-memory` alone leaves several C compilations running at once,
  and that is exactly what the GitHub runner could not finish; on a dev machine the local `clcache`
  makes parallelism cheap and `--low-memory` is enough, so the flag would only cost build time.
- **A dependency sympy reaches for by name has to be included explicitly, or the frozen app
  silently loses it.** `gmpy2` was one until it was removed (invariant 1 has the measurement that
  decided that): `sympy/external/gmpy.py` imports it inside a `try:` at module scope, and dropping it
  costs no error, only speed, so a build that misses it looks perfectly fine. If such a dependency is
  added again, `--include-package=<name>` it and verify it in a build the way the Qt lists are
  verified: start the exe and look for the module among its loaded ones
  (`(Get-Process symplify).Modules`). A wheel like that keeps its DLLs in a sibling `<pkg>.libs/`
  directory at the site-packages root (`gmpy2.libs/libgmp-10.dll`, `libmpfr-6.dll`, `libmpc-3.dll`),
  not beside the extension.
- Debugging a GUI exe that exits early: rebuild with `--windows-console-mode=force` to see the traceback.

## Versioning

- **SemVer**; canonical value in `pyproject.toml`, runtime copy `python/version.py`, shown in About
  via the `appVersion` context property.
- **Third-party dependencies are range-capped, not `==`-pinned.** `uv.lock` already pins the exact
  versions every build resolves, so `==` in `pyproject.toml` would add nothing for us and would fight
  transitive resolution; the cap is what `pip install`/`uv sync --upgrade` need to see. The bindings
  that matter are the ones whose minor bump can break us: `pyside6>=6.12,<6.13` (the prune list is a
  whitelist and a new Qt minor can add or rename DLLs it deletes — see Building), and
  `rinui>=0.5.0,<0.6` / `qmlmathplot[calc]>=0.7.2,<0.8` (RinUI's `WinEventManager`,
  `init_config` and `save_config` are replaced; qmlmathplot 0.7 is the Program/CPU-fallback
  boundary the app's worker targets, and 0.7.2 supplies the 4x MSAA/lazy-furniture baseline
  plus the endpoint tick inset the plot card is measured against). Lifting a cap is a
  verification step, not a dependency edit:
  measure the new version, then bump the bound.
- `python/version.py` is **rewritten wholesale** by `scripts/release.py` — never add code to it, the
  next release bump would erase it.
- Third-party versions in About must never be hardcoded: RinUI comes from the `rinuiVersion` context
  property (`RinUI.__version__`) and Qt from `qtVersion` (`PySide6.QtCore.qVersion()`), both
  registered in `main.py`. Do **not** reach for `importlib.metadata` (a frozen build ships no
  `.dist-info`, so it raises) or for Qt's QML global `qtRuntimeVersionString` — that global does not
  exist under PySide6, so a `typeof` guard around it silently drops the Qt version forever.
- Change it with `scripts/release.py` (patch|minor|major|explicit [+ `--tag`]) — it syncs both files
  and, with `--tag`, commits and tags `vX.Y.Z`.
- Pushing a `vX.Y.Z` tag **does not** run the packaging workflow any more: it is a
  `workflow_dispatch` build, because the GitHub runner cannot finish this build. MSVC fails there
  with `fatal error C1002` (out of heap) on sympy's own generated C —
  `polys.polyquinticconst`, 26k lines — while the same commit builds locally in ~4 minutes.
  `--low-memory` and `--jobs=1` took the failures from five files to one and still not through: it
  is the runner's memory, not the options. Releases are built locally, and since 0.6.0
  `scripts/release.py … --publish` is the whole of it (0.5.0 was made by hand this way, with
  `Compress-Archive`).
  `scripts/release.py … --publish` chains the whole thing — bump, commit, tag, build, package, push,
  `gh release create` — with two gates: the tree must be clean (checked before anything is written)
  and the build must produce the exe. It builds *before* it pushes, so a failed build leaves nothing
  remote to clean up. The downloads are written **under `build/`** (`--package-only`),
  next to the tree they package: the repository root is no place for a 100 MB artifact, and `build/`
  is already ignored.
  A push that cannot reach GitHub is the boring failure and it arrives *after* the expensive part, so
  the package is made first and the failure says what is done, what is not, and how to finish.
  Packaging is its own stage: `--package-only` builds the zip and compiles `installer/Symplify.iss`
  from the existing `build/main.dist` (no bump, build, push or Release), and it is the **only** stage
  that runs Inno Setup. `--publish-only` re-runs just the publishing half — no bump, no build, no
  packaging, no arguments (it reads the version from pyproject, insists on a clean tree and that
  `v<version>` points at HEAD) — pushing the existing commit/tag and uploading the existing zip and
  setup, over any assets a previous attempt had already uploaded. So a network or `gh` failure can be
  retried without spending another Inno compile; after an Inno failure, run `--package-only` then
  `--publish-only`. The full `--publish` path runs build → package → publish in that order.
- **The packaging is one invariant spread over three files** — `scripts/release.py` (the zip),
  `installer/Symplify.iss` (the setup) and `python/settings.py` (what portable means) — and the names
  carry what a download has to say: `Symplify-v<version>-<platform>-<arch>-<kind>`, so
  `…-windows-x64-portable.zip` and `…-windows-x64-setup.exe` (`artifact_name`, `host_arch`;
  `PLATFORM` is a constant rather than `sys.platform` because Windows is the only platform that
  ships, and a Linux/macOS artefact should be a value there, not a rename of every file). **`x64`, not
  `amd64`** — that is Windows' spelling, the DLLs in the build agree with it
  (`libcrypto-3-x64.dll`), and Inno Setup calls it `x64compatible`; `platform.machine()` reports
  `AMD64` and `ARCH_TOKENS` is the one place that maps the two.
- **The zip's top-level folder is `Symplify`, not Nuitka's `main.dist`** (`PORTABLE_ROOT`) — `make_zip`
  walks the tree and renames on the way *into* the archive, so the build directory keeps the name
  every other step knows (build script, `--prune-only`, this guide). The same walk writes an **empty
  `Symplify/data/`** entry (`zf.mkdir`, `PORTABLE_DATA_DIR`), and that folder is the whole of portable
  mode: `resolve_config_dir` in python/settings.py tests `(root / "data").is_dir()`, so extracting
  the archive is the portable installation and the settings land in `data/config.yaml`. Two ways to
  break it: a *file* named `data` would not match (`is_dir()`), and the folder needs an entry of its
  own because an empty directory survives extraction only if the archive lists it — measured with
  PowerShell's `Expand-Archive` (what Explorer uses), which leaves `data` out otherwise.
- **The installer must not ship `data/`, on purpose.** An installed copy would put its settings in the
  install directory (Program Files, or `%LOCALAPPDATA%\Programs` for the per-user default), which is
  the wrong place for something the user edits and which an uninstall would then delete. So
  `installer/Symplify.iss` installs the tree and never creates that folder; the portable zip is the
  download that has it. Verified both ways: an installed copy honours `%APPDATA%\Symplify`, an
  extracted zip writes `<extracted>\Symplify\data\config.yaml` and touches nothing outside it.
- **Inno Setup 7, found rather than hardcoded** (`find_iscc`): `ISCC` from the environment, else the
  newest `Inno Setup */ISCC.exe` under `%LOCALAPPDATA%\Programs`, `ProgramFiles`, `ProgramFiles(x86)`,
  else `PATH`. That it *is* 7 matters: the script uses `SetupArchitecture=x64` (a 64-bit Setup, so
  the LZMA2 dictionary is not capped at 1 GB and the compressor needs no separate process) and
  `WizardStyle=modern dynamic`, neither of which Inno Setup 6 understands. The decisions in the
  script worth not rediscovering: `PrivilegesRequired=lowest` +
  `PrivilegesRequiredOverridesAllowed=dialog` (no UAC prompt for a calculator; an all-users install is
  one dialog choice, `/ALLUSERS` for a script), `MinVersion=10.0.17763` (Qt 6.11's floor — Setup's own
  default is Windows 7 SP1, so without it the installer happily installs an app that cannot start;
  Qt 6.12 supports Windows 10 1809+ and is **the last Qt that supports Windows 10 at all**, so a
  6.13 bump raises this floor),
  `CloseApplications=yes` (an upgrade replaces a running copy instead of failing on a locked file) and
  `Compression=lzma2/ultra64` + `SolidCompression=yes` (78 s and 64 MB against the zip's 97 MB).
  The script refuses to compile without `MyAppVersion`, so an unversioned setup cannot be built by
  accident; its other defaults are what the IDE compiles with.
- **Uninstall cleanup is explicit, and only the config is optional.** Inno removes the files it
  installed but leaves a non-empty `{app}` behind; `[UninstallDelete]` therefore removes
  `Type: filesandordirs; Name: "{app}"` (the directory is exclusively ours) and
  `{localappdata}\symplify` (Qt's `QStandardPaths::CacheLocation`, based on the exe name — a
  disposable cache, not the settings). The settings are `%APPDATA%\Symplify`; the uninstaller must
  not delete them silently. `CurUninstallStepChanged(usPostUninstall)` asks via a `[CustomMessages]`
  prompt and `DelTree`s the directory only on Yes. Silent uninstalls (which is how an upgrade runs
  the previous uninstaller) skip the prompt and keep the config. Measured with a compiled setup:
  install to a temporary directory, add a leftover file, create a cache marker, silent uninstall →
  `{app}` and `%LOCALAPPDATA%\symplify` gone, config untouched; the real cache was backed up and
  restored around the test.
- **A second run is a clean update.** Inno detects the same `AppId` and reuses the previous
  directory, but by itself it only copies files over — files that disappeared from the new build
  would remain. `PrepareToInstall` reads `InstallLocation` from the AppId's uninstall key in the
  current mode (`HKCU`/`HKLM`) and synchronously removes the old app directory **before** `[Files]`,
  then clears the Qt cache. It deliberately does **not** launch the old uninstaller: that copies
  itself to `%TEMP%` and returns while the copy is still deleting, which raced the new uninstaller
  and left Add/Remove pointing at a deleted `unins000.exe` (measured). The configuration lives
  outside `{app}`, so an update keeps it; the new setup writes a fresh uninstaller. Verified with
  two compiled dummy versions: silent v1→v2 leaves only v2's marker, `unins000.exe` exists and
  works, the cache is gone; a subsequent uninstall removes the directory.
- **Installer languages mirror the app, not Inno's full catalogue.** `[Languages]` declares
  `english`, `chinesesimplified` and `chinesetraditional`, the three catalogues the app ships
  (`en`, `zh_Hans`, `zh_Hant`). The uninstall prompt is the reason this cannot be every language
  Inno provides: `[CustomMessages]` has our own `RemoveConfigPrompt`, so each `[Languages]` entry
  needs its prefixed translation. Adding an app language means adding the matching Inno `.isl` and
  its `RemoveConfigPrompt` block, not editing `[Code]`. The privilege labels are left to Inno:
  the per-user default (`PrivilegesRequired=lowest`, also what a silent install uses) is correctly
  labelled "(recommended)", and the built-in text is already translated by the selected `.isl`.
- **Setup wears the app icon.** `SetupIconFile={#SourceDir}\icon\Symplify.ico` compiles the
  *packaged build's* artwork into Setup.exe — the compile fails if that folder is pruned, which is
  the point: a setup must never show a different icon from the binary it installs.
  `UninstallDisplayIcon={app}\symplify.exe` is the installed exe, so Add/Remove Programs and the
  uninstall shortcut draw the same artwork without a second copy on disk. The icon redesign landed
  with 0.8.0 (`scripts/build_icon.py`, nine sizes in one .ico), which is why the old "Inno's default
  until the redesign" deferral is gone. Verified by compiling the script with the release defines and
  reading the setup exe's icon back.
- The `AppId` is a GUID with the architecture appended: that is what makes an upgrade replace the
  previous installation instead of sitting next to it, while still letting an arm64 build be installed
  on the same machine later without either one uninstalling the other. Never change it — a new `AppId`
  orphans every existing installation from its uninstaller.

## History of routes (read-only branches)

- `main` — RinUI + PySide6/QML (current)
- `v3-fluentwinui3-qml` — third route, FluentWinUI3-styled QML
- `v1-qfluentwidget`, `v2-qfluentwidget` — early QWidget (qfluentwidgets) prototypes

## Plotting (QMLMathPlot)

The plot is **qmlmathplot**'s (a PySide6/QML component with per-pixel fragment-shader curves; it is
also this author's package). The app contributes three things around it: the **decision** of what to
draw (`python/model/plotting.py`, zero Qt), the **object** every surface binds to
(`CalculatorViewModel.plot`), and the QML card on the Calculator page.

- **Detection is by value, never by text.** `plot_series()` reads the sympy result's
  `free_symbols`: only `x` (or a constant) is `y = f(x)`; a free `y` is the level set `F = 0`, so
  `x + y` draws the line and an `Eq` is normalized to `lhs - rhs`; an empty set is a constant and is
  *not* drawn; any other free symbol (`a*x` with unbound `a`) is refused here. That last one matters:
  qmlmathplot raises `ValueError` for it, and a raise inside a Qt slot would break the whole result
  refresh. The 1000-character ceiling mirrors `latex_render.MAX_LATEX_CHARS` — the expression becomes
  generated text (GLSL, LaTeX) either way.
- **An expression explains where it came from**, and the model records it without parsing text:
  `Calculator` shadows `diff`, `integrate`, `solve`, … in the parser's `local_dict`
  (`_TransformRecorder`) and notes `(Origin(call, first argument), result)` for each call.
  **Identity decides top-level-ness**: only a call whose result *is* the returned value counts, so
  `diff(f, x)` has an origin and `diff(f, x) + 1` does not (the user changed the result).
  `plot_series` then applies the policy: `diff`/`Derivative` and `integrate`/`Integral` draw the
  argument **and** the result (`f`, `f′`, `∫ f dx`); `solve`/`solveset`/`roots`/`linsolve`/
  `nonlinsolve`/`nsolve` draw the argument **only** (roots are not a function); everything else draws
  its result. An assignment never carries an origin — it defines one value.
- **The Plot belongs to the viewmodel, and the worker builds its Programs.** RinUI destroys and
  recreates pages (invariant 2), so `CalculatorViewModel` owns it and a page only injects it
  (`PlotView { plot: calcVM.plot }`); curves survive navigation, and `clear_result()`/a failure
  clears them. `PlotView` itself is inside a `Loader active: calcVM.hasPlot`, so an empty
  calculator does not create its GPU/RHI item (the pane's toolbar and focus wrapper remain). The
  worker's `python/plot_programs.py` converts each `plot_series` item to a qmlmathplot `Program`;
  the ViewModel only calls `plot.add_program(program)` and `curve.set_program(program)`. Curves are
  reused slot by slot, so a recalculation is a program write, not a rebuild. qmlmathplot's
  `plotError`/`plotErrorChanged` is mirrored into the card; shader failures never escape a Qt slot.
- **qmlmathplot 0.7 is the UI boundary.** The package imports no SymPy at base; the worker uses
  the optional `calc` extra to build `Program`s from the SymPy result. The UI's Plot source is
  `None`; text parsing never happens in the UI. A Program carries the `intervals`/`adaptive`/
  `implicit`/`data` kind and its GLSL/math/numpy sources, so CPU fallback and the interval compute
  path remain available without importing SymPy into the UI.
- **The plot's units are square** (`plot.aspect = 1.0`, set once with the Plot). One
  world unit is the same length on both axes, so a circle draws round and a slope
  reads as its value; the camera then shows *more* canvas when the card grows
  instead of stretching the drawing, which is what `"auto"` does. Measured:
  `scale_x == scale_y` (0.013333 at the home view) and `x**2 + y**2 - 4` renders as
  a circle.
- **The theme follows the UI, and the style owns the colours.** The window calls
  `calcVM.setPlotTheme(Theme.currentTheme.isDark)` at start-up and from its `Theme` connection (a
  switch rebuilds RinUI's theme object, so a QML binding would not survive). The pair is
  Matplotlib's own `default` and `dark_background`, one constant
  (`calculator_viewmodel.PLOT_THEMES`); `dark_background` is the only shipped style that is a
  genuinely dark canvas (seaborn's "dark" is a light-grey one), and each brings its own colour
  cycle — so a switch re-dresses the curves already drawn (`setPlotTheme` re-applies the stored
  series; a curve keeps the colour it was given, and would otherwise contradict the legend). A
  picker later is a setting that names any of `plot.available_themes`, not a second code path.
- **The legend is qmlmathplot's own** (`plot.legend = True`, set once in the viewmodel). It is
  model-driven from `Curve.label` — which is why `plot_series` names the curves (`f`, `f′`,
  `∫ f dx`) — and lives in the scene, so it follows the plot's theme (background, text, axis
  colours) and an export includes it. The page used to draw a `Repeater` legend row above the card;
  there is no `plotLegend` property any more, and nothing in QML knows the curves' colours.
- **The plot surface is square, with the Card's 1px border and no radius.** `plotFrame` is the
  same `Control` the focus ring already needs; its `background` is a transparent `Rectangle`
  whose only chrome is `appearance.borderWidth` / `colors.cardBorderColor` (the Card border
  token), with the default square corners. The plot content is inset by that border width so
  the canvas cannot paint over it; the toolbar keeps an 8px margin. There is no
  `layer`/`OpacityMask`, no rounded-mask rectangle and no corner overlay: with square corners
  none of them is needed. Do not add a radius back without also adding a real rounded clip —
  a card background's `radius` does not clip its children, and Qt's `Item.clip` is only
  rectangular.
  qmlmathplot 0.7.2 fixes the endpoint tick labels: `PlotFurniture._edgeInset` is
  `max(1, plot.tick_pad, plot.axis_width)`, and both axes clamp their labels inside that inset,
  so an edge tick no longer touches the host card border. The app requires 0.7.2 for this reason;
  do not downgrade to 0.7.1, whose labels sat flush against the edge.
- **The plot's MSAA level is explicit.** qmlmathplot 0.7.2 defaults to 4×; the viewmodel sets
  `plot.sampleCount = 4` anyway, so a future library default cannot silently enlarge the
  render target. 0.7.2's lazy grid/minor-tick/guide canvases and its RHI cache release are
  used as-is; the plot still belongs to the viewmodel and its `PlotView` remains Loader-gated.
- **The plot card is a `Control`, so its ring is the same one every other control raises.** Ctrl+Tab
  (the app's focus shortcut — a bare Tab belongs to the code input, which types it) lands on
  `plotFrame`, whose `visualFocus` + `focusReason` drive `ProjectFocusIndicator`; no
  `keyboardFocus` override. There is **no ring after a mouse click**: the click focuses the plot
  itself (`PlotInput` calls `forceActiveFocus`), which leaves the control unfocused — exactly what
  clicking a button does. `focusPolicy: Qt.StrongFocus` is needed as well as `activeFocusOnTab`:
  Controls took the tab chain over from the item property in 6.5 and `NoFocus` is their default.
  The keys are **forwarded** (`Keys.forwardTo: [plotView]`) because the control owns the focus while
  the plot owns the handlers; on focus-out the camera's `panEnabled`/`zoomEnabled` are toggled off
  and back, which is qmlmathplot's public way of dropping held keys — without it, leaving with an
  arrow held would keep panning for ever (measured: the camera stops at its last position). The
  frame carries a 3px **left** margin: the ring draws two pixels outside its control and the
  result/plot splitter has no page margin for it, so without that gutter the ring's left side is
  cut off. The **right and bottom** margins are `Spacing.content` (16), the same as the result
  text and copy buttons, so the card's right/bottom gaps read as one rectangle; the page margin
  there is wide enough for the ring. The frame is `visible: calcVM.hasPlot`: a `ColumnLayout` skips an invisible child, so an
  empty result leaves **no 4:3 hole** — the placeholder card is gone, and the outcome box's
  `Press Ctrl+Return to calculate` hint is the only empty-state text.
- **`x` and `y` are ordinary free symbols, not pre-seeded rows.** A fresh Store is empty: the
  parser creates an unknown name as a `Symbol`, and `plot_series` reads the result's
  `free_symbols`, so the plot works without a stored `x`/`y`. The app used to seed both into the
  Store, which put two rows in the Variables table the user never added; it no longer does.
  `plotting.plot_variables()` and `MainViewModel(initial_variables=…)` remain for the
  legacy/headless path only. Touching a plotting name — value edit, rename in either direction,
  delete, or an Assign-mode write that creates it — raises the house warning
  `"x is a plotting variable. You asked for it."`, the same tone as the SymPy-built-in one
  (`plot_variable_warning`). `VariablesModel` reads its `_keys` from the manager at construction so
  the legacy path can still start with explicit entries.
- **Registration happens once, before the engine**: `main.py` calls
  `qmlmathplot.register_qml_types()` right after `prepare(ROOT)`, and the page imports
  `QmlMathPlot 2.0`, `Qt5Compat.GraphicalEffects` and `../components` (for the ring).
- **Measured here:** `diff(x**2, x)` → two curves (`f`, `f′`) with the built-in legend and a 400×300
  offscreen render with ~4.8k painted pixels; `x + y` → one implicit curve; `2 + 2` → cleared.
  Focus, driven with `QTest` against the real window: Ctrl+Tab reaches `plotFrame`
  (`visualFocus` true, `focusReason` Tab, ring visible), a real `mouseClick` on the plot focuses the
  plot and leaves the ring hidden, and a held arrow key does not keep panning after the focus
  leaves. The first bake of a curve costs ~0.13 s, then the cache answers.

## The Variables page

The page scrolls as a *page* — `PageScaffold` + a `Flickable` whose attached `Rin.ScrollBar` sits at
the window edge — and the table is given `height: contentHeight`, so it shows every row and owns no
scroll of its own. Two measured things make that work:

- **Sized to its content, the view's own bars draw nothing** (both report `size == 1.0`) and the
  wheel passes straight through to the page's flickable (`contentY` 0 → 216 on one notch), so the
  page carries exactly one scroll bar, at the window edge, like Log and History.
- **The view keeps its own mouse handling** (`acceptedButtons: Qt.LeftButton` plus the double-click
  edit trigger), so clicks select, a double click edits the cell and F2 edits from the keyboard —
  all as before. A *drag* that starts on a row does not scroll the page; the wheel, the edge bar and
  a drag beside the table all do. History's cards behave the same, so this belongs to the pages'
  content rather than to this page.

The trade is that a view sized to its content cannot recycle: it builds **a delegate per row**. That
is accepted here — this list is a handful of variables, not thousands — and it is why no other page
does it. The page drives the scroll itself: `reveal(row)` (History's shape, in this table's row
pitch) runs after adding a variable and whenever the selection's current row changes, because
`positionViewAtIndex` moves nothing once the view has no extent.

The sticky part is `PageScaffold`'s: the title row and the toolbar ride up into the floating bar. The
table has no card around it — no outline, no rounding, no plate behind the rows; their own tint is
the table, and the body uses the shared content inset (`Spacing.content`, 16) while the title stays
at `Spacing.header` (24). There is no page-specific inset any more: `PageBody` reads the scaffold's
`contentInset` for its own `x`/`y`/`width`, and the floating bar follows the header inset, so the
table and the title cannot drift apart. Its details panel is `page.panelWidth`, a named number
because 320 means
something unrelated on other pages (History's prefetch margin, the dialogs' width); it is resizable
(240–480, capped by the page width) through the same 16px ContentSizer splitter the rest of the app
uses, and the body ends at `detailsSplitter.left`. The panel deliberately has **no fill**
(`color: "transparent"`): the native window backdrop (Mica/Acrylic) and RinUI's app layer show
through instead of a card colour or an acrylic brush sampled from the table. A hairline at its left
edge and the splitter keep the boundary legible. What holds the table is a plain
`Item` sized to `max(table, what the viewport leaves)`, which is also what the empty state centres in.

**The bar's title and its actions are one row, with a spacer between them.** They used to be two
independent items — the title anchored left, the actions anchored right — and a narrow window (or the
details panel, which takes 320px) let the search box draw straight over the title. That is a layout
collision, so changing the typeface or the size cannot fix it: the title has to be *in* the same
layout to give way. `barRow` is that layout, and what yields is the title (`elide`,
`Layout.minimumWidth: 0`), then the search field.

**Never cap a `Text` at `Layout.maximumWidth: implicitWidth`.** It reads as the tidy way to say
"natural width when there is room, shrink when there is not", and it breaks: `implicitWidth` is a
fractional advance width, so the rounded width the layout hands back is a hair *under* it —
`Text.truncated` flips true at full width and the title renders as `Histo…` with the whole row empty
beside it. Measured: History/Log/Settings all `truncated == true` with `width == implicitWidth`
(74/74, 37/37, 82/82), while Variables — whose width happened to land on a whole pixel — was fine.
Leave the title uncapped and let it carry the slack; the spacer is a fixed gap, and the actions stay
pinned right through it.

**The bar is parked, not travelling, and its box is one control tall.** It used to ride the inline
row and then stick, from when the title also lived in the content; with one title in one control,
riding bought nothing and cost consistency — pages used to inset their content differently, so the
same bar sat at a different height, with different padding round its title, on every page. The
scaffold now gives every page the same split (`Spacing.header` for the bar/title, `Spacing.content`
for the body), and `barRow` sits at `restingY` always. `restingY` centres it in a box of RinUI's own
control height (`Button`: `max(text + 12, 32)`); without that floor a page with no actions
(Settings) sized the bar to its title alone and stood 52 tall against every other page's 56, with
its title 2px lower. Measured after: four pages, both window widths, title at y=22 and the bar 56
tall, every time.

**`SearchBar`'s field is the piece that gives way, and the mode is a menu, not a combo box.** The
field carries `Layout.fillWidth: true` + `Layout.minimumWidth: 90`, so the component's own implicit
minimum is its real limit; the pages cap it with `Layout.maximumWidth: implicitWidth` (grow to
natural, shrink when short) and must not impose a smaller floor of their own. The match mode used to
be a 118px `ComboBox` — a fifth of the toolbar, spent on a choice made about once a session, and the
thing that used to sit on the trash icon when the row ran short. It is now a flat icon button (the
funnel) whose tooltip names the current mode and whose menu carries the labels. The box owns the
query: it is handed the filter it drives and writes every query into it, so there is no
`searchRequested` signal and no per-page handler, and it adopts that filter's state when it is built
(see the proxy rule in *Core rules*). The front window's
minimum is 860px (`MainWindow.qml`) and the panel takes 320, so the tight case is real — and the
toolbar's answer to it is the `CommandBar` fold above, not a wider row.

**There is exactly one page title, and it lives in the bar beside the actions.** `PageHeader`'s
`titleLabel` is `Typography.Subtitle` — the same face as the Calculator page's toolbar title, so
every page's title looks alike whichever bar carries it — and it is always visible, not faded in when
`barShown` turns true.

It used to be drawn *twice*: once here and once in `PageHeaderRow`, inside the content. That could not
work, and the mid-scroll state showed why: the content's copy scrolls with the page while the bar's
copy sticks, so the moment the reader scrolled, the title and the toolbar visibly came apart — one
sliding up, the other already at rest — and the bar's copy was still hidden, so there was nothing to
hand over to. Two copies of one title travelling by different rules cannot be kept in step; one title
in one control can. `PageHeaderRow` now reserves only space (`reservedWidth`/`reservedHeight`), and
the page's first row starts below the bar instead of under it.

The same reasoning retired the smaller mismatch before it: with the *bar's* copy alone changed to
`Typography.Body` (20/`DemiBold` → 14/normal), the two copies simply wore different faces and the
handoff looked like a different element arriving.

**An assignment's LaTeX is the whole definition** (`x = …`), not just its value:
`Calculator.assign` renders it with `render_latex_definition`, so the calculator's result pane and the
history card both show one line that reads on its own. The history card's value line therefore loses
its `name = ` prefix for assignments — the LaTeX carries it — while code entries keep it, since their
LaTeX is a bare result. Augmented assignments report what they made (`x += 1` prints as `x = …`),
which is the honest reading and keeps one shape for the card.

**The panel is a boundary, not an overlay.** `PageScaffold.rightBoundary` stops the floating bar at
the panel's left edge, so the title, the actions and the AcrylicBrush stay over the table they act on
instead of riding across the panel; unset, the frame spans the page as before. The body itself is
already anchored to `details.left`.

**Two traps that only show up with the panel open.** The column widths come from the view's own width
(`QQuickTableView.columnWidthProvider`), and the view does *not* re-ask when that width changes.
`onWidthChanged: varTable.forceLayout()` is what re-runs the provider — but the panel *animates* its
width, so that fires on every frame and the frame that last runs is not necessarily the final width:
the columns could end up sized for an intermediate one. The animation therefore relayouts once more
when it stops (`onRunningChanged: if (!running) varTable.forceLayout()`), which is the only moment
that decides it. The provider itself is now proportional (70/80/70 minima, 220/110 maxima) rather
than two fixed columns plus a 140px minimum: the fixed version could sum to more than the view as
soon as the panel narrowed it, and with both bars declared away that clipped the Type column instead
of producing a scroll bar.
And `page.selectedRow` reads the *selection* first, falling back to the view's `currentIndex.row`: a
click sets the selection, but the arrow keys move only the current row, which RinUI's delegate paints as
selected too, so without the fallback the panel ignored the keyboard. The same pair of ideas bites when
the selection is *written*: `selectionModel.select(...)` moves the selected row and leaves the current
index where it was, so adding or duplicating a variable highlighted the new row *beside* the one the
reader had clicked — two selected rows, one of them stale. `selectRow` uses
`setCurrentIndex(index, ClearAndSelect | Current)` for that reason.

**The details panel** (a toolbar toggle, closed by default) shows the selected variable, its type,
its two fields, and duplicates or deletes the row. It is its own component,
`qml/components/VariableDetailsPanel.qml` — the page hands it `host` (everything it shows is the
page's state: which row is selected, the definition read through `dataRevision`, `sidebarOpen`,
the mutable `panelWidth`, and the row's two actions), it owns the two fields and the
`syncDetails`/`applyDetails` pair that reads and writes them,
and it calls `host.refreshTableLayout()` when its width animation stops (see the traps above — the
animation's last frame is not the final width). The animation is `Motion.normal` with WinUI's
entering spline (see Motion). The page's 16px `detailsSplitter` drags
`panelWidth` (240–480, capped by the page) and is hidden with the panel; while it drags, the
panel's width `Behavior` is disabled so the pointer is not fighting the easing. Both the open
state and width persist through `workspace.variables_sidebar_open` /
`workspace.variables_sidebar_width`, restored by the page bindings on the next visit. One thing about the
move: the two functions are called by the *page* (its `onSelectedRowChanged` and the proxy's
`onDataChanged`), so a page that keeps calling `page.syncDetails()` gets a `ReferenceError:
nameField is not defined` — the fields live in the panel now. Four more things about it are worth
keeping:

- **It shows one LaTeX line, not a name beside an expression.** sympy typesets the *name* too —
  `alpha` is `\alpha` — so a plain-text name next to a Greek expression reads as two different
  variables. `VariablesModel.latexAt` therefore renders the whole definition
  (`python/model/latex.py`'s `render_latex_definition`: `latex(Symbol(name)) = render_latex(obj)`)
  and answers `""` for an invalid entry or a value sympy cannot render, which is the panel's cue to
  show the raw entry instead (in the critical colour). The SVG is rendered on demand by
  `VariablesViewModel.latexFor(row)`, memoized by the definition text and the `LatexStyle`, and the
  page's `definition` binding returns nothing while the details panel is closed — a ziamath layout
  is ~7 ms and a closed panel used to pay for it on every model change. Opening the panel names
  `sidebarOpen` in the binding, so it re-renders then. The viewmodel owns the `LatexStyle` and
  announces it with `latexStyleChanged`; the search proxy only maps rows (`latexAt`), it never
  typesets.
- **Its bindings name `page.dataRevision`.** The line is read through functions (`latexFor`,
  `cellAt`), and a call in a binding creates no dependency of its own, so without that the line kept
  showing the value an edit had replaced. The counter is bumped from the proxy's `dataChanged`.
- **`TableView` has no `selectRow` in this RinUI build.** The call failed silently: `+` added a
  variable without selecting it and duplicate threw. `page.selectRow(row)` — the selection model,
  the same expression the delegate's click handler uses — is the only door, and it is used by all
  three callers now.
- **A pending draft is shown here too.** While the visible row is in `VariablesModel._pending`,
  `variablesFilter.cellAt`/the panel's fields return the raw draft; `latexAt` answers `""`, so the
  panel shows that raw line (secondary colour, not the critical “invalid” colour) and a small
  spinner with `Calculating…`. The type row says `Calculating…` until the answer lands, then shows
  the committed type (`Invalid` after an abort). This is driven by `VariablesViewModel.isPending`
  (through the search proxy) and `page.dataRevision`; see
  `test_details_pending_lookup_follows_the_filter_proxy`.
- **RinUI's `ProgressRing` animates even while hidden.** Its internal Canvas
  animations are gated by `indeterminate`/`state`, not by `visible`, so every
  spinner in the app binds `indeterminate: visible` (ResultPane, the Variables
  header and this panel). Without that, an idle window keeps several invisible
  rings painting every frame — measurable GPU work for no status on screen.

## Testing

`tests/` holds the behaviour contract — plain asserts plus a runner, no test framework needed (the
files are also pytest-compatible if one is ever added). One command runs everything:

```bash
uv run python -m tests                # every module
uv run python -m tests.test_completion # token boundary, ranking, docs, replacement range, refusals
uv run python -m tests.test_signatures # call/active-parameter scan, generated signature table
uv run python -m tests.test_hover      # pointer token, variable/constant/function resolution
uv run python -m tests.test_diagnostics # lexical diagnostics ranges, messages, policy switches
uv run python -m tests.test_model     # model + viewmodels
uv run python -m tests.test_plot_render # GPU/CPU renderer choice for qmlmathplot
uv run python -m tests.test_protocol  # worker DTOs, scope revisions, JSON round trips
uv run python -m tests.test_store     # Store revisions, deltas, snapshot persistence
uv run python -m tests.test_scope     # Compute cache, only-changed restore, srepr corpus
uv run python -m tests.test_settings  # settings store, config paths, RinUI bootstrap
uv run ruff check .                   # configured in pyproject: E/F/I/UP, target py311
uv run python scripts/ruff_all.py      # same check over every project .py explicitly
uv run python scripts/ruff_all.py --select UP --fix  # mechanical typing migration
```

`python/sympy_names.json`, `python/sympy_help.json` and `python/sympy_docs.json` are generated by
`scripts/update_sympy_names.py`; the UI lexer/completion/signature/hover/docs paths read them
without importing SymPy, and the three `test_the_static_*_table_matches_the_runtime` tests fail if
an upgrade drifts. `test_building_the_app_viewmodels_does_not_import_sympy` constructs the Store-backed
`MainViewModel` in a fresh interpreter and asserts `sympy` and `python.model` are absent — the
regression that matters for the UI/worker boundary.

Typing uses PEP 585/604 (`list[str]`, `X | None`); `Any`, `NamedTuple`, `TypedDict`, `Mapping`,
`Sequence` and `TYPE_CHECKING` remain where they express something Python's builtins cannot.
`scripts/ruff_all.py --fix` is the supported mechanical cleanup; it skips `.venv`, `build`, `.vs`
and `__pycache__`.

`test_model.py` locks the deliberate permissiveness (unknown symbols stay symbolic, `2x`, `x^2`,
shadowing a sympy name) **and** the rules that were hard-won (unknown calls are reported, augmented
assignment needs an existing target, a rejected write leaves no variable behind). **Run it before
and after touching `calculator.py` or the write path** — the parser transformations are user-visible
behaviour, and a "harmless" transform swap can change parsing across the whole app
(`implicit_multiplication_application` turns `foo(1)` into `f*o**2`).

`test_settings.py` runs the config-directory rules against injected environments and temporary
directories (the real user config is never touched), and runs the RinUI bootstrap in a **subprocess**
(RinUI's config is process-wide and bound to the first window, so a fresh interpreter is the only
honest check): no `./RinUI/`, values migrated, writes disabled. It also holds the accent ramp to the recorded vectors — an offline check, because the
shell cannot be asked anything in a test; when the derivation changes, re-verify against
`windowsthemefinetuner` (which owns the full 484-vector corpus and the live comparator) and
re-sample `tests/golden_accent_palettes.json` from it rather than editing the numbers by hand.
Two QML-side contracts live there too, both read as text because neither needs a QML engine: the
settings page's code-theme list holds `code_themes.FAMILIES` in order, and
`qml/components/qmldir` holds the component directory (every `*.qml` listed, every entry a file) —
that inventory had drifted to fifteen of twenty files, the five missing ones being the components the
pages import most, because nothing imports the module by URI and so nothing ever complained.

When changing QML pages, a short manual/app-launch check plus scanning the startup console for QML
warnings is still the baseline; GUI smoke scripts stay throwaway (kept out of git). Remember the
model layer itself needs no Qt at all: `MainViewModel(store)` round-trips in a bare `python -c`.
