"""Typing Race: a break-time game for typing and English.

Type a couple of everyday English sentences (or a run of useful words) as fast and as right as
you can. Pomo runs along a track as you type, and a ghost runs at the pace of your best race.
The clock starts with your first key. Speed counts only the letters you got right (five letters
make a word); accuracy counts every key you pressed, mistakes you fixed included. Each race is
saved, so the game shows how your speed and accuracy grow, and which words tripped you up.
"""
from __future__ import annotations

import math
import random
import time
from datetime import date

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QPainter, QPainterPath, QPen

from .pomo import BODY_RY, Pomo

MODES = ("sentences", "words")
MODE_LABELS = {"sentences": "Sentences", "words": "Words"}
MIN_CHARS = 100          # a sentences race is a couple of sentences, about 20 to 30 words
WORDS_PER_RACE = 24
MAX_RUNS = 200           # races kept in the settings
TREND_RUNS = 15          # races in the trend line
POMO_S = 30.0

# Original sentences: everyday, study and work English, short enough to type in one breath.
SENTENCES = (
    "Small steps every day add up to big results by the end of the year.",
    "Please let me know if you have any questions about the report.",
    "I usually study in the morning because my mind feels fresh and clear.",
    "The library is quiet today, so it is a good place to focus.",
    "Could you send me the slides from yesterday's lecture, please?",
    "She practices the piano for twenty minutes before dinner every evening.",
    "Drinking enough water helps you stay awake and think more clearly.",
    "We decided to take the train because it was cheaper than flying.",
    "Thank you for your patience while we fix the problem.",
    "If you get stuck, take a short walk and try again with fresh eyes.",
    "The meeting has been moved to Thursday afternoon at three o'clock.",
    "Learning a new language takes time, patience and a lot of practice.",
    "He forgot his umbrella, so he waited under the bridge for the rain to stop.",
    "Reading a few pages every night is a calm way to end the day.",
    "I am looking forward to hearing from you soon.",
    "The best way to remember something is to explain it to someone else.",
    "Our team finished the project two days before the deadline.",
    "The weather was so nice that we ate lunch outside in the park.",
    "Write down three things you want to finish before you open your email.",
    "My laptop battery is almost empty, so I need to find a charger.",
    "Mistakes are not failures; they show you what to practice next.",
    "Could we schedule a short call to discuss the next steps?",
    "The little cafe on the corner makes the best green tea in town.",
    "A good night's sleep is one of the easiest ways to learn faster.",
    "I would like to apply for the junior developer position at your company.",
    "Turn off your phone notifications while you work on difficult problems.",
    "The museum is open every day except Monday, and entry is free.",
    "He explained the idea so clearly that everyone understood it at once.",
    "Before the exam, review your notes and get plenty of rest.",
    "The bus was late again, so I walked to work and enjoyed the fresh air.",
    "Every expert was once a beginner who refused to give up.",
    "Please find the updated schedule attached to this email.",
    "We planted tomatoes, beans and sunflowers in the small garden behind the house.",
    "Focus on one task at a time and you will finish more by the evening.",
    "I'm sorry for the delay; I will send the final version tomorrow morning.",
    "Practice typing a little every day and your speed will grow quickly.",
    "The river was calm, and the mountains were covered in soft white snow.",
    "Asking good questions is just as important as knowing the answers.",
    "My favorite part of the weekend is a slow breakfast with my family.",
    "The software update fixed the bug that crashed the app at startup.",
    "When you feel tired, a ten-minute break can bring your energy back.",
    "She smiled, closed her book and looked out of the window at the stars.",
    "Could you please check whether the numbers in this table are correct?",
    "Pomo likes green tea, soft music and people who finish what they start.",
    "Our flight leaves at seven, so we should be at the airport by five.",
    "Clean code is code that other people can read and change easily.",
    "Studying for one hour every day beats studying for seven hours once a week.",
    "The children laughed as the puppy chased its own tail around the kitchen.",
    "I appreciate your feedback and will make the changes this afternoon.",
    "A clear goal makes it much easier to decide what to do next.",
    "The new bakery opens at eight and sells warm bread until noon.",
    "Remember to save your work before you close the program.",
    "Confidence grows when you keep small promises to yourself.",
    "We are excited to welcome you to the team next Monday.",
    "Rain tapped softly on the roof while the city slowly fell asleep.",
    "Good notes are short, clear and written in your own words.",
    "The interview went well, and they asked me to come back for a second round.",
    "If the internet is slow, try restarting the router and waiting a minute.",
    "Every finished pomodoro is a small win worth celebrating.",
    "Let's meet at the station entrance and walk to the concert together.",
)

