"""The island: the timer as a soft pill sitting on an edge of the screen.

It sits on any edge (the top, by default), anywhere along it. Drag it along the edge, or round a corner to
another one, and it glides there: on the top and bottom it's a wide pill, and on the left and right it stands
up as a column, with Pomo on top and the time stacked under him. See edges.py for the geometry.

Three sizes, blended by two animated values:
  presence  0 = a thin sliver (no timer running), 1 = the compact pill (time + mini Pomo)
  expand    0 = as above, 1 = the open card with Pomo, controls, progress and notes
Hovering springs it open, growing away from its edge; it tucks away again shortly after the pointer leaves.
The window only moves when the island does (a drag, or a glide to another edge): opening and closing just
repaint the outline inside it, and Windows passes clicks through its fully transparent pixels.
"""
from __future__ import annotations

import math
import sys
import time
from dataclasses import dataclass
from types import SimpleNamespace

from PySide6.QtCore import QEasingCurve, QLineF, QPoint, QPointF, QRect, QRectF, Qt, QTimer, QVariantAnimation, Signal
from PySide6.QtGui import QColor, QCursor, QFont, QFontMetricsF, QGuiApplication, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QApplication, QLineEdit, QToolTip, QWidget

from . import agent_mochi, edges, habits, medals
from .engine import State
from .icons import draw_glyph
from .music_card import now_playing_tip, paint_cover, songs_left_text
from .orb import ARC_SPAN, TimeEdit, apply_typed_time, rank_shown
from .pomo import Pomo, mood_for
from .stats import fmt_clock
from .theme import FONT_FAMILY, mode_color


SLIVER = (110.0, 8.0, 4.0)       # length along the edge, depth, far corners' radius
COMPACT = (212.0, 38.0, 19.0)
GAMING = (352.0, 38.0, 19.0)     # the pill in gaming mode: wide enough for FPS, GPU and CPU
COLUMN = (52.0, 116.0, 26.0)     # the upright column on the left or right edge: width, height, radius
COLUMN_RANK = 34.0               # the column grows this much for the habit medal
GAMING_COLUMN_H = 196.0          # the column in gaming mode: FPS, GPU and CPU stacked
PANEL_OPEN_DELAY_MS = 260        # a moment's rest on the pill before the panel drops down (not just passing by)
EXPANDED = (392.0, 136.0, 28.0)
NOTES_H = 40.0                   # the open island's Notes row: the Notes button and the quick note box
RANK_H = 40.0                    # the habit rank row of the open island, while you track habits
MUSIC_H = 46.0                   # the now-playing row the open island grows while music plays or is paused
FLARE = 10.0                     # concave ears where the pill meets the screen edge
PAD = 30                         # room for spring overshoot and the shadow
FRAME_MS = 33                    # while Pomo moves
CALM_FRAME_MS = 125              # while he only breathes
GROOVE_FRAME_MS = 50             # while he only sways to music
MOCHI_MAX = 4                    # agents' mochis on the pill (the rest show as "+2")
MOCHI_STEP = 21.0                # each mochi makes the pill this much longer...
COLUMN_MOCHI_STEP = 25.0         # ...and the column this much (room for a raised hand's "!" above each)
MOCHI_SIZE = 17.0
MOCHI_X = 48.0                   # ...and the first sits here, right after Pomo
MORE_W = 16.0                    # room for the "+2"
OPEN_DELAY_MS = 120
CLOSE_DELAY_MS = 450
PIN_AFTER_SESSION = 5.0
GLIDE_MS = 340                   # moving to another edge: the outline, Pomo and the layout glide over
SAID_S = 2.6                     # how long "Added to today's note" shows
QUICK_NOTE_HINT = "Jot a thought…"
DRAGGABLE = ("pill", "pomo")     # a press here can become a drag (a button or a mochi stays a click)
FOLLOW_MS = 15                   # a drag the panel handed over: how often the island looks where the mouse is


def primary_down() -> bool:
    """Is the main mouse button held down? On Windows this asks Windows itself: when the panel hands a drag
    over, the island never heard the press, and Qt's own idea of the buttons can be out of date."""
    if sys.platform == "win32" and QGuiApplication.platformName() == "windows":
        import ctypes

        user32 = ctypes.windll.user32
        vk = 0x02 if user32.GetSystemMetrics(23) else 0x01  # SM_SWAPBUTTON: the main button is the right one
        return bool(user32.GetAsyncKeyState(vk) & 0x8000)
    return bool(QGuiApplication.mouseButtons() & Qt.LeftButton)

# The window is the same size on every edge, big enough for the open card there (with its spring and shadow).
CARD_MAX_H = EXPANDED[1] + NOTES_H + RANK_H + MUSIC_H
SIDE_ROOM = max(CARD_MAX_H, COLUMN[1] + COLUMN_RANK + (MOCHI_STEP * MOCHI_MAX - 4 + MORE_W) * COLUMN_MOCHI_STEP / MOCHI_STEP,
                GAMING_COLUMN_H)
WIN_W = int(max(EXPANDED[0] * 1.08 + 2 * (FLARE + PAD), EXPANDED[0] * 1.1 + PAD))
WIN_H = int(max(CARD_MAX_H * 1.1 + PAD, SIDE_ROOM * 1.1 + 2 * (FLARE + PAD)))

TIPS = {
    "reset": "Reset  (R)",
    "dashboard": "Dashboard",
    "chat": "Ask Pomo",
    "notes": "Your notes: Markdown pages you can link, tag and search",
    "quicknote": "Type a thought and press Enter: it goes into today's note",
    "sticky": "Sticky notes",
    "style": "Switch to the floating orb",
    "feed": "Feed Pomo a treat (you earn one per focus session)",
    "play": "Play a game with Pomo",
    "ultra": "Ultra focus: block your distractions, and Pomo powers up",
    "settings": "Settings",
    "pomo": "Pomo, your focus buddy. Poke him!",
    "time": "Double-click to type a time, scroll to adjust,\nright-click for everything else",
    "m_prev": "Previous",
    "m_next": "Next",
}
MUSIC_GLYPHS = {"m_prev": "previous", "m_next": "skip"}
MUSIC_COMMANDS = {"m_prev": "previous", "m_toggle": "toggle", "m_next": "next"}


def sounds_tip(settings) -> str:
    """The focus sounds badge's tooltip."""
    from .config import FOCUS_SOUNDS

    if settings.focus_sound == "off":
        return "Focus sounds: rain, café, brown noise or lo-fi, on a loop.\nClick to pick one"
    when = "while you focus" if settings.focus_sound_only_focus else "on a loop"
    return f"Focus sounds: {FOCUS_SOUNDS[settings.focus_sound]}, playing {when}\nClick to change"


def _lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * t


def _clamp01(x: float) -> float:
    return max(0.0, min(1.0, x))


def _int_rect(r: QRectF) -> QRect:
    """r in whole pixels, keeping its size (toRect() can come out a pixel short)."""
    return QRect(round(r.left()), round(r.top()), round(r.width()), round(r.height()))


@dataclass
class _Glide:
    """Where the island was when it set off for another edge, in screen coordinates."""
    rect: QRectF
    radius: float
    corners: tuple
    pomo: QPointF
    pomo_size: float
    pill: QRectF     # the pill it was, its layout fading out
    edge: str
    origin: QPointF  # where the window was
    area: QRectF     # the screen it was on


@dataclass
class _Frame:
    """The island as it's painted right now, in the window's coordinates."""
    rect: QRectF            # the outline
    radius: float
    corners: tuple          # see edges.look()
    edge: str               # the edge it's on (or gliding to)
    target: QRectF          # the outline once it's there: the layout is laid out in this
    pomo: QPointF
    pomo_size: float
    old: tuple | None       # gliding: (the edge it left, the pill there, how much of that layout still shows)
    fade: float             # how much of the new layout shows (1 once it's settled)
    area: QPainterPath      # the screen (and the one it's leaving): nothing is drawn past it


class NoteEdit(QLineEdit):
    """The open island's quick note: Enter adds it to today's note, Esc throws it away. Click elsewhere and
    the draft waits in the box for next time."""

    committed = Signal(str)
    closed = Signal()

    def __init__(self, parent: QWidget):
        super().__init__(parent)
        self.setPlaceholderText(QUICK_NOTE_HINT)
        self.setMaxLength(500)
        self.returnPressed.connect(self._commit)
        self.hide()

    def _commit(self) -> None:
        self.committed.emit(self.text())

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key_Escape:
            self.clear()
            self.closed.emit()
            return
        super().keyPressEvent(event)

    def focusOutEvent(self, event) -> None:
        super().focusOutEvent(event)
        if self.isVisible():
            self.closed.emit()


