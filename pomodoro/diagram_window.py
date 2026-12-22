"""The Diagrams window: type Mermaid code on the left, see the diagram on the right as you type.

Pomo draws the diagram itself (see mermaid.py), so nothing is sent anywhere. Diagrams are saved as
Markdown notes in the vault's Diagrams folder: a `# Title` line and a ```mermaid block, which
Obsidian and other Markdown apps draw too.
"""
from __future__ import annotations

import re
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontMetricsF,
    QGuiApplication,
    QKeySequence,
    QPainter,
    QShortcut,
    QSyntaxHighlighter,
    QTextCharFormat,
    QTextCursor,
    QTextFormat,
)
from PySide6.QtWidgets import (
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMenu,
    QPlainTextEdit,
    QPushButton,
    QSplitter,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from . import mermaid
from .notes import safe_name
from .theme import mode_color
from .winutil import set_dark_title_bar

FOLDER = "Diagrams"
RENDER_DELAY_MS = 300
DRAFT_DELAY_MS = 1200
BLOCK_RE = re.compile(r"^(?P<fence>```|~~~)[ \t]*mermaid[ \t]*\n(?P<code>.*?)^(?P=fence)[ \t]*$", re.M | re.S)
STARTER = "flowchart TD\n    A[Start] --> B[Finish]\n"


# ------------------------------------------------------------------ notes with a diagram in them
def extract_block(text: str) -> str | None:
    """The code of the first ```mermaid block in a note, or None."""
    m = BLOCK_RE.search(text.replace("\r\n", "\n"))
    return m["code"] if m else None


def note_text(title: str, code: str) -> str:
    return f"# {title}\n\n```mermaid\n{code.rstrip()}\n```\n"


def replace_block(text: str, code: str) -> str:
    """The note with its first mermaid block swapped for code (added at the end if it has none)."""
    m = BLOCK_RE.search(text)
    block = f"```mermaid\n{code.rstrip()}\n```"
    if not m:
        return text.rstrip() + ("\n\n" if text.strip() else "") + block + "\n"
    return text[:m.start()] + block + text[m.end():]


def _label(text: str = "", role: str | None = None, wrap: bool = False) -> QLabel:
    label = QLabel(text)
    if role:
        label.setProperty("role", role)
    label.setWordWrap(wrap)
    return label


def _styled_menu(menu: QMenu) -> QMenu:
    """Frameless and translucent so the stylesheet's rounded corners look clean."""
    menu.setWindowFlags(menu.windowFlags() | Qt.FramelessWindowHint | Qt.NoDropShadowWindowHint)
    menu.setAttribute(Qt.WA_TranslucentBackground)
    return menu


def _readable(color: str, theme) -> QColor:
    c = QColor(color)
    return c if theme.dark else c.darker(165)


# ------------------------------------------------------------------ the code editor
class MermaidHighlighter(QSyntaxHighlighter):
    KEYWORDS = re.compile(
        r"^\s*(flowchart|graph|sequenceDiagram|stateDiagram-v2|stateDiagram|pie|mindmap|subgraph|end note|end|"
        r"direction|classDef|class|style|linkStyle|click|participant|actor|activate|deactivate|loop|alt|else|opt|"
        r"par|and|critical|option|break|rect|box|autonumber|title|state|note|Note|showData|create|destroy)\b")
    DIRECTION = re.compile(r"\b(TD|TB|BT|LR|RL)\b|\b(left of|right of|over|as)\b|<<\w+>>|\[\*\]")
    ARROW = re.compile(r"<<-->>|<<->>|-->>|->>|--[x)]|-[x)]|<?-{2,}>|<?={2,}>|<?-\.+->?|-{3,}|={3,}|--[ox]\b|->|"
                       r"\s&\s|:::\w+|\|")
    BRACKETS = re.compile(r"\(\(\(|\)\)\)|\(\[|\]\)|\[\[|\]\]|\[\(|\)\]|\{\{|\}\}|\[/|/\]|\[\\|\\\]|[\[\](){}]")
    STRING = re.compile(r'"[^"\n]*"')
    COMMENT = re.compile(r"^\s*%%.*$")

    def __init__(self, document, theme):
        super().__init__(document)
        self.set_theme(theme)

    def set_theme(self, theme) -> None:
        def fmt(color, bold=False, italic=False) -> QTextCharFormat:
            f = QTextCharFormat()
            f.setForeground(QColor(color))
            if bold:
                f.setFontWeight(QFont.DemiBold)
            if italic:
                f.setFontItalic(True)
            return f

        self.f_keyword = fmt(QColor(theme.focus if theme.dark else theme.chart), bold=True)
        self.f_direction = fmt(_readable(theme.long, theme), bold=True)
        self.f_arrow = fmt(_readable(theme.long, theme), bold=True)
        self.f_bracket = fmt(_readable(theme.short, theme), bold=True)
        self.f_string = fmt(theme.success)
        self.f_comment = fmt(theme.muted, italic=True)
        self.rehighlight()

    def highlightBlock(self, text: str) -> None:
        wide = any(ord(ch) > 0xFFFF for ch in text)

        def put(start: int, end: int, f: QTextCharFormat) -> None:
            if wide:  # Qt counts UTF-16 units
                start, end = (len(text[:start].encode("utf-16-le")) // 2, len(text[:end].encode("utf-16-le")) // 2)
            self.setFormat(start, end - start, f)

        if self.COMMENT.match(text):
            put(0, len(text), self.f_comment)
            return
        for pattern, f in ((self.BRACKETS, self.f_bracket), (self.ARROW, self.f_arrow),
                           (self.DIRECTION, self.f_direction)):
            for m in pattern.finditer(text):
                put(m.start(), m.end(), f)
        m = self.KEYWORDS.match(text)
        if m:
            put(m.start(1), m.end(1), self.f_keyword)
        for m in self.STRING.finditer(text):
            put(m.start(), m.end(), self.f_string)


class _Gutter(QWidget):
    def __init__(self, editor: "CodeEditor"):
        super().__init__(editor)
        self.editor = editor

    def sizeHint(self) -> QSize:
        return QSize(self.editor.gutter_width(), 0)

    def paintEvent(self, event) -> None:
        self.editor.paint_gutter(event)


class CodeEditor(QPlainTextEdit):
    """Monospace, with line numbers; Tab indents by four spaces and Enter keeps the indentation."""

    OPENERS = re.compile(r"^\s*(subgraph|loop|alt|else|opt|par|and|critical|option|break|rect|box)\b|\{\s*$|"
                         r"^\s*(flowchart|graph|sequenceDiagram|stateDiagram(-v2)?|pie|mindmap)\b")

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("code")
        font = QFont()
        font.setFamilies(["Cascadia Mono", "Consolas", "Courier New"])
        font.setStyleHint(QFont.Monospace)
        font.setPixelSize(14)
        self.setFont(font)
        self.setTabStopDistance(QFontMetricsF(font).horizontalAdvance(" ") * 4)
        self.setLineWrapMode(QPlainTextEdit.NoWrap)
        self.setFrameShape(QFrame.NoFrame)
        self.setPlaceholderText("Type Mermaid code here, or pick one from Templates.")
        self.gutter = _Gutter(self)
        self.gutter_color = QColor("#9b8a82")
        self.gutter_bg = QColor("#fffdf8")
        self.error_color = QColor(181, 84, 78, 40)
        self.error_line = 0
        self.blockCountChanged.connect(self._update_gutter_width)
        self.updateRequest.connect(self._update_gutter)
        self._update_gutter_width()

    # ------------------------------------------------------------- line numbers
    def gutter_width(self) -> int:
        digits = max(2, len(str(max(1, self.blockCount()))))
        return int(14 + QFontMetricsF(self.font()).horizontalAdvance("9") * digits)

    def _update_gutter_width(self, _count: int = 0) -> None:
        self.setViewportMargins(self.gutter_width(), 0, 0, 0)

    def _update_gutter(self, rect, dy: int) -> None:
        if dy:
            self.gutter.scroll(0, dy)
        else:
            self.gutter.update(0, rect.y(), self.gutter.width(), rect.height())

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        cr = self.contentsRect()
        self.gutter.setGeometry(cr.left(), cr.top(), self.gutter_width(), cr.height())

    def paint_gutter(self, event) -> None:
        p = QPainter(self.gutter)
        p.fillRect(event.rect(), self.gutter_bg)
        block = self.firstVisibleBlock()
        number = block.blockNumber()
        top = self.blockBoundingGeometry(block).translated(self.contentOffset()).top()
        bottom = top + self.blockBoundingRect(block).height()
        p.setFont(self.font())
        while block.isValid() and top <= event.rect().bottom():
            if block.isVisible() and bottom >= event.rect().top():
                p.setPen(self.gutter_color if number + 1 != self.error_line else QColor(self.error_color.rgb()))
                p.drawText(QRectF(0, top, self.gutter.width() - 8, bottom - top), int(Qt.AlignRight | Qt.AlignVCenter),
                           str(number + 1))
            block = block.next()
            top = bottom
            bottom = top + self.blockBoundingRect(block).height()
            number += 1
        p.end()

    def mark_error(self, line: int) -> None:
        """Tint the line with a problem (0 to clear)."""
        self.error_line = line
        selections = []
        if line > 0:
            block = self.document().findBlockByNumber(line - 1)
            if block.isValid():
                sel = QTextEdit.ExtraSelection()
                sel.format.setBackground(self.error_color)
                sel.format.setProperty(QTextFormat.FullWidthSelection, True)
                sel.cursor = QTextCursor(block)
                selections.append(sel)
        self.setExtraSelections(selections)
        self.gutter.update()

    # ------------------------------------------------------------- keys
    def keyPressEvent(self, event) -> None:
        key, mods = event.key(), event.modifiers()
        cursor = self.textCursor()
        if key == Qt.Key_Tab and not (mods & (Qt.ControlModifier | Qt.AltModifier)):
            if cursor.hasSelection() and "\u2029" in cursor.selectedText():
                self._indent_lines(1)
            else:
                col = cursor.positionInBlock()
                cursor.insertText(" " * (4 - col % 4))
            return
        if key == Qt.Key_Backtab:
            self._indent_lines(-1)
            return
        if key in (Qt.Key_Return, Qt.Key_Enter) and not mods:
            line = cursor.block().text()[:cursor.positionInBlock()]
            indent = line[:len(line) - len(line.lstrip(" "))]
            if self.OPENERS.search(line):
                indent += "    "
            cursor.insertText("\n" + indent)
            self.ensureCursorVisible()
            return
        super().keyPressEvent(event)

    def _indent_lines(self, step: int) -> None:
        cursor = self.textCursor()
        doc = self.document()
        first = doc.findBlock(cursor.selectionStart()).blockNumber()
        last = doc.findBlock(max(cursor.selectionStart(), cursor.selectionEnd() - 1)).blockNumber()
        cursor.beginEditBlock()
        for n in range(first, last + 1):
            block = doc.findBlockByNumber(n)
            c = QTextCursor(block)
            if step > 0:
                c.insertText("    ")
            else:
                spaces = len(block.text()) - len(block.text().lstrip(" "))
                for _ in range(min(4, spaces)):
                    c.deleteChar()
        cursor.endEditBlock()


# ------------------------------------------------------------------ the preview
class DiagramCanvas(QWidget):
    """The diagram on a soft card: fits itself to the view until you zoom; Ctrl+wheel zooms, drag to pan."""

    zoom_changed = Signal(float)

    def __init__(self, theme_fn, parent=None):
        super().__init__(parent)
        self.theme_fn = theme_fn
        self.scene: mermaid.Scene | None = None
        self.faded = False
        self.zoom = 1.0
        self.offset = QPointF(0, 0)
        self.auto_fit = True
        self._drag: QPointF | None = None
        self.hint = "Type some Mermaid on the left, or pick a template."
        self.setMinimumSize(240, 200)
        self.setCursor(Qt.OpenHandCursor)

    def set_scene(self, scene: mermaid.Scene | None, faded: bool = False) -> None:
        self.scene = scene
        self.faded = faded
        if self.auto_fit:
            self.fit()
        self.update()

    def set_faded(self, faded: bool) -> None:
        self.faded = faded
        self.update()

    def fit(self) -> None:
        self.auto_fit = True
        if self.scene is None:
            return
        sw, sh = self.scene.size.width(), self.scene.size.height()
        avail_w, avail_h = max(40.0, self.width() - 48.0), max(40.0, self.height() - 48.0)
        self.zoom = max(0.08, min(avail_w / sw, avail_h / sh, 1.5))
        self.offset = QPointF((self.width() - sw * self.zoom) / 2, (self.height() - sh * self.zoom) / 2)
        self.zoom_changed.emit(self.zoom)
        self.update()

    def zoom_by(self, factor: float, anchor: QPointF | None = None) -> None:
        if self.scene is None:
            return
        anchor = anchor if anchor is not None else QPointF(self.width() / 2, self.height() / 2)
        new = max(0.08, min(6.0, self.zoom * factor))
        point = (anchor - self.offset) / self.zoom
        self.offset = anchor - point * new
        self.zoom = new
        self.auto_fit = False
        self.zoom_changed.emit(self.zoom)
        self.update()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        if self.auto_fit:
            self.fit()

    def wheelEvent(self, event) -> None:
        if event.modifiers() & Qt.ControlModifier:
            self.zoom_by(1.0015 ** event.angleDelta().y(), event.position())
        else:
            delta = event.pixelDelta() if not event.pixelDelta().isNull() else event.angleDelta() / 2
            if event.modifiers() & Qt.ShiftModifier:
                delta = QPointF(delta.y(), delta.x())
            self.offset += QPointF(delta.x(), delta.y())
            self.auto_fit = False
            self.update()
        event.accept()

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.LeftButton:
            self._drag = event.position()
            self.setCursor(Qt.ClosedHandCursor)

    def mouseMoveEvent(self, event) -> None:
        if self._drag is not None:
            self.offset += event.position() - self._drag
            self._drag = event.position()
            self.auto_fit = False
            self.update()

    def mouseReleaseEvent(self, event) -> None:
        self._drag = None
        self.setCursor(Qt.OpenHandCursor)

    def mouseDoubleClickEvent(self, event) -> None:
        self.fit()

    def paintEvent(self, event) -> None:
        t = self.theme_fn()
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.fillRect(self.rect(), QColor(t.page))
        if self.scene is None:
            p.setPen(QColor(t.muted))
            p.drawText(self.rect().adjusted(20, 20, -20, -20), int(Qt.AlignCenter | Qt.TextWordWrap), self.hint)
            p.end()
            return
        card = QRectF(self.offset.x(), self.offset.y(), self.scene.size.width() * self.zoom,
                      self.scene.size.height() * self.zoom)
        radius = 14
        for k, alpha in ((6, 0.25), (3, 0.5), (1, 1.0)):
            p.setPen(Qt.NoPen)
            p.setBrush(t.shadow(int(t.shadow_alpha * 0.35 * alpha)))
            p.drawRoundedRect(card.adjusted(-k * 0.5, k * 0.6, k * 0.5, k * 1.2), radius, radius)
        p.setBrush(QColor(t.surface))
        p.setPen(t.border)
        p.drawRoundedRect(card, radius, radius)
        p.translate(self.offset)
        p.scale(self.zoom, self.zoom)
        if self.faded:
            p.setOpacity(0.4)
        mermaid.paint(p, self.scene, t)
        p.end()


# ------------------------------------------------------------------ the window
class DiagramWindow(QWidget):
    def __init__(self, ctrl):
        super().__init__(None, Qt.Window)
        self.ctrl = ctrl
        self.note_path: Path | None = None
        self.scene: mermaid.Scene | None = None
        self.error: mermaid.MermaidError | None = None
        self._export_dir = ""
        self.setWindowTitle("Pomo · Diagrams")
        self.setWindowIcon(ctrl.icon)
        self.resize(1200, 760)

        page = QWidget()
        page.setObjectName("page")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(page)
        lay = QVBoxLayout(page)
        lay.setContentsMargins(18, 14, 18, 14)
        lay.setSpacing(10)

        bar = QHBoxLayout()
        bar.setSpacing(6)
        self.title = QLineEdit()
        self.title.setObjectName("diagramTitle")
        self.title.setPlaceholderText("Untitled diagram")
        self.title.setMinimumWidth(180)
        bar.addWidget(self.title, 1)
        self.templates_btn = self._button("Templates", self._templates_menu)
        self.new_btn = self._button("New", self.new)
        self.open_btn = self._button("Open…", self._open_menu)
        self.save_btn = self._button("Save", self.save, "primary")
        for b in (self.templates_btn, self.new_btn, self.open_btn, self.save_btn):
            bar.addWidget(b)
        bar.addSpacing(10)
        self.png_btn = self._button("Export PNG…", lambda: self.export_png())
        self.svg_btn = self._button("Export SVG…", lambda: self.export_svg())
        self.copy_btn = self._button("Copy image", self.copy_image)
        for b in (self.png_btn, self.svg_btn, self.copy_btn):
            bar.addWidget(b)
        lay.addLayout(bar)

        self.split = QSplitter(Qt.Horizontal)
        self.split.setChildrenCollapsible(False)
        self.split.setHandleWidth(10)
        left = QFrame()
        left.setObjectName("card")
        ll = QVBoxLayout(left)
        ll.setContentsMargins(4, 4, 4, 8)
        ll.setSpacing(4)
        self.editor = CodeEditor()
        ll.addWidget(self.editor, 1)
        self.message = _label("", "muted", wrap=True)
        self.message.setContentsMargins(10, 2, 10, 0)
        ll.addWidget(self.message)
        self.split.addWidget(left)

        right = QFrame()
        right.setObjectName("card")
        rl = QVBoxLayout(right)
        rl.setContentsMargins(1, 1, 1, 6)
        rl.setSpacing(4)
        self.canvas = DiagramCanvas(lambda: self.ctrl.theme)
        self.canvas.setObjectName("diagramCanvas")
        rl.addWidget(self.canvas, 1)
        zoom = QHBoxLayout()
        zoom.setContentsMargins(10, 0, 8, 0)
        self.status = _label("", "muted")
        zoom.addWidget(self.status, 1)
        self.zoom_label = _label("100%", "muted")
        self.zoom_out_btn = self._button("−", lambda: self.canvas.zoom_by(1 / 1.2), "ghost")
        self.zoom_in_btn = self._button("+", lambda: self.canvas.zoom_by(1.2), "ghost")
        self.fit_btn = self._button("Fit", self.canvas.fit, "ghost")
        for w in (self.zoom_out_btn, self.zoom_label, self.zoom_in_btn, self.fit_btn):
            zoom.addWidget(w)
        rl.addLayout(zoom)
        self.split.addWidget(right)
        self.split.setStretchFactor(1, 1)
        self.split.setSizes([440, 740])
        lay.addWidget(self.split, 1)
        self.canvas.zoom_changed.connect(lambda z: self.zoom_label.setText(f"{round(z * 100)}%"))

        self.render_timer = QTimer(self)
        self.render_timer.setSingleShot(True)
        self.render_timer.setInterval(RENDER_DELAY_MS)
        self.render_timer.timeout.connect(self.render)
        self.draft_timer = QTimer(self)
        self.draft_timer.setSingleShot(True)
        self.draft_timer.setInterval(DRAFT_DELAY_MS)
        self.draft_timer.timeout.connect(self._save_draft)
        self.status_timer = QTimer(self)
        self.status_timer.setSingleShot(True)
        self.status_timer.setInterval(4000)
        self.status_timer.timeout.connect(lambda: self.status.setText(""))

        self.highlighter = MermaidHighlighter(self.editor.document(), ctrl.theme)
        draft = getattr(ctrl.settings, "diagram_draft", "") or mermaid.TEMPLATES["Flowchart"]
        self.editor.setPlainText(draft)
        note = getattr(ctrl.settings, "diagram_note", "")
        if note and Path(note).is_file():
            self.note_path = Path(note)
            self.title.setText(Path(note).stem)
        self.editor.textChanged.connect(self._changed)
        QShortcut(QKeySequence.Save, self, activated=self.save)
        QShortcut(QKeySequence("Ctrl+0"), self, activated=self.canvas.fit)
        QShortcut(QKeySequence("Ctrl+="), self, activated=lambda: self.canvas.zoom_by(1.2))
        QShortcut(QKeySequence("Ctrl+-"), self, activated=lambda: self.canvas.zoom_by(1 / 1.2))
        self.retheme()
        self.render()

    def _button(self, text: str, slot, name: str = "") -> QPushButton:
        b = QPushButton(text)
        if name:
            b.setObjectName(name)
        b.clicked.connect(slot)
        return b

    # ------------------------------------------------------------- text and drawing
    def text(self) -> str:
        return self.editor.toPlainText()

    def set_text(self, text: str) -> None:
        """Replace the code (undoable) and draw it right away."""
        cursor = self.editor.textCursor()
        cursor.beginEditBlock()
        cursor.select(QTextCursor.Document)
        cursor.insertText(text)
        cursor.endEditBlock()
        self.render()

    def _changed(self) -> None:
        self.render_timer.start()
        self.draft_timer.start()

    def render(self) -> None:
        """Draw the code now. On an error, keep the last good diagram, faded, and say what's wrong."""
        self.render_timer.stop()
        text = self.text()
        if not text.strip():
            self.scene, self.error = None, None
            self.canvas.set_scene(None)
            self._show_message("")
            return
        try:
            scene = mermaid.layout(mermaid.parse(text))
        except mermaid.MermaidError as e:
            self.error = e
            self.canvas.set_faded(self.canvas.scene is not None)
            self._show_message(f"Line {e.line}: {e.message}", e.line)
            return
        except Exception as e:  # a bug in drawing must never take the window down
            self.error = mermaid.MermaidError(1, f"Pomo couldn't draw this one ({type(e).__name__}).")
            self.canvas.set_faded(self.canvas.scene is not None)
            self._show_message(str(self.error), 0)
            return
        self.scene, self.error = scene, None
        self.canvas.set_scene(scene)
        self._show_message("")

    def _show_message(self, text: str, line: int = 0) -> None:
        t = self.ctrl.theme
        if text:
            self.message.setText(text)
            self.message.setStyleSheet(f"color: {t.danger};")
        else:
            self.message.setText("Ctrl+wheel to zoom, drag to move around. Saved diagrams go in your notes, "
                                 f"in {FOLDER}.")
            self.message.setStyleSheet(f"color: {t.muted};")
        self.editor.mark_error(line)

    def _save_draft(self) -> None:
        settings = self.ctrl.settings
        text = self.text()
        if getattr(settings, "diagram_draft", None) != text:
            settings.diagram_draft = text
            if hasattr(self.ctrl, "save_settings"):
                self.ctrl.save_settings()

    def _remember_note(self) -> None:
        self.ctrl.settings.diagram_note = str(self.note_path) if self.note_path else ""

    def flash(self, text: str) -> None:
        self.status.setText(text)
        self.status_timer.start()

    # ------------------------------------------------------------- new, templates, open, save
    def new(self) -> None:
        self.note_path = None
        self._remember_note()
        self.title.clear()
        self.set_text(STARTER)
        self.editor.setFocus()

    def use_template(self, name: str) -> None:
        self.note_path = None
        self._remember_note()
        self.title.clear()
        self.set_text(mermaid.TEMPLATES[name])

    def _templates_menu(self) -> None:
        menu = _styled_menu(QMenu(self))
        for name in mermaid.TEMPLATES:
            menu.addAction(name, lambda n=name: self.use_template(n))
        menu.exec(self.templates_btn.mapToGlobal(self.templates_btn.rect().bottomLeft()))

    def _vault(self):
        return self.ctrl.notes_vault()

    def saved_diagrams(self) -> list[Path]:
        """Notes in the Diagrams folder that hold a mermaid block, newest first."""
        vault = self._vault()
        folder = vault.root / FOLDER
        if not folder.is_dir():
            return []
        found = [p for p in vault.notes() if folder in p.parents and extract_block(vault.read(p)) is not None]
        return sorted(found, key=lambda p: p.stat().st_mtime, reverse=True)

    def _open_menu(self) -> None:
        menu = _styled_menu(QMenu(self))
        paths = self.saved_diagrams()
        if not paths:
            act = menu.addAction("No saved diagrams yet")
            act.setEnabled(False)
        for path in paths[:30]:
            menu.addAction(path.stem, lambda p=path: self.open_note(p))
        menu.exec(self.open_btn.mapToGlobal(self.open_btn.rect().bottomLeft()))

    def open_note(self, path) -> bool:
        """Open a note's first mermaid block for editing. False if it has none."""
        path = Path(path)
        text = self._vault().read(path)
        code = extract_block(text)
        if code is None:
            self.flash(f"{path.stem} has no mermaid block.")
            return False
        self.note_path = path
        self._remember_note()
        m = re.match(r"^#\s+(.+)$", text.lstrip("\ufeff"), re.M)
        self.title.setText(m[1].strip() if m and text.lstrip().startswith("#") else path.stem)
        self.set_text(code)
        self._save_draft()
        if not self.isVisible():
            self.show()
        self.raise_()
        self.activateWindow()
        return True

    def save(self) -> Path:
        """Save to the vault's Diagrams folder; saving the same diagram again updates its note."""
        vault = self._vault()
        title = self.title.text().strip() or "Untitled diagram"
        name = safe_name(title) or "Untitled diagram"
        code = self.text()
        if self.note_path is not None and self.note_path.exists() and self.note_path.stem == name:
            path = self.note_path
            vault.write(path, replace_block(vault.read(path), code))
        else:
            path = vault.new_path(name, FOLDER)
            vault.write(path, note_text(title, code))
        self.note_path = path
        self._remember_note()
        self.title.setText(title if safe_name(title) == path.stem else path.stem)
        self._save_draft()
        self.flash(f"Saved in {FOLDER}/{path.stem}")
        return path

    # ------------------------------------------------------------- pictures
    def _picture_name(self, suffix: str) -> str:
        base = safe_name(self.title.text().strip()) or "diagram"
        folder = self._export_dir or str(Path.home() / "Pictures" if (Path.home() / "Pictures").is_dir()
                                         else Path.home())
        return str(Path(folder) / f"{base}{suffix}")

    def _check_scene(self) -> bool:
        if self.scene is None or self.error is not None:
            self.flash("Fix the code first, then try again." if self.error else "Nothing to save yet.")
            return False
        return True

    def export_png(self, path: str | Path | None = None) -> Path | None:
        if not self._check_scene():
            return None
        if path is None:
            path, _f = QFileDialog.getSaveFileName(self, "Export PNG", self._picture_name(".png"), "PNG image (*.png)")
            if not path:
                return None
        path = Path(path)
        self._export_dir = str(path.parent)
        mermaid.save_png(self.scene, path, self.ctrl.theme, 2.0)
        self.flash(f"Saved {path.name}")
        return path

    def export_svg(self, path: str | Path | None = None) -> Path | None:
        if not self._check_scene():
            return None
        if path is None:
            path, _f = QFileDialog.getSaveFileName(self, "Export SVG", self._picture_name(".svg"), "SVG image (*.svg)")
            if not path:
                return None
        path = Path(path)
        self._export_dir = str(path.parent)
        mermaid.save_svg(self.scene, path, self.ctrl.theme)
        self.flash(f"Saved {path.name}")
        return path

    def copy_image(self) -> None:
        if not self._check_scene():
            return
        QGuiApplication.clipboard().setImage(mermaid.render_image(self.scene, self.ctrl.theme, 2.0))
        self.flash("Copied. Paste it anywhere.")

    # ------------------------------------------------------------- look
    def retheme(self) -> None:
        t = self.ctrl.theme
        accent = mode_color(t, self.ctrl.settings, "focus")
        self.setStyleSheet(f"""
            QPlainTextEdit#code {{ background: {t.surface}; border: none; color: {t.ink};
                selection-background-color: {accent.name()}; selection-color: {t.on_accent}; }}
            QSplitter::handle {{ background: transparent; }}
            QLineEdit#diagramTitle {{ background: transparent; border: none; font-size: 20px; font-weight: 600;
                padding: 2px 2px; color: {t.ink}; }}
        """)
        self.editor.gutter_bg = QColor(t.surface)
        self.editor.gutter_color = QColor(t.muted)
        err = QColor(t.danger)
        err.setAlpha(38)
        self.editor.error_color = err
        self.editor.mark_error(self.editor.error_line)
        self.highlighter.set_theme(t)
        if self.error is not None:
            self._show_message(f"Line {self.error.line}: {self.error.message}", self.error.line)
        else:
            self._show_message("")
        set_dark_title_bar(self, t.dark)
        self.canvas.update()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        set_dark_title_bar(self, self.ctrl.theme.dark)

    def closeEvent(self, event) -> None:
        self._save_draft()
        super().closeEvent(event)
