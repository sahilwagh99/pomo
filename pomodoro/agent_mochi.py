"""A little mochi for every coding agent, sitting next to Pomo on the timer.

Each agent session gets its own flavor (a color, and a name for tooltips) for as long as it runs,
and the same mochi everywhere: on the island, on the orb and in the panel's Agents tab. What it
does tells you what the agent is doing, at a glance:

  nap    the agent is idle, or has gone quiet: eyes closed, a slow breath, a drifting "z"
  work   the agent is working: a busy little bounce and a drop of sweat
  ask    it needs you (a permission or a question): a hand up and a "!"
  wave   it just finished: a happy wave for a few seconds...
  happy  ...then it sits there pleased with itself, until it dozes off

Everything is drawn in code, in Pomo's own line art, at any size.
"""
from __future__ import annotations

import math
import random
from dataclasses import dataclass
from datetime import datetime, timedelta
from functools import lru_cache

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen, QPixmap

from .agents import HOME_FLAVOR, MOCHI_FLAVORS
from .pomo import BLUSH, BODY_RY, EYE, OUTLINE, SHINE, SNOOZE, Pomo


@dataclass(frozen=True)
class Flavor:
    name: str
    body: str
    shade: str


FLAVORS = (
    Flavor("Strawberry", "#f8cbd5", "#eda8b8"),
    Flavor("Blueberry", "#cbd6f7", "#a9b8ea"),
    Flavor("Custard", "#f7e4a8", "#e9cd7d"),
    Flavor("Taro", "#dccbf3", "#c3ade7"),
    Flavor("Peach", "#f9d3b8", "#efb590"),
    Flavor("Ramune", "#c0e7ef", "#9dd3df"),
    Flavor("Hojicha", "#e6d0b6", "#d0b493"),
    Flavor("Snow", "#f6f3ec", "#ddd6c8"),
)
WAVE_S = 6.0                        # a finished agent waves this long...
HAPPY_FOR = timedelta(minutes=10)   # ...then sits happily this long before dozing off
QUIET_AFTER = timedelta(minutes=10)  # a "working" agent with no news this long has gone quiet: it naps
SWEAT = QColor("#8cc8ef")
ALERT = QColor("#e8707c")
MOODS = ("nap", "work", "ask", "wave", "happy")
assert len(FLAVORS) == MOCHI_FLAVORS
KINDS = ("claude", "codex", "gemini")  # every agent Pomo can watch, in the order their mochis sit
KIND_LABELS = {"claude": "Claude Code", "codex": "Codex CLI", "gemini": "Gemini CLI"}
FADED = 0.45  # a mochi whose agent isn't connected yet


@dataclass
class Seat:
    """An agent's own mochi while none of its sessions run: always there, napping, and faded until you
    connect that agent."""
    agent: str
    connected: bool = False
    status: str = "idle"
    activity: str = ""
    started: datetime = datetime.min
    last_event: datetime = datetime.min

    @property
    def id(self) -> str:
        return f"home:{self.agent}"

    @property
    def project(self) -> str:
        return KIND_LABELS.get(self.agent, self.agent)

    @property
    def agent_label(self) -> str:
        return self.project

    @property
    def flavor(self) -> int:
        return HOME_FLAVOR.get(self.agent, 0)


def _seat_order(s) -> tuple:
    kind = KINDS.index(s.agent) if s.agent in KINDS else len(KINDS)
    return kind, s.started, s.id


def mood_of(session, now: datetime | None = None) -> str:
    """What a session's mochi is doing, from the agent's status and how long ago it last did something."""
    now = now or datetime.now()
    quiet = now - session.last_event
    if session.status in ("approval", "waiting"):
        return "ask"
    if session.status == "working":
        return "work" if quiet < QUIET_AFTER else "nap"
    if session.status == "done":
        if quiet.total_seconds() < WAVE_S:
            return "wave"
        return "happy" if quiet < HAPPY_FOR else "nap"
    return "nap"


def tip(session, now: datetime | None = None) -> str:
    """A tooltip line about one agent, in its mochi's words."""
    flavor = FLAVORS[session.flavor % len(FLAVORS)].name
    if isinstance(session, Seat):
        if not session.connected:
            return f"{flavor} is waiting for {session.project}\nConnect it in Settings > Agents"
        return f"{flavor} is napping: no {session.project} session right now"
    who = f"{session.project} ({session.agent_label})"
    mood = mood_of(session, now)
    if mood == "ask":
        what = "needs your OK" if session.status == "approval" else "is waiting for you"
        return f"{flavor} {what}: {who}" + (f"\n{session.activity}" if session.activity else "")
    if mood == "work":
        return f"{flavor} is working on {who}" + (f"\n{session.activity}" if session.activity else "")
    if mood in ("wave", "happy"):
        return f"{flavor} finished in {who}"
    return f"{flavor} is napping: {who} is quiet"


