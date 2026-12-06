"""Code colour themes (pure Python, zero Qt).

Every family has a **dark and a light** member, because the code colours follow
the app's UI theme: pick Atom One and the code goes One Dark on a dark UI and
One Light on a light one.

Data, not logic — and deliberately keyed by *style name* rather than by
``code_style.Style``, so this module stays independent of the renderer:

* ``one`` — Atom One Dark / Light, from `akamud/vscode-theme-onedark` and its light
  counterpart.
* ``default``/``modern``/``2026``/``visualstudio``/``solarized``/``highcontrast`` —
  VS Code's own built-in paired themes, from `microsoft/vscode`. ``visualstudio`` is
  the pair it names after the editor it came from ("Dark (Visual Studio)" /
  "Light (Visual Studio)"): the same ``#1e1e1e`` surface as ``default``, differing
  in the scopes it leaves undifferentiated.
* ``github``/``githubdefault``/``githubcolorblind``/``githubhighcontrast`` — GitHub's
  Dark/Light themes and their variants, from `primer/github-vscode-theme`. That
  repository commits the generator rather than the built JSON, so these are read
  from the published extension archive (see ``scripts/extract_themes.py``).
* ``catppuccin`` — Mocha on a dark UI and Latte on a light one, from
  `catppuccin/vscode`.
* ``ayu`` — Ayu **Mirage** on a dark UI and Ayu Light on a light one, from
  `ayu-theme/vscode-ayu`, the theme's own organisation's VS Code port of the
  Sublime original. Mirage is the family's dark half by choice: upstream's
  ``ayu-dark.json`` is a third flavour and is not selectable.

Three more entries — ``githubdimmed``, ``catppuccinfrappe`` and
``catppuccinmacchiato`` — are **unused material**: flavours that exist on one side
only, kept here for later and deliberately left out of :data:`FAMILIES`, so no
setting can select them (each has a ``dark`` layer and no ``light`` one).

Both come from ``scripts/extract_themes.py``, which reads every family's file
straight from GitHub at a pinned tag or commit (so the extraction needs no local
VS Code and the same ref always yields the same table), follows each theme's
``include`` chain and maps it by TextMate scope — the only part of a theme that is
standard across all of them. Spot check: Dark+'s ``constant.numeric`` resolves to
``#b5cea8``, which is also the colour that theme gives its own ``numberLiteral``
semantic token.

The one deviation from a theme's own numbers is ``unknown`` for Atom One, which
the extractor applies from an explicit table there (the theme's ``invalid`` is the
literal colour ``white``, invisible on One Light's background).

``brackets`` is whatever the theme's ``editorBracketHighlight.foreground1..6``
says. Most of these themes say nothing, so ``code_style.theme`` fills in
``VSCODE_BRACKET_COLORS`` for the kind — VS Code registers those as the colours'
*defaults*, which is why a theme that names none still colourises brackets there.
``background`` and
``ink`` are the theme's ``editor.background`` and ``editor.foreground``: they are
what the *surface* a code input sits on is painted with, so a family carries its
own paper as well as its ink. Either may be ``""`` — High Contrast Light states
neither — which means "no opinion", and the control keeps the UI theme's own
colours.

Two style keys beyond the token colours: ``string`` (resolved through a concrete
``string.quoted.double.python`` scope, so a theme's general ``string`` colour wins
over its language-specific Pug/XML lists) and ``unmatched`` (the theme's
``editorBracketHighlight.unexpectedBracket.foreground``). A theme may state
neither: absence is not a failure — ``code_style`` leaves an uncoloured string to
the control's ink and falls back to :data:`VSCODE_UNMATCHED_BRACKET` for an
unmatched bracket, the same red VS Code's registry states for every theme kind.

The generated-code preview adds ``comment``, ``keyword``, ``type`` and ``builtin``.
They are extracted from the same TextMate scopes and, unlike the expression-only
kinds, fall back to the nearest existing colour when an upstream theme omits one.
"""

from typing import TypedDict