# Common words, plus a few that are easy to misspell.
WORDS = (
    "about", "after", "again", "always", "answer", "because", "before", "believe", "between", "bright",
    "build", "business", "calendar", "change", "choose", "clear", "climb", "cloud", "college", "common",
    "complete", "consider", "continue", "country", "create", "decide", "definitely", "describe", "develop",
    "different", "difficult", "during", "early", "effort", "energy", "enough", "environment", "especially",
    "every", "example", "experience", "explain", "family", "finally", "follow", "forward", "friend",
    "future", "garden", "government", "grammar", "great", "happen", "health", "history", "however", "idea",
    "important", "improve", "interest", "island", "journey", "knowledge", "language", "laugh", "learn",
    "library", "light", "listen", "little", "machine", "maybe", "minute", "morning", "mountain", "nature",
    "necessary", "neighbor", "never", "notice", "number", "ocean", "often", "people", "perhaps", "picture",
    "place", "possible", "practice", "problem", "question", "quiet", "quickly", "really", "receive",
    "remember", "rhythm", "river", "science", "separate", "should", "simple", "small", "special", "spring",
    "story", "strength", "student", "study", "success", "summer", "surprise", "teacher", "think", "thought",
    "through", "together", "tomorrow", "travel", "until", "usually", "village", "weather", "which",
    "window", "winter", "without", "wonder", "world", "write", "young", "yesterday", "accommodate",
    "achieve", "address", "argument", "beginning", "calm", "career", "chocolate", "curious", "daily",
    "focus", "gentle", "honest", "imagine", "kitchen", "measure", "message", "opinion", "patient",
    "pleasant", "recommend", "restaurant", "schedule", "sentence", "tired", "vegetable",
)


def make_text(mode: str, rng: random.Random) -> str:
    """The text for one race: two or three sentences, or a run of words."""
    if mode == "words":
        words: list[str] = []
        while len(words) < WORDS_PER_RACE:
            word = rng.choice(WORDS)
            if not words or word != words[-1]:
                words.append(word)
        return " ".join(words)
    pool = list(SENTENCES)
    rng.shuffle(pool)
    picked: list[str] = []
    for sentence in pool:
        picked.append(sentence)
        if len(" ".join(picked)) >= MIN_CHARS:
            break
    return " ".join(picked)