def shown(sessions, most: int) -> tuple[list, int]:
    """The sessions to draw (in the order they started, so mochis never swap places) and how many didn't fit.
    When there are too many, the ones that need you or are busy get the seats."""
    sessions = list(sessions)
    extra = max(0, len(sessions) - most)
    if extra:
        urgency = {"approval": 0, "waiting": 1, "working": 2, "done": 3, "idle": 4}
        sessions = sorted(sessions, key=lambda s: (urgency.get(s.status, 9), -s.last_event.timestamp()))[:most]
    return sorted(sessions, key=_seat_order), extra


def crew(sessions, connections: dict | None, most: int) -> tuple[list, int]:
    """Who sits on the timer: the running sessions (see shown), and in the seats left over, a napping mochi
    for each agent that has no session, connected or not. The count of those that didn't fit is sessions only."""
    sessions = list(sessions)
    out, extra = shown(sessions, most)
    running = {s.agent for s in sessions}
    for kind in KINDS:
        if kind not in running and len(out) < most:
            out.append(Seat(kind, bool((connections or {}).get(kind))))
    return sorted(out, key=_seat_order), extra


def crew_of(ctrl, most: int) -> tuple[list, int]:
    """The mochis a timer shows for this app (none with the setting off)."""
    if not getattr(ctrl.settings, "agent_mochis", True):
        return [], 0
    hub = getattr(ctrl, "agents", None)
    connections = ctrl.agent_connections() if hasattr(ctrl, "agent_connections") else {}
    return crew(hub.sessions.values() if hub is not None else (), connections, most)


def needs_connecting(session) -> bool:
    return isinstance(session, Seat) and not session.connected


class Crew:
    """The mochis one timer draws: their little animations, kept per session so each moves on its own."""

    def __init__(self, rng: random.Random | None = None):
        self.rng = rng or random.Random()
        self.t = 0.0
        self._phase: dict[str, float] = {}
        self._born: dict[str, float] = {}
        self._hops: dict[str, float] = {}

    def update(self, dt: float, sessions) -> None:
        self.t += dt
        live = {s.id for s in sessions}
        for sid in list(self._phase):
            if sid not in live:
                del self._phase[sid]
                self._born.pop(sid, None)
                self._hops.pop(sid, None)
        for s in sessions:
            if s.id not in self._phase:
                self._phase[s.id] = self.rng.uniform(0, 10)  # so they never bounce in step
                self._born[s.id] = self.t

    def phase(self, sid: str) -> float:
        return self.t + self._phase.get(sid, 0.0)

    def appear(self, sid: str) -> float:
        """0 to 1 (with a little overshoot) as a new mochi pops in."""
        k = min(1.0, (self.t - self._born.get(sid, -9.0)) / 0.45)
        return 1.0 + 0.25 * math.sin(k * math.pi) * (1 - k) if k >= 0.6 else k / 0.6 * 1.1

    def hop(self, sid: str) -> None:
        """Clicked: a little jump."""
        self._hops[sid] = self.t

    def lift(self, sid: str) -> float:
        """How high a clicked mochi is in its jump: 0 to 1 and back."""
        k = (self.t - self._hops.get(sid, -9.0)) / 0.42
        return 4 * k * (1 - k) if 0.0 <= k < 1.0 else 0.0

    def calm(self, sessions, now: datetime | None = None) -> bool:
        """Only napping and happy mochis, none popping in or jumping: a few frames a second are plenty."""
        return all(mood_of(s, now) in ("nap", "happy") and self.t - self._born.get(s.id, -9.0) > 0.5
                   and self.lift(s.id) == 0.0 for s in sessions)

    def paint(self, p: QPainter, session, anchor: QPointF, size: float, now: datetime | None = None) -> None:
        """Draw one session's mochi, moving on its own clock (faded while its agent isn't connected)."""
        faded = getattr(session, "connected", True) is False
        if faded:
            p.save()
            p.setOpacity(p.opacity() * FADED)
        paint(p, anchor, size, session.flavor, mood_of(session, now), self.phase(session.id),
              self.appear(session.id), self.lift(session.id))
        if faded:
            p.restore()