class IslandWidget(QWidget):
    dashboard_requested = Signal()
    settings_requested = Signal()
    chat_requested = Signal()
    menu_requested = Signal(QPoint)
    moved = Signal()  # dropped on a new spot (saved already); the orb has the same signal
    interacted = Signal()

    def __init__(self, ctrl):
        super().__init__(None)
        self.ctrl = ctrl
        self.engine = ctrl.engine
        self.pomo = Pomo()
        self._pomo_on = True
        self._presence = 1.0
        self._expand = 0.0
        self._music = 0.0  # 0 = no music row, 1 = the now-playing row is shown
        self._crew_w = 0.0  # how much longer the pill is for the agents' mochis
        self.crew = agent_mochi.Crew()
        self._hover = False
        self._menu_open = False
        self._editing = False
        self._noting = False
        self._said = ("", 0.0, True)  # the quick note's answer: (text, until, worked)
        self._pinned_until = 0.0
        self._hot: str | None = None
        self._pressed: str | None = None
        self._press_at: QPointF | None = None
        self._dragging = False
        self._grabbed = False  # dragging on from the panel: the island holds the mouse
        self._grab_offset = 0.0
        self._wheel_acc = 0
        self._last_frame = time.monotonic()
        self._last_second = -1
        self._last_move_x = 0.0

        # where it sits: an edge, how far along it (0..1), and on which screen
        self.edge, self.along, self._screen_name = "top", 0.5, ""
        self._area = QRectF(0, 0, 1280, 720)
        self._origin = QPoint(0, 0)
        self._watched = None
        self._shift = 1.0  # gliding to another edge: 0 -> 1
        self._glide: _Glide | None = None

        self.setWindowFlags(Qt.FramelessWindowHint | Qt.Tool | Qt.WindowStaysOnTopHint | Qt.NoDropShadowWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setMouseTracking(True)
        self.setAcceptDrops(True)
        self.setWindowTitle("Pomo island")
        self.setFixedSize(WIN_W, WIN_H)

        self._presence_anim = self._animation(lambda v: self._set("_presence", float(v)))
        self._expand_anim = self._animation(lambda v: self._set("_expand", float(v)))
        self._music_anim = self._animation(lambda v: self._set("_music", float(v)))
        self._crew_anim = self._animation(lambda v: self._set("_crew_w", float(v)))
        self._shift_anim = self._animation(self._set_shift)
        self._shift_anim.finished.connect(self._glided)
        self._open_timer = self._single_shot(OPEN_DELAY_MS, lambda: self._set_hover(True))
        self._close_timer = self._single_shot(CLOSE_DELAY_MS, lambda: self._set_hover(False))
        self._tip_timer = self._single_shot(600, self._show_tip)
        self._said_timer = self._single_shot(int(SAID_S * 1000) + 50, self.update)
        self._follow = QTimer(self)  # a drag the panel handed over: follow the mouse until its button comes up
        self._follow.setInterval(FOLLOW_MS)
        self._follow.timeout.connect(self._follow_mouse)
        self._frames = QTimer(self)
        self._frames.setInterval(FRAME_MS)
        self._frames.timeout.connect(self._animate)

        self._edit = TimeEdit(self)
        self._edit.committed.connect(self._commit_edit)
        self._edit.cancelled.connect(self._end_edit)
        self._note_edit = NoteEdit(self)
        self._note_edit.committed.connect(self._commit_note)
        self._note_edit.closed.connect(self._end_note)

        self.engine.ticked.connect(self._on_tick)
        self.engine.changed.connect(self._update_targets)
        self.apply_settings()
        self.place()
        QGuiApplication.instance().screenAdded.connect(self._screen_added)

    def _on_tick(self) -> None:
        second = math.ceil(self.engine.remaining)
        if second != self._last_second:
            self._last_second = second
            self.update()

    # ------------------------------------------------------------------ setup
    def _animation(self, setter) -> QVariantAnimation:
        anim = QVariantAnimation(self)
        anim.valueChanged.connect(setter)
        return anim

    def _single_shot(self, ms: int, fn) -> QTimer:
        timer = QTimer(self)
        timer.setSingleShot(True)
        timer.setInterval(ms)
        timer.timeout.connect(fn)
        return timer

    def _set(self, attr: str, value) -> None:
        setattr(self, attr, value)
        if self._editing or self._noting:
            self._place_editors()  # the open card can move as it grows (on the bottom and the sides)
        self.update()

    @staticmethod
    def _spring_to(anim: QVariantAnimation, start: float, end: float) -> None:
        anim.stop()
        anim.setStartValue(start)
        anim.setEndValue(end)
        if end > start:
            curve = QEasingCurve(QEasingCurve.OutBack)
            curve.setOvershoot(1.1)
            anim.setEasingCurve(curve)
            anim.setDuration(420)
        else:
            anim.setEasingCurve(QEasingCurve.InOutCubic)
            anim.setDuration(260)
        anim.start()

    def apply_settings(self) -> None:
        self._pomo_on = bool(self.ctrl.settings.show_buddy)
        self._open_timer.setInterval(PANEL_OPEN_DELAY_MS if self.ctrl.settings.panel_on else OPEN_DELAY_MS)
        self._update_targets()
        self.update()

    def _gaming(self) -> bool:
        gaming = getattr(self.ctrl, "gaming", None)
        return gaming is not None and gaming.active

    # ------------------------------------------------------------- where it sits
    @staticmethod
    def _screen_named(name: str):
        """The screen with this name, or the main one (a screen that's been unplugged, or none saved)."""
        for screen in QGuiApplication.screens():
            if name and screen.name() == name:
                return screen
        return QGuiApplication.primaryScreen()

    def place(self) -> None:
        """Where you left it (top center the first time), on the screen it was on if that's still there."""
        s = self.ctrl.settings
        try:
            along = _clamp01(float(getattr(s, "island_along", 0.5)))
        except (TypeError, ValueError):
            along = 0.5
        self._settle(self._screen_named(getattr(s, "island_screen", "")),
                     edges.clean_edge(getattr(s, "island_edge", "top")), along)

    def ensure_on_screen(self) -> None:
        """Screens changed: the same edge and spot, kept on the screen (the main one if its screen is gone)."""
        self._settle(self._screen_named(self._screen_name), self.edge, self.along)

    def _settle(self, screen, edge: str, along: float) -> None:
        """Straight there, no glide."""
        self._shift_anim.stop()
        self._shift, self._glide = 1.0, None
        self._set_dock(screen, edge, along, glide=False)

    def _set_dock(self, screen, edge: str, along: float, glide: bool) -> None:
        name = screen.name() if screen is not None else ""
        if glide and (edge != self.edge or name != self._screen_name):
            self._start_glide()
        self.edge, self.along, self._screen_name = edge, _clamp01(along), name
        if screen is not None:
            self._area = QRectF(screen.availableGeometry())
            self._watch(screen)
        self._sync_origin()
        self._place_editors()
        self.update()

    def _watch(self, screen) -> None:
        """Keep it on its screen when the taskbar moves or the resolution changes."""
        if screen is self._watched:
            return
        if self._watched is not None:
            try:
                self._watched.availableGeometryChanged.disconnect(self._screen_changed)
            except (RuntimeError, TypeError):
                pass
        self._watched = screen
        screen.availableGeometryChanged.connect(self._screen_changed)

    def _screen_changed(self, *_args) -> None:
        if not self._dragging:
            self.ensure_on_screen()

    def _screen_added(self, screen) -> None:
        """The screen you left it on is back (a monitor plugged in again): back onto it."""
        if screen.name() and screen.name() == getattr(self.ctrl.settings, "island_screen", "") and not self._dragging:
            QTimer.singleShot(400, self.place)

    def _target(self) -> SimpleNamespace:
        """Where everything goes on the current edge, in screen coordinates: the pill (collapsed), the open card
        (opened), the outline between them by how open it is, and Pomo."""
        edge, area = self.edge, self._area
        cw, ch, cr = self._collapsed_size(edge)
        collapsed = edges.docked_rect(edge, self.along, cw, ch, area)
        ow, orr = EXPANDED[0], EXPANDED[2]
        opened = edges.docked_rect(edge, self.along, ow, self._expanded_h(), area)
        e = self._expand
        rect = edges.lerp_rect(collapsed, opened, e)
        pomo, size = self._pomo_for(rect, edge)
        return SimpleNamespace(edge=edge, collapsed=collapsed, opened=opened, rect=rect, radius=_lerp(cr, orr, e),
                               pomo=pomo, pomo_size=size)

    def _target_origin(self) -> QPointF:
        """Where the window goes for the current spot: holding the most the island can take up there."""
        side = edges.is_side(self.edge)
        w, h = (EXPANDED[0], SIDE_ROOM) if side else (EXPANDED[0], CARD_MAX_H)
        room = edges.docked_rect(self.edge, self.along, w, h, self._area)
        return edges.window_origin(self.edge, room, self.width(), self.height(), self._area)

    def _sync_origin(self) -> None:
        target = self._target_origin()
        if self._glide is not None and self._shift < 1.0:
            target = edges.lerp_point(self._glide.origin, target, self._shift)
        pt = QPoint(round(target.x()), round(target.y()))
        if pt != self._origin or pt != self.pos():
            self._origin = pt
            self.move(pt)

    def _frame(self) -> _Frame:
        o = QPointF(self._origin)
        tgt = self._target()
        rect, radius, corners = tgt.rect, tgt.radius, edges.look(tgt.edge)
        pomo, size = tgt.pomo, tgt.pomo_size
        area = QPainterPath()
        area.setFillRule(Qt.WindingFill)  # two screens: both, not their difference
        area.addRect(self._area.translated(-o))
        old, fade = None, 1.0
        g, s = self._glide, self._shift
        if g is not None and s < 1.0:
            rect = edges.lerp_rect(g.rect, rect, s)
            radius = _lerp(g.radius, radius, s)
            corners = edges.blend_looks(g.corners, corners, s)
            pomo, size = edges.lerp_point(g.pomo, pomo, s), _lerp(g.pomo_size, size, s)
            old = (g.edge, g.pill.translated(-o), _clamp01(1.0 - s / 0.4))
            fade = _clamp01((s - 0.45) / 0.55)
            if g.area != self._area:
                area.addRect(g.area.translated(-o))
        return _Frame(rect.translated(-o), radius, corners, tgt.edge, tgt.rect.translated(-o), pomo - o, size,
                      old, fade, area)

    def _start_glide(self) -> None:
        """Off to another edge (or screen): remember where it is now, to glide from there."""
        f = self._frame()
        o = QPointF(self._origin)
        self._glide = _Glide(f.rect.translated(o), f.radius, f.corners, f.pomo + o, f.pomo_size,
                             self._target().collapsed, self.edge, o, QRectF(self._area))
        self._shift = 0.0
        self._shift_anim.stop()
        self._shift_anim.setStartValue(0.0)
        self._shift_anim.setEndValue(1.0)
        self._shift_anim.setDuration(GLIDE_MS)
        self._shift_anim.setEasingCurve(QEasingCurve(QEasingCurve.OutCubic))
        self._shift_anim.start()

    def _set_shift(self, value) -> None:
        self._shift = float(value)
        self._sync_origin()
        self.update()

    def _glided(self) -> None:
        self._shift, self._glide = 1.0, None
        self._sync_origin()
        self.update()

    def pill_rect_global(self) -> QRect:
        """The compact pill, in screen coordinates: the panel grows out of here."""
        cw, ch, _ = self._collapsed_size(self.edge)
        if edges.is_side(self.edge):
            cw = max(cw, 12.0)
        else:
            ch = max(ch, 12.0)
        return _int_rect(edges.docked_rect(self.edge, self.along, cw, ch, self._area))

    def anchor_rect_global(self) -> QRect:
        """The open card, in screen coordinates: cards and toasts go beside it."""
        return _int_rect(self._target().opened)

    def whisper_anchor(self) -> QRect:
        """Where Pomo's cheer bubble points. On the top or bottom: his spot, across the pill (the bubble goes
        below or above it). On a side: his height, from the screen edge across the column (it goes beside)."""
        f = self._frame()
        o = QPointF(self._origin)
        rect, anchor, size = f.rect.translated(o), f.pomo + o, f.pomo_size
        if edges.is_side(f.edge):
            return _int_rect(QRectF(rect.left(), anchor.y() - size, rect.width(), size * 1.5))
        return _int_rect(QRectF(anchor.x() - size / 2, rect.top(), size, rect.height()))

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self._last_frame = time.monotonic()
        self._frames.start()

    def hideEvent(self, event) -> None:
        super().hideEvent(event)
        self._frames.stop()

    # ------------------------------------------------------------------ state
    def _update_targets(self) -> None:
        s, e = self.ctrl.settings, self.engine
        hub = getattr(self.ctrl, "agents", None)
        agents_active = hub is not None and hub.signal() is not None
        tucked = (s.island_autohide and e.state is State.IDLE and self.pomo.reaction is None and not agents_active
                  and not self._gaming())
        presence = 0.0 if tucked else 1.0
        approval_waiting = hub is not None and bool(hub.pending)
        held_open = (self._hover or self._menu_open or self._editing or self._noting or approval_waiting
                     or time.monotonic() < self._pinned_until)
        expand = 1.0 if held_open and not self._dragging else 0.0
        music = 1.0 if self._music_shown() else 0.0
        for anim, current, target in ((self._presence_anim, self._presence, presence),
                                      (self._expand_anim, self._expand, expand),
                                      (self._music_anim, self._music, music),
                                      (self._crew_anim, self._crew_w, self._crew_width())):
            running_to = anim.endValue() if anim.state() == QVariantAnimation.Running else None
            if running_to != target and abs(current - target) > 1e-3:
                self._spring_to(anim, current, target)
        self.update()

    def _crew(self) -> tuple[list, int]:
        """The mochis on the timer (running sessions, and a napping one for each agent without a session),
        and how many more sessions there are."""
        return agent_mochi.crew_of(self.ctrl, MOCHI_MAX)

    def _crew_width(self) -> float:
        if self._gaming():
            return 0.0  # the gaming pill shows FPS, GPU and CPU instead
        shown, more = self._crew()
        return max(0.0, MOCHI_STEP * len(shown) - 4.0) + (MORE_W if more else 0.0)

    def _mochi_places(self, rect: QRectF | None = None, edge: str | None = None) -> list[tuple[object, QPointF, float]]:
        """Each shown agent's mochi: (session, anchor, size), on the pill (in a row, or down the column) or on
        the open island's agent line. rect and edge: the pill to lay them out on (the current one by default)."""
        shown, _ = self._crew()
        if not shown:
            return []
        if self._expand < 0.5 and not self._gaming():
            if rect is None:
                f = self._frame()
                rect, edge = f.target, f.edge
            if edges.is_side(edge):
                x, top = self._column_x(rect, edge), rect.top() + self._column_h() + 16
                return [(s, QPointF(x, top + i * COLUMN_MOCHI_STEP), MOCHI_SIZE) for i, s in enumerate(shown)]
            y = rect.top() + rect.height() / 2 + 3
            return [(s, QPointF(rect.left() + MOCHI_X + i * MOCHI_STEP, y), MOCHI_SIZE) for i, s in enumerate(shown)]
        if self._expand > 0.5:
            r = self._expanded_rect()  # at the end of the agent line, under the timer's buttons
            right = r.right() - 32 - (len(shown) - 1) * 19
            return [(s, QPointF(right + i * 19, r.top() + 108), 15.0) for i, s in enumerate(shown)]
        return []

    def _mochi_at(self, pos: QPointF) -> str | None:
        """'mochi:<session id>' for the mochi under the pointer."""
        if self._presence < 0.5 and self._expand < 0.5 or 0.5 <= self._expand < 0.8 or self._editing:
            return None
        for session, anchor, size in self._mochi_places():
            if abs(pos.x() - anchor.x()) <= size * 0.55 and -size * 0.75 <= pos.y() - anchor.y() <= size * 0.5:
                return f"mochi:{session.id}"
        return None

    def _mochi_session(self, hot: str | None):
        if not hot or not hot.startswith("mochi:"):
            return None
        sid = hot[len("mochi:"):]
        return next((s for s in self._crew()[0] if s.id == sid), None)

    def _music_shown(self) -> bool:
        return self.ctrl.settings.music_controls and getattr(self.ctrl, "track", None) is not None

    def on_music_changed(self) -> None:
        self._update_targets()
        self.update()

    def _set_hover(self, hover: bool) -> None:
        if self._dragging:
            return
        if hover and self.ctrl.settings.panel_on and not (self._editing or self._noting):
            # the panel drops down instead of the island opening up: on your agents, if you came for a mochi
            self.ctrl.open_panel(tab="agents" if self._mochi_session(self._hot) else None, attached="island")
            return
        if hover != self._hover:
            self._hover = hover
            if not hover:
                self._set_hot(None)
            elif getattr(self.ctrl, "whisper", None) is not None:
                self.ctrl.whisper.fade_out()  # the island opens up where Pomo's bubble is
            self._update_targets()

    def pin(self, seconds: float) -> None:
        self._pinned_until = max(self._pinned_until, time.monotonic() + seconds)
        self._update_targets()

    def flash(self, loops: int = 3) -> None:
        self.pin(1.2 * loops)
        if self._pomo_on:
            self.pomo.hop(1.6)

    def celebrate(self, big: bool = False) -> None:
        self.pin(PIN_AFTER_SESSION)
        if self._pomo_on:
            self.pomo.celebrate(big)

    def hello(self) -> None:
        self.pin(2.5)
        if self._pomo_on:
            self.pomo.hello()

    def _animate(self) -> None:
        now = time.monotonic()
        dt, self._last_frame = now - self._last_frame, now
        if self._pinned_until and now >= self._pinned_until:
            self._pinned_until = 0.0
            self._update_targets()
        resizing = (self._presence_anim.state() == QVariantAnimation.Running
                    or self._expand_anim.state() == QVariantAnimation.Running
                    or self._shift_anim.state() == QVariantAnimation.Running or self._dragging)
        calm = True
        if self._pomo_on:
            e = self.engine
            self.pomo.set_mood(mood_for(e.state, e.mode.is_break, self.ctrl.idle_seconds()))
            self.pomo.signal = self.ctrl.agent_signal()
            self.pomo.outfit = self.ctrl.current_outfit()
            self.pomo.listening = self.ctrl.pomo_listening()
            anchor, size = self._pomo_place()
            cursor = QPointF(QCursor.pos()) - QPointF(self._origin) - anchor
            self.pomo.update(dt, (cursor.x() / size, cursor.y() / size))
            calm = self.pomo.is_calm()
            if not resizing and (self._presence > 0.3 or self._expand > 0.3):
                if any(part.kind != "note" for part in self.pomo.particles):  # notes stay in the box below
                    self.update()
                else:
                    # body, leaf and the highest hop all fit in this box
                    self.update(QRectF(anchor.x() - size, anchor.y() - 1.4 * size, 2 * size, 2.3 * size).toAlignedRect())
        if self.engine.state is State.FINISHED and not resizing:
            self.update()  # the compact ring pulses
            calm = False
        shown, _ = self._crew()
        self.crew.update(dt, shown)
        busy_crew = bool(shown) and not self.crew.calm(shown)
        if shown and not resizing and self._crew_anim.state() != QVariantAnimation.Running:
            for _session, anchor, size in self._mochi_places():  # each mochi with its hand, sweat and "z"
                self.update(QRectF(anchor.x() - size, anchor.y() - size * 1.3, 2 * size, size * 2).toAlignedRect())
        groove = not calm and self._pomo_on and self.pomo.is_grooving() and self.engine.state is not State.FINISHED
        if calm:  # mochis at work keep a gentle frame rate even while Pomo rests
            self._frames.setInterval(GROOVE_FRAME_MS if busy_crew else CALM_FRAME_MS)
        else:
            self._frames.setInterval(GROOVE_FRAME_MS if groove else FRAME_MS)

    # --------------------------------------------------------------- geometry
    def _collapsed_size(self, edge: str) -> tuple[float, float, float]:
        """The pill's width, height and far corners' radius on this edge: the sliver, the pill or between."""
        p = self._presence
        if edges.is_side(edge):
            full = (COLUMN[0], GAMING_COLUMN_H if self._gaming() else self._column_h() + 12.0, COLUMN[2])
            thin = (SLIVER[1], SLIVER[0], SLIVER[2])
            w, h, r = (_lerp(a, b, p) for a, b in zip(thin, full))
            return w, h + self._crew_w * p * COLUMN_MOCHI_STEP / MOCHI_STEP, r
        w, h, r = (_lerp(a, b, p) for a, b in zip(SLIVER, GAMING if self._gaming() else COMPACT))
        return w + self._crew_w * p, h, r

    def _column_h(self) -> float:
        """How far down the column its own things go (Pomo, the time, the ring and the medal); the agents'
        mochis come after, and 12 px of room at the end."""
        return COLUMN[1] - 12.0 + (COLUMN_RANK if rank_shown(self.ctrl) is not None else 0.0)

    @staticmethod
    def _column_x(rect: QRectF, edge: str) -> float:
        """The middle of the column, measured from the screen edge, so it holds still while the card opens."""
        return rect.left() + COLUMN[0] / 2 if edge == "left" else rect.right() - COLUMN[0] / 2

    def _pomo_for(self, rect: QRectF, edge: str) -> tuple[QPointF, float]:
        """Pomo's anchor and size in this outline, blended between the pill's layout and the open card's."""
        if edges.is_side(edge):
            small = (QPointF(self._column_x(rect, edge), rect.top() + 24), 22.0)
        else:
            small = (QPointF(rect.left() + 24, rect.top() + rect.height() / 2 + 2), 22.0)
        big = (QPointF(rect.left() + 62, rect.top() + 72), 58.0)
        t = _clamp01((self._expand - 0.15) / 0.85)
        anchor = QPointF(_lerp(small[0].x(), big[0].x(), t), _lerp(small[0].y(), big[0].y(), t))
        return anchor, _lerp(small[1], big[1], t)

    def _pill(self) -> tuple[QRectF, float]:
        """The outline as it is right now (window coordinates) and its far corners' radius."""
        f = self._frame()
        return f.rect, f.radius

    def _expanded_h(self) -> float:
        return self._music_top() + MUSIC_H * max(0.0, self._music)

    def _rank_h(self) -> float:
        return RANK_H if rank_shown(self.ctrl) is not None else 0.0

    def _rank_top(self) -> float:
        """Where the rank row starts in the open card: under the Notes row."""
        return EXPANDED[1] + NOTES_H

    def _music_top(self) -> float:
        """Where the now-playing row starts in the open island: below the rank row, if there is one."""
        return self._rank_top() + self._rank_h()

    def _rank_rect(self) -> QRectF:
        r = self._expanded_rect()
        return QRectF(r.left() + 14, r.top() + self._rank_top() - 2, r.width() - 28, RANK_H - 2)

    def _expanded_rect(self) -> QRectF:
        return self._target().opened.translated(-QPointF(self._origin))

    def _outline(self, rect: QRectF, radius: float, corners: tuple, area: QRectF | None = None) -> QPainterPath:
        return edges.shape_path(rect, radius, FLARE, corners, area)

    def _pomo_place(self) -> tuple[QPointF, float]:
        """Pomo's anchor and size, blended between the compact and expanded layouts (and between edges)."""
        f = self._frame()
        return f.pomo, f.pomo_size

    def _on_pomo(self, pos: QPointF) -> bool:
        if not self._pomo_on or self._presence < 0.5 and self._expand < 0.5:
            return False
        anchor, size = self._pomo_place()
        body = self.pomo.body_center(anchor, size)
        return QLineF(pos, body).length() <= size * 0.62

    def _buttons(self) -> dict[str, tuple[QPointF, float]]:
        r = self._expanded_rect()
        return {
            "style": (QPointF(r.right() - 122, r.top() + 28), 12.0),
            "chat": (QPointF(r.right() - 92, r.top() + 28), 12.0),
            "dashboard": (QPointF(r.right() - 62, r.top() + 28), 12.0),
            "settings": (QPointF(r.right() - 32, r.top() + 28), 12.0),
            "reset": (QPointF(r.right() - 120, r.top() + 80), 15.0),
            "toggle": (QPointF(r.right() - 76, r.top() + 80), 21.0),
            "skip": (QPointF(r.right() - 32, r.top() + 80), 15.0),
        }

    def _notes_row(self) -> dict[str, QRectF]:
        """The Notes button and the quick note box, in the row under the timer."""
        r = self._expanded_rect()
        cy = r.top() + EXPANDED[1] + NOTES_H / 2 - 3
        button = QRectF(r.left() + 18, cy - 14, 88, 28)
        left = button.right() + 10
        return {"notes": button, "quicknote": QRectF(left, cy - 14, r.right() - 18 - left, 28)}

    def _badges(self) -> dict[str, tuple[QPointF, float]]:
        """Toys beside the big Pomo in the open island: treat (feed), games (play) and focus sounds."""
        if self._expand < 0.8:
            return {}
        r = self._expanded_rect()
        out = {"sticky": (QPointF(r.left() + 104, r.top() + 36), 11.0)}  # sticky notes, with or without Pomo
        if not self._pomo_on:
            return out
        out.update({"play": (QPointF(r.left() + 104, r.top() + 114), 11.0),
                    "sounds": (QPointF(r.left() + 104, r.top() + 88), 11.0),
                    "ultra": (QPointF(r.left() + 104, r.top() + 62), 11.0)})
        if self.ctrl.settings.treats > 0:
            out["feed"] = (QPointF(r.left() + 20, r.top() + 114), 11.0)
        return out

    def _music_buttons(self) -> dict[str, tuple[QPointF, float, bool]]:
        """Previous, play/pause and next in the now-playing row: name -> (center, radius, enabled)."""
        track = getattr(self.ctrl, "track", None)
        if track is None or self._music < 0.05:
            return {}
        r = self._expanded_rect()
        cy = r.top() + self._music_top() + MUSIC_H / 2 - 5
        return {
            "m_prev": (QPointF(r.right() - 120, cy), 12.0, track.can_previous),
            "m_toggle": (QPointF(r.right() - 76, cy), 15.0, track.can_toggle),
            "m_next": (QPointF(r.right() - 32, cy), 12.0, track.can_next),
        }

    def _music_rect(self) -> QRectF:
        """The cover and song: hover it for the full title."""
        r = self._expanded_rect()
        cy = r.top() + self._music_top() + MUSIC_H / 2 - 5
        return QRectF(r.left() + 20, cy - 17, r.right() - 140 - (r.left() + 20), 34)

    def _button_at(self, pos: QPointF) -> str | None:
        if self._expand < 0.8 or self._editing:
            return None
        for name, (center, radius) in {**self._badges(), **self._buttons()}.items():
            if QLineF(pos, center).length() <= radius + 3:
                return name
        for name, rect in self._notes_row().items():
            if rect.contains(pos) and not (name == "quicknote" and self._noting):
                return name
        if self._music > 0.8:
            for name, (center, radius, enabled) in self._music_buttons().items():
                if enabled and QLineF(pos, center).length() <= radius + 3:
                    return name
        if self._rank_h() and self._rank_rect().contains(pos):
            return "rank"
        return None

    def _time_rect(self) -> QRectF:
        r = self._expanded_rect()
        return QRectF(r.left() + 120, r.top() + 42, 138, 42)

    def _inside(self, pos: QPointF) -> bool:
        f = self._frame()
        return self._outline(edges.grown(f.rect, f.edge, 2, 2), f.radius, f.corners).contains(pos)

    # --------------------------------------------------------------- painting
    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing)
        t = self.ctrl.theme
        f = self._frame()
        p.setClipPath(f.area)  # never onto the screen next door
        bounds = f.area.boundingRect()
        path = self._outline(f.rect, f.radius, f.corners, bounds)

        # a soft shadow around the pill, away from the edge
        p.setPen(Qt.NoPen)
        for i in range(10, 0, -2):
            p.setBrush(t.shadow(10 if not t.dark else 22))
            p.drawPath(self._outline(edges.grown(f.rect, f.edge, i * 0.6, i * 0.3 + 2), f.radius + i * 0.5, f.corners,
                                     bounds))
        p.setBrush(QColor(t.orb_face))
        p.drawPath(path)
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(QColor(t.orb_edge), 1.2))
        p.drawPath(path)

        p.save()
        p.setClipPath(path, Qt.IntersectClip)
        e = self._expand
        accent = mode_color(self.ctrl.theme, self.ctrl.settings, self.engine.mode.value)
        sliver_alpha = (1 - self._presence) * (1 - e)
        compact_alpha = self._presence * _clamp01(1 - e * 2.2)
        full_alpha = _clamp01((e - 0.45) / 0.55)
        if sliver_alpha > 0.01:
            p.setOpacity(sliver_alpha)
            p.setPen(Qt.NoPen)
            p.setBrush(accent)
            p.drawRoundedRect(self._sliver_mark(f.rect, f.edge), 1.25, 1.25)
        if compact_alpha > 0.01:
            gliding = path if f.old is not None else None
            if f.old is not None and f.old[2] > 0.01:  # gliding: the old layout fades as the new one comes in
                p.setOpacity(compact_alpha * f.old[2])
                self._paint_pill_layout(p, f.old[1], f.old[0], accent, gliding)
            if f.fade > 0.01:
                p.setOpacity(compact_alpha * f.fade)
                self._paint_pill_layout(p, f.target, f.edge, accent, gliding)
        if full_alpha > 0.01 and f.fade > 0.01:
            p.setOpacity(full_alpha * f.fade)
            self._paint_expanded(p, accent)
        if self._pomo_on and (self._presence > 0.3 or e > 0.3):
            p.setOpacity(_clamp01(max(self._presence, e) * 1.6 - 0.5))
            self.pomo.paint(p, f.pomo, f.pomo_size, ground_shadow=e > 0.6)
        p.restore()
        p.end()

    @staticmethod
    def _sliver_mark(rect: QRectF, edge: str) -> QRectF:
        """The little accent line on the sliver, along its side away from the edge."""
        c = rect.center()
        return {"top": QRectF(c.x() - 17, rect.bottom() - 4.5, 34, 2.5),
                "bottom": QRectF(c.x() - 17, rect.top() + 2, 34, 2.5),
                "left": QRectF(rect.right() - 4.5, c.y() - 17, 2.5, 34),
                "right": QRectF(rect.left() + 2, c.y() - 17, 2.5, 34)}[edge]

    def _paint_pill_layout(self, p: QPainter, rect: QRectF, edge: str, accent: QColor,
                           outline: QPainterPath | None = None) -> None:
        """The compact pill's insides for this edge: a row on the top and bottom, a column on the sides.
        outline: while gliding, the outline so far (a mochi shows once it fits inside)."""
        side = edges.is_side(edge)
        if self._gaming():
            if side:
                self._paint_gaming_column(p, rect, edge)
            else:
                from .gaming import paint_pill

                paint_pill(p, rect, self.ctrl.theme, self.ctrl.gaming.reading, FONT_FAMILY, 46 if self._pomo_on else 18)
        elif side:
            self._paint_column(p, rect, edge, accent, outline)
        else:
            self._paint_compact(p, rect, accent, edge, outline)

    def _paint_mochis(self, p: QPainter, places: list, outline: QPainterPath | None) -> None:
        for session, anchor, size in places:
            # a mochi shades itself with a clip of its own, which would let it spill past a moving outline
            if outline is None or outline.contains(QRectF(anchor.x() - size, anchor.y() - size, 2 * size, 1.6 * size)):
                self.crew.paint(p, session, anchor, size)

    def _font(self, px: float, weight=QFont.Normal, spacing: float = 0.0) -> QFont:
        f = QFont(FONT_FAMILY)
        f.setPixelSize(round(px))
        f.setWeight(weight)
        if spacing:
            f.setLetterSpacing(QFont.AbsoluteSpacing, spacing)
        return f

    def _ring(self, p: QPainter, center: QPointF, r: float, width: float, accent: QColor) -> None:
        track = QColor(accent)
        track.setAlpha(70)
        rect = QRectF(center.x() - r, center.y() - r, 2 * r, 2 * r)
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(track, width))
        p.drawEllipse(rect)
        frac = self.engine.fraction_left
        if frac > 0.0005:
            p.setPen(QPen(accent, width, Qt.SolidLine, Qt.RoundCap))
            p.drawArc(rect, round((90 - (1 - frac) * 360) * 16), round(-frac * 360 * 16))

    def _ring_accent(self, accent: QColor) -> QColor:
        if self.engine.state is State.FINISHED:  # the ring pulses until the next session starts
            accent = QColor(accent)
            accent.setAlphaF(0.55 + 0.45 * abs(math.sin(time.monotonic() * 3.0)))
        return accent

    def _paint_medal(self, p: QPainter, center: QPointF, standing) -> None:
        """Your habit rank: the little medal with its 40% arc, like the orb's."""
        t, ra = self.ctrl.theme, 12.5
        medals.paint_arc(p, QRectF(center.x() - ra, center.y() - ra, 2 * ra, 2 * ra), 270 - ARC_SPAN / 2, ARC_SPAN, 2.5,
                         standing, t.dark, QColor(t.danger))
        medals.paint_cached(p, center, 8.5, standing.rank, self.devicePixelRatioF())

    def _paint_compact(self, p: QPainter, rect: QRectF, accent: QColor, edge: str = "top",
                       outline: QPainterPath | None = None) -> None:
        e, t = self.engine, self.ctrl.theme
        shift = self._crew_w * self._presence  # the agents' mochis sit between Pomo and everything else
        p.setFont(self._font(15, QFont.DemiBold))
        p.setPen(QColor(t.muted if e.state is State.PAUSED else t.ink))
        p.drawText(QRectF(rect.left() + 44 + shift, rect.top(), rect.width() - 44 - 36 - shift, rect.height()),
                   Qt.AlignRight | Qt.AlignVCenter, fmt_clock(e.remaining))
        self._ring(p, QPointF(rect.right() - 20, rect.center().y()), 7.5, 2.6, self._ring_accent(accent))
        standing = rank_shown(self.ctrl)
        if standing is not None:
            self._paint_medal(p, QPointF(rect.left() + 76 + shift, rect.center().y() - 2), standing)
        places = self._mochi_places(rect, edge)
        if places:  # a little mochi for every agent: napping, sweating, hand up or waving
            self._paint_mochis(p, places, outline)
            _, more = self._crew()
            if more:
                p.setFont(self._font(10.5, QFont.DemiBold))
                p.setPen(QColor(t.muted))
                last = places[-1][1].x() + MOCHI_STEP / 2 - 2
                p.drawText(QRectF(last, rect.top(), MORE_W + 4, rect.height()), Qt.AlignCenter, f"+{more}")
            return
        signal = self.ctrl.agent_signal()
        if signal:
            # a small dot between Pomo and the time: sakura when an agent needs you, matcha while one works
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(t.short if signal == "alert" else t.focus))
            p.drawEllipse(QPointF(rect.left() + 50, rect.center().y()), 3.5, 3.5)

    def _paint_column(self, p: QPainter, rect: QRectF, edge: str, accent: QColor,
                      outline: QPainterPath | None = None) -> None:
        """The upright column on a side edge: Pomo on top (painted on his own), the minutes over the seconds,
        the ring, your medal, then the agents' mochis down the column. Text stays upright."""
        e, t = self.engine, self.ctrl.theme
        x = self._column_x(rect, edge)
        head, _colon, tail = fmt_clock(e.remaining).rpartition(":")
        p.setFont(self._font(15, QFont.DemiBold))
        p.setPen(QColor(t.muted if e.state is State.PAUSED else t.ink))
        p.drawText(QRectF(x - 26, rect.top() + 41, 52, 19), Qt.AlignCenter, head)
        p.drawText(QRectF(x - 26, rect.top() + 59, 52, 19), Qt.AlignCenter, tail)
        self._ring(p, QPointF(x, rect.top() + 95), 7.5, 2.6, self._ring_accent(accent))
        standing = rank_shown(self.ctrl)
        if standing is not None:
            self._paint_medal(p, QPointF(x, rect.top() + 122), standing)
        places = self._mochi_places(rect, edge)
        if places:
            self._paint_mochis(p, places, outline)
            _, more = self._crew()
            if more:
                p.setFont(self._font(10.5, QFont.DemiBold))
                p.setPen(QColor(t.muted))
                p.drawText(QRectF(x - 16, places[-1][1].y() + 7, 32, MORE_W), Qt.AlignCenter, f"+{more}")
            return
        signal = self.ctrl.agent_signal()
        if signal:  # the agents' dot, beside Pomo's head
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(t.short if signal == "alert" else t.focus))
            p.drawEllipse(QPointF(x + (16 if edge == "left" else -16), rect.top() + 13), 3.5, 3.5)

    def _paint_gaming_column(self, p: QPainter, rect: QRectF, edge: str) -> None:
        """Gaming mode on a side edge: FPS, then GPU and CPU, stacked under Pomo in his headset."""
        from .gaming import hud_stats

        t = self.ctrl.theme
        x = self._column_x(rect, edge)
        y = rect.top() + 44
        groups = hud_stats(getattr(self.ctrl.gaming, "reading", None))
        small, value, big = self._font(10, QFont.DemiBold), self._font(13, QFont.DemiBold), self._font(15, QFont.DemiBold)
        if not groups:
            p.setFont(small)
            p.setPen(QColor(t.muted))
            p.drawText(QRectF(x - 26, y, 52, 16), Qt.AlignCenter, "Gaming")
            return
        for name, stats in groups:
            if y > rect.bottom() - 30:
                break
            if name == "FPS":
                p.setFont(big)
                p.setPen(QColor(t.ink))
                p.drawText(QRectF(x - 26, y, 52, 18), Qt.AlignCenter, stats[0].value)
                p.setFont(small)
                p.setPen(QColor(t.muted))
                p.drawText(QRectF(x - 26, y + 18, 52, 13), Qt.AlignCenter, "FPS")
                y += 37
                continue
            p.setFont(small)
            p.setPen(QColor(t.muted))
            p.drawText(QRectF(x - 26, y, 52, 13), Qt.AlignCenter, name)
            y += 13
            p.setFont(value)
            for stat in stats:
                p.setPen(QColor(t.danger if stat.hot else t.ink))
                p.drawText(QRectF(x - 26, y, 52, 16), Qt.AlignCenter, stat.value)
                y += 16
            y += 6

    def _agent_line(self) -> tuple[str, str] | None:
        hub = getattr(self.ctrl, "agents", None)
        if hub is None or not hub.sessions:
            # no agents running: the line stays for their napping mochis
            return ("Your agents are napping", "") if self._crew()[0] else None
        return hub.headline(), hub.signal() or ""

    def _paint_expanded(self, p: QPainter, accent: QColor) -> None:
        e, s, t = self.engine, self.ctrl.settings, self.ctrl.theme
        r = self._expanded_rect()
        x0 = r.left() + 122

        label = "PAUSED" if e.state is State.PAUSED else self.ctrl.mode_label().upper()
        if e.state is State.FINISHED:
            label = f"UP NEXT · {label}"
        p.setPen(Qt.NoPen)
        p.setBrush(self.ctrl.mode_dot() or accent)
        p.drawEllipse(QPointF(x0 + 3, r.top() + 30), 3.2, 3.2)
        p.setFont(self._font(10.5, QFont.DemiBold, 1.2))
        p.setPen(QColor(t.ink_2))
        room = r.right() - 138 - (x0 + 12)  # up to the first of the buttons
        p.drawText(QRectF(x0 + 12, r.top() + 22, room, 16), Qt.AlignLeft | Qt.AlignVCenter,
                   QFontMetricsF(p.font()).elidedText(label, Qt.ElideRight, room))

        if not self._editing:
            text = fmt_clock(e.remaining)
            p.setFont(self._font(34 if len(text) <= 5 else 27, QFont.DemiBold))
            p.setPen(QColor(t.muted if e.state is State.PAUSED else t.ink))
            p.drawText(self._time_rect().adjusted(-2, 0, 0, 0), Qt.AlignLeft | Qt.AlignVCenter, text)

        info = f"{self.ctrl.today_count}/{s.daily_goal} today"
        if s.show_task and e.task:
            info += f"  ·  {e.task}"
        font = self._font(12)
        p.setFont(font)
        p.setPen(QColor(t.muted))
        p.drawText(QRectF(x0, r.top() + 84, 136, 16), Qt.AlignLeft | Qt.AlignVCenter,
                   QFontMetricsF(font).elidedText(info, Qt.ElideRight, 136))
        agent = self._agent_line()
        if agent:
            text, signal = agent
            places = self._mochi_places()
            if places:  # the agents' mochis, at the end of the line
                for session, anchor, size in places:
                    self.crew.paint(p, session, anchor, size)
                left, right = x0, places[0][1].x() - 14
            else:
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(t.short if signal == "alert" else t.focus if signal == "busy" else t.muted))
                p.drawEllipse(QPointF(x0 + 3, r.top() + 108), 3, 3)
                left, right = x0 + 11, x0 + 137
            p.setFont(font)
            p.setPen(QColor(t.ink_2))
            p.drawText(QRectF(left, r.top() + 100, right - left, 16), Qt.AlignLeft | Qt.AlignVCenter,
                       QFontMetricsF(font).elidedText(text, Qt.ElideRight, right - left))

        bar = QRectF(x0, r.top() + EXPANDED[1] - 17, r.right() - 22 - x0, 4)
        track = QColor(accent)
        track.setAlpha(60)
        p.setPen(Qt.NoPen)
        p.setBrush(track)
        p.drawRoundedRect(bar, 2, 2)
        frac = e.fraction_left
        if frac > 0:
            p.setBrush(accent)
            p.drawRoundedRect(QRectF(bar.left(), bar.top(), max(4.0, bar.width() * frac), bar.height()), 2, 2)

        glyphs = {"reset": "reset", "skip": "skip", "dashboard": "chart", "chat": "chat", "settings": "gear",
                  "style": "orb"}
        for name, (center, radius) in self._buttons().items():
            hot = name == self._hot
            if name == "toggle":
                p.setPen(Qt.NoPen)
                p.setBrush(accent.lighter(112) if hot else accent)
                p.drawEllipse(center, radius, radius)
                running = e.state is State.RUNNING
                nudge = QPointF(0 if running else 1.5, 0)
                draw_glyph(p, "pause" if running else "play", center + nudge, radius * 1.05, QColor(t.on_accent))
                continue
            if hot:
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(t.hover))
                p.drawEllipse(center, radius, radius)
            draw_glyph(p, glyphs[name], center, radius * 1.2, QColor(t.ink if hot else t.ink_2))

        self._paint_notes_row(p, accent)
        standing = rank_shown(self.ctrl)
        if standing is not None:
            self._paint_rank(p, standing)
        if self._music > 0.01:
            self._paint_music(p, accent)

        for name, (center, radius) in self._badges().items():
            sounding = (name == "sounds" and s.focus_sound != "off") or (name == "ultra" and s.ultra_on)
            p.setPen(QPen(QColor("#f2a51b" if name == "ultra" and sounding else t.focus if sounding else t.orb_edge),
                          1.6 if sounding else 1))
            p.setBrush(QColor(t.hover if name == self._hot else t.raised))
            p.drawEllipse(center, radius, radius)
            glyph = {"feed": "dango", "play": "petal", "sounds": "headphones", "sticky": "sticky",
                     "ultra": "bolt_on" if s.ultra_on else "bolt"}[name]
            draw_glyph(p, glyph, center, radius * (1.15 if name in ("sounds", "sticky") else 1.35), QColor(t.ink_2))
            if name == "feed" and s.treats > 1:
                dot = QPointF(center.x() + radius * 0.75, center.y() - radius * 0.75)
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(t.short))
                p.drawEllipse(dot, radius * 0.55, radius * 0.55)
                p.setFont(self._font(9, QFont.DemiBold))
                p.setPen(QColor(t.on_accent))
                p.drawText(QRectF(dot.x() - radius, dot.y() - radius, 2 * radius, 2 * radius), Qt.AlignCenter,
                           str(s.treats))

    def _said_text(self) -> tuple[str, bool] | None:
        text, until, worked = self._said
        return (text, worked) if text and time.monotonic() < until else None

    def _paint_notes_row(self, p: QPainter, accent: QColor) -> None:
        """The Notes row: a labelled button that opens your notes, and a box for a one-line quick note."""
        t = self.ctrl.theme
        r = self._expanded_rect()
        line = QColor(t.ink_2)
        line.setAlpha(30)
        p.setPen(QPen(line, 1))
        top = r.top() + EXPANDED[1] - 3.5
        p.drawLine(QPointF(r.left() + 22, top), QPointF(r.right() - 22, top))

        rows = self._notes_row()
        button, box = rows["notes"], rows["quicknote"]
        hot = self._hot == "notes"
        p.setPen(QPen(QColor(t.orb_edge), 1))
        p.setBrush(QColor(t.hover if hot else t.raised))
        p.drawRoundedRect(button, button.height() / 2, button.height() / 2)
        ink = QColor(t.ink if hot else t.ink_2)
        draw_glyph(p, "notes", QPointF(button.left() + 20, button.center().y()), 15, ink)
        p.setFont(self._font(12.5, QFont.DemiBold))
        p.setPen(QColor(t.ink))
        p.drawText(button.adjusted(33, 0, -6, 0), Qt.AlignLeft | Qt.AlignVCenter, "Notes")

        typing = self._noting
        p.setPen(QPen(accent if typing else QColor(t.orb_edge), 1.4 if typing else 1))
        p.setBrush(QColor(t.hover if self._hot == "quicknote" else t.surface))
        p.drawRoundedRect(box, box.height() / 2, box.height() / 2)
        if typing:
            return  # the real text box sits on top while you type
        said = self._said_text()
        draft = self._note_edit.text().strip()
        if said is not None:
            text, color, font = said[0], QColor(t.success if said[1] else t.danger), self._font(12.5, QFont.DemiBold)
        elif draft:
            text, color, font = draft, QColor(t.ink_2), self._font(12.5)
        else:
            text, color, font = QUICK_NOTE_HINT, QColor(t.muted), self._font(12.5)
        p.setFont(font)
        p.setPen(color)
        inner = box.adjusted(14, 0, -12, 0)
        p.drawText(inner, Qt.AlignLeft | Qt.AlignVCenter, QFontMetricsF(font).elidedText(text, Qt.ElideRight, inner.width()))

    def _paint_rank(self, p: QPainter, standing) -> None:
        """The habit rank row: the medal, your rank and its progress, and today's habits."""
        t = self.ctrl.theme
        r = self._expanded_rect()
        top = r.top() + self._rank_top()
        if self._hot == "rank":
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(t.hover))
            p.drawRoundedRect(self._rank_rect().adjusted(4, 1, -4, -3), 12, 12)
        line = QColor(t.ink_2)
        line.setAlpha(30)
        p.setPen(QPen(line, 1))
        p.drawLine(QPointF(r.left() + 22, top - 3.5), QPointF(r.right() - 22, top - 3.5))

        rank = standing.rank
        medals.paint_cached(p, QPointF(r.left() + 42, top + 16), 12.0, rank, self.devicePixelRatioF())
        x = r.left() + 68
        name_font = self._font(12.5, QFont.DemiBold)
        p.setFont(name_font)
        p.setPen(QColor(t.ink))
        p.drawText(QRectF(x, top + 1, 150, 18), Qt.AlignLeft | Qt.AlignVCenter, rank.label)
        after = x + QFontMetricsF(name_font).horizontalAdvance(rank.label) + 8
        p.setFont(self._font(11))
        p.setPen(QColor(t.muted))
        bar_right = r.right() - 150
        p.drawText(QRectF(after, top + 1, bar_right - after, 18), Qt.AlignLeft | Qt.AlignVCenter,
                   f"{rank.to_next} to {rank.next_label}")
        medals.paint_bar(p, QRectF(x, top + 23, bar_right - x, 5), standing, t.dark, QColor(t.danger))

        right = QRectF(r.right() - 142, top + 1, 120, 18)
        p.setFont(self._font(12, QFont.DemiBold))
        p.setPen(QColor(t.ink))
        p.drawText(right, Qt.AlignRight | Qt.AlignVCenter,
                   f"Today {standing.today_done}/{standing.today_target}")
        pending = standing.pending
        note = "target reached!" if pending == habits.WIN else f"{habits.signed(pending)} so far"
        p.setFont(self._font(11, QFont.DemiBold if pending == habits.WIN else QFont.Normal))
        p.setPen(QColor(t.success if pending > 0 else t.danger))
        p.drawText(right.translated(0, 16), Qt.AlignRight | Qt.AlignVCenter, note)

    def _paint_music(self, p: QPainter, accent: QColor) -> None:
        """The now-playing row: cover, song and artist, then previous, play/pause and next."""
        track = self.ctrl.track
        if track is None:
            return
        t = self.ctrl.theme
        r = self._expanded_rect()
        top = r.top() + self._music_top()
        p.save()
        p.setOpacity(p.opacity() * _clamp01((self._music - 0.35) / 0.65))
        line = QColor(t.ink_2)
        line.setAlpha(30)
        p.setPen(QPen(line, 1))
        p.drawLine(QPointF(r.left() + 22, top - 3.5), QPointF(r.right() - 22, top - 3.5))

        area = self._music_rect()
        cover = QRectF(area.left() + 2, area.center().y() - 15, 30, 30)
        paint_cover(p, cover, self.ctrl.track_art, accent, t)
        x = cover.right() + 10
        width = area.right() - x
        title_font = self._font(12.5, QFont.DemiBold)
        p.setFont(title_font)
        p.setPen(QColor(t.ink))
        p.drawText(QRectF(x, cover.top() - 1, width, 17), Qt.AlignLeft | Qt.AlignVCenter,
                   QFontMetricsF(title_font).elidedText(track.title, Qt.ElideRight, width))
        byline_font = self._font(11)
        p.setFont(byline_font)
        p.setPen(QColor(t.muted))
        left = songs_left_text(self.ctrl)
        byline = f"{track.artist}  ·  {left}" if left and track.artist else left or track.byline
        p.drawText(QRectF(x, cover.top() + 16, width, 15), Qt.AlignLeft | Qt.AlignVCenter,
                   QFontMetricsF(byline_font).elidedText(byline, Qt.ElideRight, width))

        for name, (center, radius, enabled) in self._music_buttons().items():
            hot = name == self._hot
            ink = QColor(t.ink if hot else t.ink_2)
            if not enabled:
                ink = QColor(t.muted)
                ink.setAlpha(110)
            if name == "m_toggle":
                p.setPen(QPen(QColor(t.orb_edge), 1))
                p.setBrush(QColor(t.hover if hot else t.raised))
                p.drawEllipse(center, radius, radius)
                nudge = QPointF(0 if track.playing else 1.2, 0)
                draw_glyph(p, "pause" if track.playing else "play", center + nudge, radius * 1.0, ink)
                continue
            if hot:
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(t.hover))
                p.drawEllipse(center, radius, radius)
            draw_glyph(p, MUSIC_GLYPHS[name], center, radius * 1.05, ink)
        p.restore()

    # ------------------------------------------------------------------ input
    def _set_hot(self, name: str | None) -> None:
        if name == self._hot:
            return
        self._hot = name
        QToolTip.hideText()
        if name:
            self._tip_timer.start()
        else:
            self._tip_timer.stop()
        if name == "quicknote":
            self.setCursor(Qt.IBeamCursor)
        else:
            self.setCursor(Qt.PointingHandCursor if name and name not in ("time", "track") else Qt.ArrowCursor)
        self.update()

    def _show_tip(self) -> None:
        name = self._hot
        if not name:
            return
        if name == "toggle":
            text = "Pause" if self.engine.is_running else "Start"
        elif name == "m_toggle":
            text = "Pause the music" if self.ctrl.music_playing() else "Play the music"
        elif name == "track":
            text = now_playing_tip(self.ctrl)
        elif name == "skip":
            text = f"Skip to {self.engine.skip_target().label.lower()}"
        elif name == "sounds":
            text = sounds_tip(self.ctrl.settings)
        elif name == "rank":
            standing = rank_shown(self.ctrl)
            text = habits.tip(standing) if standing is not None else ""
        elif self._mochi_session(name) is not None:
            text = agent_mochi.tip(self._mochi_session(name))
        else:
            text = TIPS.get(name, "")
        QToolTip.showText(QCursor.pos(), text, self)

    def _track_pointer(self, pos: QPointF) -> None:
        if self._inside(pos):
            self._close_timer.stop()
            if not self._hover and not self._open_timer.isActive():
                self._open_timer.start()
            hot = self._button_at(pos) or self._mochi_at(pos)
            if hot is None and self._on_pomo(pos):
                hot = "pomo"
                dx = pos.x() - self._last_move_x
                if abs(dx) > 2:  # rubbing back and forth pets him
                    self.pomo.rub(1 if dx > 0 else -1)
            elif hot is None and self._expand > 0.8 and self._time_rect().contains(pos):
                hot = "time"
            elif hot is None and self._expand > 0.8 and self._music > 0.8 and self._music_rect().contains(pos):
                hot = "track"
            self._last_move_x = pos.x()
            self._set_hot(hot)
            if hot is None and not (self._editing or self._noting):
                self.setCursor(Qt.OpenHandCursor)  # grab it here to move it
        else:
            self._open_timer.stop()
            self._set_hot(None)
            self.setCursor(Qt.ArrowCursor)
            if self._hover and not self._close_timer.isActive():
                self._close_timer.start()

    def mouseMoveEvent(self, event) -> None:
        if self._dragging:
            self._drag_to(event.globalPosition())
            return
        if self._ready_to_drag(event):
            self._begin_drag(self._press_at)
            self._drag_to(event.globalPosition())
            return
        self._track_pointer(event.position())

    def enterEvent(self, event) -> None:
        if not self._dragging:
            self._track_pointer(event.position())
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        if not self._dragging:
            self._open_timer.stop()
            self._set_hot(None)
            if self._hover:
                self._close_timer.start()
        super().leaveEvent(event)

    def mousePressEvent(self, event) -> None:
        pos = event.position()
        if not self._inside(pos):
            event.ignore()
            return
        if event.button() == Qt.RightButton:
            QToolTip.hideText()
            self.interacted.emit()
            self._menu_open = True
            self._update_targets()
            self.menu_requested.emit(event.globalPosition().toPoint())  # blocks while the menu is open
            self._menu_open = False
            self._update_targets()
        elif event.button() == Qt.LeftButton:
            self._pressed = self._button_at(pos) or self._mochi_at(pos) or ("pomo" if self._on_pomo(pos) else "pill")
            self._press_at = event.globalPosition()
            if self._pressed in DRAGGABLE:
                self._open_timer.stop()  # you may be about to drag it: a click still opens it, on release

    def mouseReleaseEvent(self, event) -> None:
        if event.button() != Qt.LeftButton:
            return
        self._press_at = None
        if self._dragging:
            self._end_drag()
            return
        if self._pressed is None:
            return
        pos = event.position()
        pressed, self._pressed = self._pressed, None
        if pressed.startswith("mochi:"):
            if pressed == self._mochi_at(pos):
                self.open_mochi(pressed[len("mochi:"):])
        elif pressed == "pomo" and self._on_pomo(pos):
            self.interacted.emit()
            anchor, size = self._pomo_place()
            self.pomo.poke(((pos.x() - anchor.x()) / size, (pos.y() - anchor.y()) / size))
        elif pressed == "pill" and self._inside(pos) and self._expand < 0.5:
            if self.ctrl.settings.panel_on:
                self.ctrl.open_panel(attached="island")
            else:
                self.pin(4.0)  # a click opens it too, for touch screens
        elif pressed == self._button_at(pos):
            self._trigger(pressed)

    # ------------------------------------------------------------------ dragging it to another spot
    def _ready_to_drag(self, event) -> bool:
        """The button went down on the pill (or Pomo, or an empty bit of the card) and the pointer has moved
        far enough that it isn't a click."""
        if self._pressed not in DRAGGABLE or self._press_at is None or self._editing or self._noting:
            return False
        if not event.buttons() & Qt.LeftButton:
            return False
        moved = event.globalPosition() - self._press_at
        return moved.manhattanLength() >= QApplication.startDragDistance()

    def _begin_drag(self, at: QPointF) -> None:
        self._dragging = True
        self._pressed = None
        for timer in (self._open_timer, self._close_timer, self._tip_timer):
            timer.stop()
        QToolTip.hideText()
        self._hot = None
        self._hover = False
        self._pinned_until = 0.0
        aside = getattr(self.ctrl, "panel_aside", None)
        if aside is not None:
            aside()
        whisper = getattr(self.ctrl, "whisper", None)
        if whisper is not None:
            whisper.fade_out()
        # hold the pill where you grabbed it, not by its middle
        pill = self._target().collapsed.center()
        self._grab_offset = pill.y() - at.y() if edges.is_side(self.edge) else pill.x() - at.x()
        self.setCursor(Qt.ClosedHandCursor)
        self.interacted.emit()
        self._update_targets()  # the open card tucks away while you drag

    def _drag_to(self, at: QPointF) -> None:
        """Follow the pointer along the nearest edge of the screen it's on."""
        screen = QGuiApplication.screenAt(at.toPoint()) or self._screen_named(self._screen_name)
        if screen is None:
            return
        area = QRectF(screen.availableGeometry())
        same = screen.name() == self._screen_name
        edge = edges.nearest_edge(at, area, self.edge if same else None)
        if edge != self.edge or not same:
            self._grab_offset = 0.0  # round a corner: it comes to the pointer
        point = QPointF(at.x(), at.y() + self._grab_offset) if edges.is_side(edge) \
            else QPointF(at.x() + self._grab_offset, at.y())
        self._set_dock(screen, edge, edges.along_of(edge, point, area), glide=True)

    def _end_drag(self) -> None:
        """Dropped: it stays there, now and next time."""
        if not self._dragging:
            return
        self._dragging = False
        self._follow.stop()
        if self._grabbed:
            self._grabbed = False
            self.releaseMouse()
        self.setCursor(Qt.ArrowCursor)
        s = self.ctrl.settings
        s.island_edge, s.island_along, s.island_screen = self.edge, round(self.along, 4), self._screen_name
        save = getattr(self.ctrl, "save_settings", None)
        if save is not None:
            save()
        self.moved.emit()
        self._update_targets()

    def drag_from_panel(self, press: QPointF, now: QPointF) -> None:
        """The panel was open over the pill and you started dragging there: the panel steps aside and you're
        dragging the island."""
        if self._dragging or self._editing or self._noting:
            return
        self._begin_drag(press)
        self._grabbed = True
        self.grabMouse()
        self._drag_to(now)
        self._follow.start()  # the press went to the panel: don't count on the moves reaching the island

    def _follow_mouse(self) -> None:
        """A drag the panel handed over: the island goes where the mouse is, and stays when its button
        comes up (wherever that happens)."""
        if not self._dragging:
            self._follow.stop()
        elif not primary_down():
            self._end_drag()
        else:
            self._drag_to(QPointF(QCursor.pos()))

    # ------------------------------------------------------------------ clicks
    def open_mochi(self, sid: str) -> None:
        """A mochi was clicked: it jumps, and your agents open in the panel (or, for an agent that isn't
        connected yet, Settings > Agents)."""
        self.interacted.emit()
        self.crew.hop(sid)
        if agent_mochi.needs_connecting(self._mochi_session(f"mochi:{sid}")) and hasattr(self.ctrl, "open_settings"):
            self.ctrl.open_settings("Agents")
        else:
            self.ctrl.open_panel(tab="agents", attached="island")

    def mouseDoubleClickEvent(self, event) -> None:
        pos = event.position()
        if event.button() == Qt.LeftButton and self._expand > 0.8 and self._time_rect().contains(pos):
            self.begin_edit()
        elif event.button() == Qt.LeftButton and self._on_pomo(pos) and self._button_at(pos) is None:
            self.pomo.twirl()
            self.interacted.emit()
        else:
            self.mousePressEvent(event)

    def dragEnterEvent(self, event) -> None:
        """Files dragged onto the island: the panel drops down on the Shelf, ready for them."""
        if self.ctrl.settings.panel_on and event.mimeData() is not None and event.mimeData().hasUrls():
            self.ctrl.open_panel(tab="shelf", attached="island")
            event.acceptProposedAction()
        else:
            event.ignore()

    def dropEvent(self, event) -> None:
        panel = self.ctrl.panel
        if panel is not None and panel.page("shelf") is not None:
            panel.page("shelf").dropEvent(event)
        else:
            event.ignore()

    def wheelEvent(self, event) -> None:
        if self._editing or self._noting:
            return
        self._wheel_acc += event.angleDelta().y() or event.angleDelta().x()
        steps = int(self._wheel_acc / 120)
        if steps:
            self._wheel_acc -= steps * 120
            big = event.modifiers() & (Qt.ShiftModifier | Qt.ControlModifier)
            self.engine.adjust(steps * (300 if big else 60))
            self.interacted.emit()

    def _trigger(self, name: str) -> None:
        self.interacted.emit()
        if name == "toggle":
            self.engine.toggle()
        elif name == "reset":
            self.engine.reset()
        elif name == "skip":
            self.engine.skip()
        elif name == "dashboard":
            self.dashboard_requested.emit()
        elif name == "chat":
            self.chat_requested.emit()
        elif name == "notes":
            self.ctrl.open_notes()
        elif name == "quicknote":
            self.begin_note()
        elif name == "sticky":
            self.ctrl.sticky_button(QCursor.pos())
        elif name == "settings":
            self.settings_requested.emit()
        elif name == "style":
            self.ctrl.set_display_mode("orb")
        elif name == "feed":
            self.ctrl.feed_pomo()
        elif name == "play":
            self.ctrl.open_game()
        elif name == "sounds":
            self.ctrl.open_sounds_menu(QCursor.pos())
        elif name == "ultra":
            self.ctrl.toggle_ultra()
        elif name == "rank":
            self.ctrl.open_habits()
        elif name in MUSIC_COMMANDS:
            self.ctrl.media_command(MUSIC_COMMANDS[name])

    # ------------------------------------------------------------ inline edits
    def _place_editors(self) -> None:
        """The time and quick note boxes sit over what they edit, wherever the open card is."""
        if self._editing:
            self._edit.setGeometry(self._time_rect().adjusted(-2, 2, -10, -2).toRect())
        if self._noting:
            self._note_edit.setGeometry(self._notes_row()["quicknote"].adjusted(14, 3, -12, -3).toRect())

    def begin_edit(self) -> None:
        if self._editing:
            return
        self._editing = True
        self._set_hot(None)
        accent = mode_color(self.ctrl.theme, self.ctrl.settings, self.engine.mode.value)
        self._place_editors()
        self._edit.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        t = self.ctrl.theme
        self._edit.style_for(accent, t.ink, t.on_accent, 30)
        self._update_targets()
        self.activateWindow()
        self._edit.begin(fmt_clock(self.engine.remaining))

    def _commit_edit(self, text: str) -> None:
        self._end_edit()
        if apply_typed_time(self.ctrl, text):
            self.interacted.emit()

    def _end_edit(self) -> None:
        self._editing = False
        self._update_targets()

    def begin_note(self) -> None:
        """Click the quick note box: type a line, Enter puts it in today's note. The island stays open meanwhile."""
        if self._noting:
            return
        self._noting = True
        self._said = ("", 0.0, True)
        self._set_hot(None)
        t = self.ctrl.theme
        accent = mode_color(t, self.ctrl.settings, self.engine.mode.value)
        self._note_edit.setStyleSheet(
            f"QLineEdit {{ background: transparent; border: none; color: {t.ink}; padding: 0;"
            f" selection-background-color: {accent.name()}; selection-color: {t.on_accent};"
            f" font-family: '{FONT_FAMILY}'; font-size: 13px; }}")
        self._place_editors()
        self._update_targets()
        self.activateWindow()
        self._note_edit.show()
        self._note_edit.setFocus(Qt.OtherFocusReason)
        self._note_edit.end(False)
        self.update()

    def _commit_note(self, text: str) -> None:
        text = text.strip()
        if not text:
            self._end_note()
            return
        add = getattr(self.ctrl, "add_to_daily_note", None)
        worked = bool(add is not None and add(text))
        if worked:
            self._note_edit.clear()
            self._said = ("Added to today's note", time.monotonic() + SAID_S, True)
            if self._pomo_on:
                self.pomo.hop(1.2)
        else:  # the draft stays in the box, to try again
            self._said = ("Pomo couldn't reach your notes folder", time.monotonic() + SAID_S, False)
        self._said_timer.start()
        self.interacted.emit()
        self.pin(SAID_S)  # open a moment longer, so you see it went in
        self._end_note()

    def _end_note(self) -> None:
        if not self._noting:
            return
        self._noting = False  # before hiding it: hiding takes its focus, and that mustn't end it twice
        self._note_edit.hide()
        self._update_targets()
        self.update()
