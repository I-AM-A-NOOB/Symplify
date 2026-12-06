"""Behaviour tests for the settings store and the RinUI bootstrap.

Run from the repository root:

    uv run python -m tests.test_settings     # this module alone
    uv run python -m tests                   # every test module

Plain asserts plus a runner, no test framework needed. Everything runs against
temporary directories with an injected environment, so the real user config
directory is never touched.
"""

import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PySide6.QtCore import QObject, Qt, Signal  # noqa: E402

from python.brackets import DEFAULT_COLORS  # noqa: E402
from python.settings import (  # noqa: E402
    CONFIG_FILENAME,
    DEFAULTS,
    SettingsStore,
    resolve_config_dir,
)

REPO_ROOT = Path(__file__).resolve().parents[1]


def temp_dir() -> Path:
    return Path(tempfile.mkdtemp(prefix="symplify_test_"))


# --------------------------------------------------------------------------
# Where the config lives
# --------------------------------------------------------------------------

def test_portable_data_dir_wins_over_everything():
    root = temp_dir()
    (root / "data").mkdir()
    directory, portable = resolve_config_dir(
        root, {"APPDATA": "C:/Roaming", "XDG_CONFIG_HOME": "/x"}
    )
    assert portable is True
    assert directory == root / "data"


def test_windows_config_dir():
    root = temp_dir()
    home = {"HOME": "C:/Users/me"}
    assert resolve_config_dir(root, {**home, "APPDATA": "C:/Roaming"}, "windows")[0] == \
        Path("C:/Roaming/Symplify")
    assert resolve_config_dir(root, {**home, "LOCALAPPDATA": "C:/Local"}, "windows")[0] == \
        Path("C:/Local/Symplify")
    assert resolve_config_dir(root, home, "windows")[0] == Path("C:/Users/me/Symplify")
    assert resolve_config_dir(root, home, "windows")[1] is False


def test_linux_config_dir_follows_xdg():
    root = temp_dir()
    assert resolve_config_dir(
        root, {"XDG_CONFIG_HOME": "/home/me/.config"}, "linux"
    )[0] == Path("/home/me/.config/symplify")
    assert resolve_config_dir(root, {"HOME": "/home/me"}, "linux")[0] == \
        Path("/home/me/.config/symplify")


def test_macos_config_dir():
    root = temp_dir()
    assert resolve_config_dir(root, {"HOME": "/Users/me"}, "macos")[0] == \
        Path("/Users/me/Library/Application Support/Symplify")


# --------------------------------------------------------------------------
# The store
# --------------------------------------------------------------------------

def store_at(path: Path) -> SettingsStore:
    store = SettingsStore(path)
    store.load()
    return store


def test_missing_file_yields_defaults_without_creating_it():
    path = temp_dir() / CONFIG_FILENAME
    store = store_at(path)
    assert store.get("appearance.theme") == DEFAULTS["appearance"]["theme"]
    assert store.warning == ""
    # Reading must never write: an unwritable install stays usable until the
    # user actually changes something.
    assert not path.exists()


def test_set_persists_and_round_trips():
    path = temp_dir() / CONFIG_FILENAME
    store = store_at(path)
    assert store.set("appearance.theme", "Dark") == "Dark"
    assert path.is_file()
    assert store_at(path).get("appearance.theme") == "Dark"


def test_parser_settings_are_defaults_and_round_trip():
    path = temp_dir() / CONFIG_FILENAME
    store = store_at(path)
    assert store.get("parser.implicit_multiplication") is True
    assert store.get("parser.convert_xor") is True
    assert store.get("parser.split_symbols") is False
    assert store.get("parser.implicit_application") is False

    assert store.set("parser.implicit_multiplication", False) is False
    reloaded = store_at(path)
    assert reloaded.get("parser.implicit_multiplication") is False
    assert reloaded.get("parser.convert_xor") is True


def test_layout_settings_round_trip_and_clamp():
    path = temp_dir() / CONFIG_FILENAME
    store = store_at(path)
    assert store.get("workspace.input_width") == 400
    assert store.get("workspace.result_share") == 0.5
    assert store.get("workspace.keyboard_collapsed") is False
    assert store.get("workspace.variables_sidebar_open") is False
    assert store.get("workspace.variables_sidebar_width") == 320

    store.update({
        "workspace.input_width": 420,
        "workspace.result_share": 0.25,
        "workspace.keyboard_collapsed": True,
        "workspace.variables_sidebar_open": True,
        "workspace.variables_sidebar_width": 400,
    })
    reloaded = store_at(path)
    assert reloaded.get("workspace.input_width") == 420
    assert reloaded.get("workspace.result_share") == 0.25
    assert reloaded.get("workspace.keyboard_collapsed") is True
    assert reloaded.get("workspace.variables_sidebar_open") is True
    assert reloaded.get("workspace.variables_sidebar_width") == 400

    assert reloaded.set("workspace.input_width", 100) == 340
    assert reloaded.set("workspace.result_share", 2.0) == 1.0
    assert reloaded.set("workspace.result_share", -1.0) == 0.0
    assert reloaded.set("workspace.variables_sidebar_width", 100) == 240
    assert reloaded.set("workspace.variables_sidebar_width", 999) == 480


def test_reset_workspace_layout_leaves_other_workspace_settings_alone():
    from python.viewmodel.settings_viewmodel import SettingsViewModel

    store = store_at(temp_dir() / CONFIG_FILENAME)
    store.update({
        "workspace.input_width": 500,
        "workspace.result_share": 0.2,
        "workspace.keyboard_collapsed": True,
        "workspace.variables_sidebar_open": True,
        "workspace.variables_sidebar_width": 440,
        "workspace.code_theme": "one",
        "workspace.zen_fullscreen": True,
        "window.width": 1400,
    })
    vm = SettingsViewModel(store)
    vm.resetWorkspaceLayout()

    assert vm.inputPanelWidth == 400
    assert vm.resultShare == 0.5
    assert vm.keyboardCollapsed is False
    assert vm.variablesSidebarOpen is False
    assert vm.variablesSidebarWidth == 320
    # These are workspace/window settings, but not layout, and must survive.
    assert vm.codeTheme == "one"
    assert vm.zenFullscreen is True
    assert store.get("window.width") == 1400


def test_indent_rainbow_is_a_workspace_boolean_that_persists():
    path = temp_dir() / CONFIG_FILENAME
    store = store_at(path)
    assert store.get("workspace.indent_rainbow") is True
    assert store.set("workspace.indent_rainbow", False) is False
    assert store_at(path).get("workspace.indent_rainbow") is False
    assert store.set("workspace.indent_rainbow", "yes") is True


def test_bracket_settings_round_trip_and_repair_what_cannot_be_painted():
    path = temp_dir() / CONFIG_FILENAME
    store = store_at(path)
    assert store.get("workspace.bracket_mode") == "theme"
    # The custom list starts as the rainbow the app has always used, so the mode
    # is usable the moment it is picked.
    assert store.get("workspace.bracket_colors") == ",".join(DEFAULT_COLORS)

    # A mode that is not one of the two choices falls back instead of sticking.
    assert store.set("workspace.bracket_mode", "rainbow") == "theme"
    assert store.set("workspace.bracket_mode", "custom") == "custom"

    # The list keeps only what can be painted, normalised — so the field shows
    # back exactly what the renderer will use.
    assert store.set("workspace.bracket_colors", " #FF0000 , nope, #00ff00 ") == \
        "#ff0000,#00ff00"
    assert store_at(path).get("workspace.bracket_colors") == "#ff0000,#00ff00"

    # A list that keeps nothing is repaired to the default rather than to "",
    # because an empty custom palette has no meaning.
    assert store.set("workspace.bracket_colors", "nope, also nope") == \
        ",".join(DEFAULT_COLORS)
    assert store.set("workspace.bracket_colors", "") == ",".join(DEFAULT_COLORS)