class ThemeLayer(TypedDict):
    """One side of a family: the colours, the surfaces and what is written faintly.

    ``background``/``ink``/``placeholder`` are the input's own colours; the last is
    VSCode's ``input.placeholderForeground``, resolved to a solid over the
    background it sits on.
    """

    styles: dict[str, str]
    brackets: list[str]
    background: str
    ink: str
    placeholder: str


#: Families in the order the settings page lists them: (id, label). This is the
#: list the settings page offers *and* the one the store validates against, so a
#: family missing here (the unused material in :data:`THEMES`) cannot be chosen
#: even by hand-editing the config.
#:
#: **A label names the family, not its two halves.** A family *is* a dark member
#: and a light one, so upstream's own pair spelling is noise in a list of
#: families: "Dark+ / Light+" is VS Code's default pair, "Dark Modern / Light
#: Modern" is its modern one, and "GitHub Dark Default / Light Default" is simply
#: GitHub Default. No slashes, and no word a family already implies — which also
#: keeps the labels short enough to read as a list.
FAMILIES = (
    ("one", "Atom One"),
    ("visualstudio", "Visual Studio"),
    ("default", "VS Code Default"),
    ("modern", "VS Code Modern"),
    ("2026", "VS Code 2026"),
    ("solarized", "Solarized"),
    ("highcontrast", "High Contrast"),
    ("github", "GitHub"),
    ("githubdefault", "GitHub Default"),
    ("githubcolorblind", "GitHub Colorblind"),
    ("githubhighcontrast", "GitHub High Contrast"),
    ("catppuccin", "Catppuccin"),
    ("ayu", "Ayu"),
)

#: Default family — the one the app shipped with before this setting existed.
DEFAULT_FAMILY = "one"

#: VS Code's own bracket-pair colours, for the themes that name none.
#:
#: ``editorBracketHighlight.foreground1..3`` are *registered* with these defaults
#: in VS Code's ``editorColorRegistry.ts`` (dark ``#FFD700``/``#DA70D6``/``#179FFF``,
#: light ``#0431FA``/``#319331``/``#7B3814``, and the same two in the contrast
#: kinds; 4..6 are registered transparent, so there are three), and the nesting
#: levels cycle through whatever the list ends up holding — ``colorValues[level %
#: colorValues.length]`` over up to 30 levels, in
#: ``colorizedBracketPairsDecorationProvider.ts``. That is the whole of VS Code's
#: "follow the theme" behaviour for brackets, and it is what this app follows too:
#: the family's own six when it states them, these when it does not.
VSCODE_BRACKET_COLORS: dict[str, tuple[str, ...]] = {
    "dark": ("#ffd700", "#da70d6", "#179fff"),
    "light": ("#0431fa", "#319331", "#7b3814"),
}

#: VS Code's default for ``editorBracketHighlight.unexpectedBracket.foreground``
#: — the foreground it gives a bracket whose partner never came, when the theme
#: names no colour of its own. The registry states the same red for every theme
#: kind (dark, light and both contrast kinds), so one value is correct here.
VSCODE_UNMATCHED_BRACKET = "#ff1212"

