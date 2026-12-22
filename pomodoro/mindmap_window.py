"""The Mind map window: think out loud in a tree of ideas, all from the keyboard.

Tab adds an idea under the selected one, Enter adds one next to it, typing renames, Space folds a branch,
arrows walk the map, and dragging an idea onto another moves it there. The map is kept as a draft in the
settings as you go, saves as a Markdown outline in the notes' Mind maps folder, and exports as a picture
or as Mermaid text.
"""
from __future__ import annotations

from dataclasses import replace
from pathlib import Path

from PySide6.QtCore import QEvent, QPoint, QPointF, QRectF, QStandardPaths, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QGuiApplication, QKeySequence, QPainter, QPainterPath, QPen, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMenu,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from . import mindmap as mm
from .mindmap import FOLDER, MindMap, Node
from .notes import safe_name

MIN_ZOOM, MAX_ZOOM = 0.3, 2.5
HINT = "Tab: new idea · Enter: sibling · F2: rename · Space: fold · Drag onto another idea to move it"


def _label(text: str = "", role: str | None = None) -> QLabel:
    label = QLabel(text)
    if role:
        label.setProperty("role", role)
    return label


def _button(text: str, slot, name: str = "ghost", tip: str = "") -> QPushButton:
    b = QPushButton(text)
    if name:
        b.setObjectName(name)
    b.setFocusPolicy(Qt.NoFocus)  # the map keeps the keyboard
    b.setCursor(Qt.PointingHandCursor)
    if tip:
        b.setToolTip(tip)
    b.clicked.connect(slot)
    return b


class _Editor(QLineEdit):
    """The little text box that sits right on an idea while you rename it."""
    commit = Signal()
    cancel = Signal()
    tab = Signal()

    def event(self, e) -> bool:
        if e.type() == QEvent.KeyPress and e.key() in (Qt.Key_Tab, Qt.Key_Backtab):
            self.tab.emit()
            return True
        return super().event(e)

    def keyPressEvent(self, e) -> None:
        if e.key() == Qt.Key_Escape:
            self.cancel.emit()
        elif e.key() in (Qt.Key_Return, Qt.Key_Enter):
            self.commit.emit()
        else:
            super().keyPressEvent(e)

    def focusOutEvent(self, e) -> None:
        super().focusOutEvent(e)
        # clicking elsewhere keeps what you typed; switching windows doesn't end it, and once the editor
        # is hidden (the edit already ended, or the window is going away) there's nothing left to keep
        if self.isVisible() and e.reason() not in (Qt.ActiveWindowFocusReason, Qt.PopupFocusReason):
            self.commit.emit()