def test_language_defaults_to_system_and_discovers_compiled_catalogues():
    from PySide6.QtCore import QLocale

    from python.localization import (
        available_languages,
        resolve_language,
        translation_file,
    )

    assert DEFAULTS["appearance"]["language"] == "system"
    path = temp_dir() / CONFIG_FILENAME
    store = store_at(path)
    assert store.get("appearance.language") == "system"
    assert store.set("appearance.language", "zh_CN") == "zh_CN"
    assert store_at(path).get("appearance.language") == "zh_CN"

    languages = temp_dir()
    (languages / "symplify_zh_CN.qm").write_bytes(b"")
    discovered = available_languages(languages)
    assert {"code": "zh_CN", "name": discovered[1]["name"]} in discovered
    assert translation_file(languages, "zh_CN") == languages / "symplify_zh_CN.qm"
    script_variant = temp_dir()
    (script_variant / "symplify_zh_Hans.qm").write_bytes(b"")
    assert translation_file(script_variant, "zh_CN") == (
        script_variant / "symplify_zh_Hans.qm")
    # A Traditional locale must not silently receive Simplified Chinese.
    assert translation_file(script_variant, "zh_TW") is None

    both_scripts = temp_dir()
    (both_scripts / "symplify_zh_Hans.qm").write_bytes(b"")
    (both_scripts / "symplify_zh_Hant.qm").write_bytes(b"")
    assert translation_file(both_scripts, "zh_CN").name == "symplify_zh_Hans.qm"
    assert translation_file(both_scripts, "zh_SG").name == "symplify_zh_Hans.qm"
    assert translation_file(both_scripts, "zh_TW").name == "symplify_zh_Hant.qm"
    assert translation_file(both_scripts, "zh_HK").name == "symplify_zh_Hant.qm"
    assert resolve_language("system", QLocale("zh_CN")) == "zh_CN"
    assert resolve_language("zh_CN", QLocale("en_US")) == "zh_CN"


def test_rinui_strings_are_our_own_fragments_not_its_catalogue():
    """We own the translations of the RinUI strings this UI shows."""
    from python.localization import RINUI_TRANSLATION_PREFIX, translation_file

    assert RINUI_TRANSLATION_PREFIX == "rinui"
    languages = temp_dir()
    (languages / "rinui_zh_Hans.qm").write_bytes(b"")
    (languages / "rinui_zh_Hant.qm").write_bytes(b"")
    # The same script/region lookup as the app catalogues, on our prefix.
    assert translation_file(languages, "zh_CN", "rinui") == (
        languages / "rinui_zh_Hans.qm")
    assert translation_file(languages, "zh_Hant", "rinui") == (
        languages / "rinui_zh_Hant.qm")
    assert translation_file(languages, "zh_TW", "rinui") == (
        languages / "rinui_zh_Hant.qm")
    assert translation_file(languages, "en", "rinui") is None
    # A missing fragment is not an error: RinUI's English source is the fallback.
    assert translation_file(temp_dir(), "zh_Hans", "rinui") is None

    # The fragments actually cover the RinUI contexts this UI displays, in both
    # writing systems. Their sources belong to the dependency, so these files
    # cannot be checked against RinUI at test time; the runtime degrades per
    # string (English) if RinUI renames one.
    i18n = REPO_ROOT / "i18n"
    for code in ("zh_Hans", "zh_Hant"):
        text = (i18n / f"rinui_{code}.ts").read_text(encoding="utf-8")
        for context in ("CtrlBtn", "ColorPicker", "NavigationBar", "Switch",
                        "InfoBar", "TextInputMenu"):
            assert f"<name>{context}</name>" in text
        assert "<source>Maximize</source>" in text
        assert "<source>Select All</source>" in text


def test_language_section_is_first_and_offers_a_system_choice():
    from python.viewmodel.settings_viewmodel import SettingsViewModel

    page = (REPO_ROOT / "qml" / "pages" / "SettingsPage.qml").read_text(
        encoding="utf-8")
    #: The order is the contract; each section also carries an id for the sticky
    #: bar, so match the component name rather than an empty `{}` block.
    assert page.index("SettingsLanguageSection {") < page.index(
        "SettingsInterfaceSection {")

    store = store_at(temp_dir() / CONFIG_FILENAME)
    viewmodel = SettingsViewModel(store)
    changed = []
    viewmodel.languageChanged.connect(lambda: changed.append(viewmodel.language))
    assert viewmodel.language == "system"
    viewmodel.language = "en"
    assert store.get("appearance.language") == "en"
    assert changed == ["en"]
    viewmodel.language = "not-a-language"
    assert viewmodel.language == "system"

    section = (REPO_ROOT / "qml" / "components" /
               "SettingsLanguageSection.qml").read_text(encoding="utf-8")
    assert "qsTr(\"System default\")" in section
    assert "settingsVM.languages" in section


def test_the_settings_page_offers_exactly_the_families_the_data_has():
    """The page lists the families itself (ids and blurbs; the display names come
    from `code_themes.FAMILIES` through the viewmodel), so the two lists can
    drift: a family added to the data but not to the page is selectable through
    the config and invisible in the UI — which is exactly what happened when
    GitHub's and Catppuccin's families were added. `FAMILIES` is the contract;
    this holds the page to it, in order.

    The list lives in the Workspace section (`qml/components/
    SettingsWorkspaceSection.qml`) since the Settings page became a frame around
    five section components; the contract is the same wherever it is written."""
    from python.code_themes import family_ids

    section = (REPO_ROOT / "qml" / "components" / "SettingsWorkspaceSection.qml").read_text(
        encoding="utf-8")
    # The section has other `model: [...]` blocks (the appearance combos live in
    # the Interface section); the one that holds `key:` entries is the code-theme list.
    model = next(block for block in re.findall(r"model:\s*\[(.*?)\]", section, re.S)
                 if "key:" in block)
    listed = re.findall(r'key:\s*"([^"]+)"', model)
    assert listed == family_ids(), listed


def test_the_components_directory_and_its_qmldir_agree():
    """`qmldir` is the component library's inventory, and the repo's own rule makes
    it documentation that has to stay true — so it is checked, not trusted.

    It had drifted both ways: five of the components the pages import most
    (`CodeArea`, `CodeField`, `CommandBar`, `RadioSettingGroup`, `SettingFieldRow`)
    were missing from it while two with no page-level user were listed, and one of
    its comments documented a `fullText` property `CopyableLabel` does not have.
    Nothing imports the module by URI (`import "../components"` resolves by file
    name), so nothing ever complained."""
    components = REPO_ROOT / "qml" / "components"
    directives = {"module", "pragma", "depends", "prefer", "singleton", "internal",
                  "typeinfo", "classname"}
    listed = set()
    for line in (components / "qmldir").read_text(encoding="utf-8").splitlines():
        line = line.split("#", 1)[0].strip()
        if not line:
            continue
        head = line.split()[0]
        if head == "singleton":
            # `singleton Spacing 1.0 Spacing.qml` names the type in the second
            # token; the directive itself is not an inventory entry.
            listed.add(line.split()[1])
        elif head not in directives:
            listed.add(head)

    present = {path.stem for path in components.glob("*.qml")}
    assert listed == present, {
        "in the tree, not in qmldir": sorted(present - listed),
        "in qmldir, not in the tree": sorted(listed - present),
    }


def test_unknown_keys_survive_a_write():
    path = temp_dir() / CONFIG_FILENAME
    path.write_text(
        "version: 1\nappearance:\n  theme: Light\nmy_own_key:\n  keep: 7\n",
        encoding="utf-8",
    )
    store = store_at(path)
    assert store.get("appearance.theme") == "Light"
    store.set("workspace.latex_size", 20)
    reloaded = store_at(path)
    assert reloaded.values["my_own_key"] == {"keep": 7}
    assert reloaded.get("appearance.theme") == "Light"
    assert reloaded.get("workspace.latex_size") == 20


def test_invalid_values_fall_back_to_defaults():
    path = temp_dir() / CONFIG_FILENAME
    path.write_text(
        "appearance:\n  theme: Purple\n  backdrop: 5\n  accent: red\n"
        "fonts:\n  latex_size: abc\nwindow:\n  x: nowhere\n",
        encoding="utf-8",
    )
    store = store_at(path)
    assert store.get("appearance.theme") == "Auto"
    assert store.get("appearance.backdrop") == "mica"
    assert store.get("appearance.accent") == DEFAULTS["appearance"]["accent"]
    assert store.get("workspace.latex_size") == 24
    assert store.get("window.x") is None


def test_picking_a_font_that_cannot_be_typeset_is_refused():
    """The dropdown's scan is cheap, so it can list a font ziamath cannot read.
    `trySetLatexFont` is where that is proven — with a real layout, hence on the one
    font the user picked — and a refusal must leave the setting alone and name the
    family, so the page can say which font it was."""
    from python.viewmodel import settings_fonts as sfm
    from python.viewmodel import settings_viewmodel as svm

    store = store_at(temp_dir() / CONFIG_FILENAME)
    viewmodel = svm.SettingsViewModel(store)
    store.set("workspace.latex_font", "Cambria Math")

    original = sfm.math_font_typesets
    sfm.math_font_typesets = lambda family: family != "UnifontExMono"
    try:
        assert viewmodel.trySetLatexFont("UnifontExMono") is False
        assert viewmodel.latexFontError == "UnifontExMono"
        assert store.get("workspace.latex_font") == "Cambria Math"   # untouched
        assert viewmodel.trySetLatexFont("Cambria Math") is True
        assert viewmodel.latexFontError == ""
        assert store.get("workspace.latex_font") == "Cambria Math"
    finally:
        sfm.math_font_typesets = original


