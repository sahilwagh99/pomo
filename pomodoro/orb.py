"""The floating circular timer.

A frameless, translucent, always-on-top window that paints a round face with a
progress ring, with Pomo sitting on top. Drag it anywhere (it snaps to screen
edges), hover for controls, double-click the time to type a new one, scroll to
nudge it by a minute, poke Pomo.
"""
from __future__ import annotations

import math
import time

from PySide6.QtCore import (
    QEasingCurve,
    QLineF,
    QPoint,
    QPointF,
    QRect,
    QRectF,
    QRegularExpression,
    QSize,
    Qt,
    QTimer,
    QVariantAnimation,
    Signal,
)
from PySide6.QtGui import (
    QColor,
    QCursor,
    QFont,
    QFontMetricsF,
    QGuiApplication,
    QPainter,
    QPen,
    QPixmap,
    QRadialGradient,
    QRegularExpressionValidator,
)
from PySide6.QtWidgets import QLineEdit, QToolTip, QWidget

from . import agent_mochi, habits, medals
from .engine import Mode, State
from .icons import draw_equalizer, draw_glyph
from .music_card import now_playing_tip
from .pomo import BODY_RY, Pomo, mood_for
from .stats import fmt_clock
from .theme import FONT_FAMILY, mode_color

BASE = 190.0     # layout below is designed at this diameter and scaled
MARGIN = 18      # transparent border for the drop shadow and glow
HEAD = 56.0      # room above the circle for Pomo (at BASE scale)
POMO_SIZE = 50.0
MOCHI_SIZE = 14.0                        # the agents' mochis on the top rim (at BASE scale)...
MOCHI_SEATS = (21.0, -21.0, 31.5, -31.5)  # ...at these angles from the top: right of Pomo first, then left
# your habit rank: a 40% arc just outside the face, along the bottom, with the medal hanging in its middle
ARC_SPAN = 144.0
ARC_GAP = 4.5
ARC_W = 5.0
MEDAL_R = 14.5
RANK_FOOT = ARC_GAP + ARC_W / 2 + MEDAL_R * 1.13 + 2  # how far the medal reaches below the circle
SNAP = 28
EDGE_GAP = 16
FRAME_MS = 33        # while Pomo moves
CALM_FRAME_MS = 125  # while he only breathes
GROOVE_FRAME_MS = 50  # while he only sways to music

TIPS = {
    "reset": "Reset  (R)",
    "dashboard": "Dashboard  (D)",
    "chat": "Ask Pomo",
    "notes": "Notes",
    "sticky": "Sticky notes",
    "style": "Switch to the top island",
    "feed": "Feed Pomo a treat (you earn one per focus session)",
    "play": "Play a game with Pomo",
    "ultra": "Ultra focus: block your distractions, and Pomo powers up",
    "settings": "Settings",
    "pomo": "Pomo, your focus buddy. Poke him!",
    "time": "Click for the panel, double-click to type a time,\nscroll to adjust, right-click for everything else",
}


def rank_shown(ctrl):
    """Your habit standing, when the timer shows your rank (you track habits and the setting is on)."""
    standing = getattr(ctrl, "habit_standing", None)
    return standing if standing is not None and ctrl.settings.show_rank else None


def parse_duration(text: str) -> int | None:
    """'25' -> 25 min, '25:30' -> 25 min 30 s, '1:10:00' -> 70 min. None if invalid."""
    parts = text.strip().split(":")
    if not any(parts):
        return None
    try:
        nums = [int(p) if p else 0 for p in parts]
    except ValueError:
        return None
    if len(nums) == 1:
        secs = nums[0] * 60
    elif len(nums) == 2 and nums[1] < 60:
        secs = nums[0] * 60 + nums[1]
    elif len(nums) == 3 and nums[1] < 60 and nums[2] < 60:
        secs = nums[0] * 3600 + nums[1] * 60 + nums[2]
    else:
        return None
    return secs if secs > 0 else None


