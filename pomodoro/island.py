"""Top-of-screen island: the timer as a soft pill hanging from the top edge.

Three sizes, blended by two animated values:
  presence  0 = a thin sliver (no timer running), 1 = a compact pill (time + mini Pomo)
  expand    0 = as above, 1 = the full panel with Pomo, controls and progress
Hovering springs it open; it tucks away again shortly after the pointer leaves.
The window itself never moves or resizes (that flickers); only the painted pill
changes, and Windows passes clicks through its fully transparent pixels.
"""
from __future__ import annotations

import math
import time

from PySide6.QtCore import QEasingCurve, QLineF, QPoint, QPointF, QRect, QRectF, QSize, Qt, QTimer, QVariantAnimation, Signal
from PySide6.QtGui import QColor, QCursor, QFont, QFontMetricsF, QGuiApplication, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QToolTip, QWidget

from . import agent_mochi, habits, medals
from .engine import State
from .icons import draw_glyph
from .music_card import now_playing_tip, paint_cover, songs_left_text
from .orb import ARC_SPAN, TimeEdit, apply_typed_time, rank_shown
from .pomo import Pomo, mood_for
from .stats import fmt_clock
from .theme import FONT_FAMILY, mode_color


SLIVER = (110.0, 8.0, 4.0)       # width, height, bottom corner radius
COMPACT = (212.0, 38.0, 19.0)
GAMING = (352.0, 38.0, 19.0)     # the pill in gaming mode: wide enough for FPS, GPU and CPU
PANEL_OPEN_DELAY_MS = 260        # a moment's rest on the pill before the panel drops down (not just passing by)
EXPANDED = (392.0, 136.0, 28.0)
RANK_H = 40.0                    # the habit rank row of the open island, while you track habits
MUSIC_H = 46.0                   # the now-playing row the open island grows while music plays or is paused
FLARE = 10.0                     # concave shoulders where the pill meets the screen edge
PAD = 30                         # room for spring overshoot and the shadow
FRAME_MS = 33                    # while Pomo moves
CALM_FRAME_MS = 125              # while he only breathes
GROOVE_FRAME_MS = 50             # while he only sways to music
MOCHI_MAX = 4                    # agents' mochis on the pill (the rest show as "+2")
MOCHI_STEP = 21.0                # each mochi widens the pill this much...
MOCHI_SIZE = 17.0
MOCHI_X = 48.0                   # ...and the first sits here, right after Pomo
MORE_W = 16.0                    # room for the "+2"
OPEN_DELAY_MS = 120
CLOSE_DELAY_MS = 450
PIN_AFTER_SESSION = 5.0