def test_a_picked_latex_font_is_announced_and_reaches_the_renderers():
    """A successful pick has to be *announced*, not only stored.

    `latexFont` notifies on `changed`, and `MainViewModel` re-assembles the one
    `LatexStyle` all three LaTeX surfaces are handed on that signal — so a setter
    that writes the store without emitting leaves the family persisted, every
    surface rendering the previous font and the row's own "In use: …" note stale,
    until some unrelated setting happens to move. (The emit used to sit after
    `return True`, where it could never run.)

    The path resolution is patched rather than the font picked, so the test holds
    with no math font installed: `_latex_style` is what the renderers were actually
    handed, and comparing it against a *resolved* path is what makes the difference
    visible.
    """
    from python.viewmodel import settings_fonts as sfm
    from python.viewmodel.main_viewmodel import MainViewModel

    store = store_at(temp_dir() / CONFIG_FILENAME)
    view_model = MainViewModel(store)

    original_typesets = sfm.math_font_typesets
    original_path = sfm.math_font_path
    sfm.math_font_typesets = lambda family: True
    sfm.math_font_path = lambda family: f"/math-fonts/{family}.ttf" if family else ""
    try:
        # The built-in STIX: no family, no font file.
        assert view_model.settings.latexFont == ""
        assert view_model.calculator._latex_style.font == ""

        announced = []
        view_model.settings.changed.connect(lambda: announced.append(1))
        assert view_model.settings.trySetLatexFont("Test Math") is True

        assert announced, "the pick must announce itself on `changed`"
        assert view_model.settings.latexFont == "Test Math"
        assert view_model.settings.latexFontPath == "/math-fonts/Test Math.ttf"
        assert view_model.calculator._latex_style.font == "/math-fonts/Test Math.ttf"
    finally:
        sfm.math_font_typesets = original_typesets
        sfm.math_font_path = original_path


def test_accent_mode_is_validated_and_persisted():
    path = temp_dir() / CONFIG_FILENAME
    store = store_at(path)
    assert store.get("appearance.accent_mode") == "default"
    assert store.set("appearance.accent_mode", "nonsense") == "default"
    assert store.set("appearance.accent_mode", "system") == "system"
    assert store_at(path).get("appearance.accent_mode") == "system"


def test_a_config_from_before_accent_modes_keeps_its_colour():
    """Such a file applied `accent` directly, so it must not land on `default`."""
    path = temp_dir() / CONFIG_FILENAME
    path.write_text(
        "appearance:\n  theme: Dark\n  accent: '#ff8800'\n", encoding="utf-8"
    )
    store = store_at(path)
    assert store.get("appearance.accent_mode") == "custom"
    assert store.get("appearance.accent") == "#ff8800"


def test_numeric_values_are_clamped():
    path = temp_dir() / CONFIG_FILENAME
    store = store_at(path)
    assert store.set("workspace.latex_size", 999) == 96
    assert store.set("workspace.latex_size", 3) == 8
    assert store.set("workspace.code_size", 999) == 72
    assert store.set("workspace.code_size", 1) == 6
    assert store.set("workspace.keyboard_size", 0) == 6
    assert store.set("window.width", 10) == 860
    assert store.set("window.height", 999999) == 20000


def test_workspace_defaults_are_cross_platform_preference_lists():
    """The defaults must name Windows, macOS and Linux faces and be lists."""
    from python.fonts import split_families

    workspace = DEFAULTS["workspace"]
    code = split_families(workspace["code_family"])
    keyboard = split_families(workspace["keyboard_family"])
    # A list, not one name: the list is what Qt resolves each character against,
    # and QML cannot express it (its `font` type has no `families`).
    assert len(code) > 3 and len(keyboard) > 3
    assert "monospace" in code and "serif" in keyboard
    assert any("Consolas" in n or "Cascadia" in n for n in code)              # Windows
    assert any("Menlo" in n or "Monaco" in n or "SF Mono" in n for n in code)  # macOS
    assert any(n.startswith("DejaVu") for n in code)                          # Linux
    assert workspace["latex_font"] == ""      # "" = ziamath's bundled STIX Two Math
    assert (workspace["code_size"], workspace["keyboard_size"],
            workspace["latex_size"]) == (14, 16, 24)


def test_font_family_keys_keep_the_preference_list_verbatim():
    path = temp_dir() / CONFIG_FILENAME
    store = store_at(path)
    typed = "NoSuchFont, Consolas, monospace"
    assert store.set("workspace.code_family", typed) == typed
    assert store_at(path).get("workspace.code_family") == typed
    # An empty list is not a choice, so it falls back rather than sticking.
    assert store.set("workspace.code_family", "   ") == DEFAULTS["workspace"]["code_family"]
    assert store.set("workspace.latex_font", "Cambria Math") == "Cambria Math"


def test_a_pre_workspace_config_keeps_its_latex_size():
    """`rendering.latex_size` only moved; a file written before it must migrate."""
    path = temp_dir() / CONFIG_FILENAME
    path.write_text("rendering:\n  latex_size: 40\n", encoding="utf-8")
    assert store_at(path).get("workspace.latex_size") == 40


def test_the_old_fonts_key_wins_over_the_older_rendering_one():
    path = temp_dir() / CONFIG_FILENAME
    path.write_text(
        "rendering:\n  latex_size: 40\nfonts:\n  latex_size: 20\n", encoding="utf-8"
    )
    assert store_at(path).get("workspace.latex_size") == 20


def test_a_scalar_fonts_section_degrades_instead_of_crashing_the_migration():
    """A non-mapping ``fonts`` value must not replace the section: the old
    ``rendering.latex_size`` still migrates and the other workspace keys keep
    their defaults."""
    path = temp_dir() / CONFIG_FILENAME
    path.write_text("rendering:\n  latex_size: 40\nfonts: hello\n", encoding="utf-8")
    store = store_at(path)
    assert store.get("workspace.latex_size") == 40
    assert store.get("workspace.code_size") == DEFAULTS["workspace"]["code_size"]


def test_the_code_theme_and_brackets_move_out_of_appearance():
    """They were rows of the Interface section, so their keys lived under
    `appearance`; the section moved them, and the keys moved with them."""
    path = temp_dir() / CONFIG_FILENAME
    path.write_text(
        "appearance:\n  theme: Dark\n  code_theme: github\n  bracket_mode: custom\n"
        "  bracket_colors: '#ff0000,#00ff00'\n",
        encoding="utf-8",
    )
    store = store_at(path)
    assert store.get("workspace.code_theme") == "github"
    assert store.get("workspace.bracket_mode") == "custom"
    assert store.get("workspace.bracket_colors") == "#ff0000,#00ff00"
    assert store.get("appearance.theme") == "Dark"      # the rest stays put


def test_a_config_from_before_the_rename_keeps_its_faces():
    """The group was `fonts`; every key in it moved, not just the latex size."""
    path = temp_dir() / CONFIG_FILENAME
    path.write_text(
        "fonts:\n  code_family: Consolas, monospace\n  code_size: 20\n"
        "  keyboard_size: 18\n  latex_font: Cambria Math\n",
        encoding="utf-8",
    )
    store = store_at(path)
    assert store.get("workspace.code_family") == "Consolas, monospace"
    assert store.get("workspace.code_size") == 20
    assert store.get("workspace.keyboard_size") == 18
    assert store.get("workspace.latex_font") == "Cambria Math"


def test_the_new_group_wins_over_the_keys_it_moved_away_from():
    """A file the user has since edited through the new page: the old key is
    stale, so the value under `workspace` is the one to keep."""
    path = temp_dir() / CONFIG_FILENAME
    path.write_text(
        "appearance:\n  code_theme: github\nworkspace:\n  code_theme: solarized\n",
        encoding="utf-8",
    )
    assert store_at(path).get("workspace.code_theme") == "solarized"


def test_window_coordinates_and_flags():
    path = temp_dir() / CONFIG_FILENAME
    store = store_at(path)
    assert store.set("window.x", 120) == 120
    assert store.set("window.x", "abc") is None
    assert store.set("window.maximized", 1) is True
    assert store.set("window.remember", 0) is False


