"""Application settings: where they live and how they are stored.

Pure Python (no Qt) so the whole store is testable headless.

**Location**, in priority order:

1. *Portable*: if a ``data`` directory exists next to the app (the exe's
   directory when frozen, the repository root otherwise), settings live in
   ``<root>/data/config.yaml`` — ship that folder and the app is
   self-contained.
2. Otherwise the platform's user configuration directory:

   =========  ===========================================================
   Windows    ``%APPDATA%\\Symplify\\config.yaml`` (falls back to
              ``%LOCALAPPDATA%``, then the home directory)
   Linux      ``$XDG_CONFIG_HOME/symplify/config.yaml`` (falls back to
              ``~/.config/symplify/config.yaml``)
   macOS      ``~/Library/Application Support/Symplify/config.yaml``
   =========  ===========================================================

**Format** is YAML: PyYAML is already a dependency (the keyboard layout uses
it), it tolerates comments in a hand-edited file, and one library both reads and
writes it. Writes are **atomic** — a temporary file in the same directory plus
``os.replace`` — so a crash or a full disk cannot leave a half-written config.

A broken or hand-edited file never breaks startup: unknown keys are preserved,
known keys are validated and clamped, and anything unreadable falls back to the
defaults (with ``warning`` set for the UI to show).
"""

import copy
import os
import re
import sys
from pathlib import Path
from typing import Any

import yaml

from .brackets import DEFAULT_COLORS as DEFAULT_BRACKET_COLORS
from .brackets import parse_colors
from .code_themes import DEFAULT_FAMILY as DEFAULT_CODE_THEME
from .code_themes import family_ids
from .fonts import DEFAULT_CODE_FAMILY, DEFAULT_KEYBOARD_FAMILY
from .parse_options import DEFAULT_OPTIONS

#: Directory (next to the app) whose presence switches on portable mode.
PORTABLE_DIRNAME = "data"

#: Settings file name inside the resolved configuration directory.
CONFIG_FILENAME = "config.yaml"

#: Folder name used under the platform's config directory.
APP_DIRNAME = "Symplify"