class TypeRace:
    """One race's state and scoring, with no widgets, so it can be tested on its own.

    Typing goes word by word, as in most typing tests: space always moves on to the next word, so a
    skipped or extra letter stays a mistake in its own word instead of shifting everything after it.
    """

    MAX_EXTRA = 6  # letters past the end of a word, shown in red, before more are ignored

    def __init__(self, mode: str = "sentences", rng: random.Random | None = None, clock=time.monotonic):
        self.rng = rng or random.Random()
        self.clock = clock
        self.mode = mode if mode in MODES else "sentences"
        self.reset()

    def reset(self) -> None:
        self.text = make_text(self.mode, self.rng)
        self.words = self.text.split(" ")
        self.typed: list[str] = [""]   # what you typed for each word so far; the last one is in progress
        self.keystrokes = 0
        self.errors = 0
        self.running = False
        self.finished = False
        self._start: float | None = None
        self._end: float | None = None
        self._missed: set[int] = set()  # words (by index) where a wrong key was pressed

    def set_text(self, text: str) -> None:
        """A given text instead of a random one (tests and screenshots)."""
        self.text, self.words, self.typed = text, text.split(" "), [""]

    def start(self) -> None:
        self.reset()
        self.running = True

    @property
    def current(self) -> int:
        return len(self.typed) - 1

    # ------------------------------------------------------------------ input
    def type_char(self, ch: str) -> list[str]:
        """One typed character; returns events: 'start', 'ok', 'miss', 'word', 'finish'."""
        if not self.running or len(ch) != 1 or not ch.isprintable():
            return []
        i = self.current
        word, done = self.words[i], self.typed[i]
        if ch == " " and not done:
            return []  # nothing typed for this word yet: a stray space
        events: list[str] = []
        if self._start is None:
            self._start = self.clock()
            events.append("start")
        self.keystrokes += 1
        if ch == " ":
            if i == len(self.words) - 1:  # the last word has no space after it
                self.errors += 1
                self._missed.add(i)
                return events + ["miss"]
            if len(done) < len(word):  # moved on before the word was finished
                self.errors += 1
                self._missed.add(i)
                events.append("miss")
            else:
                events.append("ok")
            if done == word:
                events.append("word")
            self.typed.append("")
            return events
        if len(done) >= len(word) + self.MAX_EXTRA:
            self.errors += 1
            return events + ["miss"]
        pos = len(done)
        self.typed[i] = done + ch
        if pos < len(word) and ch == word[pos]:
            events.append("ok")
        else:
            self.errors += 1
            self._missed.add(i)
            events.append("miss")
        if i == len(self.words) - 1 and len(self.typed[i]) >= len(word):  # the last letter: the race is done
            if self.typed[i] == word:
                events.append("word")
            self.running = False
            self.finished = True
            self._end = self.clock()
            events.append("finish")
        return events

    def backspace(self, whole_word: bool = False) -> bool:
        """Remove a letter (or the word); at the start of a word, step back into the one before."""
        if not self.running or self.typed == [""]:
            return False
        i = self.current
        if not self.typed[i]:
            self.typed.pop()
            i -= 1
            if not whole_word:
                return True
        self.typed[i] = "" if whole_word else self.typed[i][:-1]
        return True

    # ---------------------------------------------------------------- scoring
    @property
    def elapsed(self) -> float:
        if self._start is None:
            return 0.0
        return (self._end if self._end is not None else self.clock()) - self._start

    @property
    def correct(self) -> int:
        """Letters in the right place, plus the space after each word you got fully right."""
        total = 0
        for i, done in enumerate(self.typed):
            word = self.words[i]
            total += sum(1 for a, b in zip(done, word) if a == b)
            if i < self.current and done == word:
                total += 1
        return total

    @property
    def wpm(self) -> float:
        """Words per minute, counting only the letters you got right (five letters make a word)."""
        seconds = self.elapsed
        return self.correct / 5 / (seconds / 60) if seconds >= 1.0 else 0.0

    @property
    def accuracy(self) -> float:
        """Right keys out of all keys pressed, mistakes you fixed included."""
        if not self.keystrokes:
            return 100.0
        return 100.0 * (self.keystrokes - self.errors) / self.keystrokes

    @property
    def position(self) -> int:
        """Where you are in the text, in characters."""
        i = self.current
        return sum(len(w) + 1 for w in self.words[:i]) + min(len(self.typed[i]), len(self.words[i]))

    @property
    def progress(self) -> float:
        return 1.0 if self.finished else self.position / len(self.text)

    def ghost(self, best_wpm: int) -> float:
        """How far a racer at your best pace would be by now, 0..1."""
        return min(1.0, best_wpm * 5 / 60 * self.elapsed / len(self.text))

    def missed_words(self, limit: int = 4) -> list[str]:
        words = self.text.split(" ")
        out: list[str] = []
        for i in sorted(self._missed):
            word = words[i].strip(".,;:!?'\"") if i < len(words) else ""
            if word and word not in out:
                out.append(word)
        return out[:limit]