def apply_typed_time(ctrl, text: str) -> bool:
    """Apply a time typed by the user: the next session's length, or the time left."""
    seconds = parse_duration(text)
    if seconds is None:
        return False
    e = ctrl.engine
    if e.state in (State.IDLE, State.FINISHED):
        e.set_duration(seconds)
        if seconds % 60 == 0:
            ctrl.set_default_minutes(e.mode, seconds // 60)
    else:
        e.set_remaining(seconds)
    return True


class TimeEdit(QLineEdit):
    """Inline time entry: Enter or focus-out commits, Esc cancels."""

    committed = Signal(str)
    cancelled = Signal()

    def __init__(self, parent: QWidget):
        super().__init__(parent)
        self._done = True
        self.setAlignment(Qt.AlignCenter)
        self.setValidator(QRegularExpressionValidator(QRegularExpression(r"^\d{0,3}(:\d{0,2}){0,2}$"), self))
        self.returnPressed.connect(self._commit)
        self.hide()

    def begin(self, text: str) -> None:
        self._done = False
        self.setText(text)
        self.show()
        self.setFocus(Qt.OtherFocusReason)
        self.selectAll()

    def style_for(self, color: QColor, ink: str, on_accent: str, px: int) -> None:
        self.setStyleSheet(
            f"QLineEdit {{ background: transparent; border: none; border-radius: 0;"
            f" border-bottom: 2px solid {color.name()}; color: {ink}; padding: 0;"
            f" selection-background-color: {color.name()}; selection-color: {on_accent};"
            f" font-family: '{FONT_FAMILY}'; font-size: {px}px; font-weight: 600; }}"
        )

    def _commit(self) -> None:
        if self._done:
            return
        self._done = True
        self.hide()
        self.committed.emit(self.text())

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key_Escape:
            self._done = True
            self.hide()
            self.cancelled.emit()
            return
        super().keyPressEvent(event)

    def focusOutEvent(self, event) -> None:
        super().focusOutEvent(event)
        self._commit()


class OrbWidget(QWidget):
    dashboard_requested = Signal()
    settings_requested = Signal()
    chat_requested = Signal()
    menu_requested = Signal(QPoint)
    moved = Signal()
    interacted = Signal()

    def __init__(self, ctrl):
        super().__init__(None)
        self.ctrl = ctrl
        self.engine = ctrl.engine
        self.pomo = Pomo()
        self.crew = agent_mochi.Crew()  # a little mochi for every coding agent, on the rim beside Pomo
        self._pomo_on = True
        self._diam = BASE
        self._flags = None
        self._hover = 0.0
        self._inside = False
        self._hot: str | None = None
        self._pressed: str | None = None
        self._press_global: QPoint | None = None
        self._press_origin = QPoint()
        self._dragging = False
        # a click on the face opens the panel, once it's clear it isn't the start of a double-click
        self._panel_timer = QTimer(self)
        self._panel_timer.setSingleShot(True)
        self._panel_timer.timeout.connect(lambda: self.ctrl.open_panel(attached="orb"))
        self._wheel_acc = 0
        self._editing = False
        self._opacity = 1.0
        self._pulse = 0.0
        self._color = QColor()
        self._last_mode: Mode | None = None
        self._last_frame = time.monotonic()
        self._last_second = -1
        self._last_move_x = 0.0
        self._bg: QPixmap | None = None
        self._bg_key: tuple | None = None

        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setMouseTracking(True)
        self.setAcceptDrops(True)  # files dragged onto the orb open the panel's Shelf
        self.setFocusPolicy(Qt.ClickFocus)
        self.setWindowTitle("Pomo")

        self._hover_anim = self._animation(170, lambda v: self._set("_hover", float(v)))
        self._opacity_anim = self._animation(260, lambda v: self._set("_opacity", float(v)))
        self._color_anim = self._animation(450, lambda v: self._set("_color", QColor(v)))
        self._pulse_anim = self._animation(1500, lambda v: self._set("_pulse", float(v)))
        self._pulse_anim.setEasingCurve(QEasingCurve.InOutSine)
        self._pulse_anim.setStartValue(0.0)
        self._pulse_anim.setKeyValueAt(0.5, 1.0)
        self._pulse_anim.setEndValue(0.0)

        self._tip_timer = QTimer(self)
        self._tip_timer.setSingleShot(True)
        self._tip_timer.timeout.connect(self._show_tip)
        self._frames = QTimer(self)
        self._frames.setInterval(FRAME_MS)
        self._frames.timeout.connect(self._animate)

        self._edit = TimeEdit(self)
        self._edit.committed.connect(self._commit_edit)
        self._edit.cancelled.connect(self._end_edit)

        self.engine.ticked.connect(self._on_tick)
        self.engine.changed.connect(self._on_engine_changed)
        self.apply_settings()

    def _on_tick(self) -> None:
        # the digits change once a second and the ring moves well under a pixel per second
        second = math.ceil(self.engine.remaining)
        if second != self._last_second:
            self._last_second = second
            self.update()

    # ------------------------------------------------------------- setup/state
    def _animation(self, ms: int, setter) -> QVariantAnimation:
        anim = QVariantAnimation(self)
        anim.setDuration(ms)
        anim.setEasingCurve(QEasingCurve.OutCubic)
        anim.valueChanged.connect(setter)
        return anim

    def _set(self, attr: str, value) -> None:
        setattr(self, attr, value)
        self.update()

    @staticmethod
    def _run(anim: QVariantAnimation, start, end) -> None:
        anim.stop()
        anim.setStartValue(start)
        anim.setEndValue(end)
        anim.start()

    def apply_settings(self) -> None:
        s = self.ctrl.settings
        was_visible = self.isVisible()
        keep_center = self.circle_center_global() if was_visible else None
        self._diam = float(s.orb_size)
        self._pomo_on = bool(s.show_buddy)
        side = int(self._diam) + 2 * MARGIN
        flags = Qt.FramelessWindowHint | Qt.Tool | Qt.NoDropShadowWindowHint
        if s.always_on_top:
            flags |= Qt.WindowStaysOnTopHint
        if flags != self._flags:
            self._flags = flags
            self.setWindowFlags(flags)
            if was_visible:
                self.show()
        self.setFixedSize(side, side + int(self._head()) + math.ceil(max(0.0, self._below() - MARGIN)))
        if keep_center is not None:
            self.move_circle_to(keep_center)
            self.ensure_on_screen()
        self._color = self._target_color()
        self._last_mode = self.engine.mode
        self._opacity = self._target_opacity()
        self._layout_edit()
        self._sync_frames()
        self.update()

    def _target_color(self) -> QColor:
        return mode_color(self.ctrl.theme, self.ctrl.settings, self.engine.mode.value)

    def _target_opacity(self) -> float:
        s = self.ctrl.settings
        base = s.opacity / 100
        away = not self._inside and not self._editing and not self._dragging
        if s.fade_when_away and away and self.engine.state is State.RUNNING:
            return base * 0.55
        return base

    def _update_opacity(self) -> None:
        target = self._target_opacity()
        if abs(target - self._opacity) > 0.001:
            self._run(self._opacity_anim, self._opacity, target)

    def _on_engine_changed(self) -> None:
        target = self._target_color()
        if self._last_mode is not None and self.engine.mode is not self._last_mode and self.isVisible():
            self._run(self._color_anim, QColor(self._color), target)
        elif self._color_anim.state() != QVariantAnimation.Running:
            self._color = target
        self._last_mode = self.engine.mode

        waiting = self.engine.state is State.FINISHED
        if waiting and self._pulse_anim.loopCount() != -1:
            self._pulse_anim.stop()
            self._pulse_anim.setLoopCount(-1)
            self._pulse_anim.start()
        elif not waiting and self._pulse_anim.loopCount() == -1:
            self._pulse_anim.stop()
            self._pulse_anim.setLoopCount(1)
            self._pulse = 0.0
        self._update_opacity()
        self.update()

    def flash(self, loops: int = 3) -> None:
        if self._pomo_on:
            self.pomo.hop(1.6)
        if self._pulse_anim.loopCount() == -1 and self._pulse_anim.state() == QVariantAnimation.Running:
            return
        self._pulse_anim.stop()
        self._pulse_anim.setLoopCount(loops)
        self._pulse_anim.start()

    def celebrate(self, big: bool = False) -> None:
        if self._pomo_on:
            self.pomo.celebrate(big)

    def hello(self) -> None:
        if self._pomo_on:
            self.pomo.hello()

    # ------------------------------------------------------------------ Pomo
    def on_agents_changed(self) -> None:
        """Agents came, went or changed: their mochis may need frames even while Pomo is hidden."""
        self._sync_frames()
        self.update()

    def _sync_frames(self) -> None:
        if (self._pomo_on or self._crew()[0]) and self.isVisible():
            if not self._frames.isActive():
                self._last_frame = time.monotonic()
                self._frames.start()
        else:
            self._frames.stop()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self._sync_frames()

    def hideEvent(self, event) -> None:
        super().hideEvent(event)
        self._sync_frames()

    def _animate(self) -> None:
        now = time.monotonic()
        dt, self._last_frame = now - self._last_frame, now
        e = self.engine
        self.pomo.set_mood(mood_for(e.state, e.mode.is_break, self.ctrl.idle_seconds()))
        self.pomo.signal = self.ctrl.agent_signal()
        self.pomo.outfit = self.ctrl.current_outfit()
        self.pomo.listening = self.ctrl.pomo_listening()
        anchor = self._pomo_anchor()
        size = POMO_SIZE * self._k()
        cursor = QPointF(self.mapFromGlobal(QCursor.pos())) - anchor
        self.pomo.update(dt, (cursor.x() / size, cursor.y() / size))
        shown, _ = self._crew()
        self.crew.update(dt, shown)
        music = self._badges().get("music") if self.ctrl.music_playing() else None
        if any(part.kind != "note" for part in self.pomo.particles):
            self.update()  # confetti can fall anywhere over the orb
        else:
            # only Pomo's headroom changes (music notes stay in it), and the mochis on the rim: repaint that strip
            strip = (22 if shown else 14) * self._k()
            self.update(QRect(0, 0, self.width(), int(self._center().y() - self._diam / 2 + strip)))
            if music is not None:  # and the little equalizer
                center, r, _ = music
                self.update(QRectF(center.x() - r - 2, center.y() - r - 2, 2 * r + 4, 2 * r + 4).toAlignedRect())
        calm, groove = self.pomo.is_calm() or not self._pomo_on, self.pomo.is_grooving()
        if shown and not self.crew.calm(shown):  # a mochi at work: gentle frames, like Pomo swaying
            groove, calm = True, False
        if calm and music is None:
            self._frames.setInterval(CALM_FRAME_MS)
        else:
            self._frames.setInterval(GROOVE_FRAME_MS if calm or groove else FRAME_MS)

    def _pomo_anchor(self) -> QPointF:
        k = self._k()
        circle_top = self._center().y() - self._diam / 2
        return QPointF(self._center().x(), circle_top + 8 * k - POMO_SIZE * BODY_RY * k)

    def _crew(self) -> tuple[list, int]:
        """The mochis on the rim (running sessions, and a napping one for each agent without a session),
        and how many more sessions there are."""
        return agent_mochi.crew_of(self.ctrl, len(MOCHI_SEATS))

    def _mochi_places(self) -> list[tuple[object, QPointF, float]]:
        """Each shown agent's mochi on the top rim: (session, anchor, size), first to Pomo's right, then his left."""
        shown, _ = self._crew()
        k, c, R = self._k(), self._center(), self._diam / 2
        size = MOCHI_SIZE * k
        out = []
        for session, angle in zip(shown, MOCHI_SEATS):
            a = math.radians(angle)
            bottom = c.y() - R * math.cos(a) + 3 * k  # sitting just inside the rim, like Pomo
            out.append((session, QPointF(c.x() + R * math.sin(a), bottom - size * BODY_RY), size))
        return out

    def _mochi_at(self, pos: QPointF) -> str | None:
        """'mochi:<session id>' for the mochi under the pointer."""
        for session, anchor, size in self._mochi_places():
            if abs(pos.x() - anchor.x()) <= size * 0.55 and -size * 0.75 <= pos.y() - anchor.y() <= size * 0.5:
                return f"mochi:{session.id}"
        return None

    def _mochi_session(self, hot: str | None):
        if not hot or not hot.startswith("mochi:"):
            return None
        sid = hot[len("mochi:"):]
        return next((s for s in self._crew()[0] if s.id == sid), None)

    def _on_pomo(self, pos: QPointF) -> bool:
        if not self._pomo_on:
            return False
        size = POMO_SIZE * self._k()
        body = self.pomo.body_center(self._pomo_anchor(), size)
        dx, dy = (pos.x() - body.x()) / (size * 0.62), (pos.y() - body.y()) / (size * 0.62)
        return dx * dx + dy * dy <= 1.0

    # --------------------------------------------------------------- geometry
    def _k(self) -> float:
        return self._diam / BASE

    def _head(self) -> float:
        return HEAD * self._k() if self._pomo_on else 0.0

    def _below(self) -> float:
        """How far the rank medal hangs below the circle (0 when the rank isn't shown)."""
        return RANK_FOOT * self._k() if rank_shown(self.ctrl) is not None else 0.0

    def _medal_center(self) -> QPointF:
        c = self._center()
        return QPointF(c.x(), c.y() + self._diam / 2 + (ARC_GAP + ARC_W / 2) * self._k())

    def _center(self) -> QPointF:
        return QPointF(self.width() / 2, MARGIN + self._head() + self._diam / 2)

    def circle_center_global(self) -> QPoint:
        return self.mapToGlobal(self._center().toPoint())

    def circle_rect_global(self) -> QRect:
        d = int(self._diam)
        return QRect(self.mapToGlobal(QPoint(MARGIN, MARGIN + int(self._head()))), QSize(d, d))

    def anchor_rect_global(self) -> QRect:
        return self.circle_rect_global()

    def whisper_anchor(self) -> QRect:
        """Where Pomo's cheer bubble points: Pomo on top of the orb (hats included)."""
        size = POMO_SIZE * self._k()
        body = self.pomo.body_center(self._pomo_anchor(), size)
        local = QRectF(body.x() - size / 2, body.y() - size * 0.9, size, size * 1.3).toRect()
        return QRect(self.mapToGlobal(local.topLeft()), local.size())

    def move_circle_to(self, center: QPoint) -> None:
        local = self._center().toPoint()
        self.move(center.x() - local.x(), center.y() - local.y())

    def _in_circle(self, pos: QPointF) -> bool:
        return QLineF(pos, self._center()).length() <= self._diam / 2

    def _time_rect(self) -> QRectF:
        c, k = self._center(), self._k()
        return QRectF(c.x() - 64 * k, c.y() - 27 * k, 128 * k, 48 * k)

    def _gaming(self) -> bool:
        gaming = getattr(self.ctrl, "gaming", None)
        return gaming is not None and gaming.active

    def _button_geometry(self) -> dict[str, tuple[QPointF, float]]:
        c, k = self._center(), self._k()
        if self._gaming():  # no timer while you play: only the top row
            return {
                "dashboard": (QPointF(c.x() - 50 * k, c.y() - 55 * k), 10.5 * k),
                "chat": (QPointF(c.x() - 25 * k, c.y() - 55 * k), 10.5 * k),
                "notes": (QPointF(c.x(), c.y() - 55 * k), 10.5 * k),
                "style": (QPointF(c.x() + 25 * k, c.y() - 55 * k), 10.5 * k),
                "settings": (QPointF(c.x() + 50 * k, c.y() - 55 * k), 10.5 * k),
            }
        return {
            "dashboard": (QPointF(c.x() - 50 * k, c.y() - 55 * k), 10.5 * k),
            "chat": (QPointF(c.x() - 25 * k, c.y() - 55 * k), 10.5 * k),
            "notes": (QPointF(c.x(), c.y() - 55 * k), 10.5 * k),
            "style": (QPointF(c.x() + 25 * k, c.y() - 55 * k), 10.5 * k),
            "settings": (QPointF(c.x() + 50 * k, c.y() - 55 * k), 10.5 * k),
            "reset": (QPointF(c.x() - 40 * k, c.y() + 40 * k), 14 * k),
            "toggle": (QPointF(c.x(), c.y() + 40 * k), 19 * k),
            "skip": (QPointF(c.x() + 40 * k, c.y() + 40 * k), 14 * k),
        }

    def _badges(self) -> dict[str, tuple[QPointF, float, float]]:
        """Toys beside Pomo: name -> (center, radius, visibility 0..1).

        The treat (feed) shows whenever he has treats; the petal (play) shows on hover and during breaks.
        """
        out = {}
        if self.ctrl.settings.music_controls and getattr(self.ctrl, "track", None) is not None:
            # what's playing: a badge on the upper-left rim, opening the mini player
            c, r = self._center(), 0.21 * POMO_SIZE * self._k()
            d = (self._diam / 2 + r * 0.3) / math.sqrt(2)
            out["music"] = (QPointF(c.x() - d, c.y() - d), r, 1.0)
        # focus sounds: on the upper-right rim, while one is picked or when you hover
        c, r = self._center(), 0.21 * POMO_SIZE * self._k()
        d = (self._diam / 2 + r * 0.3) / math.sqrt(2)
        seen = 1.0 if self.ctrl.settings.focus_sound != "off" else self._hover
        if seen > 0.05:
            out["sounds"] = (QPointF(c.x() + d, c.y() - d), r, seen)
        # Ultra focus: on the lower-left rim (or the left, when the rank's arc runs along the bottom),
        # while it's on or when you hover
        ranked = rank_shown(self.ctrl) is not None
        seen = 1.0 if self.ctrl.settings.ultra_on else self._hover
        if seen > 0.05:
            out["ultra"] = (QPointF(c.x() - self._diam / 2 - r * 0.3, c.y()) if ranked else QPointF(c.x() - d, c.y() + d),
                            r, seen)
        # sticky notes: on the lower-right rim (or the right, when the rank's arc runs along the bottom), on hover
        if self._hover > 0.05:
            out["sticky"] = (QPointF(c.x() + self._diam / 2 + r * 0.3, c.y()) if ranked else QPointF(c.x() + d, c.y() + d),
                             r, self._hover)
        if ranked:  # your habit rank: the medal hanging from the bottom of the timer
            out["rank"] = (self._medal_center(), MEDAL_R * self._k(), 1.0)
        if not self._pomo_on:
            return out
        anchor, size = self._pomo_anchor(), POMO_SIZE * self._k()
        y, r = anchor.y() + 0.2 * size, 0.2 * size
        if self.ctrl.settings.treats > 0:
            out["feed"] = (QPointF(anchor.x() - 0.84 * size, y), r, max(0.8, self._hover))
        play = 1.0 if self.engine.mode.is_break else self._hover
        if play > 0.05:
            out["play"] = (QPointF(anchor.x() + 0.84 * size, y), r, play)
        return out

    def _button_at(self, pos: QPointF) -> str | None:
        if self._editing:
            return None
        slack = 3 * self._k()
        for name, (center, r, seen) in self._badges().items():
            if seen > 0.5 and QLineF(pos, center).length() <= r + slack:
                return name
        if self._hover < 0.5:
            return None
        for name, (center, r) in self._button_geometry().items():
            if QLineF(pos, center).length() <= r + slack:
                return name
        return None

    # -------------------------------------------------------------- placement
    def place(self) -> None:
        s = self.ctrl.settings
        center = None
        if s.orb_cx is not None and s.orb_cy is not None:
            center = QPoint(s.orb_cx, s.orb_cy)
        elif s.orb_x is not None and s.orb_y is not None:
            # settings from 1.0 stored the window's top-left corner
            half = MARGIN + int(self._diam) // 2
            center = QPoint(s.orb_x + half, s.orb_y + half)
        if center is not None and QGuiApplication.screenAt(center) is not None:
            self.move_circle_to(center)
            self.ensure_on_screen()
            return
        self.move_to_corner()

    def move_to_corner(self) -> None:
        geo = QGuiApplication.primaryScreen().availableGeometry()
        d, h = int(self._diam), int(self._head() + self._below())
        self.move(geo.right() + 1 - EDGE_GAP - d - MARGIN, geo.bottom() + 1 - EDGE_GAP - d - h - MARGIN)

    def ensure_on_screen(self) -> None:
        self.move(self._clamp(self.pos(), snap=False))

    def _clamp(self, top_left: QPoint, snap: bool) -> QPoint:
        # the visible block is Pomo's headroom plus the circle, plus the rank medal hanging below it
        bw, bh = int(self._diam), int(self._diam + self._head() + self._below())
        left, top = top_left.x() + MARGIN, top_left.y() + MARGIN
        center = QPoint(left + bw // 2, top + bh // 2)
        screen = QGuiApplication.screenAt(center) or QGuiApplication.screenAt(QCursor.pos()) or QGuiApplication.primaryScreen()
        geo = screen.availableGeometry()
        right_edge, bottom_edge = geo.right() + 1, geo.bottom() + 1
        if snap:
            if abs(left - geo.left()) < SNAP + EDGE_GAP:
                left = geo.left() + EDGE_GAP
            elif abs(right_edge - (left + bw)) < SNAP + EDGE_GAP:
                left = right_edge - EDGE_GAP - bw
            if abs(top - geo.top()) < SNAP + EDGE_GAP:
                top = geo.top() + EDGE_GAP
            elif abs(bottom_edge - (top + bh)) < SNAP + EDGE_GAP:
                top = bottom_edge - EDGE_GAP - bh
        left = max(geo.left(), min(left, right_edge - bw))
        top = max(geo.top(), min(top, bottom_edge - bh))
        return QPoint(left - MARGIN, top - MARGIN)

    # --------------------------------------------------------------- painting
    def _background(self) -> QPixmap:
        """Drop shadow and face, rendered once per size/theme/scale: gradients are costly per frame."""
        t = self.ctrl.theme
        dpr = self.devicePixelRatioF()
        key = (self.width(), self.height(), t.key, dpr)
        if self._bg is not None and self._bg_key == key:
            return self._bg
        pm = QPixmap(round(self.width() * dpr), round(self.height() * dpr))
        pm.setDevicePixelRatio(dpr)
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.Antialiasing)
        k, c, R = self._k(), self._center(), self._diam / 2

        offset = QPointF(0, 3 * k)
        sr = R + MARGIN - 3 * k - 1
        shadow = QRadialGradient(c + offset, sr)
        shadow.setColorAt(0.0, t.shadow(t.shadow_alpha))
        shadow.setColorAt(R / sr * 0.94, t.shadow(t.shadow_alpha))
        shadow.setColorAt(1.0, t.shadow(0))
        p.setPen(Qt.NoPen)
        p.setBrush(shadow)
        p.drawEllipse(c + offset, sr, sr)

        face = QColor(t.orb_face)
        sheen = QRadialGradient(QPointF(c.x(), c.y() - R * 0.65), R * 1.7)
        sheen.setColorAt(0.0, face.lighter(125) if t.dark else QColor("#ffffff"))
        sheen.setColorAt(1.0, face if t.dark else face.darker(103))
        p.setBrush(sheen)
        p.setPen(QPen(QColor(t.orb_edge), 1))
        p.drawEllipse(c, R - 0.5, R - 0.5)
        p.end()
        self._bg, self._bg_key = pm, key
        return pm

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing)
        p.setOpacity(self._opacity)
        t = self.ctrl.theme
        e = self.engine
        k = self._k()
        c = self._center()
        R = self._diam / 2
        accent = QColor(self._color)
        # Pomo's frames repaint only the strip above the circle; skip what lies below it
        reaches_face = event.rect().bottom() >= c.y() - 66 * k

        p.drawPixmap(0, 0, self._background())

        # attention glow around the face when a session ends
        if self._pulse > 0.01:
            hr = R + MARGIN - 1
            halo = QRadialGradient(c, hr)
            glow = QColor(accent)
            glow.setAlphaF(0.55 * self._pulse)
            clear = QColor(accent)
            clear.setAlpha(0)
            halo.setColorAt(0.0, clear)
            halo.setColorAt((R - 1) / hr, clear)
            halo.setColorAt(R / hr, glow)
            halo.setColorAt(1.0, clear)
            p.setPen(Qt.NoPen)
            p.setBrush(halo)
            p.drawEllipse(c, hr, hr)

        # progress ring: the colored arc is the time left, draining clockwise
        ring_w = 7 * k
        rr = R - 13 * k
        ring = QRectF(c.x() - rr, c.y() - rr, 2 * rr, 2 * rr)
        track = QColor(accent)
        track.setAlpha(48 if t.dark else 42)
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(track, ring_w, Qt.SolidLine, Qt.FlatCap))
        p.drawEllipse(ring)
        gaming = self._gaming()
        if gaming:  # the ring shows how busy the GPU is
            from .gaming import ring_fraction

            frac = ring_fraction(self.ctrl.gaming.reading)
        else:
            frac = e.fraction_left
        if frac > 0.0005:
            start = 90 - (1 - frac) * 360
            p.setPen(QPen(accent, ring_w, Qt.SolidLine, Qt.RoundCap))
            p.drawArc(ring, round(start * 16), round(-frac * 360 * 16))
            if e.state in (State.RUNNING, State.PAUSED) and not gaming:
                a = math.radians(start)
                head = QPointF(c.x() + rr * math.cos(a), c.y() - rr * math.sin(a))
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(255, 255, 255, 235))
                p.drawEllipse(head, ring_w * 0.24, ring_w * 0.24)

        if reaches_face:
            standing = rank_shown(self.ctrl)
            if standing is not None:  # your habit rank: 40% of a ring, just outside the face
                ra = R + (ARC_GAP + ARC_W / 2) * k
                medals.paint_arc(p, QRectF(c.x() - ra, c.y() - ra, 2 * ra, 2 * ra), 270 - ARC_SPAN / 2, ARC_SPAN,
                                 ARC_W * k, standing, t.dark, QColor(t.danger))
        if reaches_face and gaming:
            from .gaming import paint_orb_face

            paint_orb_face(p, c, k, t, self.ctrl.gaming.reading, FONT_FAMILY, accent,
                           label_opacity=self._opacity * (1.0 - self._hover))
            if self._hover > 0.01:
                p.setOpacity(self._opacity * self._hover)
                self._paint_controls(p, k, accent)
        elif reaches_face:
            self._paint_label(p, c, k, accent)
            if not self._editing:
                self._paint_time(p, k)
            info = 1.0 - self._hover
            if info > 0.01:
                p.setOpacity(self._opacity * info)
                self._paint_info(p, c, k)
            if self._hover > 0.01:
                p.setOpacity(self._opacity * self._hover)
                self._paint_controls(p, k, accent)
        p.setOpacity(self._opacity)
        if self._pomo_on:
            self.pomo.paint(p, self._pomo_anchor(), POMO_SIZE * k)
        for session, anchor, size in self._mochi_places():
            self.crew.paint(p, session, anchor, size)
        self._paint_badges(p, k)
        p.end()

    def _paint_badges(self, p: QPainter, k: float) -> None:
        t = self.ctrl.theme
        for name, (center, r, seen) in self._badges().items():
            p.setOpacity(self._opacity * seen)
            if name == "rank":
                standing = rank_shown(self.ctrl)
                if name == self._hot:  # a soft glow says it opens your habits
                    glow = QColor(medals.color(standing.rank.medal))
                    glow.setAlpha(90)
                    p.setPen(Qt.NoPen)
                    p.setBrush(glow)
                    p.drawEllipse(center, r * 1.35, r * 1.35)
                medals.paint_cached(p, center, r, standing.rank, self.devicePixelRatioF())
                continue
            p.setPen(QPen(QColor(t.orb_edge), 1))
            p.setBrush(QColor(t.hover if name == self._hot else t.orb_face))
            p.drawEllipse(center, r, r)
            if name == "music":
                if self.ctrl.music_playing():
                    draw_equalizer(p, center, r * 1.15, QColor(t.ink_2), time.monotonic())
                else:
                    draw_glyph(p, "note", center, r * 1.25, QColor(t.ink_2))
                continue
            if name == "ultra":
                on = self.ctrl.settings.ultra_on
                if on:
                    p.setBrush(Qt.NoBrush)
                    p.setPen(QPen(QColor("#f2a51b"), 1.6))
                    p.drawEllipse(center, r, r)
                draw_glyph(p, "bolt_on" if on else "bolt", center, r * 1.3, QColor(t.ink_2))
                continue
            if name == "sounds":
                if self.ctrl.settings.focus_sound != "off":
                    p.setBrush(Qt.NoBrush)
                    p.setPen(QPen(QColor(t.focus), 1.6))
                    p.drawEllipse(center, r, r)
                draw_glyph(p, "headphones", center, r * 1.15, QColor(t.ink_2))
                continue
            if name == "sticky":
                draw_glyph(p, "sticky", center, r * 1.2, QColor(t.ink_2))
                continue
            draw_glyph(p, "dango" if name == "feed" else "petal", center, r * 1.35, QColor(t.ink_2))
            if name == "feed" and self.ctrl.settings.treats > 1:
                p.setFont(self._font(8.5 * k, QFont.DemiBold))
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(t.short))
                dot = QPointF(center.x() + r * 0.75, center.y() - r * 0.75)
                p.drawEllipse(dot, r * 0.55, r * 0.55)
                p.setPen(QColor(t.on_accent))
                p.drawText(QRectF(dot.x() - r, dot.y() - r, 2 * r, 2 * r), Qt.AlignCenter, str(self.ctrl.settings.treats))
        p.setOpacity(self._opacity)

    def _font(self, px: float, weight=QFont.Normal, spacing: float = 0.0) -> QFont:
        f = QFont(FONT_FAMILY)
        f.setPixelSize(max(8, round(px)))
        f.setWeight(weight)
        if spacing:
            f.setLetterSpacing(QFont.AbsoluteSpacing, spacing)
        return f

    def _paint_label(self, p: QPainter, c: QPointF, k: float, accent: QColor) -> None:
        t = self.ctrl.theme
        label = "PAUSED" if self.engine.state is State.PAUSED else self.ctrl.mode_label().upper()
        f = self._font(10.5 * k, QFont.DemiBold, 1.3 * k)
        fm = QFontMetricsF(f)
        tw = fm.horizontalAdvance(label) - 1.3 * k
        dot_r, gap = 3 * k, 6 * k
        x0 = c.x() - (2 * dot_r + gap + tw) / 2
        y = c.y() - 38 * k
        p.setPen(Qt.NoPen)
        p.setBrush(self.ctrl.mode_dot() or accent)
        p.drawEllipse(QPointF(x0 + dot_r, y), dot_r, dot_r)
        p.setFont(f)
        p.setPen(QColor(t.ink_2))
        p.drawText(QRectF(x0 + 2 * dot_r + gap, y - fm.height() / 2, tw + 8 * k, fm.height()),
                   Qt.AlignLeft | Qt.AlignVCenter, label)

    def _paint_time(self, p: QPainter, k: float) -> None:
        t = self.ctrl.theme
        text = fmt_clock(self.engine.remaining)
        p.setFont(self._font((40 if len(text) <= 5 else 31) * k, QFont.DemiBold))
        p.setPen(QColor(t.ink_2 if self.engine.state is State.PAUSED else t.ink))
        p.drawText(self._time_rect(), Qt.AlignCenter, text)

    def _paint_info(self, p: QPainter, c: QPointF, k: float) -> None:
        t, s, e = self.ctrl.theme, self.ctrl.settings, self.engine
        focus = mode_color(t, s, "focus")
        # one dot per focus session in the cycle before the long break
        n = e.cycle_length
        done = min(e.cycle_index, n)
        y = c.y() + 26 * k
        if n <= 8:
            r, step = 3.2 * k, 11 * k
            x0 = c.x() - (n - 1) * step / 2
            current = e.mode is Mode.FOCUS and e.state in (State.RUNNING, State.PAUSED)
            for i in range(n):
                center = QPointF(x0 + i * step, y)
                if i < done:
                    p.setPen(Qt.NoPen)
                    p.setBrush(focus)
                elif i == done and current:
                    p.setPen(QPen(focus, 1.4 * k))
                    p.setBrush(Qt.NoBrush)
                else:
                    ring = QColor(t.muted)
                    ring.setAlpha(150)
                    p.setPen(QPen(ring, 1.2 * k))
                    p.setBrush(Qt.NoBrush)
                p.drawEllipse(center, r, r)
        else:
            p.setFont(self._font(10.5 * k))
            p.setPen(QColor(t.ink_2))
            p.drawText(QRectF(c.x() - 60 * k, y - 8 * k, 120 * k, 16 * k), Qt.AlignCenter, f"Cycle {done}/{n}")

        count, goal = self.ctrl.today_count, s.daily_goal
        met = count >= goal
        p.setFont(self._font(11 * k, QFont.DemiBold if met else QFont.Normal))
        p.setPen(QColor(t.success if met else t.ink_2))
        text = f"✓ {count}/{goal} today" if met else f"{count}/{goal} today"
        p.drawText(QRectF(c.x() - 60 * k, c.y() + 35 * k, 120 * k, 16 * k), Qt.AlignCenter, text)

        if s.show_task and e.task:
            f = self._font(10.5 * k)
            p.setFont(f)
            p.setPen(QColor(t.muted))
            elided = QFontMetricsF(f).elidedText(e.task, Qt.ElideRight, 88 * k)
            p.drawText(QRectF(c.x() - 50 * k, c.y() + 51 * k, 100 * k, 15 * k), Qt.AlignCenter, elided)

    def _paint_controls(self, p: QPainter, k: float, accent: QColor) -> None:
        t, e = self.ctrl.theme, self.engine
        glyphs = {"reset": "reset", "skip": "skip", "dashboard": "chart", "chat": "chat", "settings": "gear",
                  "style": "island", "notes": "notes"}
        for name, (center, r) in self._button_geometry().items():
            hot = name == self._hot
            if name == "toggle":
                p.setPen(Qt.NoPen)
                p.setBrush(accent.lighter(112) if hot else accent)
                p.drawEllipse(center, r, r)
                running = e.state is State.RUNNING
                nudge = QPointF(0 if running else 1.5 * k, 0)
                draw_glyph(p, "pause" if running else "play", center + nudge, r * 1.05, QColor(t.on_accent))
                continue
            if hot:
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(t.hover))
                p.drawEllipse(center, r, r)
            draw_glyph(p, glyphs[name], center, r * 1.2, QColor(t.ink if hot else t.ink_2))

    # ------------------------------------------------------------------ input
    def _set_inside(self, inside: bool) -> None:
        if inside == self._inside:
            return
        self._inside = inside
        self._run(self._hover_anim, self._hover, 1.0 if inside else 0.0)
        if not inside:
            self._set_hot(None)
        self._update_opacity()

    def _set_hot(self, name: str | None) -> None:
        if name == self._hot:
            return
        self._hot = name
        QToolTip.hideText()
        if name:
            self._tip_timer.start(900 if name in ("time", "pomo") else 500)
        else:
            self._tip_timer.stop()
        self.setCursor(Qt.PointingHandCursor if name and name != "time" else Qt.ArrowCursor)
        self.update()

    def _show_tip(self) -> None:
        name = self._hot
        if not name:
            return
        if name == "toggle":
            text = "Pause  (Space)" if self.engine.is_running else "Start  (Space)"
        elif name == "skip":
            text = f"Skip to {self.engine.skip_target().label.lower()}  (S)"
        elif name == "music":
            text = now_playing_tip(self.ctrl) + "\nClick for the music controls"
        elif name == "sounds":
            from .island import sounds_tip

            text = sounds_tip(self.ctrl.settings)
        elif name == "rank":
            standing = rank_shown(self.ctrl)
            text = habits.tip(standing) if standing is not None else ""
        elif self._mochi_session(name) is not None:
            text = agent_mochi.tip(self._mochi_session(name)) + "\nClick for your agents"
        elif name == "pomo" and self.ctrl.agents.sessions:
            lines = [f"{a.project}: {a.status_text}" + (f" · {a.activity}" if a.status == "working" else "")
                     for a in self.ctrl.agents.live_sessions()[:5]]
            text = "Pomo is keeping an eye on your agents:\n" + "\n".join(lines)
        else:
            text = TIPS.get(name, "")
        QToolTip.showText(QCursor.pos(), text, self)

    def _hit(self, pos: QPointF) -> bool:
        if self._in_circle(pos) or self._on_pomo(pos) or self._mochi_at(pos):
            return True
        return any(seen > 0.5 and QLineF(pos, center).length() <= r
                   for center, r, seen in self._badges().values())

    def enterEvent(self, event) -> None:
        self._set_inside(self._hit(event.position()))
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        if not self._dragging:
            self._set_inside(False)
        super().leaveEvent(event)

    def mousePressEvent(self, event) -> None:
        pos = event.position()
        if not self._hit(pos):
            event.ignore()
            return
        if event.button() == Qt.LeftButton:
            self._pressed = self._button_at(pos) or self._mochi_at(pos) or ("pomo" if self._on_pomo(pos) else None)
            self._press_global = event.globalPosition().toPoint()
            self._press_origin = self.pos()
            self._dragging = False
        elif event.button() == Qt.RightButton:
            QToolTip.hideText()
            self.interacted.emit()
            self.menu_requested.emit(event.globalPosition().toPoint())

    def mouseMoveEvent(self, event) -> None:
        pos = event.position()
        if self._press_global is not None and event.buttons() & Qt.LeftButton:
            delta = event.globalPosition().toPoint() - self._press_global
            if not self._dragging and delta.manhattanLength() > 5:
                self._dragging = True
                self._pressed = None
                QToolTip.hideText()
                self.setCursor(Qt.ClosedHandCursor)
            if self._dragging:
                self.move(self._clamp(self._press_origin + delta, snap=True))
            return
        self._set_inside(self._hit(pos))
        if not self._inside:
            return
        hot = self._button_at(pos) or self._mochi_at(pos)
        if hot is None and self._on_pomo(pos):
            hot = "pomo"
            # rubbing back and forth over him pets him
            dx = pos.x() - self._last_move_x
            if abs(dx) > 2:
                self.pomo.rub(1 if dx > 0 else -1)
        elif hot is None and self._time_rect().contains(pos) and not self._editing:
            hot = "time"
        self._last_move_x = pos.x()
        self._set_hot(hot)

    def mouseReleaseEvent(self, event) -> None:
        if event.button() != Qt.LeftButton:
            return
        pos = event.position()
        if self._dragging:
            self._dragging = False
            self.setCursor(Qt.ArrowCursor)
            self._set_inside(self._hit(pos))
            self.moved.emit()
        elif self._pressed == "pomo" and self._on_pomo(pos):
            self._poke_at = pos
            self._trigger("pomo")
        elif self._pressed and self._pressed.startswith("mochi:"):
            if self._pressed == self._mochi_at(pos):  # it jumps, and your agents open in the panel
                self.interacted.emit()
                self.crew.hop(self._pressed[len("mochi:"):])
                if agent_mochi.needs_connecting(self._mochi_session(self._pressed)) and hasattr(self.ctrl,
                                                                                               "open_settings"):
                    self.ctrl.open_settings("Agents")
                else:
                    self.ctrl.open_panel(tab="agents", attached="orb")
        elif self._pressed and self._pressed == self._button_at(pos):
            self._trigger(self._pressed)
        elif (self._pressed is None and self._press_global is not None and self._in_circle(pos)
              and self.ctrl.settings.panel_on and not self._editing):
            from PySide6.QtWidgets import QApplication

            self._panel_timer.start(QApplication.doubleClickInterval())
        self._pressed = None
        self._press_global = None

    def mouseDoubleClickEvent(self, event) -> None:
        if event.button() != Qt.LeftButton:
            return
        self._panel_timer.stop()  # a double-click, not a click: no panel
        pos = event.position()
        if self._button_at(pos) is not None:
            # the second click of a fast double-click still counts as a click
            self.mousePressEvent(event)
        elif self._on_pomo(pos):
            self.pomo.twirl()
            self.interacted.emit()
        elif self._time_rect().contains(pos):
            self.begin_edit()

    def dragEnterEvent(self, event) -> None:
        """Files dragged onto the orb: the panel opens beside it on the Shelf, ready for them."""
        if self.ctrl.settings.panel_on and event.mimeData() is not None and event.mimeData().hasUrls():
            self.ctrl.open_panel(tab="shelf", attached="orb")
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
        if self._editing:
            return
        delta = event.angleDelta().y() or event.angleDelta().x()
        self._wheel_acc += delta
        steps = int(self._wheel_acc / 120)
        if steps:
            self._wheel_acc -= steps * 120
            big = event.modifiers() & (Qt.ShiftModifier | Qt.ControlModifier)
            self.engine.adjust(steps * (300 if big else 60))
            self.interacted.emit()

    def keyPressEvent(self, event) -> None:
        key = event.key()
        actions = {
            Qt.Key_Space: self.engine.toggle,
            Qt.Key_R: self.engine.reset,
            Qt.Key_S: self.engine.skip,
            Qt.Key_D: self.dashboard_requested.emit,
            Qt.Key_E: self.begin_edit,
            Qt.Key_Return: self.begin_edit,
            Qt.Key_Enter: self.begin_edit,
            Qt.Key_Up: lambda: self.engine.adjust(60),
            Qt.Key_Down: lambda: self.engine.adjust(-60),
        }
        if key in actions:
            actions[key]()
            self.interacted.emit()
        else:
            super().keyPressEvent(event)

    def _trigger(self, name: str) -> None:
        self.interacted.emit()
        if name == "pomo":
            pos, self._poke_at = getattr(self, "_poke_at", None), None
            if pos is not None and self._pomo_on:
                anchor, size = self._pomo_anchor(), POMO_SIZE * self._k()
                self.pomo.poke(((pos.x() - anchor.x()) / size, (pos.y() - anchor.y()) / size))
            else:
                self.pomo.poke()
        elif name == "toggle":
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
        elif name == "sticky":
            self.ctrl.sticky_button(QCursor.pos())
        elif name == "settings":
            self.settings_requested.emit()
        elif name == "style":
            self.ctrl.set_display_mode("island")
        elif name == "feed":
            self.ctrl.feed_pomo()
        elif name == "play":
            self.ctrl.open_game()
        elif name == "music":
            self.ctrl.open_music_card()
        elif name == "sounds":
            self.ctrl.open_sounds_menu(QCursor.pos())
        elif name == "ultra":
            self.ctrl.toggle_ultra()
        elif name == "rank":
            self.ctrl.open_habits()

    # ------------------------------------------------------------ inline edit
    def _layout_edit(self) -> None:
        k = self._k()
        t = self.ctrl.theme
        self._edit.setGeometry(self._time_rect().adjusted(6 * k, 4 * k, -6 * k, -4 * k).toRect())
        self._edit.style_for(self._color, t.ink, t.on_accent, round(32 * k))

    def begin_edit(self) -> None:
        if self._editing:
            return
        self._editing = True
        self._set_hot(None)
        QToolTip.hideText()
        self._layout_edit()
        self.raise_()
        self.activateWindow()
        self._edit.begin(fmt_clock(self.engine.remaining))
        self._update_opacity()
        self.update()

    def _commit_edit(self, text: str) -> None:
        self._end_edit()
        if apply_typed_time(self.ctrl, text):
            self.interacted.emit()

    def _end_edit(self) -> None:
        self._editing = False
        self._update_opacity()
        self.update()