#: Every setting the app understands, with its default.
DEFAULTS: dict[str, Any] = {
    "version": 2,
    "appearance": {
        "theme": "Auto",          # Auto | Light | Dark
        "language": "system",     # system | language code (see i18n/*.qm)
        "backdrop": "mica",       # mica | acrylic | tabbed | none (Windows only)
        "accent": "#605ed2",      # the CUSTOM accent colour, #rrggbb (accent_mode == custom)
        "accent_mode": "default", # default (RinUI's own colour) | system (QPalette) | custom
        # Finetune the accent per colour scheme with our own WinUI-style steps,
        # for every mode. Off uses each colour exactly as it is.
        "accent_shading": True,
        # Use the OS's own tuned accent per scheme where it has one (Windows)
        # instead of deriving it. Only meaningful with the system accent
        # and shading on; see SettingsViewModel.accentOsShadingAvailable.
        "accent_os_shading": True,
    },
    # What the Workspace section of the settings page owns: how code is
    # coloured, how brackets are coloured, and the three faces. The group and
    # the section are the same thing — it was called `fonts` until the section
    # was renamed, and the code theme and the brackets used to live under
    # `appearance`; `load()` migrates both shapes.
    "workspace": {
        # Which family the code colouring uses. Every family has a dark and a
        # light member and follows the UI theme, so this names a STYLE rather
        # than a colour scheme (see python/code_themes.py).
        "code_theme": DEFAULT_CODE_THEME,
        # How the bracket colours are chosen. `theme` follows the code theme (its
        # own editorBracketHighlight, or VS Code's registered defaults when the
        # family names none — see code_themes.VSCODE_BRACKET_COLORS); `custom`
        # uses the list below instead.
        "bracket_mode": "theme",  # theme | custom
        # The custom list: comma-separated #rrggbb, one per nesting level,
        # cycled. Only read with `bracket_mode == "custom"` — and it starts as,
        # and is repaired to, the rainbow the app has always used for brackets
        # (`brackets.DEFAULT_COLORS`), so clearing the field returns to it rather
        # than silently leaving the mode with nothing to paint.
        "bracket_colors": ",".join(DEFAULT_BRACKET_COLORS),
        # Tint each indentation level in the code inputs. On by default: a
        # deeply nested, Lisp/Mathematica-style expression typed over several
        # lines reads its depth from the tint when its brackets are far apart.
        "indent_rainbow": True,
        # A comma-separated PREFERENCE list, resolved to the first family the
        # system has (QML cannot express a fallback list — see python/fonts.py).
        "code_family": DEFAULT_CODE_FAMILY,
        "code_size": 14,          # code text: inputs, outputs, log, table cells
        "keyboard_family": DEFAULT_KEYBOARD_FAMILY,
        "keyboard_size": 16,
        "latex_font": "",         # "" = ziamath's bundled STIX Two Math
        "latex_size": 24,         # ziamath's own default font size, in points
        # A filename under <config dir>/keyboards/; "" = the shipped layout.
        "keyboard_layout": "",
        # Enter Windows full screen when Zen mode starts. Off keeps the window
        # frame and just hides the calculator chrome.
        "zen_fullscreen": False,
        # Calculator layout: the input pane width, the result/plot ratio and
        # whether the on-screen keyboard is collapsed. 400/340 keeps the
        # keyboard's six-column pages legible; 320 was sized for four columns.
        "input_width": 400,
        "result_share": 0.5,
        "keyboard_collapsed": False,
        # Variables page details panel: whether it is open and how wide it is.
        "variables_sidebar_open": False,
        "variables_sidebar_width": 320,
        # The empty result pane's watermark: "icon" (the app's Σ monogram,
        # tinted neutral) or "random" (a random item from the pool drawn in the
        # result ink).
        "result_watermark": "icon",
        # The random watermark's pool: one LaTeX snippet per item, drawn in the
        # result's own style. The shipped items are pure mathematics, so the
        # watermark can never be wrong. Replace the list to use your own pool.
        "result_watermark_pool": (
            r"e^{i\pi}+1=0",
            r"\sum_{n=1}^{\infty}\frac{1}{n^{2}}=\frac{\pi^{2}}{6}",
            r"\int_{-\infty}^{\infty} e^{-x^{2}}\,\mathrm{d}x=\sqrt{\pi}",
            r"\lim_{x\to 0}\frac{\sin x}{x}=1",
            r"\nabla\cdot\mathbf{B}=0",
        ),
    },
    "parser": dict(DEFAULT_OPTIONS),
    "window": {
        "remember": True,         # restore size/position on the next launch
        "width": 1180,
        "height": 760,
        "x": None,                # None = let the window manager decide
        "y": None,
        "maximized": False,
    },
}

#: Keys restricted to a fixed set of values.
_CHOICES = {
    "appearance.theme": ("Auto", "Light", "Dark"),
    "appearance.backdrop": ("mica", "acrylic", "tabbed", "none"),
    "appearance.accent_mode": ("default", "system", "custom"),
    "workspace.result_watermark": ("icon", "random"),
    "workspace.code_theme": tuple(family_ids()),
    "workspace.bracket_mode": ("theme", "custom"),
}

#: Keys clamped into a numeric range.
_CLAMPS = {
    "workspace.code_size": (6, 72),
    "workspace.keyboard_size": (6, 72),
    "workspace.latex_size": (8, 96),
    "workspace.input_width": (340, 640),
    "workspace.variables_sidebar_width": (240, 480),
    "window.width": (860, 20000),
    "window.height": (560, 20000),
}

_HEX_COLOR = re.compile(r"^#[0-9a-fA-F]{6}$")