TIPS = {
    "reset": "Reset  (R)",
    "dashboard": "Dashboard",
    "chat": "Ask Pomo",
    "notes": "Notes",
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


class IslandWidget(QWidget):
    dashboard_requested = Signal()
    settings_requested = Signal()
    chat_requested = Signal()
    menu_requested = Signal(QPoint)
    moved = Signal()  # unused; keeps the same interface as the orb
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
        self._crew_w = 0.0  # how much wider the pill is for the agents' mochis
        self.crew = agent_mochi.Crew()
        self._hover = False
        self._menu_open = False
        self._editing = False
        self._pinned_until = 0.0
        self._hot: str | None = None
        self._pressed: str | None = None
        self._wheel_acc = 0
        self._last_frame = time.monotonic()
        self._last_second = -1
        self._last_move_x = 0.0

        self.setWindowFlags(Qt.FramelessWindowHint | Qt.Tool | Qt.WindowStaysOnTopHint | Qt.NoDropShadowWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setMouseTracking(True)
        self.setAcceptDrops(True)
        self.setWindowTitle("Pomo island")
        ew, eh, _ = EXPANDED
        self.setFixedSize(int(ew * 1.08 + 2 * (FLARE + PAD)), int((eh + RANK_H + MUSIC_H) * 1.1 + PAD))

        self._presence_anim = self._animation(lambda v: self._set("_presence", float(v)))
        self._expand_anim = self._animation(lambda v: self._set("_expand", float(v)))
        self._music_anim = self._animation(lambda v: self._set("_music", float(v)))
        self._crew_anim = self._animation(lambda v: self._set("_crew_w", float(v)))
        self._open_timer = self._single_shot(OPEN_DELAY_MS, lambda: self._set_hover(True))
        self._close_timer = self._single_shot(CLOSE_DELAY_MS, lambda: self._set_hover(False))
        self._tip_timer = self._single_shot(600, self._show_tip)
        self._frames = QTimer(self)
        self._frames.setInterval(FRAME_MS)
        self._frames.timeout.connect(self._animate)

        self._edit = TimeEdit(self)
        self._edit.committed.connect(self._commit_edit)
        self._edit.cancelled.connect(self._end_edit)

        self.engine.ticked.connect(self._on_tick)
        self.engine.changed.connect(self._update_targets)
        self.apply_settings()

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

    def pill_rect_global(self) -> QRect:
        """The compact pill, in screen coordinates: the panel drops down from here."""
        p, _ = self._presence, self._expand
        bw, bh, _br = (_lerp(a, b, p) for a, b in zip(SLIVER, GAMING if self._gaming() else COMPACT))
        bw += self._crew_w * p
        local = QRectF((self.width() - bw) / 2, 0.0, bw, max(bh, 12.0)).toRect()
        return QRect(self.mapToGlobal(local.topLeft()), local.size())

    def place(self) -> None:
        geo = QGuiApplication.primaryScreen().availableGeometry()
        self.move(geo.center().x() - self.width() // 2 + 1, geo.top())

    def ensure_on_screen(self) -> None:
        self.place()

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
        expand = 1.0 if (self._hover or self._menu_open or self._editing or approval_waiting
                         or time.monotonic() < self._pinned_until) else 0.0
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

    def _mochi_places(self) -> list[tuple[object, QPointF, float]]:
        """Each shown agent's mochi: (session, anchor, size), on the pill or on the open island's agent line."""
        shown, _ = self._crew()
        if not shown:
            return []
        if self._expand < 0.5 and not self._gaming():
            rect, _ = self._pill()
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
        if hover and self.ctrl.settings.panel_on and not self._editing:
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
                    or self._expand_anim.state() == QVariantAnimation.Running)
        calm = True
        if self._pomo_on:
            e = self.engine
            self.pomo.set_mood(mood_for(e.state, e.mode.is_break, self.ctrl.idle_seconds()))
            self.pomo.signal = self.ctrl.agent_signal()
            self.pomo.outfit = self.ctrl.current_outfit()
            self.pomo.listening = self.ctrl.pomo_listening()
            anchor, size = self._pomo_place()
            cursor = QPointF(self.mapFromGlobal(QCursor.pos())) - anchor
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
    def _pill(self) -> tuple[QRectF, float]:
        p, e = self._presence, self._expand
        bw, bh, br = (_lerp(a, b, p) for a, b in zip(SLIVER, GAMING if self._gaming() else COMPACT))
        bw += self._crew_w * p
        ew, _, er = EXPANDED
        w, h, r = _lerp(bw, ew, e), _lerp(bh, self._expanded_h(), e), _lerp(br, er, e)
        return QRectF((self.width() - w) / 2, 0.0, w, h), r

    def _expanded_h(self) -> float:
        return self._music_top() + MUSIC_H * max(0.0, self._music)

    def _rank_h(self) -> float:
        return RANK_H if rank_shown(self.ctrl) is not None else 0.0

    def _music_top(self) -> float:
        """Where the now-playing row starts in the open island: below the rank row, if there is one."""
        return EXPANDED[1] + self._rank_h()

    def _rank_rect(self) -> QRectF:
        r = self._expanded_rect()
        return QRectF(r.left() + 14, r.top() + EXPANDED[1] - 2, r.width() - 28, RANK_H - 2)

    def _expanded_rect(self) -> QRectF:
        ew = EXPANDED[0]
        return QRectF((self.width() - ew) / 2, 0.0, ew, self._expanded_h())

    def anchor_rect_global(self) -> QRect:
        r = self._expanded_rect().toRect()
        return QRect(self.mapToGlobal(r.topLeft()), r.size())

    def whisper_anchor(self) -> QRect:
        """Where Pomo's cheer bubble points: his spot on the pill, down to the pill's bottom edge."""
        rect, _ = self._pill()
        anchor, size = self._pomo_place()
        local = QRectF(anchor.x() - size / 2, rect.top(), size, rect.height()).toRect()
        return QRect(self.mapToGlobal(local.topLeft()), local.size())

    @staticmethod
    def _path(rect: QRectF, radius: float) -> QPainterPath:
        f = min(FLARE, rect.height() * 0.6)
        r = max(0.0, min(radius, rect.height() - f, rect.width() / 2))
        x0, x1, top, bottom = rect.left(), rect.right(), rect.top(), rect.bottom()
        path = QPainterPath(QPointF(x0 - f, top))
        path.quadTo(x0, top, x0, top + f)
        path.lineTo(x0, bottom - r)
        path.arcTo(QRectF(x0, bottom - 2 * r, 2 * r, 2 * r), 180, 90)
        path.lineTo(x1 - r, bottom)
        path.arcTo(QRectF(x1 - 2 * r, bottom - 2 * r, 2 * r, 2 * r), 270, 90)
        path.lineTo(x1, top + f)
        path.quadTo(x1, top, x1 + f, top)
        path.closeSubpath()
        return path

    def _pomo_place(self) -> tuple[QPointF, float]:
        """Pomo's anchor and size, blended between the compact and expanded layouts."""
        rect, _ = self._pill()
        small = (QPointF(rect.left() + 24, rect.top() + rect.height() / 2 + 2), 22.0)
        big = (QPointF(rect.left() + 62, rect.top() + 72), 58.0)
        t = _clamp01((self._expand - 0.15) / 0.85)
        anchor = QPointF(_lerp(small[0].x(), big[0].x(), t), _lerp(small[0].y(), big[0].y(), t))
        return anchor, _lerp(small[1], big[1], t)

    def _on_pomo(self, pos: QPointF) -> bool:
        if not self._pomo_on or self._presence < 0.5 and self._expand < 0.5:
            return False
        anchor, size = self._pomo_place()
        body = self.pomo.body_center(anchor, size)
        return QLineF(pos, body).length() <= size * 0.62

    def _buttons(self) -> dict[str, tuple[QPointF, float]]:
        r = self._expanded_rect()
        return {
            "notes": (QPointF(r.right() - 152, r.top() + 28), 12.0),
            "style": (QPointF(r.right() - 122, r.top() + 28), 12.0),
            "chat": (QPointF(r.right() - 92, r.top() + 28), 12.0),
            "dashboard": (QPointF(r.right() - 62, r.top() + 28), 12.0),
            "settings": (QPointF(r.right() - 32, r.top() + 28), 12.0),
            "reset": (QPointF(r.right() - 120, r.top() + 80), 15.0),
            "toggle": (QPointF(r.right() - 76, r.top() + 80), 21.0),
            "skip": (QPointF(r.right() - 32, r.top() + 80), 15.0),
        }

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
        rect, radius = self._pill()
        return self._path(rect.adjusted(-2, 0, 2, 4), radius).contains(pos)

    # --------------------------------------------------------------- painting
    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing)
        t = self.ctrl.theme
        rect, radius = self._pill()
        path = self._path(rect, radius)

        # soft shadow below the pill
        p.setPen(Qt.NoPen)
        for i in range(10, 0, -2):
            p.setBrush(t.shadow(10 if not t.dark else 22))
            p.drawPath(self._path(rect.adjusted(-i * 0.6, 0, i * 0.6, i * 0.9 + 2), radius + i * 0.5))
        p.setBrush(QColor(t.orb_face))
        p.drawPath(path)
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(QColor(t.orb_edge), 1.2))
        p.drawPath(path)

        p.save()
        p.setClipPath(path)
        e = self._expand
        accent = mode_color(self.ctrl.theme, self.ctrl.settings, self.engine.mode.value)
        sliver_alpha = (1 - self._presence) * (1 - e)
        compact_alpha = self._presence * _clamp01(1 - e * 2.2)
        full_alpha = _clamp01((e - 0.45) / 0.55)
        if sliver_alpha > 0.01:
            p.setOpacity(sliver_alpha)
            p.setPen(Qt.NoPen)
            p.setBrush(accent)
            p.drawRoundedRect(QRectF(rect.center().x() - 17, rect.bottom() - 4.5, 34, 2.5), 1.25, 1.25)
        if compact_alpha > 0.01:
            p.setOpacity(compact_alpha)
            if self._gaming():
                from .gaming import paint_pill

                paint_pill(p, rect, t, self.ctrl.gaming.reading, FONT_FAMILY, 46 if self._pomo_on else 18)
            else:
                self._paint_compact(p, rect, accent)
        if full_alpha > 0.01:
            p.setOpacity(full_alpha)
            self._paint_expanded(p, accent)
        if self._pomo_on and (self._presence > 0.3 or e > 0.3):
            p.setOpacity(_clamp01(max(self._presence, e) * 1.6 - 0.5))
            anchor, size = self._pomo_place()
            self.pomo.paint(p, anchor, size, ground_shadow=e > 0.6)
        p.restore()
        p.end()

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

    def _paint_compact(self, p: QPainter, rect: QRectF, accent: QColor) -> None:
        e, t = self.engine, self.ctrl.theme
        shift = self._crew_w * self._presence  # the agents' mochis sit between Pomo and everything else
        p.setFont(self._font(15, QFont.DemiBold))
        p.setPen(QColor(t.muted if e.state is State.PAUSED else t.ink))
        p.drawText(QRectF(rect.left() + 44 + shift, rect.top(), rect.width() - 44 - 36 - shift, rect.height()),
                   Qt.AlignRight | Qt.AlignVCenter, fmt_clock(e.remaining))
        if e.state is State.FINISHED:
            accent = QColor(accent)
            accent.setAlphaF(0.55 + 0.45 * abs(math.sin(time.monotonic() * 3.0)))
        self._ring(p, QPointF(rect.right() - 20, rect.center().y()), 7.5, 2.6, accent)
        standing = rank_shown(self.ctrl)
        if standing is not None:  # your habit rank: the little medal with its 40% arc, like the orb's
            mc = QPointF(rect.left() + 76 + shift, rect.center().y() - 2)
            ra = 12.5
            medals.paint_arc(p, QRectF(mc.x() - ra, mc.y() - ra, 2 * ra, 2 * ra), 270 - ARC_SPAN / 2, ARC_SPAN, 2.5,
                             standing, t.dark, QColor(t.danger))
            medals.paint_cached(p, mc, 8.5, standing.rank, self.devicePixelRatioF())
        places = self._mochi_places()
        if places:  # a little mochi for every agent: napping, sweating, hand up or waving
            for session, anchor, size in places:
                self.crew.paint(p, session, anchor, size)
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
            dot = QColor(t.short if signal == "alert" else t.focus)
            p.setPen(Qt.NoPen)
            p.setBrush(dot)
            p.drawEllipse(QPointF(rect.left() + 50, rect.center().y()), 3.5, 3.5)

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
        p.drawText(QRectF(x0 + 12, r.top() + 22, 92, 16), Qt.AlignLeft | Qt.AlignVCenter,  # the notes button follows
                   QFontMetricsF(p.font()).elidedText(label, Qt.ElideRight, 92))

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
                  "style": "orb", "notes": "notes"}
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

    def _paint_rank(self, p: QPainter, standing) -> None:
        """The habit rank row: the medal, your rank and its progress, and today's habits."""
        t = self.ctrl.theme
        r = self._expanded_rect()
        top = r.top() + EXPANDED[1]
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
        else:
            self._open_timer.stop()
            self._set_hot(None)
            if self._hover and not self._close_timer.isActive():
                self._close_timer.start()

    def mouseMoveEvent(self, event) -> None:
        self._track_pointer(event.position())

    def enterEvent(self, event) -> None:
        self._track_pointer(event.position())
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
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

    def mouseReleaseEvent(self, event) -> None:
        if event.button() != Qt.LeftButton or self._pressed is None:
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
        if self._editing:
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

    # ------------------------------------------------------------ inline edit
    def begin_edit(self) -> None:
        if self._editing:
            return
        self._editing = True
        self._set_hot(None)
        accent = mode_color(self.ctrl.theme, self.ctrl.settings, self.engine.mode.value)
        self._edit.setGeometry(self._time_rect().adjusted(-2, 2, -10, -2).toRect())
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