def test_corrupt_yaml_never_breaks_startup():
    path = temp_dir() / CONFIG_FILENAME
    path.write_text("{{{{ not yaml", encoding="utf-8")
    store = store_at(path)
    assert store.get("appearance.theme") == "Auto"
    assert "unreadable" in store.warning


def test_non_mapping_yaml_falls_back_to_defaults():
    path = temp_dir() / CONFIG_FILENAME
    path.write_text("- 1\n- 2\n", encoding="utf-8")
    store = store_at(path)
    assert store.values["appearance"]["theme"] == "Auto"


def test_malformed_keyboard_yaml_never_breaks_startup():
    """A hand-edited layout — a list at the root, or a scalar tab — must fall
    back to the numeric keypad rather than raise at boot."""
    import python.keyboard_config as kc

    for doc in ("- a\n- b\n", "basic: hello\n"):
        path = temp_dir() / "keyboard_config.yaml"
        path.write_text(doc, encoding="utf-8")
        original = kc.KEYBOARD_CONFIG_PATH
        kc.KEYBOARD_CONFIG_PATH = path
        try:
            tabs = kc.load_keyboard_tabs()
        finally:
            kc.KEYBOARD_CONFIG_PATH = original
        assert tabs and tabs[0]["key"] == "basic" and tabs[0]["keys"]


def test_a_key_can_carry_a_latex_label():
    """`latex` is optional artwork; `label` stays the plain fallback and
    `insert` stays what the key types."""
    import python.keyboard_config as kc

    path = temp_dir() / "keyboard_config.yaml"
    path.write_text(
        "basic:\n"
        "  title: Basic\n"
        "  grid:\n"
        "    - [{label: '√', latex: '\\sqrt{x}', insert: sqrt}]\n",
        encoding="utf-8",
    )
    original = kc.KEYBOARD_CONFIG_PATH
    kc.KEYBOARD_CONFIG_PATH = path
    try:
        tabs = kc.load_keyboard_tabs()
    finally:
        kc.KEYBOARD_CONFIG_PATH = original
    key = tabs[0]["keys"][0]
    assert key["label"] == "√"
    assert key["latex"] == r"\sqrt{x}"
    assert key["insert"] == "sqrt"


def test_a_tab_can_carry_a_shift_layer():
    """`shiftGrid` is a second full key layer; its labels join the glyph scan."""
    import python.keyboard_config as kc

    path = temp_dir() / "keyboard_config.yaml"
    path.write_text(
        "basic:\n"
        "  title: Basic\n"
        "  grid:\n"
        "    - ['a']\n"
        "  shiftGrid:\n"
        "    - ['A']\n",
        encoding="utf-8",
    )
    original = kc.KEYBOARD_CONFIG_PATH
    kc.KEYBOARD_CONFIG_PATH = path
    try:
        tabs = kc.load_keyboard_tabs()
        glyphs = kc.label_glyphs()
    finally:
        kc.KEYBOARD_CONFIG_PATH = original
    assert tabs[0]["keys"][0]["insert"] == "a"
    assert tabs[0]["shiftColumns"] == 1
    assert tabs[0]["shiftKeys"][0]["label"] == "A"
    assert tabs[0]["shiftKeys"][0]["insert"] == "A"
    assert "A" in glyphs


def test_the_greek_tab_displays_greek_and_inserts_english_names():
    """The Greek keyboard shows the glyph but types the English spelling.

    The layout follows GeoGebra's Greek keyboard: the QWERTY positions carry the
    alphabet, including that layout's duplicated phi and its final-sigma/sigma
    pair. `insert` is the ASCII name SymPy translates to LaTeX by itself, so the
    variable stays Pythonic; built-in collisions (`beta`, `gamma`, `zeta`, `pi`,
    `Chi`, `Lambda`) are the language's, and are overridden by defining that name
    in the variable list. `lambda` is a Python keyword, so the λ key types
    `lambda_` — the conventional escape and a valid identifier (SymPy spells it
    ``\lambda_{}``). `label` is the Greek glyph, rendered in the keyboard font;
    no `latex` keycap is involved.
    """
    import python.keyboard_config as kc
    from python.model.variable import validate_name

    tabs = kc.load_keyboard_tabs()
    greek = next(tab for tab in tabs if tab["key"] == "greek")

    def cells(keys, index):
        return [key for key in sorted(keys, key=lambda key: key["col"])
                if key["row"] == index]

    expected = [
        (greek["keys"], 0, "φςερτυθιοπ",
         ["varphi", "varsigma", "varepsilon", "rho", "tau",
          "upsilon", "theta", "iota", "omicron", "pi"]),
        (greek["keys"], 1, "ασδφγηξκλ",
         ["alpha", "sigma", "delta", "varphi", "gamma",
          "eta", "xi", "kappa", "lambda_"]),
        (greek["keys"], 2, "ζχψωβνμ",
         ["zeta", "chi", "psi", "omega", "beta", "nu", "mu"]),
        (greek["shiftKeys"], 0, "ΦΣΕΡΤΥΘΙΟΠ",
         ["Phi", "Sigma", "Epsilon", "Rho", "Tau",
          "Upsilon", "Theta", "Iota", "Omicron", "Pi"]),
        (greek["shiftKeys"], 1, "ΑΣΔΦΓΗΞΚΛ",
         ["Alpha", "Sigma", "Delta", "Phi", "Gamma",
          "Eta", "Xi", "Kappa", "Lambda"]),
        (greek["shiftKeys"], 2, "ΖΧΨΩΒΝΜ",
         ["Zeta", "Chi", "Psi", "Omega", "Beta", "Nu", "Mu"]),
    ]
    for keys, index, labels, inserts in expected:
        row = cells(keys, index)
        assert "".join(key["label"] for key in row) == labels
        assert [key["insert"] for key in row] == inserts

    every = greek["keys"] + greek["shiftKeys"]
    assert all("\u0370" <= key["label"] <= "\u03ff" for key in every)
    assert all(key["latex"] == "" for key in every)       # plain keyboard-font labels
    assert all(key["insert"].isascii() for key in every)
    assert all(validate_name(key["insert"]) for key in every)
    # The one name that cannot be typed as-is, and why the λ key is escaped.
    assert not validate_name("lambda")


def test_the_shipped_keyboard_uses_parser_spellings_and_full_pages():
    """The default pages are task-sized and every key inserts parser input.

    Broken keys used to hide among valid ones: `abs` is a Python builtin rather
    than a SymPy name, `log10` has no SymPy function, and `|`/`=` are not in the
    expression grammar. `∞` typed complex infinity (`zoo`) behind a real-infinity
    label. The rectangular pages keep a key's position predictable; the letter
    pages stay staggered on purpose.
    """
    import python.keyboard_config as kc

    tabs = kc.load_keyboard_tabs()
    assert [tab["key"] for tab in tabs] == [
        "basic", "alphabet", "greek", "functions",
        "algebra", "calculus", "symbols",
    ]
    for tab in tabs:
        if tab["key"] in {"alphabet", "greek"}:
            continue
        rows = {}
        for key in tab["keys"]:
            rows.setdefault(key["row"], []).append(key)
        assert all(len(keys) == tab["columns"] for keys in rows.values()), tab["key"]

    inserts = {key["insert"] for tab in tabs for key in tab["keys"]}
    assert not inserts & {"abs", "log10", "|", "=", "zoo"}
    assert "Eq" in inserts
    assert "oo" in inserts and "-oo" in inserts

    by_page = {
        tab["key"]: {key["insert"] for key in tab["keys"]}
        for tab in tabs
    }
    # Basic is the convenience page; the dedicated function pages stay pure.
    assert {"sqrt", "Abs"} <= by_page["basic"]
    assert not by_page["functions"] & {"pi", "E", "I", "x", "y"}
    assert not by_page["calculus"] & {"pi", "E", "I", "oo", "-oo"}
    assert not by_page["symbols"] & {"sin", "cos", "solve"}

    # Constructor and lower-case function share a column: Sum/summation,
    # Product/product.
    calculus = next(tab for tab in tabs if tab["key"] == "calculus")
    cells = {(key["row"], key["col"]): key["insert"] for key in calculus["keys"]}
    assert cells[(2, 0)] == "Sum" and cells[(2, 1)] == "summation"
    assert cells[(2, 2)] == "Product" and cells[(2, 3)] == "product"