def paint(p: QPainter, anchor: QPointF, size: float, flavor: int, mood: str, t: float, appear: float = 1.0,
          hop: float = 0.0) -> None:
    """One mochi, sitting where Pomo would sit at this anchor and `size` wide; hop (0 to 1) lifts it off the ground."""
    if appear <= 0.01:
        return
    f = FLAVORS[flavor % len(FLAVORS)]
    s = size * appear
    breath = 0.5 + 0.5 * math.sin(t * (1.6 if mood == "nap" else 2.4))
    sx, sy = 1 + 0.025 * breath, 1 - 0.025 * breath
    lift = 0.0
    if mood == "work":  # a busy bounce
        b = abs(math.sin(t * 9.0))
        lift = 0.07 * s * b
        sx, sy = 1 + 0.05 * (1 - b), 1 - 0.06 * (1 - b)
    elif mood == "wave":
        lift = 0.05 * s * abs(math.sin(t * 6.0))
    elif mood == "ask":
        lift = 0.02 * s * (0.5 + 0.5 * math.sin(t * 4.0))
    lift += hop * s * 0.45
    rx, ry = s * 0.5 * sx, s * BODY_RY * sy
    bottom = anchor.y() + size * BODY_RY
    c = QPointF(anchor.x(), bottom - ry - lift)
    line = max(1.0, s * 0.055)
    p.save()
    p.setRenderHint(QPainter.Antialiasing)

    arm_up = mood in ("ask", "wave")
    if arm_up:  # behind the body: the arm that waves or asks
        swing = math.sin(t * (7.0 if mood == "wave" else 3.0)) * (28 if mood == "wave" else 5)
        _arm(p, QPointF(c.x() + rx * 0.72, c.y() + ry * 0.05), s, (-30 if mood == "wave" else -12) + swing, f, line)

    body = Pomo._body_path(c.x(), c.y(), rx, ry)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(f.shade))
    p.drawPath(body)
    p.save()
    p.setClipPath(body)
    p.setBrush(QColor(f.body))
    p.drawPath(Pomo._body_path(c.x() - rx * 0.07, c.y() - ry * 0.1, rx * 0.97, ry * 0.97))
    p.restore()
    p.setBrush(Qt.NoBrush)
    p.setPen(QPen(OUTLINE, line, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    p.drawPath(body)
    p.setPen(Qt.NoPen)
    p.setBrush(SHINE)
    p.drawEllipse(QPointF(c.x() - rx * 0.45, c.y() - ry * 0.45), s * 0.05, s * 0.05)

    _face(p, c, rx, ry, s, mood, t, line)

    if mood == "work":  # a drop of sweat sliding down the side of its head
        k = (t * 0.7) % 1.0
        drop = QPointF(c.x() + rx * 0.78, c.y() - ry * 0.75 + ry * 0.7 * k)
        sweat = QColor(SWEAT)
        sweat.setAlphaF(max(0.0, 1.0 - k * 1.1))
        _drop(p, drop, s * 0.11, sweat)
    elif mood == "ask":  # "!" over its head
        mark = QPointF(c.x() - rx * 0.3, c.y() - ry - s * 0.42)
        p.setPen(QPen(ALERT, max(1.2, s * 0.08), Qt.SolidLine, Qt.RoundCap))
        p.drawLine(mark, QPointF(mark.x(), mark.y() + s * 0.16))
        p.setPen(Qt.NoPen)
        p.setBrush(ALERT)
        p.drawEllipse(QPointF(mark.x(), mark.y() + s * 0.27), s * 0.045, s * 0.045)
    elif mood == "nap":  # a "z" drifting up and away
        k = (t * 0.4) % 1.0
        z = QColor(SNOOZE)
        z.setAlphaF(max(0.0, min(1.0, k * 4)) * (1 - k))
        font = QFont()
        font.setPixelSize(max(6, round(s * (0.3 + 0.15 * k))))
        font.setBold(True)
        p.setFont(font)
        p.setPen(z)
        at = QPointF(c.x() + rx * (0.55 + 0.4 * k), c.y() - ry * (0.7 + 0.9 * k))
        p.drawText(QRectF(at.x() - s * 0.3, at.y() - s * 0.3, s * 0.6, s * 0.6), Qt.AlignCenter, "z")
    elif mood == "wave":  # a sparkle
        k = (t * 1.3) % 1.0
        star = QColor("#f5d77e")
        star.setAlphaF(1 - k)
        _sparkle(p, QPointF(c.x() - rx * 0.3, c.y() - ry - s * (0.12 + 0.2 * k)), s * 0.12, star)
    p.restore()


def _face(p: QPainter, c: QPointF, rx: float, ry: float, s: float, mood: str, t: float, line: float) -> None:
    ex, ey = rx * 0.36, c.y() + ry * 0.02
    blush = QColor(BLUSH)
    p.setPen(Qt.NoPen)
    p.setBrush(blush)
    for side in (-1, 1):
        p.drawEllipse(QPointF(c.x() + side * rx * 0.6, ey + ry * 0.3), s * 0.08, s * 0.045)
    pen = QPen(EYE, line, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
    if mood == "nap":  # closed, sleepy
        p.setPen(pen)
        p.setBrush(Qt.NoBrush)
        for side in (-1, 1):
            p.drawArc(QRectF(c.x() + side * ex - s * 0.07, ey - s * 0.05, s * 0.14, s * 0.08), 200 * 16, 140 * 16)
    elif mood in ("wave", "happy"):  # ^ ^
        p.setPen(pen)
        p.setBrush(Qt.NoBrush)
        for side in (-1, 1):
            p.drawArc(QRectF(c.x() + side * ex - s * 0.07, ey - s * 0.04, s * 0.14, s * 0.12), 20 * 16, 140 * 16)
    else:  # open eyes; while working they blink now and then
        blink = mood == "work" and (t % 3.1) < 0.12
        p.setPen(Qt.NoPen)
        p.setBrush(EYE)
        r = s * (0.06 if mood == "ask" else 0.05)
        for side in (-1, 1):
            if blink:
                p.setPen(pen)
                p.drawLine(QPointF(c.x() + side * ex - r, ey), QPointF(c.x() + side * ex + r, ey))
                p.setPen(Qt.NoPen)
            else:
                p.drawEllipse(QPointF(c.x() + side * ex, ey), r, r * 1.15)
    # the mouth
    p.setPen(QPen(EYE, line * 0.9, Qt.SolidLine, Qt.RoundCap))
    p.setBrush(Qt.NoBrush)
    my = ey + ry * 0.28
    if mood == "ask":
        p.setBrush(QColor("#7a3a35"))
        p.drawEllipse(QPointF(c.x(), my + s * 0.01), s * 0.035, s * 0.045)
    elif mood == "work":
        p.drawLine(QPointF(c.x() - s * 0.04, my), QPointF(c.x() + s * 0.04, my))
    elif mood != "nap":
        p.drawArc(QRectF(c.x() - s * 0.06, my - s * 0.05, s * 0.12, s * 0.08), 200 * 16, 140 * 16)


def _arm(p: QPainter, root: QPointF, s: float, angle: float, f: Flavor, line: float) -> None:
    """A little arm held up high, with a round hand: angle in degrees from straight up
    (negative leans out to the right)."""
    a = math.radians(angle)
    length = s * 0.42
    hand = QPointF(root.x() - math.sin(a) * length, root.y() - math.cos(a) * length)
    width = s * 0.13
    p.setPen(QPen(OUTLINE, width + 2 * line, Qt.SolidLine, Qt.RoundCap))
    p.drawLine(root, hand)
    p.setPen(QPen(QColor(f.body), width, Qt.SolidLine, Qt.RoundCap))
    p.drawLine(root, hand)
    p.setPen(QPen(OUTLINE, line))
    p.setBrush(QColor(f.body))
    p.drawEllipse(hand, s * 0.1, s * 0.1)


def _drop(p: QPainter, at: QPointF, r: float, color: QColor) -> None:
    path = QPainterPath(QPointF(at.x(), at.y() - r * 1.6))
    path.cubicTo(at.x() + r * 0.4, at.y() - r * 0.6, at.x() + r, at.y() - r * 0.1, at.x() + r, at.y() + r * 0.3)
    path.arcTo(QRectF(at.x() - r, at.y() - r * 0.7, 2 * r, 2 * r), 0, -180)
    path.cubicTo(at.x() - r, at.y() - r * 0.1, at.x() - r * 0.4, at.y() - r * 0.6, at.x(), at.y() - r * 1.6)
    p.setPen(Qt.NoPen)
    p.setBrush(color)
    p.drawPath(path)


def _sparkle(p: QPainter, at: QPointF, r: float, color: QColor) -> None:
    path = QPainterPath(QPointF(at.x(), at.y() - r))
    path.quadTo(at.x(), at.y(), at.x() + r, at.y())
    path.quadTo(at.x(), at.y(), at.x(), at.y() + r)
    path.quadTo(at.x(), at.y(), at.x() - r, at.y())
    path.quadTo(at.x(), at.y(), at.x(), at.y() - r)
    p.setPen(Qt.NoPen)
    p.setBrush(color)
    p.drawPath(path)


@lru_cache(maxsize=96)
def pixmap(flavor: int, mood: str, size: int, dpr: float = 1.0, faded: bool = False) -> QPixmap:
    """A still mochi for lists (the panel's Agents tab): `size` px square, transparent."""
    pm = QPixmap(round(size * dpr), round(size * dpr))
    pm.setDevicePixelRatio(dpr)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    if faded:
        p.setOpacity(FADED)
    body = size * 0.74
    paint(p, QPointF(size / 2, size - body * BODY_RY - size * 0.06), body, flavor, mood, 0.9)
    p.end()
    return pm