class MindCanvas(QWidget):
    """The map itself: draws it, and takes the mouse and the keyboard."""
    changed = Signal()       # the map changed (an idea, a fold, undo, a new map)
    view_changed = Signal()  # zoomed or panned

    def __init__(self, theme_fn, parent=None):
        super().__init__(parent)
        self._theme = theme_fn
        self.map = MindMap()
        self.selected = self.map.root.id
        self.zoom = 1.0
        self.pan = QPointF(0, 0)
        self.auto_fit = True  # fit the map to the window until you pan or zoom yourself
        self.lay = mm.layout(self.map, self._theme())
        self.setFocusPolicy(Qt.StrongFocus)
        self.setMouseTracking(True)
        self.setMinimumSize(360, 260)
        self.setAttribute(Qt.WA_OpaquePaintEvent, False)

        self.editor = _Editor(self)
        self.editor.hide()
        self.editor.setFrame(False)
        self.editor.setAlignment(Qt.AlignCenter)
        self.editor.setPlaceholderText(mm.PLACEHOLDER)
        self.editor.commit.connect(self.commit_edit)
        self.editor.cancel.connect(self.cancel_edit)
        self.editor.tab.connect(self._editor_tab)
        self.editor.textEdited.connect(self._live_text)
        self.editing: int | None = None
        self._edit_new = False
        self._edit_old = ""

        self._press: tuple[QPointF, int] | None = None   # where a press on an idea started, and which idea
        self._drag: int | None = None                    # the idea being dragged
        self._drag_at = QPointF()                        # where it is (map coordinates)
        self._drop: int | None = None                    # the idea it would land under
        self._pan_from: tuple[QPointF, QPointF] | None = None

    # ------------------------------------------------------------- the map
    def theme(self):
        return self._theme()

    def load(self, root: Node, source: str = "", record: bool = True) -> None:
        """Show a whole new tree (undoable unless record is False)."""
        self.finish_edit()
        self.map.replace(root, source, record)
        if not record:
            self.map.clear_history()
        self.selected = self.map.root.id
        self.relayout()
        self.fit()
        self.changed.emit()

    def relayout(self) -> None:
        self.lay = mm.layout(self.map, self._theme())
        if self.selected not in self.lay.boxes:
            node = self.map.find(self.selected)
            ancestors = self.map.ancestors(self.selected) if node is not None else []
            self.selected = next((a.id for a in ancestors if a.id in self.lay.boxes), self.map.root.id)
        self._place_editor()
        self.update()

    def _did(self, select: int | None = None, visible: bool = True) -> None:
        """After a change: lay out again, select, keep it in view, tell the window."""
        if select is not None:
            self.selected = select
        self.relayout()
        if visible:
            self.ensure_visible(self.selected)
        self.changed.emit()

    def select(self, node_id: int | None) -> None:
        if node_id is None or node_id not in self.lay.boxes:
            return
        self.selected = node_id
        self.ensure_visible(node_id)
        self.update()

    # ------------------------------------------------------------- actions
    def add_child(self) -> None:
        self.finish_edit()
        node = self.map.add_child(self.selected)
        if node is not None:
            self._did(node.id)
            self.start_edit(new=True)

    def add_sibling(self) -> None:
        self.finish_edit()
        node = self.map.add_sibling(self.selected)
        if node is not None:
            self._did(node.id)
            self.start_edit(new=True)

    def delete_selected(self) -> bool:
        self.finish_edit()
        nxt = self.map.delete(self.selected)
        if nxt is None:
            return False
        self._did(nxt.id)
        return True

    def toggle_fold(self, node_id: int | None = None) -> bool:
        self.finish_edit()
        if self.map.toggle(self.selected if node_id is None else node_id):
            self._did(visible=False)
            return True
        return False

    def collapse_all(self) -> None:
        self.finish_edit()
        if self.map.collapse_all():
            self._did()
            self.fit()

    def expand_all(self) -> None:
        self.finish_edit()
        if self.map.expand_all():
            self._did()
            self.fit()

    def undo(self) -> bool:
        return self._history(self.map.undo)

    def redo(self) -> bool:
        return self._history(self.map.redo)

    def _history(self, step) -> bool:
        self.finish_edit()
        trail = [self.selected] + [a.id for a in self.map.ancestors(self.selected)]
        if not step():
            return False
        self.selected = next((i for i in trail if self.map.find(i) is not None), self.map.root.id)
        self._did()
        return True

    def move(self, node_id: int, parent_id: int) -> bool:
        if self.map.move(node_id, parent_id):
            self._did(node_id)
            return True
        return False

    def reorder(self, delta: int) -> None:
        if self.map.reorder(self.selected, delta):
            self._did()

    def navigate(self, key: int) -> None:
        box = self.lay.boxes.get(self.selected)
        if box is None:
            return
        cy = box.rect.center().y()

        def nearest(ids):
            boxes = [self.lay.boxes[i] for i in ids if i in self.lay.boxes]
            return min(boxes, key=lambda b: abs(b.rect.center().y() - cy)).node_id if boxes else None

        target = None
        if key in (Qt.Key_Left, Qt.Key_Right):
            way = -1 if key == Qt.Key_Left else 1
            if box.side == 0:
                target = nearest(i for i in box.child_ids if self.lay.boxes[i].side == way)
            elif way == box.side:
                target = nearest(box.child_ids)
            else:
                target = box.parent_id
        elif box.side:
            same = sorted((b for b in self.lay.boxes.values() if b.level == box.level and b.side == box.side),
                          key=lambda b: b.rect.center().y())
            at = next(i for i, b in enumerate(same) if b.node_id == box.node_id)
            at += -1 if key == Qt.Key_Up else 1
            if 0 <= at < len(same):
                target = same[at].node_id
        self.select(target)

    # ------------------------------------------------------------- renaming in place
    def start_edit(self, text: str | None = None, new: bool = False) -> None:
        if self.editing is not None and not new:
            self.finish_edit()
        node = self.map.find(self.selected)
        if node is None:
            return
        self.editing, self._edit_new, self._edit_old = node.id, new, node.text
        self.editor.setText(node.text if text is None else text)
        if text is None:
            self.editor.selectAll()
        else:
            self.editor.end(False)
            self._live_text(text)
        self.ensure_visible(node.id)
        self._style_editor()
        self._place_editor()
        self.editor.show()
        self.editor.setFocus()
        self.update()

    def _live_text(self, text: str) -> None:
        """While you type, the idea grows to fit (the change is recorded when you're done)."""
        node = self.map.find(self.editing)
        if node is not None:
            node.text = mm.clean(text)
            self.relayout()
            self.ensure_visible(node.id)

    def commit_edit(self) -> None:
        self._end_edit(keep=True)

    def cancel_edit(self) -> None:
        self._end_edit(keep=False)

    def finish_edit(self) -> None:
        if self.editing is not None:
            self.commit_edit()

    def _end_edit(self, keep: bool) -> None:
        if self.editing is None:
            return
        nid, new, old = self.editing, self._edit_new, self._edit_old
        text = mm.clean(self.editor.text())
        self.editing = None
        node = self.map.find(nid)
        if node is not None:
            node.text = old  # put it back, so the undo step holds the old text
            if new and (not keep or not text):
                trail = [a.id for a in self.map.ancestors(nid)]
                self.map.revert()  # a new idea left empty goes away again
                self.selected = next((i for i in trail if self.map.find(i) is not None), self.map.root.id)
            elif keep and text:
                self.map.rename(nid, text, record=not new)
        had_focus = self.editor.hasFocus()
        self.editor.hide()
        if had_focus:
            self.setFocus()
        self._did()

    def _editor_tab(self) -> None:
        if self._edit_new and not mm.clean(self.editor.text()):
            return  # name this one first
        self.commit_edit()
        self.add_child()

    def _style_editor(self) -> None:
        box = self.lay.boxes.get(self.editing)
        if box is None:
            return
        _fill, _line, ink = mm.node_colors(box, self._theme())
        t = self._theme()
        sel = QColor(t.focus) if box.level else QColor(t.surface)
        self.editor.setStyleSheet(
            f"QLineEdit {{ background: transparent; border: none; padding: 0; color: {ink.name()};"
            f" selection-background-color: {sel.name()}; selection-color: {t.on_accent if box.level else t.ink}; }}")

    def _place_editor(self) -> None:
        if self.editing is None:
            return
        box = self.lay.boxes.get(self.editing)
        if box is None:
            return
        st = mm.style(box.level)
        font = QFont(box.font)
        font.setPixelSize(max(6, round(st.px * self.zoom)))
        self.editor.setFont(font)
        inner = box.rect.adjusted(st.pad_x * 0.45, 2, -st.pad_x * 0.45, -2)
        self.editor.setGeometry(self.to_screen(inner).toAlignedRect())

    # ------------------------------------------------------------- the view
    def to_screen(self, r: QRectF) -> QRectF:
        return QRectF(self.pan + r.topLeft() * self.zoom, r.size() * self.zoom)

    def to_map(self, point: QPointF) -> QPointF:
        return (point - self.pan) / self.zoom

    def fit(self) -> None:
        b, margin = self.lay.bounds, 40
        w, h = max(1, self.width() - 2 * margin), max(1, self.height() - 2 * margin)
        self.zoom = max(MIN_ZOOM, min(1.0, w / max(1.0, b.width()), h / max(1.0, b.height())))
        self.pan = QPointF(self.width() / 2 - b.center().x() * self.zoom, self.height() / 2 - b.center().y() * self.zoom)
        self.auto_fit = True
        self._view_moved()

    def zoom_at(self, point: QPointF, factor: float) -> None:
        z = max(MIN_ZOOM, min(MAX_ZOOM, self.zoom * factor))
        anchor = self.to_map(point)
        self.zoom = z
        self.pan = point - anchor * z
        self.auto_fit = False
        self._view_moved()

    def zoom_by(self, factor: float) -> None:
        self.zoom_at(QPointF(self.width() / 2, self.height() / 2), factor)

    def ensure_visible(self, node_id: int) -> None:
        box = self.lay.boxes.get(node_id)
        if box is None or self.width() < 50:
            return
        r = self.to_screen(box.rect.adjusted(-28, -22, 28, 22))
        view = QRectF(self.rect())
        dx = dy = 0.0
        if r.width() > view.width() or r.left() < view.left():
            dx = view.left() - r.left()
        elif r.right() > view.right():
            dx = view.right() - r.right()
        if r.height() > view.height() or r.top() < view.top():
            dy = view.top() - r.top()
        elif r.bottom() > view.bottom():
            dy = view.bottom() - r.bottom()
        if dx or dy:
            self.pan += QPointF(dx, dy)
            self._view_moved()

    def _view_moved(self) -> None:
        self._place_editor()
        self.update()
        self.view_changed.emit()

    def resizeEvent(self, e) -> None:
        super().resizeEvent(e)
        if self.auto_fit:
            self.fit()
        else:
            self._place_editor()

    # ------------------------------------------------------------- painting
    def paintEvent(self, _e) -> None:
        t = self._theme()
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        card = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        shape = QPainterPath()
        shape.addRoundedRect(card, 14, 14)
        p.fillPath(shape, QColor(t.surface))
        p.save()
        p.setClipPath(shape)
        step = 26 * self.zoom
        while step < 14:
            step *= 2
        dot = QColor(t.axis)
        dot.setAlpha(150 if t.dark else 170)
        p.setPen(QPen(dot, max(1.6, 2.2 * min(1.0, self.zoom)), Qt.SolidLine, Qt.RoundCap))
        x0, y0 = self.pan.x() % step, self.pan.y() % step
        points = []
        y = y0
        while y < self.height():
            x = x0
            while x < self.width():
                points.append(QPointF(x, y))
                x += step
            y += step
        p.drawPoints(points)
        p.translate(self.pan)
        p.scale(self.zoom, self.zoom)
        dragging = self._drag is not None
        mm.paint(p, self.lay, t, selected_id=None if dragging else self.selected, drop_id=self._drop,
                 editing_id=self.editing, dragging_id=self._drag)
        if dragging and self._drag in self.lay.boxes:  # the idea follows the pointer
            box = self.lay.boxes[self._drag]  # just below the pointer, so the idea it lands on shows
            shift = self._drag_at + QPointF(14, 16) / self.zoom - box.rect.topLeft()
            ghost = replace(box, rect=box.rect.translated(shift), text_rect=box.text_rect.translated(shift))
            p.setOpacity(0.92)
            mm.paint_node(p, ghost, t, selected=True)
        p.restore()
        p.setPen(QPen(t.border, 1))
        p.setBrush(Qt.NoBrush)
        p.drawPath(shape)
        p.end()

    # ------------------------------------------------------------- keyboard
    def event(self, e) -> bool:
        if e.type() == QEvent.KeyPress and e.key() in (Qt.Key_Tab, Qt.Key_Backtab):
            self.keyPressEvent(e)  # Tab adds an idea here, it doesn't move the focus away
            return True
        return super().event(e)

    def keyPressEvent(self, e) -> None:
        key, mods = e.key(), e.modifiers()
        ctrl, alt = bool(mods & Qt.ControlModifier), bool(mods & Qt.AltModifier)
        if ctrl:
            if key == Qt.Key_Z:
                self.redo() if mods & Qt.ShiftModifier else self.undo()
            elif key == Qt.Key_Y:
                self.redo()
            elif key == Qt.Key_0:
                self.fit()
            elif key in (Qt.Key_Plus, Qt.Key_Equal):
                self.zoom_by(1.2)
            elif key == Qt.Key_Minus:
                self.zoom_by(1 / 1.2)
            else:
                super().keyPressEvent(e)
            return
        if key == Qt.Key_Tab:
            self.add_child()
        elif key == Qt.Key_Backtab:
            self.select(self.lay.boxes[self.selected].parent_id if self.selected in self.lay.boxes else None)
        elif key in (Qt.Key_Return, Qt.Key_Enter):
            self.add_sibling()
        elif key in (Qt.Key_Delete, Qt.Key_Backspace):
            self.delete_selected()
        elif key == Qt.Key_Space:
            self.toggle_fold()
        elif key == Qt.Key_F2:
            self.start_edit()
        elif key in (Qt.Key_Up, Qt.Key_Down) and alt:
            self.reorder(-1 if key == Qt.Key_Up else 1)
        elif key in (Qt.Key_Left, Qt.Key_Right, Qt.Key_Up, Qt.Key_Down):
            self.navigate(key)
        elif key == Qt.Key_Home:
            self.select(self.map.root.id)
        elif e.text() and e.text().isprintable() and not alt:
            self.start_edit(text=e.text())
        else:
            super().keyPressEvent(e)

    # ------------------------------------------------------------- mouse
    def mousePressEvent(self, e) -> None:
        self.setFocus(Qt.MouseFocusReason)
        self.finish_edit()
        pos = e.position()
        at = self.to_map(pos)
        if e.button() == Qt.LeftButton:
            knob = self.lay.knob_at(at, self.selected)
            if knob is not None:
                self.toggle_fold(knob)
                return
            hit = self.lay.node_at(at)
            if hit is not None:
                self.select(hit)
                self._press = (pos, hit)
                return
        self._pan_from = (pos, QPointF(self.pan))
        self.setCursor(Qt.ClosedHandCursor)

    def mouseMoveEvent(self, e) -> None:
        pos = e.position()
        at = self.to_map(pos)
        if self._pan_from is not None:
            start, pan = self._pan_from
            self.pan = pan + (pos - start)
            self.auto_fit = False
            self._view_moved()
            return
        if self._press is not None:
            start, nid = self._press
            if self._drag is None and nid != self.map.root.id and \
                    (pos - start).manhattanLength() >= QApplication.startDragDistance():
                self._drag = nid
            if self._drag is not None:
                self._drag_at = at
                hit = self.lay.node_at(at)
                self._drop = hit if hit is not None and hit not in self.lay.subtree(self._drag) else None
                self.setCursor(Qt.ClosedHandCursor)
                self.update()
            return
        over = self.lay.node_at(at) is not None or self.lay.knob_at(at, self.selected) is not None
        self.setCursor(Qt.PointingHandCursor if over else Qt.OpenHandCursor)

    def mouseReleaseEvent(self, e) -> None:
        drag, drop = self._drag, self._drop
        self._press = self._pan_from = self._drag = self._drop = None
        self.setCursor(Qt.OpenHandCursor)
        if drag is not None and drop is not None:
            self.move(drag, drop)
        self.update()

    def mouseDoubleClickEvent(self, e) -> None:
        at = self.to_map(e.position())
        if self.lay.knob_at(at, self.selected) is not None:
            return
        hit = self.lay.node_at(at)
        if hit is not None:
            self.select(hit)
            self.start_edit()

    def wheelEvent(self, e) -> None:
        if e.modifiers() & Qt.ControlModifier:
            self.zoom_at(e.position(), 1.0015 ** e.angleDelta().y())
        else:
            d = e.pixelDelta() if not e.pixelDelta().isNull() else e.angleDelta() / 2
            dx, dy = (d.y(), d.x()) if e.modifiers() & Qt.ShiftModifier else (d.x(), d.y())
            self.pan += QPointF(dx, dy)
            self.auto_fit = False
            self._view_moved()
        e.accept()