def test_label_glyphs_cache_follows_the_layout_file():
    """The Settings keyboard-coverage hint re-reads this on every binding; the
    cache must still notice an edited layout."""
    import python.keyboard_config as kc

    path = temp_dir() / "keys.yaml"
    path.write_text(
        "basic:\n"
        "  title: Basic\n"
        "  grid:\n"
        "    - ['A']\n",
        encoding="utf-8",
    )
    assert kc.label_glyphs(path) == "A"

    path.write_text(
        "basic:\n"
        "  title: Basic\n"
        "  grid:\n"
        "    - ['B']\n",
        encoding="utf-8",
    )
    stat = path.stat()
    os.utime(path, ns=(stat.st_atime_ns, stat.st_mtime_ns + 1_000_000))
    assert kc.label_glyphs(path) == "B"


def test_custom_keyboards_copy_the_default_and_fall_back():
    """New files are numbered copies; a broken custom file leaves the default
    keyboard usable instead of collapsing to the numeric keypad."""
    import python.keyboard_config as kc

    folder = temp_dir() / "keyboards"
    first = kc.new_keyboard_file(folder)
    second = kc.new_keyboard_file(folder)
    assert first.name == "keyboard-1.yaml"
    assert second.name == "keyboard-2.yaml"
    assert kc.load_keyboard_tabs(first)[0]["key"] == "basic"

    broken = folder / "broken.yaml"
    broken.write_text("- not a mapping\n", encoding="utf-8")
    tabs, error = kc.load_keyboard_layout(broken)
    assert tabs[0]["key"] == "basic"
    assert error and "broken.yaml" in error
    assert [path.name for path in kc.keyboard_files(folder)] == [
        "broken.yaml", "keyboard-1.yaml", "keyboard-2.yaml",
    ]


def test_settings_creates_and_selects_a_custom_keyboard():
    from python.viewmodel.settings_viewmodel import SettingsViewModel

    store = store_at(temp_dir() / CONFIG_FILENAME)
    vm = SettingsViewModel(store)
    assert vm.suggestKeyboardName() == "myboard-1"
    name = vm.newKeyboardLayout("mine", "")
    assert name == "mine.yaml"
    assert vm.keyboardLayout == name
    assert name in vm.keyboardLayouts
    assert Path(vm.keyboardFolder, name).is_file()
    assert vm.keyboardError == ""
    # A second copy can use an existing custom file as its source.
    second = vm.newKeyboardLayout("copy", name)
    assert second == "copy.yaml"
    assert Path(vm.keyboardFolder, second).is_file()
    assert vm.newKeyboardLayout("../escape", "") == ""
    assert vm.keyboardError != ""
    assert vm.newKeyboardLayout("mine", "") == ""   # collision, no overwrite
    assert vm.newKeyboardLayout("myboard-1", "") == "myboard-1.yaml"
    assert vm.suggestKeyboardName() == "myboard-2"


def test_a_keyboard_layout_name_cannot_escape_its_folder():
    path = temp_dir() / CONFIG_FILENAME
    store = store_at(path)
    assert store.get("workspace.keyboard_layout") == ""
    assert store.set("workspace.keyboard_layout", "../evil.yaml") == ""
    assert store.set("workspace.keyboard_layout", "notes.txt") == ""
    assert store.set("workspace.keyboard_layout", "keyboard-1.yaml") == \
        "keyboard-1.yaml"


def test_zen_fullscreen_round_trips():
    path = temp_dir() / "config.yaml"
    store = SettingsStore(path, False)
    assert store.get("workspace.zen_fullscreen") is False
    assert store.set("workspace.zen_fullscreen", True) is True
    reloaded = SettingsStore(path, False)
    reloaded.load()
    assert reloaded.get("workspace.zen_fullscreen") is True


def test_writes_are_atomic_and_leave_no_temp_file():
    path = temp_dir() / CONFIG_FILENAME
    store = store_at(path)
    store.set("appearance.theme", "Light")
    assert store.save() is True
    leftovers = [p.name for p in path.parent.iterdir() if p.name.endswith(".tmp")]
    assert leftovers == []


def test_unwritable_target_keeps_values_in_memory_and_warns():
    blocker = temp_dir() / "blocker"
    blocker.write_text("not a directory", encoding="utf-8")
    store = store_at(blocker / CONFIG_FILENAME)
    assert store.set("appearance.theme", "Dark") == "Dark"   # still applied
    assert store.get("appearance.theme") == "Dark"
    assert store.warning != ""


def test_reset_restores_every_default():
    path = temp_dir() / CONFIG_FILENAME
    store = store_at(path)
    store.set("appearance.theme", "Dark")
    store.set("workspace.latex_size", 40)
    store.reset()
    assert store.values == DEFAULTS
    assert store_at(path).get("appearance.theme") == "Auto"


def test_portable_store_writes_into_the_data_dir():
    root = temp_dir()
    (root / "data").mkdir()
    store = SettingsStore.open(root, {}, "windows")
    assert store.is_portable is True
    store.set("appearance.theme", "Dark")
    assert (root / "data" / CONFIG_FILENAME).is_file()


def test_open_prefers_the_system_dir_without_a_data_dir():
    root = temp_dir()
    appdata = temp_dir()
    store = SettingsStore.open(root, {"APPDATA": str(appdata)}, "windows")
    assert store.is_portable is False
    assert store.path == appdata / "Symplify" / CONFIG_FILENAME


# --------------------------------------------------------------------------
# The accent: mode in effect vs. the colour the user picked
# --------------------------------------------------------------------------

def test_the_accent_ramp_reproduces_the_recorded_vectors():
    """The port against the ramps Windows published, as recorded by the reference.

    `tests/golden_accent_palettes.json` is a documented sample of
    `windowsthemefinetuner`'s corpus: accent colour in, the seven-entry
    `AccentPalette` ramp the shell wrote out, read back after the colour was pushed
    through its accent preference. Both pipelines are in the sample, because both
    quantise differently and each has its own way of being wrong.
    """
    from python.accent import palette

    fixture = json.loads(
        (Path(__file__).parent / "golden_accent_palettes.json").read_text(encoding="utf-8")
    )
    vectors = fixture["vectors"]
    assert len(vectors) == 63                      # the sample, not the whole corpus

    def errors(case):
        want = tuple(tuple(shade) for shade in case["palette"])
        return [abs(a - b) for w, h in zip(want, palette(tuple(case["rgb"])))
                for a, b in zip(w, h)]

    # Lab path: byte-exact, with the reference project's one-unit budget for the
    # colours whose channel lands within an ulp of a .5 boundary — measured there
    # as about one colour in a hundred, and never twice in one colour.
    lab = [case for case in vectors if case["pipeline"] == "lab"]
    total = sum(sum(errors(case)) for case in lab)
    worst = max(max(errors(case)) for case in lab)
    assert total <= len(lab) // 100 + 1 and worst <= 1

    # HSL path: the same shape, but its last bit is not reachable at all — the
    # quantiser there truncates where the Lab path rounds, and the shell's own
    # arithmetic lands a unit either side.
    hsl = [case for case in vectors if case["pipeline"] == "hsl"]
    assert max(max(errors(case)) for case in hsl) <= 1


def test_the_shell_picks_the_ramp_path_per_colour():
    """Lab for ordinary colours; the ends of the range and near-neutrals go HSL."""
    from python.accent import uses_lab_pipeline

    assert uses_lab_pipeline((0x00, 0x78, 0xD4)) is True
    assert uses_lab_pipeline((0x25, 0x82, 0x92)) is True
    assert uses_lab_pipeline((255, 255, 255)) is False     # L outside the window
    assert uses_lab_pipeline((0, 0, 0)) is False
    assert uses_lab_pipeline((128, 128, 128)) is False     # no saturation at all


def test_the_two_shades_windows_paints_with_are_the_ones_we_use():
    """Light mode paints the ramp's ``dark1``, dark mode its ``light2``.

    ``#258292`` is the case the reference project started from, quoted from the
    shell: these are the two colours it reports for that accent.
    """
    from python.accent import for_scheme

    assert for_scheme("#258292", dark=False) == "#1d6978"
    assert for_scheme("#258292", dark=True) == "#71d4db"


def test_the_variant_trio_is_ordered_darkest_to_lightest():
    """``(light-mode shade, the accent, dark-mode shade)`` — the ramp's three."""
    from python.accent import variants
    from python.viewmodel.settings_viewmodel import SettingsViewModel

    store = store_at(temp_dir() / CONFIG_FILENAME)
    store.update({"appearance.accent_mode": "custom", "appearance.accent": "#0078d4"})
    vm = SettingsViewModel(store)
    darker, primary, lighter = variants("#0078d4")

    assert primary == "#0078d4"                     # the accent is its own primary
    assert darker == vm.accentForScheme(False)      # light theme takes the darker
    assert lighter == vm.accentForScheme(True)      # dark theme the lighter
    # Each step moves the way its name says. A channel already at 0 (the red of
    # #0078d4) cannot decrease, so the test is "no channel moves the wrong way,
    # and at least one moves".
    def channels(h):
        h = h.lstrip("#")
        return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))
    down = channels(darker), channels(primary)
    up = channels(lighter), channels(primary)
    assert all(d <= p for d, p in zip(*down)) and any(d < p for d, p in zip(*down))
    assert all(light >= p for light, p in zip(*up)) and any(light > p for light, p in zip(*up))


