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
                "constant": "#56b6c2",
                "callable": "#61afef",
                "variable": "#abb2bf",
                "string": "#98c379",
                "operator": "#c678dd",
                "unknown": "#ff0000",    # ours, not the theme's — see OVERRIDES in scripts/extract_themes.py
                "comment": "#5c6370",
                "keyword": "#abb2bf",
                "type": "#e5c07b",
                "builtin": "#56b6c2",
            },
            "brackets": [],
            "background": "#282c34",
            "ink": "#abb2bf",
            "placeholder": "#7a7c80",
        },
        "light": {
            "styles": {
                "number": "#986801",
                "constant": "#0184bc",
                "callable": "#4078f2",
                "variable": "#383a42",
                "string": "#50a14f",
                "operator": "#a626a4",
                "unknown": "#ff0000",    # ours, not the theme's — see OVERRIDES in scripts/extract_themes.py
                "comment": "#a0a1a7",
                "keyword": "#383a42",
                "type": "#c18401",
                "builtin": "#0184bc",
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
                "callable": "#569cd6",
                "variable": "#4fc1ff",
                "string": "#ce9178",
                "operator": "#d7ba7d",
                "unknown": "#f44747",
                "comment": "#6a9955",
                "keyword": "#dcdcaa",
                "type": "#4ec9b0",
                "builtin": "#dcdcaa",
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
                "callable": "#0000ff",
                "variable": "#0070c1",
                "string": "#a31515",
                "operator": "#ee0000",
                "unknown": "#cd3131",
                "comment": "#008000",
                "keyword": "#ee0000",
                "type": "#267f99",
                "builtin": "#795e26",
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
                "callable": "#569cd6",
                "variable": "#4fc1ff",
                "string": "#ce9178",
                "operator": "#d7ba7d",
                "unknown": "#f44747",
                "comment": "#6a9955",
                "keyword": "#dcdcaa",
                "type": "#4ec9b0",
                "builtin": "#dcdcaa",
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
                "callable": "#0000ff",
                "variable": "#0070c1",
                "string": "#a31515",
                "operator": "#ee0000",
                "unknown": "#cd3131",
                "comment": "#008000",
                "keyword": "#ee0000",
                "type": "#267f99",
                "builtin": "#795e26",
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
                "callable": "#569cd6",
                "variable": "#79c0ff",
                "string": "#a5d6ff",
                "operator": "#d7ba7d",
                "unknown": "#ffa198",
                "comment": "#8b949e",
                "keyword": "#dcdcaa",
                "type": "#4ec9b0",
                "builtin": "#dcdcaa",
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
                "callable": "#0000ff",
                "variable": "#0550ae",
                "string": "#0a3069",
                "operator": "#ee0000",
                "unknown": "#82071e",
                "comment": "#6e7781",
                "keyword": "#ee0000",
                "type": "#267f99",
                "builtin": "#795e26",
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
                "callable": "#569cd6",
                "variable": "#b5cea8",
                "string": "#ce9178",
                "operator": "#569cd6",
                "unknown": "#f44747",
                "comment": "#6a9955",
                "keyword": "#569cd6",
                "type": "#569cd6",
                "builtin": "#9cdcfe",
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
                "callable": "#0000ff",
                "variable": "#098658",
                "string": "#a31515",
                "operator": "#0000ff",
                "unknown": "#cd3131",
                "comment": "#008000",
                "keyword": "#0000ff",
                "type": "#0000ff",
                "builtin": "#0451a5",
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
                "type": "#93a1a1",
                "builtin": "#268bd2",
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
                "type": "#586e75",
                "builtin": "#268bd2",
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
                "operator": "#569cd6",
                "unknown": "#f44747",
                "comment": "#7ca668",
                "keyword": "#c586c0",
                "type": "#4ec9b0",
                "builtin": "#dcdcaa",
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
                "callable": "#0f4a85",
                "variable": "#02715d",
                "string": "#0f4a85",
                "operator": "#ee0000",
                "unknown": "#b5200d",
                "comment": "#515151",
                "keyword": "#ee0000",
                "type": "#185e73",
                "builtin": "#5e2cbc",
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
                "variable": "#79b8ff",
                "string": "#9ecbff",
                "operator": "#f97583",
                "unknown": "#fdaeb7",
                "comment": "#6a737d",
                "keyword": "#f97583",
                "type": "#e1e4e8",
                "builtin": "#79b8ff",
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
                "variable": "#005cc5",
                "string": "#032f62",
                "operator": "#d73a49",
                "unknown": "#b31d28",
                "comment": "#6a737d",
                "keyword": "#d73a49",
                "type": "#24292e",
                "builtin": "#005cc5",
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
                "variable": "#79c0ff",
                "string": "#a5d6ff",
                "operator": "#ff7b72",
                "unknown": "#ffa198",
                "comment": "#8b949e",
                "keyword": "#ff7b72",
                "type": "#e6edf3",
                "builtin": "#79c0ff",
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
                "variable": "#0550ae",
                "string": "#0a3069",
                "operator": "#cf222e",
                "unknown": "#82071e",
                "comment": "#6e7781",
                "keyword": "#cf222e",
                "type": "#1f2328",
                "builtin": "#0550ae",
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
                "variable": "#79c0ff",
                "string": "#a5d6ff",
                "operator": "#ec8e2c",
                "unknown": "#fdac54",
                "comment": "#8b949e",
                "keyword": "#ec8e2c",
                "type": "#c9d1d9",
                "builtin": "#79c0ff",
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
                "variable": "#0550ae",
                "string": "#0a3069",
                "operator": "#b35900",
                "unknown": "#6f3800",
                "comment": "#6e7781",
                "keyword": "#b35900",
                "type": "#24292f",
                "builtin": "#0550ae",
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
                "variable": "#91cbff",
                "string": "#addcff",
                "operator": "#ff9492",
                "unknown": "#ffb1af",
                "comment": "#bdc4cc",
                "keyword": "#ff9492",
                "type": "#f0f3f6",
                "builtin": "#91cbff",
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
                "variable": "#023b95",
                "string": "#032563",
                "operator": "#a0111f",
                "unknown": "#6e011a",
                "comment": "#66707b",
                "keyword": "#a0111f",
                "type": "#0e1116",
                "builtin": "#023b95",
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
                "constant": "#cba6f7",
                "callable": "#cba6f7",
                "variable": "#f5c2e7",
                "string": "#a6e3a1",
                "operator": "#cba6f7",
                "comment": "#cdd6f4",
                "keyword": "#cba6f7",
                "type": "#94e2d5",
                "builtin": "#fab387",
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
                "constant": "#8839ef",
                "callable": "#8839ef",
                "variable": "#ea76cb",
                "string": "#40a02b",
                "operator": "#8839ef",
                "comment": "#4c4f69",
                "keyword": "#8839ef",
                "type": "#179299",
                "builtin": "#fe640b",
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
                "number": "#ffa659",
                "constant": "#dfbfff",
                "callable": "#d9be98",
                "variable": "#cccac2",
                "string": "#d5ff80",
                "operator": "#f29e74",
                "unknown": "#ff6666",
                "comment": "#6e7c8f",
                "keyword": "#ffa659",
                "type": "#d9be98",
                "builtin": "#f28779",
            },
            "brackets": [],
            "background": "#242936",
            "ink": "#cccac2",
            "placeholder": "#4a5261",
        },
        "light": {
            "styles": {
                "number": "#fa8532",
                "constant": "#a37acc",
                "callable": "#e59645",
                "variable": "#5c6166",
                "string": "#86b300",
                "operator": "#f2a191",
                "unknown": "#e65050",
                "comment": "#adaeb1",
                "keyword": "#fa8532",
                "type": "#e59645",
                "builtin": "#f07171",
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
                "variable": "#6cb6ff",
                "string": "#96d0ff",
                "operator": "#f47067",
                "unknown": "#ff938a",
                "comment": "#768390",
                "keyword": "#f47067",
                "type": "#adbac7",
                "builtin": "#6cb6ff",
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
                "constant": "#ca9ee6",
                "callable": "#ca9ee6",
                "variable": "#f4b8e4",
                "string": "#a6d189",
                "operator": "#ca9ee6",
                "comment": "#c6d0f5",
                "keyword": "#ca9ee6",
                "type": "#81c8be",
                "builtin": "#ef9f76",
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
                "constant": "#c6a0f6",
                "callable": "#c6a0f6",
                "variable": "#f5bde6",
                "string": "#a6da95",
                "operator": "#c6a0f6",
                "comment": "#cad3f5",
                "keyword": "#c6a0f6",
                "type": "#8bd5ca",
                "builtin": "#f5a97f",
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
