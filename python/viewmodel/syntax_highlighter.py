"""Pygments colouring for the Printing page's generated-code document.

The editable code inputs use ``CodeHighlighter`` and the expression lexer; this
is the read-only sibling for *target-language* source. Both are
``QSyntaxHighlighter`` subclasses painting spans into a ``QTextDocument``, and
both are parented to that document so a RinUI page rebuild disposes of them.

The document outlives a live theme switch, so ``set_palette`` recolours in
place. Language changes are rare (one per conversion) and recompute the whole
text, which is what the preview needs and keeps multiline tokens correct.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence

from PySide6.QtGui import QColor, QSyntaxHighlighter, QTextCharFormat, QTextDocument
from PySide6.QtQuick import QQuickTextDocument

from ..code_style import Style, color_for
from ..syntax import syntax_spans

#: ``(start_in_block, length, format)`` — what one block has to paint.
BlockFormat = tuple[int, int, QTextCharFormat]


class SyntaxHighlighter(QSyntaxHighlighter):
    """Paint Pygments spans for one Print format."""

    def __init__(
        self,
        document: QTextDocument,
        format_id: str,
        styles: Mapping[Style, str] | None = None,
        bracket_colors: Sequence[str] | None = None,
    ):
        super().__init__(document)
        self._format_id = format_id
        self._styles = styles
        self._bracket_colors = bracket_colors
        self._formats: dict[int, list[BlockFormat]] = {}
        self._cache: dict[str, QTextCharFormat] = {}
        self._recomputing = False
        document.contentsChanged.connect(self._on_contents_changed)
        self._recompute()

    def set_language(self, format_id: str) -> bool:
        """Switch the target grammar; did anything change?"""
        if format_id == self._format_id:
            return False
        self._format_id = format_id
        self._recompute()
        return True

    def set_palette(
        self,
        styles: Mapping[Style, str] | None,
        bracket_colors: Sequence[str] | None,
    ) -> bool:
        """Recolour in place after a theme or bracket-mode change."""
        if styles == self._styles and bracket_colors == self._bracket_colors:
            return False
        self._styles = styles
        self._bracket_colors = bracket_colors
        self._cache.clear()
        self._recompute()
        return True

    def refresh(self) -> None:
        """Recompute without changing the palette or language."""
        self._recompute()

    def _on_contents_changed(self) -> None:
        if self._recomputing:
            return
        self._recompute()

    def _recompute(self) -> None:
        self._recomputing = True
        try:
            document = self.document()
            text = document.toPlainText()
            marked = syntax_spans(text, self._format_id)

            formatted: list[tuple[int, int, QTextCharFormat]] = []
            for span in marked:
                color = color_for(span, self._styles, self._bracket_colors)
                if color is None:
                    continue
                formatted.append((span.start, span.length, self._format_for(color)))

            per_block: dict[int, list[BlockFormat]] = {}
            for start, length, fmt in formatted:
                block = document.findBlock(start)
                if not block.isValid():
                    continue
                remaining = length
                position = start
                while remaining > 0 and block.isValid():
                    offset = position - block.position()
                    take = min(remaining, max(0, block.length() - offset))
                    if take == 0:
                        block = block.next()
                        continue
                    per_block.setdefault(block.blockNumber(), []).append(
                        (offset, take, fmt)
                    )
                    remaining -= take
                    position += take
                    block = block.next()
            self._formats = per_block
            self.rehighlight()
        finally:
            self._recomputing = False

    def _format_for(self, color: str) -> QTextCharFormat:
        fmt = self._cache.get(color)
        if fmt is None:
            fmt = QTextCharFormat()
            fmt.setForeground(QColor(color))
            self._cache[color] = fmt
        return fmt

    def highlightBlock(self, text: str) -> None:
        for start, length, fmt in self._formats.get(self.currentBlock().blockNumber(), ()):
            self.setFormat(start, length, fmt)


def attach(
    text_document: QQuickTextDocument,
    format_id: str,
    styles: Mapping[Style, str] | None = None,
    bracket_colors: Sequence[str] | None = None,
) -> SyntaxHighlighter:
    """Attach a generated-code highlighter to a QML ``textDocument``."""
    document = text_document.textDocument()
    highlighter = SyntaxHighlighter(document, format_id, styles, bracket_colors)
    highlighter.setParent(document)
    return highlighter