# ------------------------------------------------------------------ history
def best_attr(mode: str) -> str:
    return "typing_best_words" if mode == "words" else "typing_best"


def record(settings, race: TypeRace, today: date | None = None) -> bool:
    """Save a finished race; returns True when it's a new best for its mode."""
    wpm, acc = round(race.wpm), round(race.accuracy)
    run = {"at": (today or date.today()).isoformat(), "mode": race.mode, "wpm": wpm, "acc": acc}
    settings.typing_runs = (list(settings.typing_runs) + [run])[-MAX_RUNS:]
    attr = best_attr(race.mode)
    if wpm > getattr(settings, attr):
        setattr(settings, attr, wpm)
        return True
    return False


def runs_for(settings, mode: str) -> list[dict]:
    return [r for r in settings.typing_runs if r.get("mode") == mode]


def summary(runs: list[dict], n: int = 10) -> tuple[int, int, int | None]:
    """(average speed, average accuracy) of the last n races, and the speed change against the n before
    (None until there are enough races to compare)."""
    recent = runs[-n:]
    if not recent:
        return 0, 0, None
    wpm = round(sum(r["wpm"] for r in recent) / len(recent))
    acc = round(sum(r["acc"] for r in recent) / len(recent))
    before = runs[-2 * n:-n]
    if len(before) < 3:
        return wpm, acc, None
    return wpm, acc, wpm - round(sum(r["wpm"] for r in before) / len(before))