class MindMapWindow(QWidget):
    def __init__(self, ctrl):
        super().__init__(None, Qt.Window)
        self.ctrl = ctrl
        self.setWindowTitle("Pomo · Mind map")
        self.setWindowIcon(ctrl.icon)
        self.resize(1120, 740)
        page = QWidget()
        page.setObjectName("page")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(page)
        lay = QVBoxLayout(page)
        lay.setContentsMargins(22, 16, 22, 14)
        lay.setSpacing(10)

        top = QHBoxLayout()
        top.setSpacing(6)
        heading = QVBoxLayout()
        heading.setSpacing(0)
        self.title = _label("", "h1")
        self.state = _label("", "muted")
        for label in (self.title, self.state):  # a long title never makes the window wider
            label.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
            label.setMinimumWidth(120)
            heading.addWidget(label)
        top.addLayout(heading, 1)
        self.new_btn = _button("New", self.new_map, tip="Start a new map (Ctrl+Z brings this one back)")
        self.open_btn = _button("Open…", self._open_menu, tip="Open a saved map")
        self.export_btn = _button("Export PNG…", self._export_dialog, tip="Save the map as a picture")
        self.mermaid_btn = _button("Copy as Mermaid", lambda: self.copy_mermaid(),
                                   tip="Copy the map as Mermaid mindmap text")
        self.save_btn = _button("Save", self.save, "primary", tip=f"Save to {FOLDER} in your notes (Ctrl+S)")
        for b in (self.new_btn, self.open_btn, self.export_btn, self.mermaid_btn, self.save_btn):
            top.addWidget(b, 0, Qt.AlignTop)
        lay.addLayout(top)

        tools = QHBoxLayout()
        tools.setSpacing(2)
        self.canvas = MindCanvas(lambda: self.ctrl.theme)
        c = self.canvas
        self.child_btn = _button("Add child", c.add_child, tip="A new idea under this one (Tab)")
        self.sibling_btn = _button("Add sibling", c.add_sibling, tip="A new idea next to this one (Enter)")
        self.delete_btn = _button("Delete", c.delete_selected, tip="Delete this idea and the ones under it (Delete)")
        self.collapse_btn = _button("Collapse all", c.collapse_all, tip="Fold every branch")
        self.expand_btn = _button("Expand all", c.expand_all, tip="Unfold every branch")
        self.undo_btn = _button("Undo", c.undo, tip="Ctrl+Z")
        self.redo_btn = _button("Redo", c.redo, tip="Ctrl+Y")
        self.zoom_out_btn = _button("−", lambda: c.zoom_by(1 / 1.2), tip="Zoom out (Ctrl+wheel)")
        self.zoom_label = _label("100%", "muted")
        self.zoom_label.setMinimumWidth(40)
        self.zoom_label.setAlignment(Qt.AlignCenter)
        self.zoom_in_btn = _button("+", lambda: c.zoom_by(1.2), tip="Zoom in (Ctrl+wheel)")
        self.fit_btn = _button("Fit", c.fit, tip="Show the whole map (Ctrl+0)")
        for b in (self.child_btn, self.sibling_btn, self.delete_btn):
            tools.addWidget(b)
        tools.addSpacing(14)
        for b in (self.collapse_btn, self.expand_btn):
            tools.addWidget(b)
        tools.addSpacing(14)
        for b in (self.undo_btn, self.redo_btn):
            tools.addWidget(b)
        tools.addStretch(1)
        for w in (self.zoom_out_btn, self.zoom_label, self.zoom_in_btn, self.fit_btn):
            tools.addWidget(w)
        lay.addLayout(tools)
        lay.addWidget(c, 1)

        bottom = QHBoxLayout()
        self.hint = _label(HINT, "muted")
        self.hint.setWordWrap(True)
        self.status = _label("", "muted")
        bottom.addWidget(self.hint, 1)
        bottom.addWidget(self.status)
        lay.addLayout(bottom)

        self._draft_timer = QTimer(self, singleShot=True, interval=500, timeout=self.flush_draft)
        self._status_timer = QTimer(self, singleShot=True, interval=6000, timeout=lambda: self.status.setText(""))
        QShortcut(QKeySequence.Save, self).activated.connect(self.save)
        c.changed.connect(self._changed)
        c.view_changed.connect(self._view_changed)

        draft = getattr(ctrl.settings, "mindmap_draft", "") or ""
        source = (getattr(ctrl.settings, "mindmap_note", "") or "") if draft.strip() else ""
        self.canvas.load(mm.from_text(draft if draft.strip() else mm.STARTER).root, source, record=False)
        self._draft_timer.stop()  # nothing new to keep yet
        self._refresh()

    # ------------------------------------------------------------- the map, for wiring and tests
    @property
    def map(self) -> MindMap:
        return self.canvas.map

    @property
    def selected_id(self) -> int:
        return self.canvas.selected

    def selected_node(self) -> Node | None:
        return self.map.find(self.canvas.selected)

    def outline(self) -> str:
        """The map as a Markdown outline."""
        return mm.to_markdown(self.map)

    def set_outline(self, text: str, record: bool = True) -> None:
        """Show a map from a Markdown outline (or Mermaid mindmap text). Ctrl+Z brings the last map back."""
        self.canvas.load(mm.from_text(text).root, "", record)

    def new_map(self) -> None:
        self.canvas.load(Node("Main idea"), "", record=True)
        self._say("A fresh map. Ctrl+Z brings the last one back.")
        self.canvas.start_edit()

    # ------------------------------------------------------------- notes
    def _vault(self):
        return self.ctrl.notes_vault()

    def maps(self) -> list[Path]:
        """Saved maps in the notes' Mind maps folder, newest first."""
        folder = self._vault().root / FOLDER
        if not folder.is_dir():
            return []
        found = [p for p in folder.glob("*.md") if not p.name.startswith(".")]
        return sorted(found, key=lambda p: p.stat().st_mtime, reverse=True)

    def _owned(self, path: Path) -> bool:
        """Only notes in the Mind maps folder are saved over: any other note is left as it is."""
        try:
            return path.parent.resolve() == (self._vault().root / FOLDER).resolve()
        except OSError:
            return False

    def open_note(self, path: Path | str) -> bool:
        path = Path(path)
        vault = self._vault()
        text = vault.read(path)
        if not text.strip() and not path.exists():
            self._say("That note isn't there anymore.")
            return False
        m = mm.from_text(text)
        if not m.root.text:
            m.root.text = path.stem
        self.canvas.load(m.root, str(path) if self._owned(path) else "", record=True)
        self._say(f"Opened {path.stem}." if self._owned(path) else
                  f"Opened {path.stem} as a map. Save keeps it in {FOLDER}, the note stays as it is.")
        return True

    def save(self) -> Path | None:
        """Save to Mind maps/<main idea>.md. Saving again writes the same note; after renaming the main idea,
        the note gets the new name too (unless another map already has it)."""
        self.canvas.finish_edit()
        vault = self._vault()
        title = self.map.root.text or "Mind map"
        name = safe_name(title) or "Mind map"
        path = Path(self.map.source) if self.map.source else None
        if path is not None and not self._owned(path):
            path = None
        try:
            if path is None:
                path = vault.new_path(title, FOLDER)  # never over another map
            elif path.stem != name:
                if path.exists():
                    try:
                        path, _fixed = vault.rename(path, title)
                    except (FileExistsError, ValueError):
                        pass  # another map has that name: keep this one's
                else:
                    path = vault.new_path(title, FOLDER)
            text = self.outline()
            vault.write(path, text)
        except OSError as exc:
            self._say(f"Couldn't save: {exc.strerror or exc}")
            return None
        self.map.source = str(path)
        self.ctrl.settings.mindmap_note = str(path)
        self._say(f"Saved to {FOLDER}/{path.stem}.")
        self.flush_draft()
        return path

    def export_png(self, path: Path | str) -> bool:
        self.canvas.finish_edit()
        ok = mm.render_image(self.map, self.ctrl.theme, scale=2.0).save(str(path), "PNG")
        self._say(f"Saved a picture: {Path(path).name}" if ok else "Couldn't save the picture there.")
        return ok

    def copy_mermaid(self, clipboard=None) -> str:
        """Put the map on the clipboard as Mermaid mindmap text (only when you ask)."""
        self.canvas.finish_edit()
        text = mm.to_mermaid(self.map)
        (clipboard or QGuiApplication.clipboard()).setText(text)
        self._say("Copied as Mermaid. Paste it anywhere Mermaid draws.")
        return text

    def _open_menu(self) -> None:
        menu = QMenu(self)
        menu.setWindowFlags(menu.windowFlags() | Qt.FramelessWindowHint | Qt.NoDropShadowWindowHint)
        menu.setAttribute(Qt.WA_TranslucentBackground)
        found = self.maps()
        for path in found[:30]:
            menu.addAction(path.stem, lambda p=path: self.open_note(p))
        if not found:
            menu.addAction("No saved maps yet").setEnabled(False)
        menu.addSeparator()
        menu.addAction("Another note…", self._open_any)
        menu.exec(self.open_btn.mapToGlobal(QPoint(0, self.open_btn.height() + 4)))

    def _open_any(self) -> None:
        start = str(self._vault().root)
        path, _ = QFileDialog.getOpenFileName(self, "Open a note as a mind map", start,
                                              "Markdown notes (*.md *.markdown *.txt)")
        if path:
            self.open_note(path)

    def _export_dialog(self) -> None:
        pictures = QStandardPaths.writableLocation(QStandardPaths.PicturesLocation) or str(Path.home())
        default = str(Path(pictures) / f"{safe_name(self.map.root.text) or 'Mind map'}.png")
        path, _ = QFileDialog.getSaveFileName(self, "Export the map as a picture", default, "PNG pictures (*.png)")
        if path:
            self.export_png(path if path.lower().endswith(".png") else path + ".png")

    # ------------------------------------------------------------- the draft
    def flush_draft(self) -> None:
        """Keep the map in the settings, so it's there next time even without saving."""
        self._draft_timer.stop()
        s = self.ctrl.settings
        s.mindmap_draft = self.outline()
        s.mindmap_note = self.map.source
        save = getattr(self.ctrl, "save_settings", None)
        if callable(save):
            save()
        self._refresh()

    def _changed(self) -> None:
        self._draft_timer.start()
        self._refresh(saved_state=False)

    def _refresh(self, saved_state: bool = True) -> None:
        root = self.map.root.text or mm.PLACEHOLDER
        self.title.setText(root if len(root) <= 48 else root[:47] + "…")
        self.title.setToolTip(root if len(root) > 48 else "")
        self.undo_btn.setEnabled(self.map.can_undo)
        self.redo_btn.setEnabled(self.map.can_redo)
        if not saved_state:
            return
        source = Path(self.map.source) if self.map.source else None
        if source is None:
            self.state.setText("Not saved yet · your draft is kept")
        elif self._vault().read(source) == self.outline():
            self.state.setText(f"Saved in {FOLDER}")
        else:
            self.state.setText("Changes not saved yet · your draft is kept")

    def _view_changed(self) -> None:
        self.zoom_label.setText(f"{round(self.canvas.zoom * 100)}%")

    def _say(self, text: str) -> None:
        self.status.setText(text)
        self._status_timer.start()

    # ------------------------------------------------------------- showing
    def showEvent(self, event) -> None:
        super().showEvent(event)
        from .winutil import set_dark_title_bar

        set_dark_title_bar(self, self.ctrl.theme.dark)
        self.canvas.setFocus()

    def hideEvent(self, event) -> None:
        self.canvas.finish_edit()
        if self._draft_timer.isActive():
            self.flush_draft()
        super().hideEvent(event)

    def closeEvent(self, event) -> None:
        self.canvas.finish_edit()
        if self._draft_timer.isActive():
            self.flush_draft()
        super().closeEvent(event)

    def retheme(self) -> None:
        from .winutil import set_dark_title_bar

        self.canvas.relayout()
        self.canvas._style_editor()
        if self.isVisible():
            set_dark_title_bar(self, self.ctrl.theme.dark)
