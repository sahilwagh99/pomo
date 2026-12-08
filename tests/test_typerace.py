import random
import unittest
from datetime import date

from pomodoro.config import Settings
from pomodoro.typerace import (MIN_CHARS, SENTENCES, WORDS, WORDS_PER_RACE, TypeRace, make_text, record,
                               runs_for, summary)


class Clock:
    def __init__(self):
        self.now = 100.0

    def __call__(self) -> float:
        return self.now


def race_with(text: str, clock: Clock | None = None) -> TypeRace:
    race = TypeRace(rng=random.Random(1), clock=clock or Clock())
    race.start()
    race.set_text(text)
    return race


def type_all(race: TypeRace, keys: str, clock: Clock | None = None, step: float = 0.0) -> list[str]:
    events: list[str] = []
    for ch in keys:
        if clock is not None:
            clock.now += step
        events += race.type_char(ch)
    return events


class TextTests(unittest.TestCase):
    def test_sentences_make_a_short_race(self):
        rng = random.Random(3)
        for _ in range(50):
            text = make_text("sentences", rng)
            self.assertGreaterEqual(len(text), MIN_CHARS)
            self.assertLess(len(text), 260)
            self.assertNotIn("  ", text)

    def test_words_race_has_no_word_twice_in_a_row(self):
        words = make_text("words", random.Random(4)).split(" ")
        self.assertEqual(len(words), WORDS_PER_RACE)
        self.assertTrue(all(a != b for a, b in zip(words, words[1:])))

    def test_everything_can_be_typed_on_a_plain_keyboard(self):
        for line in SENTENCES + WORDS:
            self.assertTrue(line.isascii(), line)
            self.assertNotIn("  ", line)
            self.assertEqual(line, line.strip())


class RaceTests(unittest.TestCase):
    def test_a_clean_race(self):
        clock = Clock()
        race = race_with("the cat sat", clock)
        events = type_all(race, "the cat sat", clock, step=0.2)
        self.assertEqual(events[0], "start")
        self.assertEqual(events.count("word"), 3)
        self.assertEqual(events[-1], "finish")
        self.assertTrue(race.finished)
        self.assertEqual(race.accuracy, 100.0)
        self.assertEqual(race.correct, 11)
        # the clock starts with the first key: 10 more keys at 0.2 s = 2 s for 11 letters
        self.assertAlmostEqual(race.elapsed, 2.0)
        self.assertAlmostEqual(race.wpm, 11 / 5 / (2.0 / 60))
        self.assertEqual(race.progress, 1.0)

    def test_a_skipped_letter_stays_in_its_own_word(self):
        race = race_with("yesterday was fun")
        type_all(race, "yesterdy was fun")
        self.assertTrue(race.finished)
        self.assertEqual(race.typed, ["yesterdy", "was", "fun"])
        self.assertEqual(race.missed_words(), ["yesterday"])
        # "was" and "fun" are still right: everything but the broken word counts
        self.assertEqual(race.correct, len("yesterd") + len("was ") + len("fun"))

    def test_extra_letters_are_mistakes_and_capped(self):
        race = race_with("hi there")
        type_all(race, "hiii" + "x" * 20)
        self.assertEqual(race.typed[0], "hi" + "i" * 2 + "x" * (TypeRace.MAX_EXTRA - 2))
        self.assertEqual(race.errors, 2 + 20)
        self.assertEqual(race.missed_words(), ["hi"])

    def test_space_before_anything_is_ignored_and_the_last_word_has_none(self):
        race = race_with("a b")
        self.assertEqual(race.type_char(" "), [])
        self.assertEqual(race.keystrokes, 0)
        type_all(race, "a b")
        self.assertTrue(race.finished)
        race = race_with("a bc")
        type_all(race, "a b ")
        self.assertFalse(race.finished)
        self.assertEqual(race.typed, ["a", "b"])  # the space on the last word was a mistake, not a new word
        self.assertEqual(race.errors, 1)

    def test_backspace_fixes_typos_but_accuracy_remembers(self):
        race = race_with("cat dog")
        type_all(race, "cst")
        race.backspace()
        race.backspace()
        type_all(race, "at")
        self.assertEqual(race.typed, ["cat"])
        self.assertEqual(race.errors, 1)
        self.assertAlmostEqual(race.accuracy, 100.0 * 4 / 5)

    def test_backspace_steps_back_into_the_word_before(self):
        race = race_with("cat dog")
        type_all(race, "cat ")
        self.assertEqual(race.current, 1)
        race.backspace()
        self.assertEqual(race.typed, ["cat"])
        race.backspace(whole_word=True)
        self.assertEqual(race.typed, [""])
        self.assertFalse(race.backspace())

    def test_ghost_runs_at_your_best_pace(self):
        clock = Clock()
        race = race_with("x" * 100, clock)
        race.type_char("x")
        clock.now += 6.0  # 60 WPM is 5 letters a second: 30 letters in 6 seconds
        self.assertAlmostEqual(race.ghost(60), 0.3)
        clock.now += 60.0
        self.assertEqual(race.ghost(60), 1.0)