#: Every leaf key that must be validated on load and on write.
_KNOWN_KEYS = (
    "appearance.theme",
    "appearance.language",
    "appearance.backdrop",
    "appearance.accent",
    "appearance.accent_mode",
    "appearance.accent_shading",
    "appearance.accent_os_shading",
    "workspace.code_theme",
    "workspace.bracket_mode",
    "workspace.bracket_colors",
    "workspace.indent_rainbow",
    "workspace.code_family",
    "workspace.code_size",
    "workspace.keyboard_family",
    "workspace.keyboard_size",
    "workspace.latex_font",
    "workspace.latex_size",
    "workspace.keyboard_layout",
    "workspace.zen_fullscreen",
    "workspace.input_width",
    "workspace.result_share",
    "workspace.keyboard_collapsed",
    "workspace.variables_sidebar_open",
    "workspace.variables_sidebar_width",
    "workspace.result_watermark",
    "workspace.result_watermark_pool",
    "window.remember",
    "window.width",
    "window.height",
    "window.x",
    "window.y",
    "window.maximized",
) + tuple(f"parser.{name}" for name in DEFAULT_OPTIONS)

#: The keys the ``workspace`` group owns — read off ``_KNOWN_KEYS`` so a key
#: added to the group is migrated too. See :meth:`SettingsStore._migrate_workspace`.
_WORKSPACE_KEYS = tuple(key.split(".", 1)[1] for key in _KNOWN_KEYS
                        if key.startswith("workspace."))


def _platform(system: str | None = None) -> str:
    """Which platform's convention to follow (overridable for tests)."""
    if system:
        return system
    if sys.platform.startswith("win"):
        return "windows"
    if sys.platform == "darwin":
        return "macos"
    return "linux"


def resolve_config_dir(
    root: Path,
    env: dict[str, str] | None = None,
    system: str | None = None,
) -> tuple[Path, bool]:
    """Resolve the configuration directory for this launch.

    Args:
        root: The app root (exe directory when frozen, repo root in dev).
        env: Environment mapping; defaults to ``os.environ`` (tests inject one).
        system: ``"windows"``/``"macos"``/``"linux"``; defaults to this platform.

    Returns:
        ``(directory, is_portable)``. The directory is not created here.
    """
    env = dict(os.environ if env is None else env)
    if (Path(root) / PORTABLE_DIRNAME).is_dir():
        return Path(root) / PORTABLE_DIRNAME, True

    home = Path(env.get("HOME") or env.get("USERPROFILE") or Path.home())
    if _platform(system) == "windows":
        base = env.get("APPDATA") or env.get("LOCALAPPDATA")
        return (Path(base) / APP_DIRNAME if base else home / APP_DIRNAME), False
    if _platform(system) == "macos":
        return home / "Library" / "Application Support" / APP_DIRNAME, False
    xdg = env.get("XDG_CONFIG_HOME")
    base = Path(xdg) if xdg else home / ".config"
    return base / APP_DIRNAME.lower(), False


def _merge_defaults(loaded: Any) -> dict[str, Any]:
    """Overlay a loaded mapping onto the defaults (unknown keys survive)."""
    values = copy.deepcopy(DEFAULTS)
    if not isinstance(loaded, dict):
        return values
    for key, value in loaded.items():
        default = values.get(key)
        if isinstance(value, dict) and isinstance(default, dict):
            # A section: overlay the loaded keys onto the defaults.
            values[key].update(value)
        elif not isinstance(default, dict):
            # A leaf key (or an unknown top-level key): take the loaded value,
            # validation/clamping runs afterwards.
            values[key] = value
        # A scalar loaded where the default is a section is deliberately
        # ignored: it cannot be merged, and storing it would replace the whole
        # section and break downstream writes and the section migrations.
    return values