#: family -> {"dark" | "light" -> {"styles", "brackets", "background", "ink"}}.
THEMES: dict[str, dict[str, ThemeLayer]] = {
    "one": {
        "dark": {
            "styles": {
                "number": "#d19a66",
                "constant": "#d19a66",
                "callable": "#61afef",
                "variable": "#e06c75",
                "string": "#98c379",
                "operator": "#c678dd",
                "unknown": "#ff0000",    # ours, not the theme's — see OVERRIDES in scripts/extract_themes.py
                "comment": "#5c6370",
                "keyword": "#c678dd",
                "type": "#e5c07b",
                "builtin": "#56b6c2",
                "tag": "#e06c75",
                "attribute": "#d19a66",
                "storage": "#c678dd",
            },
            "brackets": [],
            "background": "#282c34",
            "ink": "#abb2bf",
            "placeholder": "#7a7c80",
        },
        "light": {
            "styles": {
                "number": "#986801",
                "constant": "#986801",
                "callable": "#4078f2",
                "variable": "#e45649",
                "string": "#50a14f",
                "operator": "#383a42",
                "unknown": "#ff0000",    # ours, not the theme's — see OVERRIDES in scripts/extract_themes.py
                "comment": "#a0a1a7",
                "keyword": "#a626a4",
                "type": "#c18401",
                "builtin": "#0184bc",
                "tag": "#e45649",
                "attribute": "#986801",
                "storage": "#a626a4",
            },
            "brackets": [],
            "background": "#fafafa",
            "ink": "#383a42",
            "placeholder": "#aeaeae",
        },
    },
    "default": {
        "dark": {
            "styles": {
                "number": "#b5cea8",
                "constant": "#569cd6",
                "callable": "#dcdcaa",
                "variable": "#9cdcfe",
                "string": "#ce9178",
                "operator": "#d4d4d4",
                "unknown": "#f44747",
                "comment": "#6a9955",
                "keyword": "#c586c0",
                "type": "#4ec9b0",
                "builtin": "#dcdcaa",
                "tag": "#569cd6",
                "attribute": "#9cdcfe",
                "storage": "#569cd6",
            },
            "brackets": [],
            "background": "#1e1e1e",
            "ink": "#d4d4d4",
            "placeholder": "#a6a6a6",
        },
        "light": {
            "styles": {
                "number": "#098658",
                "constant": "#0000ff",
                "callable": "#795e26",
                "variable": "#001080",
                "string": "#a31515",
                "operator": "#000000",
                "unknown": "#cd3131",
                "comment": "#008000",
                "keyword": "#af00db",
                "type": "#267f99",
                "builtin": "#795e26",
                "tag": "#800000",
                "attribute": "#e50000",
                "storage": "#0000ff",
            },
            "brackets": [],
            "background": "#ffffff",
            "ink": "#000000",
            "placeholder": "#767676",
        },
    },
    "modern": {
        "dark": {
            "styles": {
                "number": "#b5cea8",
                "constant": "#569cd6",
                "callable": "#dcdcaa",
                "variable": "#9cdcfe",
                "string": "#ce9178",
                "operator": "#d4d4d4",
                "unknown": "#f44747",
                "comment": "#6a9955",
                "keyword": "#c586c0",
                "type": "#4ec9b0",
                "builtin": "#dcdcaa",
                "tag": "#569cd6",
                "attribute": "#9cdcfe",
                "storage": "#569cd6",
            },
            "brackets": [],
            "background": "#1f1f1f",
            "ink": "#cccccc",
            "placeholder": "#989898",
        },
        "light": {
            "styles": {
                "number": "#098658",
                "constant": "#0000ff",
                "callable": "#795e26",
                "variable": "#001080",
                "string": "#a31515",
                "operator": "#000000",
                "unknown": "#cd3131",
                "comment": "#008000",
                "keyword": "#af00db",
                "type": "#267f99",
                "builtin": "#795e26",
                "tag": "#800000",
                "attribute": "#e50000",
                "storage": "#0000ff",
            },
            "brackets": [],
            "background": "#ffffff",
            "ink": "#3b3b3b",
            "placeholder": "#767676",
        },
    },
    "2026": {
        "dark": {
            "styles": {
                "number": "#b5cea8",
                "constant": "#569cd6",
                "callable": "#d2a8ff",
                "variable": "#c9d1d9",
                "string": "#a5d6ff",
                "operator": "#d4d4d4",
                "unknown": "#ffa198",
                "comment": "#8b949e",
                "keyword": "#c586c0",
                "type": "#4ec9b0",
                "builtin": "#dcdcaa",
                "tag": "#7ee787",
                "attribute": "#9cdcfe",
                "storage": "#ff7b72",
            },
            "brackets": [],
            "background": "#121314",
            "ink": "#bbbebf",
            "placeholder": "#555555",
        },
        "light": {
            "styles": {
                "number": "#098658",
                "constant": "#0000ff",
                "callable": "#8250df",
                "variable": "#1f2328",
                "string": "#0a3069",
                "operator": "#000000",
                "unknown": "#82071e",
                "comment": "#6e7781",
                "keyword": "#af00db",
                "type": "#267f99",
                "builtin": "#795e26",
                "tag": "#116329",
                "attribute": "#e50000",
                "storage": "#cf222e",
            },
            "brackets": [],
            "background": "#ffffff",
            "ink": "#202020",
            "placeholder": "#999999",
        },
    },
    "visualstudio": {
        "dark": {
            "styles": {
                "number": "#b5cea8",
                "constant": "#569cd6",
                "string": "#ce9178",
                "operator": "#d4d4d4",
                "unknown": "#f44747",
                "comment": "#6a9955",
                "keyword": "#569cd6",
                "tag": "#569cd6",
                "attribute": "#9cdcfe",
                "storage": "#569cd6",
            },
            "brackets": [],
            "background": "#1e1e1e",
            "ink": "#d4d4d4",
            "placeholder": "#a6a6a6",
        },
        "light": {
            "styles": {
                "number": "#098658",
                "constant": "#0000ff",
                "string": "#a31515",
                "operator": "#000000",
                "unknown": "#cd3131",
                "comment": "#008000",
                "keyword": "#0000ff",
                "tag": "#800000",
                "attribute": "#e50000",
                "storage": "#0000ff",
            },
            "brackets": [],
            "background": "#ffffff",
            "ink": "#000000",
            "placeholder": "#767676",
        },
    },
    "solarized": {
        "dark": {
            "styles": {
                "number": "#d33682",
                "constant": "#b58900",
                "callable": "#268bd2",
                "variable": "#268bd2",
                "string": "#2aa198",
                "operator": "#859900",
                "unknown": "#dc322f",
                "comment": "#586e75",
                "keyword": "#859900",
                "type": "#cb4b16",
                "builtin": "#268bd2",
                "tag": "#268bd2",
                "attribute": "#93a1a1",
                "storage": "#93a1a1",
            },
            "brackets": ['#cdcdcd', '#b58900', '#d33682'],
            "background": "#002b36",
            "ink": "#839496",
            "placeholder": "#627a7d",
        },
        "light": {
            "styles": {
                "number": "#d33682",
                "constant": "#b58900",
                "callable": "#268bd2",
                "variable": "#268bd2",
                "string": "#2aa198",
                "operator": "#859900",
                "unknown": "#dc322f",
                "comment": "#93a1a1",
                "keyword": "#859900",
                "type": "#cb4b16",
                "builtin": "#268bd2",
                "tag": "#268bd2",
                "attribute": "#93a1a1",
                "storage": "#586e75",
            },
            "brackets": [],
            "background": "#fdf6e3",
            "ink": "#657b83",
            "placeholder": "#8f9b9a",
        },
    },
    "highcontrast": {
        "dark": {
            "styles": {
                "number": "#b5cea8",
                "constant": "#569cd6",
                "callable": "#dcdcaa",
                "variable": "#9cdcfe",
                "string": "#ce9178",
                "operator": "#d4d4d4",
                "unknown": "#f44747",
                "comment": "#7ca668",
                "keyword": "#c586c0",
                "type": "#4ec9b0",
                "builtin": "#dcdcaa",
                "tag": "#569cd6",
                "attribute": "#9cdcfe",
                "storage": "#569cd6",
            },
            "brackets": [],
            "background": "#000000",
            "ink": "#ffffff",
            "placeholder": "#b2b2b2",
        },
        "light": {
            "styles": {
                "number": "#096d48",
                "constant": "#0f4a85",
                "callable": "#5e2cbc",
                "variable": "#001080",
                "string": "#0f4a85",
                "operator": "#000000",
                "unknown": "#b5200d",
                "comment": "#515151",
                "keyword": "#b5200d",
                "type": "#185e73",
                "builtin": "#5e2cbc",
                "tag": "#0f4a85",
                "attribute": "#264f78",
                "storage": "#0f4a85",
            },
            "brackets": [],
            "background": "",
            "ink": "",
            "placeholder": "",
        },
    },
    "github": {
        "dark": {
            "styles": {
                "number": "#79b8ff",
                "constant": "#79b8ff",
                "callable": "#b392f0",
                "variable": "#e1e4e8",
                "string": "#9ecbff",
                "operator": "#f97583",
                "unknown": "#fdaeb7",
                "comment": "#6a737d",
                "keyword": "#f97583",
                "type": "#b392f0",
                "builtin": "#79b8ff",
                "tag": "#85e89d",
                "attribute": "#b392f0",
                "storage": "#f97583",
            },
            "brackets": ['#79b8ff', '#ffab70', '#b392f0', '#79b8ff', '#ffab70', '#b392f0'],
            "background": "#24292e",
            "ink": "#e1e4e8",
            "placeholder": "#959da5",
        },
        "light": {
            "styles": {
                "number": "#005cc5",
                "constant": "#005cc5",
                "callable": "#6f42c1",
                "variable": "#24292e",
                "string": "#032f62",
                "operator": "#d73a49",
                "unknown": "#b31d28",
                "comment": "#6a737d",
                "keyword": "#d73a49",
                "type": "#6f42c1",
                "builtin": "#005cc5",
                "tag": "#22863a",
                "attribute": "#6f42c1",
                "storage": "#d73a49",
            },
            "brackets": ['#005cc5', '#e36209', '#5a32a3', '#005cc5', '#e36209', '#5a32a3'],
            "background": "#ffffff",
            "ink": "#24292e",
            "placeholder": "#959da5",
        },
    },
    "githubdefault": {
        "dark": {
            "styles": {
                "number": "#79c0ff",
                "constant": "#79c0ff",
                "callable": "#d2a8ff",
                "variable": "#e6edf3",
                "string": "#a5d6ff",
                "operator": "#ff7b72",
                "unknown": "#ffa198",
                "comment": "#8b949e",
                "keyword": "#ff7b72",
                "type": "#ffa657",
                "builtin": "#79c0ff",
                "tag": "#7ee787",
                "attribute": "#79c0ff",
                "storage": "#ff7b72",
                "unmatched": "#7d8590",
            },
            "brackets": ['#79c0ff', '#56d364', '#e3b341', '#ffa198', '#ff9bce', '#d2a8ff'],
            "background": "#0d1117",
            "ink": "#e6edf3",
            "placeholder": "#6e7681",
        },
        "light": {
            "styles": {
                "number": "#0550ae",
                "constant": "#0550ae",
                "callable": "#8250df",
                "variable": "#1f2328",
                "string": "#0a3069",
                "operator": "#cf222e",
                "unknown": "#82071e",
                "comment": "#6e7781",
                "keyword": "#cf222e",
                "type": "#953800",
                "builtin": "#0550ae",
                "tag": "#116329",
                "attribute": "#0550ae",
                "storage": "#cf222e",
                "unmatched": "#656d76",
            },
            "brackets": ['#0969da', '#1a7f37', '#9a6700', '#cf222e', '#bf3989', '#8250df'],
            "background": "#ffffff",
            "ink": "#1f2328",
            "placeholder": "#6e7781",
        },
    },
    "githubcolorblind": {
        "dark": {
            "styles": {
                "number": "#79c0ff",
                "constant": "#79c0ff",
                "callable": "#d2a8ff",
                "variable": "#c9d1d9",
                "string": "#a5d6ff",
                "operator": "#ec8e2c",
                "unknown": "#fdac54",
                "comment": "#8b949e",
                "keyword": "#ec8e2c",
                "type": "#fdac54",
                "builtin": "#79c0ff",
                "tag": "#a5d6ff",
                "attribute": "#79c0ff",
                "storage": "#ec8e2c",
                "unmatched": "#8b949e",
            },
            "brackets": ['#79c0ff', '#79c0ff', '#e3b341', '#fdac54', '#ff9bce', '#d2a8ff'],
            "background": "#0d1117",
            "ink": "#c9d1d9",
            "placeholder": "#6e7681",
        },
        "light": {
            "styles": {
                "number": "#0550ae",
                "constant": "#0550ae",
                "callable": "#8250df",
                "variable": "#24292f",
                "string": "#0a3069",
                "operator": "#b35900",
                "unknown": "#6f3800",
                "comment": "#6e7781",
                "keyword": "#b35900",
                "type": "#8a4600",
                "builtin": "#0550ae",
                "tag": "#0550ae",
                "attribute": "#0550ae",
                "storage": "#b35900",
                "unmatched": "#57606a",
            },
            "brackets": ['#0969da', '#0969da', '#9a6700', '#b35900', '#bf3989', '#8250df'],
            "background": "#ffffff",
            "ink": "#24292f",
            "placeholder": "#6e7781",
        },
    },
    "githubhighcontrast": {
        "dark": {
            "styles": {
                "number": "#91cbff",
                "constant": "#91cbff",
                "callable": "#dbb7ff",
                "variable": "#f0f3f6",
                "string": "#addcff",
                "operator": "#ff9492",
                "unknown": "#ffb1af",
                "comment": "#bdc4cc",
                "keyword": "#ff9492",
                "type": "#ffb757",
                "builtin": "#91cbff",
                "tag": "#72f088",
                "attribute": "#91cbff",
                "storage": "#ff9492",
                "unmatched": "#f0f3f6",
            },
            "brackets": ['#91cbff', '#4ae168', '#f7c843', '#ffb1af', '#ffadd4', '#dbb7ff'],
            "background": "#0a0c10",
            "ink": "#f0f3f6",
            "placeholder": "#9ea7b3",
        },
        "light": {
            "styles": {
                "number": "#023b95",
                "constant": "#023b95",
                "callable": "#622cbc",
                "variable": "#0e1116",
                "string": "#032563",
                "operator": "#a0111f",
                "unknown": "#6e011a",
                "comment": "#66707b",
                "keyword": "#a0111f",
                "type": "#702c00",
                "builtin": "#023b95",
                "tag": "#024c1a",
                "attribute": "#023b95",
                "storage": "#a0111f",
                "unmatched": "#0e1116",
            },
            "brackets": ['#0349b4', '#055d20', '#744500', '#a0111f', '#971368', '#622cbc'],
            "background": "#ffffff",
            "ink": "#0e1116",
            "placeholder": "#66707b",
        },
    },
    "catppuccin": {
        "dark": {
            "styles": {
                "number": "#fab387",
                "constant": "#f38ba8",
                "callable": "#89b4fa",
                "string": "#a6e3a1",
                "operator": "#94e2d5",
                "comment": "#9399b2",
                "keyword": "#cba6f7",
                "type": "#f9e2af",
                "builtin": "#f38ba8",
                "tag": "#89b4fa",
                "attribute": "#f9e2af",
                "storage": "#cba6f7",
                "unmatched": "#eba0ac",
            },
            "brackets": ['#f38ba8', '#fab387', '#f9e2af', '#a6e3a1', '#74c7ec', '#cba6f7'],
            "background": "#1e1e2e",
            "ink": "#cdd6f4",
            "placeholder": "#6d7187",
        },
        "light": {
            "styles": {
                "number": "#fe640b",
                "constant": "#d20f39",
                "callable": "#1e66f5",
                "string": "#40a02b",
                "operator": "#179299",
                "comment": "#7c7f93",
                "keyword": "#8839ef",
                "type": "#df8e1d",
                "builtin": "#d20f39",
                "tag": "#1e66f5",
                "attribute": "#df8e1d",
                "storage": "#8839ef",
                "unmatched": "#e64553",
            },
            "brackets": ['#d20f39', '#fe640b', '#df8e1d', '#40a02b', '#209fb5', '#8839ef'],
            "background": "#eff1f5",
            "ink": "#4c4f69",
            "placeholder": "#a5a8b6",
        },
    },
    "ayu": {
        "dark": {
            "styles": {
                "number": "#dfbfff",
                "constant": "#dfbfff",
                "callable": "#ffcd66",
                "variable": "#cccac2",
                "string": "#d5ff80",
                "operator": "#f29e74",
                "unknown": "#ff6666",
                "comment": "#6e7c8f",
                "keyword": "#ffa659",
                "type": "#73d0ff",
                "builtin": "#f28779",
                "tag": "#5ccfe6",
                "attribute": "#ffcd66",
                "storage": "#ffa659",
            },
            "brackets": [],
            "background": "#242936",
            "ink": "#cccac2",
            "placeholder": "#4a5261",
        },
        "light": {
            "styles": {
                "number": "#a37acc",
                "constant": "#a37acc",
                "callable": "#eba400",
                "variable": "#5c6166",
                "string": "#86b300",
                "operator": "#f2a191",
                "unknown": "#e65050",
                "comment": "#adaeb1",
                "keyword": "#fa8532",
                "type": "#22a4e6",
                "builtin": "#f07171",
                "tag": "#55b4d4",
                "attribute": "#eba400",
                "storage": "#fa8532",
            },
            "brackets": [],
            "background": "#fcfcfc",
            "ink": "#5c6166",
            "placeholder": "#bfc5cd",
        },
    },
    "githubdimmed": {
        "dark": {
            "styles": {
                "number": "#6cb6ff",
                "constant": "#6cb6ff",
                "callable": "#dcbdfb",
                "variable": "#adbac7",
                "string": "#96d0ff",
                "operator": "#f47067",
                "unknown": "#ff938a",
                "comment": "#768390",
                "keyword": "#f47067",
                "type": "#f69d50",
                "builtin": "#6cb6ff",
                "tag": "#8ddb8c",
                "attribute": "#6cb6ff",
                "storage": "#f47067",
                "unmatched": "#768390",
            },
            "brackets": ['#6cb6ff', '#6bc46d', '#daaa3f', '#ff938a', '#fc8dc7', '#dcbdfb'],
            "background": "#22272e",
            "ink": "#adbac7",
            "placeholder": "#636e7b",
        },
    },
    "catppuccinfrappe": {
        "dark": {
            "styles": {
                "number": "#ef9f76",
                "constant": "#e78284",
                "callable": "#8caaee",
                "string": "#a6d189",
                "operator": "#81c8be",
                "comment": "#949cbb",
                "keyword": "#ca9ee6",
                "type": "#e5c890",
                "builtin": "#e78284",
                "tag": "#8caaee",
                "attribute": "#e5c890",
                "storage": "#ca9ee6",
                "unmatched": "#ea999c",
            },
            "brackets": ['#e78284', '#ef9f76', '#e5c890', '#a6d189', '#85c1dc', '#ca9ee6'],
            "background": "#303446",
            "ink": "#c6d0f5",
            "placeholder": "#747a95",
        },
    },
    "catppuccinmacchiato": {
        "dark": {
            "styles": {
                "number": "#f5a97f",
                "constant": "#ed8796",
                "callable": "#8aadf4",
                "string": "#a6da95",
                "operator": "#8bd5ca",
                "comment": "#939ab7",
                "keyword": "#c6a0f6",
                "type": "#eed49f",
                "builtin": "#ed8796",
                "tag": "#8aadf4",
                "attribute": "#eed49f",
                "storage": "#c6a0f6",
                "unmatched": "#ee99a0",
            },
            "brackets": ['#ed8796', '#f5a97f', '#eed49f', '#a6da95', '#7dc4e4', '#c6a0f6'],
            "background": "#24273a",
            "ink": "#cad3f5",
            "placeholder": "#6f758e",
        },
    },
}


def family_ids() -> list[str]:
    """The family ids, in the order the settings page lists them."""
    return [family for family, _ in FAMILIES]


def label(family: str) -> str:
    """The family's display name, or the id itself if it is unknown."""
    for known, name in FAMILIES:
        if known == family:
            return name
    return family