# --------------------------------------------------------------------- view
class TypeRaceView:
    """Typing Race inside the game window."""

    key = "typing"
    title = "Typing Race"
    blurb = ("Type English sentences, fast and right.",
             "Pomo runs as you type. The ghost is your best.",
             "The clock starts with your first key.")
    TEXT_TOP = 124
    TEXT_H = 300

    def __init__(self, host):
        self.host = host
        mode = host.ctrl.settings.typing_mode
        self.race = TypeRace(mode)
        self.pomo = Pomo()
        self.state = "ready"
        self.new_best = False
        self._shown = 0.0          # Pomo's place on the track, eased toward your progress
        self._last_key = -10.0
        self._hover = -1           # the race under the mouse in the trend line
        self._layout_for: tuple[str, int] | None = None
        self._layout: list[tuple[float, float]] = []

    @property
    def settings(self):
        return self.host.ctrl.settings

    def best(self) -> int:
        return getattr(self.settings, best_attr(self.race.mode))

    def best_text(self) -> str:
        best = self.best()
        return f"Best: {best} WPM" if best else "No race yet"

    # -------------------------------------------------------------- lifecycle
    def start(self) -> None:
        self.race.start()
        self.state = "playing"
        self.new_best = False
        self._shown = 0.0
        self.pomo.hello()

    def stop(self) -> None:
        if self.state == "playing":
            self.race.running = False
            self.state = "ready"

    def set_mode(self, mode: str) -> None:
        if mode in MODES and mode != self.race.mode and self.state != "playing":
            self.race.mode = mode
            self.race.reset()
            self.settings.typing_mode = mode
            self.host.ctrl.save_settings()
            self.state = "ready"

    def tick(self, dt: float) -> None:
        target = self.race.progress if self.state != "ready" else 0.0
        self._shown += (target - self._shown) * (1.0 - math.exp(-max(0.0, dt) * 10.0))
        ctrl = self.host.ctrl
        self.pomo.outfit = ctrl.current_outfit()
        self.pomo.listening = ctrl.pomo_listening()
        self.pomo.set_mood("focus" if self.state == "playing" else "idle")
        self.pomo.update(dt, (4.0, -0.2))  # eyes on the flag

    def _finish(self) -> None:
        self.state = "over"
        self._hover = -1
        self.new_best = record(self.settings, self.race)
        self.host.ctrl.save_settings()
        self.pomo.celebrate(big=self.new_best)
        self.host.round_over(self.key)

    # ------------------------------------------------------------------ input
    def key_event(self, event) -> bool:
        key, text = event.key(), event.text()
        if self.state != "playing":
            if self.state == "over" and self.pomo.t - self._last_key < 0.8:
                return True  # still typing as the race ended: don't start another by accident
            if key in (Qt.Key_Return, Qt.Key_Enter, Qt.Key_Space):
                self.start()
                return True
            if key in (Qt.Key_Tab, Qt.Key_Backtab):
                self.set_mode("words" if self.race.mode == "sentences" else "sentences")
                return True
            return False
        if key == Qt.Key_Backspace:
            self.race.backspace(whole_word=bool(event.modifiers() & Qt.ControlModifier))
            self._last_key = self.pomo.t
            return True
        if key in (Qt.Key_Tab, Qt.Key_Backtab, Qt.Key_Return, Qt.Key_Enter):
            return True  # not part of the text; don't let them do anything else mid-race
        if len(text) == 1 and text.isprintable():
            self._last_key = self.pomo.t
            for kind in self.race.type_char(text):
                if kind == "word":
                    self.pomo.hop(0.9)
                elif kind == "miss":
                    self.pomo.squish.kick(2.0)
                elif kind == "finish":
                    self._finish()
            return True
        return False

    def key_press(self, key) -> bool:  # the window calls key_event for this game
        return False

    def key_release(self, key) -> None:
        pass

    def _chip_rects(self) -> list[tuple[str, QRectF]]:
        w = self.host.WIDTH
        return [(mode, QRectF(w / 2 - 116 + i * 120, 326, 112, 30)) for i, mode in enumerate(MODES)]

    def _tile_rect(self) -> QRectF:
        return QRectF(40, 372, self.host.WIDTH - 80, 150)

    def _spark_rect(self) -> QRectF:
        tile = self._tile_rect()
        return QRectF(tile.left() + 18, tile.top() + 86, tile.width() - 36, 44)

    def mouse_press(self, pos: QPointF) -> None:
        if self.state == "playing":
            return
        for mode, rect in self._chip_rects():
            if rect.contains(pos):
                self.set_mode(mode)
                return
        if self._tile_rect().contains(pos):
            return
        self.start()

    def mouse_move(self, pos: QPointF) -> None:
        self._hover = -1
        if self.state == "playing":
            return
        points = self._spark_points()
        near = [(abs(pt.x() - pos.x()), i) for i, pt in enumerate(points)
                if abs(pt.x() - pos.x()) <= 12 and abs(pt.y() - pos.y()) <= 22]
        if near:
            self._hover = min(near)[1]

    # --------------------------------------------------------------- painting
    @staticmethod
    def _font(px: float, weight=QFont.Normal) -> QFont:
        f = QFont("Segoe UI")
        f.setPixelSize(round(px))
        f.setWeight(weight)
        return f

    def paint(self, p: QPainter, t, w: int, h: int) -> None:
        self._paint_track(p, t, w)
        if self.state == "playing":
            self._paint_text(p, t, w)
            p.setFont(self._font(11))
            p.setPen(QColor(t.muted))
            p.drawText(QRectF(0, self.TEXT_TOP + self.TEXT_H + 10, w, 18), Qt.AlignCenter,
                       "Backspace fixes a typo  ·  Ctrl+Backspace a word  ·  Esc quits")
        else:
            self._paint_chips(p, t)
            self._paint_trend(p, t)

    def _paint_track(self, p: QPainter, t, w: int) -> None:
        x0, x1, y = 34.0, w - 52.0, 104.0
        p.setPen(QPen(QColor(t.orb_edge), 1))
        p.setBrush(QColor(t.raised))
        p.drawRoundedRect(QRectF(x0 - 6, y - 3, x1 - x0 + 12, 6), 3, 3)
        # the finish flag
        pole = QPointF(x1 + 16, y)
        p.setPen(QPen(QColor(t.ink_2), 1.6, Qt.SolidLine, Qt.RoundCap))
        p.drawLine(pole, QPointF(pole.x(), y - 34))
        flag = QPainterPath(QPointF(pole.x(), y - 34))
        flag.lineTo(pole.x() + 18, y - 28)
        flag.lineTo(pole.x(), y - 22)
        flag.closeSubpath()
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(t.focus))
        p.drawPath(flag)
        best = self.best()
        if best and self.state == "playing":  # the ghost: a pale mochi at your best pace
            gx = x0 + (x1 - x0) * self.race.ghost(best)
            p.save()
            p.setOpacity(0.32)
            p.setPen(QPen(QColor(t.ink_2), 1.2))
            p.setBrush(QColor(t.surface))
            p.drawEllipse(QPointF(gx, y - 11), 13, 10)
            p.restore()
            p.setFont(self._font(10))
            p.setPen(QColor(t.muted))
            p.drawText(QRectF(gx - 30, y + 6, 60, 14), Qt.AlignCenter, "your best")
        x = x0 + (x1 - x0) * self._shown
        self.pomo.paint(p, QPointF(x, y - 3 - POMO_S * BODY_RY), POMO_S)

    def _layout_chars(self, font: QFont, width: float) -> list[tuple[float, float]]:
        key = (self.race.text, int(width))
        if self._layout_for == key:
            return self._layout
        fm = QFontMetricsF(font)
        line_h = fm.height() * 1.45
        positions: list[tuple[float, float]] = []
        x = y = 0.0
        words = self.race.text.split(" ")
        for i, word in enumerate(words):
            if x > 0 and x + fm.horizontalAdvance(word) > width:
                x, y = 0.0, y + line_h
            for ch in word:
                positions.append((x, y))
                x += fm.horizontalAdvance(ch)
            if i < len(words) - 1:
                positions.append((x, y))
                x += fm.horizontalAdvance(" ")
        self._layout_for, self._layout = key, positions
        return positions

    def _paint_text(self, p: QPainter, t, w: int) -> None:
        card = QRectF(20, self.TEXT_TOP, w - 40, self.TEXT_H)
        p.setPen(QPen(QColor(t.orb_edge), 1))
        p.setBrush(QColor(t.surface))
        p.drawRoundedRect(card, 16, 16)
        font = self._font(19)
        fm = QFontMetricsF(font)
        inner = card.adjusted(20, 18, -20, -18)
        positions = self._layout_chars(font, inner.width())
        race = self.race
        words, typed, current = race.words, race.typed, race.current
        line_h = fm.height() * 1.45
        offsets, at = [], 0
        for word in words:
            offsets.append(at)
            at += len(word) + 1

        def word_end(i: int) -> tuple[float, float]:
            x, y = positions[offsets[i] + len(words[i]) - 1]
            return x + fm.horizontalAdvance(words[i][-1]), y

        # the caret: after what you've typed in the current word
        k = min(len(typed[current]), len(words[current]))
        caret = positions[offsets[current] + k] if k < len(words[current]) else word_end(current)
        rows = max(1, int(inner.height() // line_h))
        scroll = max(0, int(caret[1] // line_h) - (rows - 2)) * line_h  # keep your line in view
        p.save()
        p.setClipRect(inner.adjusted(-4, -4, 4, 4))
        p.setFont(font)
        ink, muted, danger = QColor(t.ink), QColor(t.muted), QColor(t.danger)
        wrong_bg = QColor(t.danger)
        wrong_bg.setAlpha(46)
        for i, word in enumerate(words):
            done = typed[i] if i < len(typed) else None
            for k, ch in enumerate(word):
                x, y = positions[offsets[i] + k]
                top = inner.top() + y - scroll
                if top + line_h < inner.top() - 4 or top > inner.bottom():
                    continue
                base = QPointF(inner.left() + x, top + fm.ascent() + 2)
                advance = fm.horizontalAdvance(ch)
                if done is not None and k < len(done):
                    if done[k] != ch:  # a typo: the letter that belonged there, in red on a soft red patch
                        p.fillRect(QRectF(base.x(), top + 3, advance, fm.height()), wrong_bg)
                        p.setPen(danger)
                    else:
                        p.setPen(ink)
                elif done is not None and i < current:  # skipped: you moved on before typing it
                    p.setPen(QPen(danger, 1.6))
                    p.drawLine(QPointF(base.x(), base.y() + 4), QPointF(base.x() + advance, base.y() + 4))
                    p.setPen(muted)
                else:
                    p.setPen(muted)
                p.drawText(base, ch)
            if done is not None and len(done) > len(word):  # extra letters: a small red count after the word
                x, y = word_end(i)
                p.save()
                p.setFont(self._font(11, QFont.DemiBold))
                p.setPen(danger)
                p.drawText(QPointF(inner.left() + x + 1, inner.top() + y - scroll + fm.ascent() * 0.55),
                           f"+{len(done) - len(word)}")
                p.restore()
        if race.running and (self.pomo.t - self._last_key < 0.6 or int(self.pomo.t * 2.0) % 2 == 0):
            top = inner.top() + caret[1] - scroll
            p.setPen(QPen(QColor(t.focus), 2.0, Qt.SolidLine, Qt.RoundCap))
            p.drawLine(QPointF(inner.left() + caret[0] - 1, top + 5), QPointF(inner.left() + caret[0] - 1, top + fm.height()))
        p.restore()

    def _paint_chips(self, p: QPainter, t) -> None:
        p.setFont(self._font(12, QFont.DemiBold))
        for mode, rect in self._chip_rects():
            chosen = mode == self.race.mode
            p.setPen(QPen(QColor(t.focus if chosen else t.orb_edge), 1))
            p.setBrush(QColor(t.focus if chosen else t.surface))
            p.drawRoundedRect(rect, 15, 15)
            p.setPen(QColor(t.on_accent if chosen else t.ink_2))
            p.drawText(rect, Qt.AlignCenter, MODE_LABELS[mode])
        p.setFont(self._font(10))
        p.setPen(QColor(t.muted))
        p.drawText(QRectF(0, 358, self.host.WIDTH, 12), Qt.AlignCenter, "Tab switches")

    def _trend_runs(self) -> list[dict]:
        return runs_for(self.settings, self.race.mode)[-TREND_RUNS:]

    def _spark_points(self) -> list[QPointF]:
        runs = self._trend_runs()
        if len(runs) < 2:
            return []
        box = self._spark_rect()
        values = [r["wpm"] for r in runs]
        low, high = min(values), max(values)
        span = max(high - low, 4)
        mid = (high + low) / 2
        step = box.width() / (len(runs) - 1)
        return [QPointF(box.left() + i * step, box.center().y() - (v - mid) / span * box.height())
                for i, v in enumerate(values)]

    def _paint_trend(self, p: QPainter, t) -> None:
        """A stat tile: your recent speed, its change, your accuracy, and the trend of your last races."""
        tile = self._tile_rect()
        p.setPen(QPen(QColor(t.orb_edge), 1))
        p.setBrush(QColor(t.surface))
        p.drawRoundedRect(tile, 16, 16)
        runs = runs_for(self.settings, self.race.mode)
        label = MODE_LABELS[self.race.mode].lower()
        p.setFont(self._font(11))
        p.setPen(QColor(t.muted))
        if not runs:
            p.drawText(tile.adjusted(18, 0, -18, 0), Qt.AlignCenter | Qt.TextWordWrap,
                       f"Your speed and accuracy on {label} show up here after your first race.")
            return
        n = min(10, len(runs))
        wpm, acc, delta = summary(runs)
        p.drawText(QRectF(tile.left() + 18, tile.top() + 12, tile.width() - 36, 16), Qt.AlignLeft | Qt.AlignVCenter,
                   f"Last {n} {'race' if n == 1 else 'races'} on {label}")
        p.setFont(self._font(26, QFont.DemiBold))
        p.setPen(QColor(t.ink))
        big = f"{wpm} WPM"
        p.drawText(QRectF(tile.left() + 18, tile.top() + 30, 160, 34), Qt.AlignLeft | Qt.AlignVCenter, big)
        big_w = QFontMetricsF(self._font(26, QFont.DemiBold)).horizontalAdvance(big)
        side = QRectF(tile.left() + 30 + big_w, tile.top() + 32, tile.right() - 18 - (tile.left() + 30 + big_w), 16)
        p.setFont(self._font(11, QFont.DemiBold))
        if delta is not None and delta != 0:
            p.setPen(QColor(t.success if delta > 0 else t.danger))
            p.drawText(side, Qt.AlignLeft | Qt.AlignVCenter,
                       f"{'▲' if delta > 0 else '▼'} {abs(delta)} vs the 10 before")
        elif delta == 0:
            p.setPen(QColor(t.ink_2))
            p.drawText(side, Qt.AlignLeft | Qt.AlignVCenter, "Same as the 10 before")
        p.setFont(self._font(11))
        p.setPen(QColor(t.ink_2))
        p.drawText(side.translated(0, 17), Qt.AlignLeft | Qt.AlignVCenter, f"{acc}% accuracy")

        points = self._spark_points()
        if not points:
            p.setPen(QColor(t.muted))
            p.drawText(self._spark_rect(), Qt.AlignCenter, "Race again to see your trend")
            return
        line = QPainterPath(points[0])
        for pt in points[1:]:
            line.lineTo(pt)
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(QColor(t.muted), 2.0, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))  # history: de-emphasized
        p.drawPath(line)
        last = points[-1]
        p.setPen(QPen(QColor(t.surface), 2.0))  # a surface ring keeps the marker off the line
        p.setBrush(QColor(t.chart))
        p.drawEllipse(last, 5.0, 5.0)
        if 0 <= self._hover < len(points):
            run = self._trend_runs()[self._hover]
            pt = points[self._hover]
            p.setPen(QPen(QColor(t.surface), 2.0))
            p.setBrush(QColor(t.chart))
            p.drawEllipse(pt, 5.0, 5.0)
            try:
                day = date.fromisoformat(run["at"]).strftime("%b %d").replace(" 0", " ")
            except (KeyError, ValueError):
                day = ""
            tip = f"{day}: {run['wpm']} WPM, {run['acc']}%".strip(": ")
            p.setFont(self._font(11))
            tw = QFontMetricsF(self._font(11)).horizontalAdvance(tip) + 16
            box = QRectF(min(max(pt.x() - tw / 2, tile.left() + 4), tile.right() - 4 - tw), pt.y() - 34, tw, 22)
            p.setPen(QPen(QColor(t.orb_edge), 1))
            p.setBrush(QColor(t.raised))
            p.drawRoundedRect(box, 8, 8)
            p.setPen(QColor(t.ink))
            p.drawText(box, Qt.AlignCenter, tip)

    def hud(self) -> tuple[str, str]:
        race = self.race
        if self.state == "ready":
            return "", ""
        return f"{round(race.wpm)} WPM", f"{round(race.accuracy)}%" if race.keystrokes else ""

    def overlay(self) -> tuple[str, list[str], str]:
        if self.state == "ready":
            return self.title, list(self.blurb), "Click or press Enter"
        race = self.race
        title = "New best!" if self.new_best else "Finished!"
        missed = race.missed_words(3)
        practice = f"Practice: {', '.join(missed)}" if missed else "No mistakes. Lovely!"
        return title, [f"{round(race.wpm)} WPM  ·  {round(race.accuracy)}% accuracy  ·  {round(race.elapsed)} s",
                       f"Best: {self.best()} WPM", practice], "Race again"