def test_accent_shading_clamps_and_tolerates_bad_input():
    from python.accent import for_scheme, variants

    # White and black are outside the HSL lightness window, so their own lightness
    # is clamped into it first and the shades spread from there — neither can come
    # back unchanged.
    assert for_scheme("#ffffff", dark=False) == "#b2b2b2"
    assert for_scheme("#ffffff", dark=True) == "#d8d8d8"
    assert for_scheme("#000000", dark=False) == "#333333"
    assert for_scheme("#000000", dark=True) == "#595959"
    assert for_scheme("not a colour", dark=True) == "not a colour"
    assert variants("not a colour") == ("not a colour",)


def test_shading_follows_one_rule_for_every_mode():
    """The same derivation for default/system/custom, on any platform."""
    from python.accent import for_scheme
    from python.viewmodel.settings_viewmodel import SettingsViewModel

    store = store_at(temp_dir() / CONFIG_FILENAME)
    store.update({"appearance.accent_mode": "custom", "appearance.accent": "#0078d4"})
    vm = SettingsViewModel(store)
    # Light takes the darker variant, dark the lighter — no mode is special.
    assert vm.accentForScheme(False) == for_scheme("#0078d4", False)
    assert vm.accentForScheme(True) == for_scheme("#0078d4", True)
    assert vm.accentForScheme(False) != vm.accentForScheme(True)

    vm.accentMode = "default"
    base = DEFAULTS["appearance"]["accent"]
    assert vm.accentForScheme(False) == for_scheme(base, False)
    assert vm.accentForScheme(True) == for_scheme(base, True)

    # `system` derives from the OS base the same way, so the app behaves
    # identically on platforms whose toolkit offers no per-scheme accent at all.
    vm.accentMode = "system"
    assert vm.accentForScheme(False) == for_scheme(vm.accent, False)
    assert vm.accentForScheme(True) == for_scheme(vm.accent, True)


def test_the_shading_switch_turns_the_finetuning_off():
    from python.viewmodel.settings_viewmodel import SettingsViewModel

    store = store_at(temp_dir() / CONFIG_FILENAME)
    store.update({"appearance.accent_mode": "custom", "appearance.accent": "#0078d4"})
    vm = SettingsViewModel(store)
    assert vm.accentShading is True                 # on by default

    vm.accentShading = False
    # Off: the colour verbatim, in both schemes.
    assert vm.accentForScheme(False) == vm.accentForScheme(True) == "#0078d4"
    assert store.get("appearance.accent_shading") is False

    vm.accentShading = True
    assert vm.accentForScheme(True) != "#0078d4"


def test_the_preview_strip_shows_the_variant_trio_or_the_flat_colour():
    """What the swatches beside the colour dropdown show, per switch state."""
    from python.accent import variants
    from python.viewmodel.settings_viewmodel import SettingsViewModel

    store = store_at(temp_dir() / CONFIG_FILENAME)
    store.update({"appearance.accent_mode": "custom", "appearance.accent": "#0078d4"})
    vm = SettingsViewModel(store)
    assert vm.accentPreview == list(variants("#0078d4"))
    assert len(vm.accentPreview) == 3          # light-mode, base, dark-mode

    vm.accentShading = False
    assert vm.accentPreview == ["#0078d4"]     # one flat swatch
    # It follows the accent in use, not the stored custom colour: in `system`
    # mode the stored colour is irrelevant.
    vm.accentMode = "system"
    assert vm.accentPreview == [vm.accent]


def test_the_picked_colour_updates_at_once_but_writes_lazily():
    """A picker drag emits per mouse move; the disk write must not follow it.

    The timer itself is asserted rather than awaited: this suite has no event
    loop (and creating one would install an application other tests' palette
    lookups would then see), so the flush is invoked directly, which is exactly
    what the timer's timeout would do.
    """
    from python.viewmodel.settings_viewmodel import SettingsViewModel

    store = store_at(temp_dir() / CONFIG_FILENAME)
    vm = SettingsViewModel(store)
    original = store.get("appearance.accent")

    for step in ("#ff0000", "#00ff00", "#0000ff", "#ffff00"):
        vm.customAccent = step
        # In effect immediately — the accent applies live, the preview follows…
        assert vm.customAccent == step
        # …and nothing is written yet; the value waits in the viewmodel.
        # (The timer itself cannot be asserted here: QTimer.start() does not
        # activate without an application, so the real firing is covered by the
        # app probe instead.)
        assert vm._pending_accent == step
        assert store.get("appearance.accent") == original

    vm._flush_pending_accent()          # what the timer firing does
    assert store.get("appearance.accent") == "#ffff00"
    assert store_at(temp_dir() / CONFIG_FILENAME) is not None   # still readable
    vm._flush_pending_accent()          # idempotent: nothing pending any more
    assert store.get("appearance.accent") == "#ffff00"

    # An invalid colour is still ignored outright.
    vm.customAccent = "not a colour"
    assert vm.customAccent == "#ffff00"


def test_the_os_finetuning_option_states_its_conditions():
    """Windows only, system accent, shading on — and it needs captured values.

    Including the round trip: switching the option off must leave its own row
    usable.
    """
    from python.viewmodel.settings_viewmodel import SettingsViewModel

    store = store_at(temp_dir() / CONFIG_FILENAME)
    store.update({"appearance.accent_mode": "custom"})
    vm = SettingsViewModel(store)

    # On Windows the option exists (whether it is usable is separate)...
    assert vm.accentOsShadingSupported is True
    # ...but not while another accent mode is selected.
    assert vm.accentOsShadingAvailable is False
    vm.accentMode = "system"
    # Headless there is no palette, so the OS values were never captured: even
    # with all three conditions met there is nothing to prefer.
    assert vm.accentOsShadingAvailable is False

    vm.accentShading = False
    assert vm.accentOsShadingAvailable is False
    vm.accentShading = True
    # The stored preference itself is independent of availability.
    assert vm.accentOsShading is True                # on by default

    # With the OS values captured the option is usable whenever System and
    # shading are on — and switching it off keeps its own row usable. It used to
    # ask `_system_scheme_accent`, which answers "" while the option is off, so
    # the row disabled itself and the option could only ever be turned off.
    vm._system_accents = {"light": "#0078d4", "dark": "#005a9e"}
    assert vm.accentOsShadingAvailable is True
    vm.accentOsShading = False
    assert store.get("appearance.accent_os_shading") is False
    assert vm.accentOsShadingAvailable is True       # the row stays live
    vm.accentOsShading = True
    assert vm.accentForScheme(False) == "#0078d4"    # and the OS values apply
    assert vm.accentForScheme(True) == "#005a9e"
    vm.accentOsShading = False
    assert store.get("appearance.accent_os_shading") is False


def test_os_finetuning_off_falls_back_to_the_blend():
    """Turning it off must change which accent is applied, not just be stored."""
    from python.accent import for_scheme
    from python.viewmodel.settings_viewmodel import SettingsViewModel

    store = store_at(temp_dir() / CONFIG_FILENAME)
    store.update({"appearance.accent_mode": "system"})
    vm = SettingsViewModel(store)
    for dark in (False, True):
        # With no OS values available the blend is what is applied either way.
        assert vm.accentForScheme(dark) == for_scheme(vm.accent, dark)
    vm.accentOsShading = False
    for dark in (False, True):
        assert vm.accentForScheme(dark) == for_scheme(vm.accent, dark)


def test_switching_accent_mode_announces_the_accent():
    """The QML accent owner listens to `accentChanged`; a mode switch is one."""
    from python.viewmodel.settings_viewmodel import SettingsViewModel

    store = store_at(temp_dir() / CONFIG_FILENAME)
    vm = SettingsViewModel(store)
    seen = []
    vm.accentChanged.connect(lambda: seen.append(vm.accentMode))
    vm.accentMode = "system"
    assert seen == ["system"]
    vm.accentMode = "default"
    assert seen == ["system", "default"]


