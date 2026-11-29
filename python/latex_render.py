"""LaTeX -> SVG rendering via ziamath.

Qt's QSvgRenderer ignores ``<use>`` transforms, so ziamath's default SVG2
output (symbol + use) renders blank/clipped. Setting ``svg2 = False``
embeds the glyph paths directly, which Qt renders correctly.
"""

import re
import threading
import warnings
from dataclasses import dataclass
from urllib.parse import quote

from ziamath.config import config as zconfig

zconfig.svg2 = False

#: ziamath/ziafont keep module-global font caches without a lock. The renderer
#: process has its own copy, but keycaps and Variables details still render on
#: the UI thread; this lock keeps those callers from overlapping if a service
#: is ever used inline in the same process.
_RENDER_LOCK = threading.RLock()

_SVG_WIDTH_RE = re.compile(r'width="([\d.]+)"')
_SVG_HEIGHT_RE = re.compile(r'height="([\d.]+)"')


#: Refuse to typeset a source longer than this. The cost is linear in the glyph
#: count, but the numbers are large: measured on this machine, ~57 ms and 0.84 MB
#: of SVG at 1000 characters, and a `2**100000` result (30103 digits) takes 3.9 s
#: and produces 27 MB — once per history card in the renderer process, with the
#: data URL held per entry. The strip takes no space when there is nothing to render and the
#: result line above carries the value, so "" is the honest answer: the outcome is
#: still reported, the app does not stall, and nothing tries to hold 27 MB.
MAX_LATEX_CHARS = 1000
#: The Calculator's live result and its variant rows are few and transient, so
#: they may carry a slightly larger formula than the capped History cards.
MAX_LATEX_CHARS_CALCULATOR = 1500


def latex_to_svg(
    latex: str,
    size: float | None = None,
    color: str | None = None,
    font: str | None = None,
    max_chars: int = MAX_LATEX_CHARS,
) -> str:
    """Render a LaTeX string to an SVG string, or ``''`` if it cannot be parsed.

    Args:
        latex: The LaTeX source.
        size: Optional font size in points; ziamath's own default (24) is used
            when None.
        color: Optional text color (any CSS color, e.g. ``'#ffffff'``);
            ziamath defaults to black when None.
        font: Optional path to a font **file** containing a MATH typesetting
            table (see ``python/fonts.py``); None uses ziamath's bundled STIX Two
            Math. ziamath takes a file, not a family, and fails outright on a
            font without a MATH table rather than falling back to another one.
    """
    if len(latex) > max_chars:
        return ""
    try:
        from ziamath.zmath import Latex

        kwargs = {}
        if size is not None:
            kwargs["size"] = size
        if color is not None:
            kwargs["color"] = color
        if font:
            kwargs["font"] = font
        try:
            return Latex(latex, **kwargs).svg()
        except Exception as exc:
            # A configured font can be unusable — a broken MATH subtable, a font
            # update, a truncated collection in `python/fonts.py`'s cache — and
            # ziamath fails outright rather than substituting one. One bad file
            # must not disable every LaTeX surface in the app, so fall back to the
            # bundled STIX Two Math and say so. (`fonts.py` only checks that a
            # MATH table is *present*, so such a font reaches the dropdown and the
            # config; a `latex_font` of UnifontExMono fails with
            # `ValueError: Bad coverage table format 20` and used to look exactly
            # like "LaTeX is broken", with nothing in the Log.)
            if "font" not in kwargs:
                raise
            warnings.warn(
                f"{kwargs['font']!r} could not typeset {latex[:40]!r} ({exc!r}); "
                "falling back to ziamath's bundled STIX Two Math",
                RuntimeWarning,
                stacklevel=2,
            )
            del kwargs["font"]
            return Latex(latex, **kwargs).svg()
    except Exception as exc:
        # A failed render is silent by nature — no artwork means the surface falls
        # back to its text line — and in a windowed build a warning is the only
        # trace anyone would ever see of it. python/log_capture.py routes warnings
        # to the Log page; without that, a broken renderer looks like a blank
        # result pane and nothing else (which is how the frozen build's LaTeX
        # failure stayed invisible).
        warnings.warn(
            f"ziamath could not typeset {latex[:60]!r}: {exc!r}",
            RuntimeWarning,
            stacklevel=2,
        )
        return ""


#: The prefix every surface hands to QML's `Image`.
_DATA_URL_PREFIX = "data:image/svg+xml;charset=utf-8,"


@dataclass(frozen=True)
class LatexStyle:
    """The three knobs every LaTeX surface renders with.

    Frozen, so it can be handed to several viewmodels at once and compared by
    value: each of them keeps its own cache, and "did the style change?" is a
    question about the value rather than about which object holds it. ``0`` and
    ``""`` mean ziamath's own defaults (24 pt, bundled STIX Two Math); the
    settings store supplies real values.
    """

    color: str = "#000000"
    size: int = 24
    font: str = ""


def svg_data_url(markup: str) -> str:
    """Wrap SVG markup as the data URL QML's ``Image`` takes.

    One encoder for every piece of artwork the UI draws — the LaTeX renders and
    the watermark monogram — so escaping can never differ between them.
    """
    return _DATA_URL_PREFIX + quote(markup, safe="")


def render_data_url(
    latex: str,
    style: LatexStyle,
    max_chars: int = MAX_LATEX_CHARS,
) -> tuple[str, int, int]:
    """Render ``latex`` for QML: ``(data URL, width, height)``.

    ``('', 0, 0)`` when ziamath cannot typeset it, which is the one contract every
    surface leans on — an empty URL is what makes a page fall back to plain text
    instead of showing a blank image.

    The URL is a data URL rather than a file because the artwork is per-entry and
    per-theme; the size comes back with it so the item can render at screen
    resolution (see `LatexImage`).
    """
    with _RENDER_LOCK:
        svg = latex_to_svg(
            latex,
            size=style.size or None,
            color=style.color or None,
            font=style.font or None,
            max_chars=max_chars,
        )
        if not svg:
            return ("", 0, 0)
        width, height = svg_size(svg)
        return (svg_data_url(svg), width, height)


def svg_size(svg: str) -> tuple[int, int]:
    """Return the SVG's intrinsic (width, height) in pixels, or ``(0, 0)``.

    Used to render at screen resolution (sourceSize x devicePixelRatio) so the
    LaTeX stays crisp on high-DPI displays.
    """
    w = _SVG_WIDTH_RE.search(svg)
    h = _SVG_HEIGHT_RE.search(svg)
    if not w or not h:
        return (0, 0)
    return int(round(float(w.group(1)))), int(round(float(h.group(1))))
