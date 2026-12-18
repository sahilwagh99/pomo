"""The panel's Pomo tab: everything that used to hide in the right-click menu, one click away.

Talking to Pomo, studying, playing and resting, how Pomo and the app look, and the app itself.
A right-click on the timer opens the panel right here (and a second one closes it).
"""
from __future__ import annotations

import math
from datetime import date

from PySide6.QtCore import QPoint, QPointF, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QPainter, QPen
from PySide6.QtWidgets import QAbstractButton, QGridLayout, QMenu, QSizePolicy, QToolTip, QWidget

from . import garden, quests, studypath
from .config import OUTFITS
from .icons import draw_glyph
from .panel import Card, IconButton, Page, _alpha, label, row
from .panel_pages import chip
from .stats import plural
from .theme import FONT_FAMILY, THEMES, mode_color

TILE_W, TILE_H = 66, 66


def _font(px: float, bold: bool = False) -> QFont:
    font = QFont(FONT_FAMILY)
    font.setPixelSize(round(px))
    if bold:
        font.setWeight(QFont.DemiBold)
    return font


class Tile(QAbstractButton):
    """A soft square button: a glyph over a short name, and a count in a little bubble when there is one.
    `lit` fills it with the accent (a toggle that's on)."""

    def __init__(self, ctrl, glyph: str, text: str, fn, tip: str = ""):
        super().__init__()
        self.ctrl, self.glyph, self.name = ctrl, glyph, text
        self.badge = ""
        self.lit = False
        self.setToolTip(tip or text)
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.NoFocus)
        self.setFixedSize(TILE_W, TILE_H)
        self.clicked.connect(lambda _c=False: fn())

    def show_state(self, name: str | None = None, badge: str | None = None, lit: bool | None = None,
                   tip: str | None = None, glyph: str | None = None) -> None:
        if name is not None:
            self.name = name
        if badge is not None:
            self.badge = badge
        if lit is not None:
            self.lit = lit
        if tip is not None:
            self.setToolTip(tip)
        if glyph is not None:
            self.glyph = glyph
        self.update()

    def enterEvent(self, event) -> None:
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self.update()
        super().leaveEvent(event)

    def paintEvent(self, _event) -> None:
        t = self.ctrl.theme
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        rect = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        accent = mode_color(t, self.ctrl.settings, "focus")
        hover = self.underMouse() and self.isEnabled()
        if self.lit:
            p.setPen(Qt.NoPen)
            p.setBrush(accent)
        else:
            p.setPen(QPen(t.border, 1))
            p.setBrush(_alpha(accent, 70) if self.isDown() else QColor(t.hover if hover else t.surface))
        p.drawRoundedRect(rect, 14, 14)
        ink = QColor(t.on_accent if self.lit else (t.ink if hover else t.ink_2))
        if not self.isEnabled():
            ink = QColor(t.muted)
        draw_glyph(p, self.glyph, QPointF(rect.center().x(), rect.top() + 25), 22, ink)
        font = _font(11, bold=self.lit)
        p.setFont(font)
        p.setPen(ink)
        text = QFontMetricsF(font).elidedText(self.name, Qt.ElideRight, rect.width() - 6)
        p.drawText(QRectF(rect.left() + 3, rect.bottom() - 24, rect.width() - 6, 16), Qt.AlignCenter, text)
        if self.badge:
            small = _font(10, bold=True)
            w = max(17.0, QFontMetricsF(small).horizontalAdvance(self.badge) + 9)
            bubble = QRectF(rect.right() - w - 3, rect.top() + 3, w, 17)
            p.setPen(QPen(QColor(t.surface), 1.5))
            p.setBrush(QColor(t.ink) if self.lit else accent)
            p.drawRoundedRect(bubble, 8.5, 8.5)
            p.setFont(small)
            p.setPen(QColor(t.surface) if self.lit else QColor(t.on_accent))
            p.drawText(bubble, Qt.AlignCenter, self.badge)
        p.end()