class SettingsStore:
    """Loads, validates and persists the application settings."""

    def __init__(self, path: Path, is_portable: bool = False):
        """Initialize the store for ``path`` (not read yet — call :meth:`load`)."""
        self.path = Path(path)
        self.is_portable = is_portable
        self.values: dict[str, Any] = copy.deepcopy(DEFAULTS)
        self.warning = ""

    @classmethod
    def open(
        cls,
        root: Path,
        env: dict[str, str] | None = None,
        system: str | None = None,
    ) -> "SettingsStore":
        """Resolve the config location for ``root``, then load it."""
        directory, is_portable = resolve_config_dir(root, env, system)
        store = cls(directory / CONFIG_FILENAME, is_portable)
        store.load()
        return store

    def load(self) -> None:
        """Read the file (if any) and normalize every known key."""
        self.warning = ""
        loaded: Any = {}
        try:
            if self.path.is_file():
                loaded = yaml.safe_load(self.path.read_text(encoding="utf-8"))
        except (OSError, yaml.YAMLError) as exc:
            self.warning = f"config unreadable, using defaults: {exc}"
        self.values = _merge_defaults(loaded)
        self._infer_accent_mode(loaded)
        self._migrate_workspace(loaded)
        for key in _KNOWN_KEYS:
            self._write_key(key, self._validate_known(key, self.get(key)))

    def get(self, key: str, default: Any = None) -> Any:
        """Read a dotted key (``appearance.theme``), falling back to its default."""
        node: Any = self.values
        for part in key.split("."):
            if not isinstance(node, dict) or part not in node:
                value = self._default_for(key)
                return default if value is None else value
            node = node[part]
        return node

    def set(self, key: str, value: Any) -> Any:
        """Validate ``value``, store it and persist; returns what was stored."""
        self.update({key: value})
        return self.get(key)

    def stage(self, key: str, value: Any) -> Any:
        """Validate and store ``value`` in memory **without** touching the file.

        The size setters fire once per spin-box step: the value has to be live
        immediately, but a YAML dump per step is wasted work. `save` is the
        flush; the viewmodel coalesces it.
        """
        self._write_key(key, self._validate_known(key, value))
        return self.get(key)

    def update(self, values: dict[str, Any]) -> None:
        """Set several dotted keys and persist once (window geometry, resets)."""
        for key, value in values.items():
            self._write_key(key, self._validate_known(key, value))
        self.save()

    def reset(self) -> None:
        """Restore every default and persist."""
        self.values = copy.deepcopy(DEFAULTS)
        self.save()

    def save(self) -> bool:
        """Write the file atomically. Returns False (and warns) on failure."""
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            temporary = self.path.with_suffix(self.path.suffix + ".tmp")
            temporary.write_text(
                yaml.safe_dump(self.values, allow_unicode=True, sort_keys=False),
                encoding="utf-8",
            )
            os.replace(temporary, self.path)
        except OSError as exc:
            self.warning = f"settings not saved: {exc}"
            return False
        self.warning = ""
        return True

    # --- internals --------------------------------------------------------

    def _infer_accent_mode(self, loaded: Any) -> None:
        """Treat an accent colour written before accent modes existed as custom.

        Such a file has no ``accent_mode`` key, and the colour it holds *was*
        the accent the app applied — falling back to the ``default`` mode would
        silently drop the user's choice.
        """
        appearance = loaded.get("appearance") if isinstance(loaded, dict) else None
        if (isinstance(appearance, dict)
                and "accent" in appearance
                and "accent_mode" not in appearance):
            self.values["appearance"]["accent_mode"] = "custom"

    def _migrate_workspace(self, loaded: Any) -> None:
        """Move every key the ``workspace`` group owns into it, from where it was.

        Two older shapes are still in the wild, and both keep their settings.
        A file written before the section was renamed holds its faces under
        ``fonts`` — and before *that* the result font size sat under
        ``rendering``, where the first migration left it. A file written while
        the code theme and the brackets were rows of the Interface section holds
        those three under ``appearance``. The keys only moved, and each still
        means what it meant, so a file that has one keeps it.

        A key the new group already has wins: the user has been through the new
        page and the old one is stale. ``fonts`` is read before ``rendering``, so
        the nearer of the two old homes wins — the rule the two migrations had
        when they ran one after the other.
        """
        if not isinstance(loaded, dict):
            return
        present = loaded.get("workspace")
        present = present if isinstance(present, dict) else {}
        target = self.values["workspace"]
        moved: set = set()
        for section in ("fonts", "rendering", "appearance"):
            source = loaded.get(section)
            if not isinstance(source, dict):
                continue
            for key in _WORKSPACE_KEYS:
                if key in source and key not in present and key not in moved:
                    target[key] = source[key]
                    moved.add(key)

    def _default_for(self, key: str) -> Any:
        node: Any = DEFAULTS
        for part in key.split("."):
            if not isinstance(node, dict) or part not in node:
                return None
            node = node[part]
        return copy.deepcopy(node)

    def _write_key(self, key: str, value: Any) -> None:
        parts = key.split(".")
        node = self.values
        for part in parts[:-1]:
            if not isinstance(node.get(part), dict):
                node[part] = {}
            node = node[part]
        node[parts[-1]] = value

    def _validate_known(self, key: str, value: Any) -> Any:
        """Clamp/repair a value for a known key (unknown keys pass through)."""
        default = self._default_for(key)
        if key in _CHOICES:
            return value if value in _CHOICES[key] else default
        if key in _CLAMPS:
            low, high = _CLAMPS[key]
            try:
                number = int(value)
            except (TypeError, ValueError):
                return default
            return max(low, min(high, number))
        if key == "appearance.accent":
            return value if isinstance(value, str) and _HEX_COLOR.match(value) else default
        if key in ("workspace.code_family", "workspace.keyboard_family"):
            # A preference LIST: keep it verbatim so nothing the user typed is
            # silently dropped; only a non-string or an empty list falls back.
            text = value.strip() if isinstance(value, str) else ""
            return text if text else default
        if key == "workspace.latex_font":
            # A family name from the dropdown, or "" for ziamath's own font.
            return value.strip() if isinstance(value, str) else default
        if key == "workspace.keyboard_layout":
            # A bare filename inside the settings folder's keyboards/ directory.
            # A path is not a layout name, and only YAML files are offered.
            text = value.strip() if isinstance(value, str) else ""
            if not text:
                return ""
            name = Path(text).name
            if name != text or Path(name).suffix.lower() not in (".yaml", ".yml"):
                return ""
            return name
        if key == "workspace.bracket_colors":
            # A list of colours, one per nesting level. Entries that are not
            # `#rrggbb` are dropped rather than rejecting the line, and what is
            # stored is the normalised list — so the field shows what will be
            # painted, and a half-typed entry simply does not colour anything. A
            # list that keeps nothing falls back to the default palette rather
            # than to "": an empty custom palette has no meaning, and the field
            # then shows the rainbow that is about to be painted.
            entries = parse_colors(value if isinstance(value, str) else "")
            return ",".join(entries) if entries else default
        if key in ("window.x", "window.y"):
            if value is None:
                return None
            try:
                return int(value)
            except (TypeError, ValueError):
                return None
        if key == "workspace.result_share":
            try:
                share = float(value)
            except (TypeError, ValueError):
                return default
            return max(0.0, min(1.0, share))
        if key in ("workspace.zen_fullscreen",
                   "workspace.keyboard_collapsed",
                   "workspace.indent_rainbow",
                   "window.maximized", "window.remember",
                   "appearance.accent_shading",
                   "appearance.accent_os_shading"):
            return bool(value)
        if key.startswith("parser."):
            return bool(value)
        if key == "workspace.result_watermark_pool":
            # A pool of LaTeX snippets, one item per empty-state watermark;
            # rendered in the result's own style. YAML lists are the editable
            # shape (a text field would mangle backslashes and braces), so a
            # non-list is not repaired: it falls back to the shipped pool.
            # Empty entries are dropped rather than rejecting the whole key.
            if not isinstance(value, (list, tuple)):
                return default
            items = [item.strip() for item in value
                     if isinstance(item, str) and item.strip()]
            return items if items else default
        return value