def test_accent_mode_decides_the_colour_in_effect():
    from python.viewmodel.settings_viewmodel import SettingsViewModel

    store = store_at(temp_dir() / CONFIG_FILENAME)
    vm = SettingsViewModel(store)
    assert vm.accentMode == "default"
    assert vm.accent == DEFAULTS["appearance"]["accent"]

    vm.customAccent = "#ff8800"                 # stored, but not in effect yet
    assert vm.customAccent == "#ff8800"
    assert vm.accent == DEFAULTS["appearance"]["accent"]

    vm.accentMode = "custom"
    assert vm.accent == "#ff8800"

    vm.accentMode = "default"                   # the pick survives a mode change
    assert vm.accent == DEFAULTS["appearance"]["accent"]
    vm.accentMode = "custom"
    assert vm.accent == "#ff8800"


def test_system_accent_does_not_use_the_custom_colour():
    """`system` reads the palette, so whatever was picked must not leak in."""
    from PySide6.QtGui import QColor

    from python.viewmodel.settings_viewmodel import SettingsViewModel

    store = store_at(temp_dir() / CONFIG_FILENAME)
    store.update({"appearance.accent": "#ff8800", "appearance.accent_mode": "system"})
    vm = SettingsViewModel(store)
    assert QColor(vm.accent).isValid()
    assert vm.accent != "#ff8800"


def test_an_invalid_picked_colour_is_ignored():
    from python.viewmodel.settings_viewmodel import SettingsViewModel

    store = store_at(temp_dir() / CONFIG_FILENAME)
    vm = SettingsViewModel(store)
    vm.customAccent = "not a colour"
    assert vm.customAccent == DEFAULTS["appearance"]["accent"]


def test_reset_discards_a_pending_accent_write():
    """A pick that settled moments before reset must not fire after it and
    resurrect the colour the user just wiped."""
    from python.viewmodel.settings_viewmodel import SettingsViewModel

    store = store_at(temp_dir() / CONFIG_FILENAME)
    vm = SettingsViewModel(store)
    vm.customAccent = "#ff0000"          # pending, not yet written
    assert vm._pending_accent == "#ff0000"
    vm.resetToDefaults()
    assert vm._pending_accent is None
    vm._flush_pending_accent()           # what the timer would do after reset
    assert store.get("appearance.accent") == DEFAULTS["appearance"]["accent"]
    assert vm.customAccent == DEFAULTS["appearance"]["accent"]


def test_size_changes_coalesce_the_file_write():
    """A spin-box step must be live and must not dump YAML per step.

    The first change persists at once (a single setter keeps the store's
    contract); steps inside the cooldown are staged in memory and written once
    when it ends (or on quit). The timer itself needs an event loop, so this
    drives the same flush the timer calls.
    """
    from python.viewmodel.settings_viewmodel import SettingsViewModel

    path = temp_dir() / CONFIG_FILENAME
    store = store_at(path)
    viewmodel = SettingsViewModel(store)
    saves = []
    original = store.save

    def counting():
        saves.append(1)
        return original()

    store.save = counting
    try:
        viewmodel.latexSize = 20
        assert viewmodel.latexSize == 20
        assert store.get("workspace.latex_size") == 20
        assert len(saves) == 1              # a single change is on disk at once

        viewmodel.latexSize = 21
        viewmodel.latexSize = 22
        assert store.get("workspace.latex_size") == 22   # live in memory
        assert len(saves) == 1              # inside the cooldown: no write yet

        viewmodel._flush_size_save()        # what the timer / quit does
        assert len(saves) == 2
        assert store_at(path).get("workspace.latex_size") == 22
    finally:
        store.save = original


# --------------------------------------------------------------------------
# Font resolution. Needs a real QApplication (QFontDatabase aborts without one
# rather than raising, and glyph coverage has to be measured), so it runs in a
# subprocess like the bootstrap tests.
# --------------------------------------------------------------------------

FONT_SCRIPT = r"""
import pathlib, sys, tempfile
from PySide6.QtWidgets import QApplication
from python.settings import SettingsStore
from python.viewmodel.settings_viewmodel import SettingsViewModel

app = QApplication(sys.argv)
store = SettingsStore(pathlib.Path(tempfile.mkdtemp()) / "config.yaml")
store.load()
vm = SettingsViewModel(store)

# The font handed to QML carries the whole list, which is what lets Qt resolve
# each character against the next family (a real per-character fallback).
vm.codeFamily = "Consolas, Cambria"
print("CHAIN", "|".join(vm.codeFont.families()))
print("SIZE", vm.codeFont.pixelSize())

# An uninstalled name is skipped for display, but stays in the font Qt gets.
vm.codeFamily = "NoSuchFont_XYZ, Consolas"
print("DISPLAY", vm.codeFontFamily)
print("KEPT", "|".join(vm.codeFont.families()))

# Keyboard coverage is where a gap would actually show: the layout has ∛, which
# Consolas lacks and Cambria has. A gap in the primary face is covered by the
# fallback; a glyph no family has is reported. LaTeX keys keep their labels in
# the required set because that label is the fallback if rendering fails.
vm.keyboardFamily = "Consolas, Cambria"
print("COVERED", repr(vm.keyboardMissingGlyphs))
vm.keyboardFamily = "Consolas"
print("UNCOVERED", repr(vm.keyboardMissingGlyphs))

# Generic keywords expand into real families (Qt cannot look up "monospace")
# and their extra members are counted as fallbacks.
vm.keyboardFamily = "serif"
print("KEYWORD_COUNT", vm.keyboardFallbackCount)

# The shipped default covers every glyph the layout shows.
vm.keyboardFamily = ""
print("DEFAULT", vm.keyboardFontFamily)
print("COUNT", vm.keyboardFallbackCount)
print("MISSING", repr(vm.keyboardMissingGlyphs))
"""


def run_font_script() -> dict:
    """Run the font-resolution report in a fresh interpreter (needs a QApplication)."""
    env = {**os.environ}
    env.pop("QT_QPA_PLATFORM", None)
    result = subprocess.run(
        [sys.executable, "-c", FONT_SCRIPT],
        cwd=str(REPO_ROOT), env=env, capture_output=True, text=True, timeout=180,
    )
    assert result.returncode == 0, result.stderr
    report = {}
    for line in result.stdout.splitlines():
        parts = line.split(None, 1)
        if parts and parts[0].isupper():
            report[parts[0]] = parts[1].strip("'\"") if len(parts) > 1 else ""
    return report


def test_the_font_handed_to_qml_carries_the_whole_family_list():
    """Qt only falls back per character when it receives the list, not one name."""
    report = run_font_script()
    assert report["CHAIN"] == "Consolas|Cambria"
    assert report["SIZE"] == "14"
    # An uninstalled name is skipped for *display* but still passed to Qt, which
    # simply skips it during lookup.
    assert report["DISPLAY"] == "Consolas"
    assert report["KEPT"] == "NoSuchFont_XYZ|Consolas"


def test_a_glyph_missing_from_one_face_is_covered_by_the_next():
    """Fallback covers the keyboard's ∛ and floor/ceiling brackets despite Consolas."""
    report = run_font_script()
    assert report["COVERED"] == ""
    assert report["UNCOVERED"] == "∛⌈⌉⌊⌋"    # nothing in that list can draw them


def test_the_default_font_chains_cover_what_they_typeset():
    report = run_font_script()
    assert report["DEFAULT"] != ""
    assert int(report["MISSING"] == "")    # the shipped chain has no gaps
    # A generic keyword expands into real families, which is why the default of
    # either row ships more than one name and still needs no coverage warning.
    assert int(report["KEYWORD_COUNT"]) > 0
    assert int(report["COUNT"]) > 0


# --------------------------------------------------------------------------
# The window's startup size (read by MainWindow.qml at creation)
# --------------------------------------------------------------------------

def test_startup_size_follows_the_remembered_geometry():
    from python.viewmodel.settings_viewmodel import SettingsViewModel

    store = store_at(temp_dir() / CONFIG_FILENAME)
    store.update({"window.remember": True, "window.width": 1024, "window.height": 620})
    vm = SettingsViewModel(store)
    assert (vm.startupWidth, vm.startupHeight) == (1024, 620)


def test_startup_size_ignores_a_remembered_geometry_when_not_remembering():
    from python.viewmodel.settings_viewmodel import SettingsViewModel

    store = store_at(temp_dir() / CONFIG_FILENAME)
    store.update({"window.remember": False, "window.width": 1024, "window.height": 620})
    vm = SettingsViewModel(store)
    assert vm.startupWidth == DEFAULTS["window"]["width"]
    assert vm.startupHeight == DEFAULTS["window"]["height"]