def tiles(*items: Tile, columns: int = 2) -> QGridLayout:
    grid = QGridLayout()
    grid.setContentsMargins(0, 0, 0, 0)
    grid.setSpacing(6)
    for i, tile in enumerate(items):
        grid.addWidget(tile, i // columns, i % columns)
    return grid


def card_width(columns: int) -> int:
    return columns * TILE_W + (columns - 1) * 6 + 28


class ThemeSwatches(QWidget):
    """Every theme as a little dot of its own page colour and accent. Click one to wear it."""

    DOT, GAP, PAD = 24, 6, 4

    def __init__(self, ctrl):
        super().__init__()
        self.ctrl = ctrl
        self.keys = list(THEMES)
        self._hover = -1
        self.setMouseTracking(True)
        self.setCursor(Qt.PointingHandCursor)
        policy = QSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        policy.setHeightForWidth(True)
        self.setSizePolicy(policy)

    def _columns(self, width: int) -> int:
        return max(1, (width - 2 * self.PAD + self.GAP) // (self.DOT + self.GAP))

    def hasHeightForWidth(self) -> bool:
        return True

    def heightForWidth(self, width: int) -> int:
        rows = math.ceil(len(self.keys) / self._columns(width))
        return rows * self.DOT + (rows - 1) * self.GAP + 2 * self.PAD

    def sizeHint(self) -> QSize:
        width = 10 * (self.DOT + self.GAP) - self.GAP + 2 * self.PAD
        return QSize(width, self.heightForWidth(width))

    def minimumSizeHint(self) -> QSize:
        width = 5 * (self.DOT + self.GAP) - self.GAP + 2 * self.PAD
        return QSize(width, self.heightForWidth(self.width() or width))

    def dot_rect(self, i: int) -> QRectF:
        r, c = divmod(i, self._columns(self.width()))
        return QRectF(self.PAD + c * (self.DOT + self.GAP), self.PAD + r * (self.DOT + self.GAP), self.DOT, self.DOT)

    def _at(self, pos) -> int:
        for i in range(len(self.keys)):
            if self.dot_rect(i).adjusted(-2, -2, 2, 2).contains(QPointF(pos)):
                return i
        return -1

    def mouseMoveEvent(self, event) -> None:
        at = self._at(event.position())
        if at != self._hover:
            self._hover = at
            self.update()
            if at >= 0:
                theme = THEMES[self.keys[at]]
                QToolTip.showText(event.globalPosition().toPoint(), theme.label, self)
            else:
                QToolTip.hideText()

    def leaveEvent(self, event) -> None:
        self._hover = -1
        self.update()
        super().leaveEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        at = self._at(event.position())
        if event.button() == Qt.LeftButton and at >= 0 and self.keys[at] != self.ctrl.settings.theme:
            self.ctrl.set_theme(self.keys[at])

    def paintEvent(self, _event) -> None:
        now = self.ctrl.theme
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        accent = mode_color(now, self.ctrl.settings, "focus")
        for i, key in enumerate(self.keys):
            theme = THEMES[key]
            rect = self.dot_rect(i)
            c = rect.center()
            if key == self.ctrl.settings.theme:
                p.setPen(QPen(accent, 2))
                p.setBrush(Qt.NoBrush)
                p.drawEllipse(c, self.DOT / 2 + 2.5, self.DOT / 2 + 2.5)
            elif i == self._hover:
                p.setPen(QPen(QColor(now.muted), 1.5))
                p.setBrush(Qt.NoBrush)
                p.drawEllipse(c, self.DOT / 2 + 2.5, self.DOT / 2 + 2.5)
            p.setPen(QPen(now.border, 1))
            p.setBrush(QColor(theme.page))
            p.drawEllipse(c, self.DOT / 2, self.DOT / 2)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(theme.focus))
            p.drawEllipse(QPointF(c.x() - 2, c.y() + 1), self.DOT * 0.25, self.DOT * 0.25)
            p.setBrush(QColor(theme.short))
            p.drawEllipse(QPointF(c.x() + 5, c.y() - 5), self.DOT * 0.12, self.DOT * 0.12)
        p.end()


class PomoPage(Page):
    def __init__(self, ctrl):
        super().__init__(ctrl)
        c = ctrl

        def aside(fn):
            """For anything that opens a window or a card: the panel steps aside first."""
            return lambda: (c.panel_aside(), fn())

        # talk to Pomo
        talk = Card(c, "Talk to Pomo", card_width(2))
        self.ask = Tile(c, "chat", "Ask Pomo", aside(c.open_chat), "Ask Pomo anything, with your own AI key")
        self.talk = Tile(c, "mic", "Talk", aside(lambda: c.start_talk(None)), "Talk to Pomo: say your question")
        self.park = Tile(c, "thought", "Park it", aside(c.park_thought),
                         "Park a thought for later, and get back to focus")
        self.thoughts = Tile(c, "notes", "Thoughts", aside(c.open_thoughts), "Your parked thoughts")
        talk.body.addLayout(tiles(self.ask, self.talk, self.park, self.thoughts))
        talk.body.addStretch(1)
        self.add(talk)

        # study
        study = Card(c, "Study", card_width(4))
        self.step = label("", "secondary")
        self.step.setMinimumWidth(10)
        self.start = chip("Start", self._start_step)
        study.body.addLayout(row(self.step, self.start, stretch_at=0))
        self.step_note = Tile(c, "notes", "Step note", aside(self._step_note), "A note for today's step")
        self.recall = Tile(c, "cards", "Review", aside(c.open_recall), "Review your cards")
        study.body.addLayout(tiles(
            Tile(c, "flag", "My path", aside(c.open_path), "Your study path, step by step"),
            Tile(c, "tree", "Skill tree", aside(c.open_skill_tree), "What you've learned, and what it unlocks"),
            Tile(c, "map", "Big picture", aside(c.open_big_picture), "Where it's all going"),
            Tile(c, "book", "Study log", aside(c.open_study_log), "What you studied, day by day"),
            Tile(c, "mochi", "Teach Pomo", aside(lambda: c.open_teach()), "Explain it to Pomo: the best way to learn it"),
            self.recall,
            Tile(c, "wave", "Urge", aside(c.open_urge), "Ride out the urge to check your phone"),
            self.step_note,
            columns=4))
        study.body.addStretch(1)
        self.add(study)

        # play and rest
        play = Card(c, "Play & rest", card_width(2))
        self.quests = Tile(c, "star", "Quests", aside(c.open_dashboard), "")
        play.body.addLayout(tiles(
            Tile(c, "gamepad", "Games", aside(c.open_game), "A little game for your break"),
            Tile(c, "breeze", "Breathe", aside(c.open_breathe), "Breathe with Pomo for a minute"),
            Tile(c, "sofa", "Room", aside(c.open_room), "Pomo's room, and the things you've earned"),
            self.quests))
        play.body.addStretch(1)
        self.add(play)

        # how Pomo and the app look
        look = Card(c, "Look")
        look.setMinimumWidth(240)
        self.swatches = ThemeSwatches(c)
        look.body.addWidget(self.swatches)
        self.outfit = chip("Outfit", self._outfit_menu)
        self.outfit.setToolTip("Pomo's outfit")
        look.body.addLayout(row(self.outfit, None))
        self.island = chip("Island", lambda: self._style("island"), checkable=True)
        self.orb = chip("Orb", lambda: self._style("orb"), checkable=True)
        self.island.setToolTip("The timer as a pill at the top of the screen")
        self.orb.setToolTip("The timer as a floating orb you can drag anywhere")
        self.goal = label("", "title")
        less = IconButton(c, "minus", "One fewer a day", 26)
        more = IconButton(c, "plus", "One more a day", 26)
        less.clicked.connect(lambda: self._goal(-1))
        more.clicked.connect(lambda: self._goal(1))
        goal = label("Goal", "secondary")
        goal.setToolTip("Your daily goal: pomodoros to finish each day")
        look.body.addLayout(row(self.island, self.orb, None, goal, less, self.goal, more, spacing=4))
        look.body.addStretch(1)
        self.add(look, 1)

        # the app
        app = Card(c, "App", card_width(2))
        self.update_tile = Tile(c, "download", "Updates", self._update, "")
        self.startup = Tile(c, "sun", "On startup", self._toggle_startup, "")
        self.hide_tile = Tile(c, "eye_off", "Hide timer", aside(c.hide_timer),
                              "Hide the timer. Pomo stays in the tray by the clock")
        app.body.addLayout(tiles(self.update_tile, self.startup, self.hide_tile,
                                 Tile(c, "power", "Quit", c.quit, "Quit Pomo")))
        app.body.addStretch(1)
        self.add(app)

    # ------------------------------------------------------------- actions
    def _start_step(self) -> None:
        c = self.ctrl
        c.panel_aside()
        step = studypath.next_step(c.settings.study_path)
        if step is not None:
            c.start_step(step[0], step[1], small=True)
        else:
            c.start_small()

    def _step_note(self) -> None:
        step = studypath.next_step(self.ctrl.settings.study_path)
        if step is not None:
            self.ctrl.open_step_note(step[0], step[1])
        else:
            self.ctrl.open_path()

    def _outfit_menu(self) -> None:
        menu = QMenu(self)
        menu.setWindowFlags(menu.windowFlags() | Qt.FramelessWindowHint | Qt.NoDropShadowWindowHint)
        menu.setAttribute(Qt.WA_TranslucentBackground)
        self.fill_outfits(menu)
        menu.exec(self.outfit.mapToGlobal(QPoint(0, self.outfit.height())))
        menu.deleteLater()

    def fill_outfits(self, menu: QMenu) -> None:
        """Every outfit: the ones Pomo has earned to pick, the rest with how to earn them."""
        c = self.ctrl
        for key, name in OUTFITS.items():
            if c.outfit_unlocked(key):
                act = menu.addAction(name)
                act.setCheckable(True)
                act.setChecked(key == c.settings.pomo_outfit)
                act.triggered.connect(lambda _c=False, k=key: (c.set_outfit(k), self.refresh()))
            else:
                act = menu.addAction(f"{name}  ({garden.unlock_hint(key)})")
                act.setEnabled(False)

    def _style(self, mode: str) -> None:
        self.refresh()  # the chips show the style in use until it changes
        self.ctrl.set_display_mode(mode)

    def _goal(self, step: int) -> None:
        self.ctrl.set_goal(max(1, min(48, self.ctrl.settings.daily_goal + step)))
        self.refresh()

    def _toggle_startup(self) -> None:
        self.ctrl.set_start_with_windows(not self.ctrl.settings.start_with_windows)
        self.refresh()

    def _update(self) -> None:
        if self.ctrl.update_ready():
            self.ctrl.panel_aside()
            self.ctrl.install_update()
        else:
            self.ctrl.check_for_updates(manual=True)

    # ------------------------------------------------------------- showing the state
    def refresh(self) -> None:
        c, s = self.ctrl, self.ctrl.settings
        thoughts = len(c.storage.thoughts())
        self.thoughts.show_state(badge=str(thoughts) if thoughts else "")
        due = c.cards_due()
        self.recall.show_state(badge=str(due) if due else "", tip=f"Review cards: {due} due today" if due
                               else "Review your cards")
        step = studypath.next_step(s.study_path)
        if step is not None:
            text = f"Today: {studypath.step_label(step[2])}"
            self.start.setText(f"Start, {s.starter_min} min")
            self.start.setToolTip(f"Start today's step with just {s.starter_min} minutes")
        else:
            text = "No study path yet"
            self.start.setText(f"Just {s.starter_min} min")
            self.start.setToolTip(f"Start a focus session with just {s.starter_min} minutes")
        self.step.setText(QFontMetricsF(self.step.font()).elidedText(text, Qt.ElideRight, 150))
        self.step.setToolTip(text)
        self.step_note.setEnabled(step is not None)
        if s.quests_on and s.quests:
            done = len(s.quests_done)
            records = c.storage.sessions(since=date.today())
            lines = [("✓ " if key in s.quests_done else "") + quests.status_line(q, s, records, date.today())
                     for key in s.quests if (q := quests.QUESTS.get(key)) is not None]
            self.quests.show_state(badge=f"{done}/{len(s.quests)}",
                                   tip="Today's quests\n" + "\n".join(lines) + "\n\nClick for your badges")
        else:
            self.quests.show_state(badge="", tip="Your badges, on the dashboard")
        self.outfit.setText(f"Outfit: {OUTFITS.get(s.pomo_outfit, 'Nothing')}")
        self.island.setChecked(s.display_mode == "island")
        self.orb.setChecked(s.display_mode == "orb")
        self.goal.setText(str(s.daily_goal))
        self.goal.setToolTip(f"Daily goal: {plural(s.daily_goal, 'pomodoro')}")
        ready = c.update_ready()
        self.update_tile.show_state(name="Update" if ready else "Updates", badge="1" if ready else "", lit=ready,
                                    tip=f"Install Pomo {s.update_version}" if ready else "Check for a newer Pomo")
        self.startup.show_state(lit=bool(s.start_with_windows),
                                tip="Pomo starts with Windows (click to stop)" if s.start_with_windows
                                else "Start Pomo with Windows")
        self.hide_tile.setEnabled(c.tray is not None)
        self.swatches.update()

    def retheme(self) -> None:
        self.refresh()