class HistoryTests(unittest.TestCase):
    def finished(self, wpm_letters: int, mode: str = "sentences") -> TypeRace:
        clock = Clock()
        race = TypeRace(mode, rng=random.Random(1), clock=clock)
        race.start()
        race.set_text("a" * wpm_letters)
        race.type_char("a")
        clock.now += 60.0
        type_all(race, "a" * (wpm_letters - 1))
        return race

    def test_best_is_kept_per_mode(self):
        s = Settings()
        self.assertTrue(record(s, self.finished(200), date(2026, 12, 8)))  # 40 WPM
        self.assertEqual(s.typing_best, 40)
        self.assertFalse(record(s, self.finished(150), date(2026, 12, 8)))
        self.assertEqual(s.typing_best, 40)
        self.assertTrue(record(s, self.finished(100, "words"), date(2026, 12, 9)))
        self.assertEqual((s.typing_best, s.typing_best_words), (40, 20))
        self.assertEqual([r["wpm"] for r in runs_for(s, "sentences")], [40, 30])
        self.assertEqual(s.typing_runs[-1], {"at": "2026-12-09", "mode": "words", "wpm": 20, "acc": 100})

    def test_summary_compares_with_the_races_before(self):
        runs = [{"wpm": 30, "acc": 90}] * 10 + [{"wpm": 40, "acc": 96}] * 10
        self.assertEqual(summary(runs), (40, 96, 10))
        self.assertEqual(summary(runs[:4]), (30, 90, None))
        self.assertEqual(summary([]), (0, 0, None))

    def test_settings_keep_only_good_runs(self):
        s = Settings()
        s.typing_runs = [{"mode": "words", "wpm": 30, "acc": 90}, {"mode": "races", "wpm": 1, "acc": 1}, "junk",
                         {"mode": "sentences", "wpm": "fast", "acc": 90}] + [{"mode": "words", "wpm": 1, "acc": 1}] * 300
        s.typing_mode = "poems"
        s.clamp()
        self.assertEqual(len(s.typing_runs), 200)
        self.assertEqual(s.typing_mode, "sentences")


class TypingWindowTests(unittest.TestCase):
    def test_typing_race_is_the_fourth_game_and_plays_from_the_keyboard(self):
        from PySide6.QtCore import QEvent, Qt
        from PySide6.QtGui import QIcon, QKeyEvent
        from PySide6.QtWidgets import QApplication

        from pomodoro.engine import Mode, State
        from pomodoro.game import GameWindow
        from pomodoro.theme import THEMES

        app = QApplication.instance() or QApplication([])

        class Ctrl:
            settings, theme, icon = Settings(), THEMES["light"], QIcon()
            played: list[str] = []
            saved = 0

            class engine:
                is_running, mode, state = False, Mode.SHORT, State.IDLE

            def current_outfit(self):
                return "blossom"

            def pomo_listening(self):
                return False

            def save_settings(self):
                Ctrl.saved += 1

            def game_played(self, key):
                self.played.append(key)

        ctrl = Ctrl()
        window = GameWindow(ctrl)

        def press(key, text=""):
            window.keyPressEvent(QKeyEvent(QEvent.KeyPress, key, Qt.NoModifier, text))

        press(Qt.Key_4)
        view = window.view
        self.assertEqual(view.key, "typing")
        press(Qt.Key_Tab)
        self.assertEqual(view.race.mode, "words")
        self.assertEqual(ctrl.settings.typing_mode, "words")
        press(Qt.Key_Return)
        self.assertEqual(view.state, "playing")
        view.race.set_text("ok go")
        for ch in "ok go":
            press(0, ch)
        self.assertEqual(view.state, "over")
        self.assertEqual(ctrl.played, ["typing"])
        self.assertEqual(len(ctrl.settings.typing_runs), 1)
        window.grab()  # paints the results screen and the trend tile
        press(Qt.Key_Escape)
        self.assertIsNone(window.view)
        window.close()


if __name__ == "__main__":
    unittest.main()