# --------------------------------------------------------------------------
# What the window does with the remembered geometry — position only, since the
# size is declarative (see _restore_geometry)
# --------------------------------------------------------------------------

class FakeWindow(QObject):
    """Just enough of a QQuickWindow for the geometry logic, with no Qt app."""

    widthChanged = Signal()
    heightChanged = Signal()
    xChanged = Signal()
    yChanged = Signal()
    visibleChanged = Signal()
    closing = Signal()

    def __init__(self):
        super().__init__()
        self._props = {"visible": True, "width": 1180, "height": 760, "x": 0, "y": 0}
        self.maximized = False

    def setProperty(self, name, value):
        self._props[name] = value

    def property(self, name):
        return self._props.get(name)

    def showMaximized(self):
        self.maximized = True

    def windowState(self):
        return Qt.WindowState.WindowNoState


def window_with(store_values):
    from python.viewmodel.settings_viewmodel import SettingsViewModel

    store = store_at(temp_dir() / CONFIG_FILENAME)
    store.update({"window.remember": True, **store_values})
    window = FakeWindow()
    SettingsViewModel(store).attachWindow(window)
    return window


def test_windowed_restore_applies_the_remembered_position():
    window = window_with({"window.maximized": False, "window.x": 250, "window.y": 180})
    assert (window.property("x"), window.property("y")) == (250, 180)
    assert window.maximized is False


def test_a_maximized_window_still_gets_its_position_applied():
    """Windows restores a dragged-out maximized window to the rect Qt records as
    its normal geometry, and that rect is this x/y. Leaving it at the QML default
    (0, 0) is what made such a window land on the screen's top-left corner."""
    window = window_with({"window.maximized": True, "window.x": 250, "window.y": 180})
    assert (window.property("x"), window.property("y")) == (250, 180)


def test_turning_remember_on_mid_session_starts_tracking():
    """attachWindow skips the wiring when remember is off at startup; turning it
    on later must start tracking, or the final geometry is silently lost."""
    from python.viewmodel.settings_viewmodel import SettingsViewModel

    store = store_at(temp_dir() / CONFIG_FILENAME)
    store.update({"window.remember": False})
    vm = SettingsViewModel(store)
    window = FakeWindow()
    vm.attachWindow(window)               # off at startup -> no wiring
    vm.rememberWindow = True              # turn on mid-session
    window.setProperty("width", 900)
    window.setProperty("height", 600)
    window.closing.emit()                 # what Window.closing does on quit
    assert store.get("window.width") == 900
    assert store.get("window.height") == 600


def test_the_drag_fix_is_a_no_op_off_windows():
    """install() must leave the manager alone where there is no user32 — the
    module builds its WinDLL at import and the caption press would otherwise be
    wired into a platform that has no such message."""
    from python import window_drag

    class Manager:
        pass

    original = window_drag.WINDOWS
    window_drag.WINDOWS = False
    try:
        assert window_drag.install(Manager) is Manager
    finally:
        window_drag.WINDOWS = original


# --------------------------------------------------------------------------
# The RinUI bootstrap (needs a fresh process: RinUI's config is process-wide)
# --------------------------------------------------------------------------

BOOT_SCRIPT = r"""
import json, os, sys
from pathlib import Path

root = Path(sys.argv[1])
from python.rinui_bootstrap import prepare

runtime = prepare(root)
settings, RinUIWindow = runtime.settings, runtime.window_class

from PySide6.QtCore import QCoreApplication

app = QCoreApplication([])          # init_config() resolves QStandardPaths

from RinUI.core import launcher
from RinUI.core.config import RinConfig

launcher.init_config()              # our wrapper: RinUI's load, then our values
print("STORE", settings.path)
print("THEME", settings.get("appearance.theme"))
print("BACKDROP", settings.get("appearance.backdrop"))
print("ACCENT", settings.get("appearance.accent"))
print("ACCENT_MODE", settings.get("appearance.accent_mode"))
print("RINUI", json.dumps(RinConfig.config, sort_keys=True))
print("RINUI_CONFIG_EXISTS", RinConfig.full_path.exists())
RinConfig["theme"] = {"current_theme": "Light"}       # must not touch disk
RinConfig.upload_config("theme_color", "#000000")
print("RINUI_CONFIG_EXISTS_AFTER_WRITES", RinConfig.full_path.exists())
print("ROOT_ENTRIES", sorted(p.name for p in root.iterdir()))
# our own config directory holds our file only; RinUI writes nothing at import
print("CONFIG_DIR_ENTRIES", sorted(p.name for p in settings.path.parent.iterdir()))
print("WINDOW", RinUIWindow.__name__)
print("VERSION", runtime.rinui_version)
"""


def run_bootstrap(root: Path, appdata: Path) -> dict:
    """Run the bootstrap in a fresh interpreter and parse its report."""
    result = subprocess.run(
        [sys.executable, "-c", BOOT_SCRIPT, str(root)],
        cwd=str(REPO_ROOT),
        env={
            **os.environ,
            "APPDATA": str(appdata),
            # AppLocalDataLocation comes from LOCALAPPDATA; point it at the
            # throwaway directory too, so a stray write cannot reach the user's
            # real profile (and the test can see it if it happens).
            "LOCALAPPDATA": str(appdata),
            "PYTHONPATH": str(REPO_ROOT),
        },
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert result.returncode == 0, result.stderr
    report = {}
    for line in result.stdout.splitlines():
        if " " in line and line.split(" ", 1)[0].isupper():
            key, value = line.split(" ", 1)
            report[key] = value
    return report


def test_bootstrap_migrates_removes_and_never_writes_again():
    root = temp_dir()
    appdata = temp_dir()
    (root / "qml").mkdir()                      # unrelated content must survive
    legacy = root / "RinUI" / "config"
    legacy.mkdir(parents=True)
    (legacy / "rin_ui.json").write_text(json.dumps({
        "theme": {"current_theme": "Dark"},
        "theme_color": "#ff8800",
        "backdrop_effect": "acrylic",
    }), encoding="utf-8")

    report = run_bootstrap(root, appdata)

    # the legacy directory is gone, the app root is otherwise untouched
    assert report["ROOT_ENTRIES"] == "['qml']"
    assert not (root / "RinUI").exists()
    # its values were folded into our settings file
    assert report["THEME"] == "Dark"
    assert report["BACKDROP"] == "acrylic"
    assert report["ACCENT"] == "#ff8800"
    assert report["ACCENT_MODE"] == "custom"   # a real pick arrives as one
    assert str(appdata) in report["STORE"]
    # RinUI runs on our values but can no longer persist anything
    assert '"current_theme": "Dark"' in report["RINUI"]
    assert '"backdrop_effect": "acrylic"' in report["RINUI"]
    assert report["RINUI_CONFIG_EXISTS_AFTER_WRITES"] == "False"
    assert report["CONFIG_DIR_ENTRIES"] == "['config.yaml']"
    assert report["WINDOW"] == "RinUIWindow"
    assert report["VERSION"].count(".") >= 1


def test_bootstrap_keeps_default_mode_for_a_default_coloured_legacy_accent():
    """A legacy colour equal to RinUI's own default was never a pick, so the
    migration must leave the mode on `default` instead of pinning `custom`."""
    root = temp_dir()
    appdata = temp_dir()
    legacy = root / "RinUI" / "config"
    legacy.mkdir(parents=True)
    (legacy / "rin_ui.json").write_text(json.dumps({
        "theme_color": DEFAULTS["appearance"]["accent"],
    }), encoding="utf-8")

    report = run_bootstrap(root, appdata)
    assert report["ACCENT_MODE"] == "default"


def test_bootstrap_leaves_the_launch_dir_clean_without_a_legacy_config():
    root = temp_dir()
    appdata = temp_dir()
    report = run_bootstrap(root, appdata)
    assert report["ROOT_ENTRIES"] == "[]"
    assert report["RINUI_CONFIG_EXISTS_AFTER_WRITES"] == "False"
    assert report["CONFIG_DIR_ENTRIES"] == "['config.yaml']"
    assert report["THEME"] == "Auto"


def test_bootstrap_second_run_keeps_the_users_own_settings():
    """A legacy file on a *later* run must not clobber the settings file."""
    root = temp_dir()
    appdata = temp_dir()
    run_bootstrap(root, appdata)

    store = SettingsStore.open(root, {"APPDATA": str(appdata)}, "windows")
    store.set("appearance.theme", "Light")

    report = run_bootstrap(root, appdata)
    assert report["THEME"] == "Light"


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
