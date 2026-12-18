"""The panel's Pomo tab (what used to be the right-click menu), the right-click itself, the tray's short menu,
and the themes."""
import math
import unittest
from types import SimpleNamespace

from PySide6.QtCore import QPoint, QPointF, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QMenu

from pomodoro import config, panel_pomo
from pomodoro.app import PomoApp
from pomodoro.config import Settings
from pomodoro.engine import Mode, State
from pomodoro.theme import THEMES, theme_for


class Store:
    def __init__(self, thoughts=0):
        self._thoughts = list(range(thoughts))

    def thoughts(self):
        return self._thoughts

    def sessions(self, since=None):
        return []


def make_ctrl(**settings):
    s = Settings()
    for key, value in settings.items():
        setattr(s, key, value)
    calls = []
    c = SimpleNamespace(theme=theme_for("light"), settings=s, calls=calls, tray=object(), storage=Store(3))
    c.engine = SimpleNamespace(mode=Mode.FOCUS, state=State.IDLE, task="")
    c.cards_due = lambda: 5
    c.update_ready = lambda: False
    c.outfit_unlocked = lambda key: key != "crown"

    def record(name):
        return lambda *args, **kwargs: calls.append((name, args, kwargs))

    for name in ("panel_aside open_chat start_talk park_thought open_thoughts open_path open_skill_tree "
                 "open_big_picture open_study_log open_teach open_recall open_urge open_game open_breathe open_room "
                 "open_dashboard hide_timer quit check_for_updates install_update start_small start_step "
                 "open_step_note set_outfit").split():
        setattr(c, name, record(name))

    def set_theme(key):
        calls.append(("set_theme", (key,), {}))
        s.theme = key

    def set_goal(goal):
        calls.append(("set_goal", (goal,), {}))
        s.daily_goal = goal

    def set_start_with_windows(on):
        calls.append(("set_start_with_windows", (on,), {}))
        s.start_with_windows = on

    def set_display_mode(mode):
        calls.append(("set_display_mode", (mode,), {}))

    c.set_theme, c.set_goal = set_theme, set_goal
    c.set_start_with_windows, c.set_display_mode = set_start_with_windows, set_display_mode
    return c


def tile(page, name):
    return next(t for t in page.findChildren(panel_pomo.Tile) if t.name == name)


class PomoTabTests(unittest.TestCase):
    def setUp(self):
        self.ctrl = make_ctrl(daily_goal=8, start_with_windows=False, quests_on=False)
        self.page = panel_pomo.PomoPage(self.ctrl)
        self.page.resize(1140, 250)
        self.page.show()
        self.page.refresh()

    def tearDown(self):
        self.page.close()
        self.page.deleteLater()

    def names(self):
        return [call[0] for call in self.ctrl.calls]

    def test_everything_from_the_old_menu_is_a_tile(self):
        shown = {t.name for t in self.page.findChildren(panel_pomo.Tile)}
        for name in ("Ask Pomo", "Talk", "Park it", "Thoughts", "My path", "Skill tree", "Big picture", "Study log",
                     "Teach Pomo", "Review", "Urge", "Games", "Breathe", "Room", "Quests", "Updates", "On startup",
                     "Hide timer", "Quit"):
            self.assertIn(name, shown)

    def test_windows_open_with_the_panel_out_of_the_way(self):
        for name, opened in (("Ask Pomo", "open_chat"), ("Talk", "start_talk"), ("Park it", "park_thought"),
                             ("My path", "open_path"), ("Review", "open_recall"), ("Games", "open_game"),
                             ("Breathe", "open_breathe"), ("Room", "open_room"), ("Teach Pomo", "open_teach")):
            self.ctrl.calls.clear()
            QTest.mouseClick(tile(self.page, name), Qt.LeftButton)
            self.assertEqual(self.names(), ["panel_aside", opened], name)
        self.assertEqual(self.ctrl.calls[-1][1], ())  # Teach Pomo: no topic

    def test_counts_show_in_bubbles(self):
        self.assertEqual(tile(self.page, "Thoughts").badge, "3")
        self.assertEqual(tile(self.page, "Review").badge, "5")
        self.ctrl.cards_due = lambda: 0
        self.ctrl.storage = Store(0)
        self.page.refresh()
        self.assertEqual((tile(self.page, "Thoughts").badge, tile(self.page, "Review").badge), ("", ""))

    def test_toggles_and_the_goal(self):
        startup = tile(self.page, "On startup")
        self.assertFalse(startup.lit)
        QTest.mouseClick(startup, Qt.LeftButton)
        self.assertTrue(self.ctrl.settings.start_with_windows)
        self.assertTrue(startup.lit)
        self.assertNotIn("panel_aside", self.names())  # a toggle: the panel stays
        self.page._goal(1)
        self.assertEqual(self.ctrl.settings.daily_goal, 9)
        self.assertEqual(self.page.goal.text(), "9")
        self.assertIn("9 pomodoros", self.page.goal.toolTip())
        self.ctrl.settings.daily_goal = 1
        self.page._goal(-1)
        self.assertEqual(self.ctrl.settings.daily_goal, 1)  # never below one

    def test_timer_style_chips(self):
        self.assertTrue(self.page.island.isChecked() or self.page.orb.isChecked())
        QTest.mouseClick(self.page.orb, Qt.LeftButton)
        self.assertEqual(self.ctrl.calls[-1][:2], ("set_display_mode", ("orb",)))

    def test_updates(self):
        QTest.mouseClick(tile(self.page, "Updates"), Qt.LeftButton)
        self.assertEqual(self.ctrl.calls[-1], ("check_for_updates", (), {"manual": True}))
        self.ctrl.update_ready = lambda: True
        self.ctrl.settings.update_version = "9.9.9"
        self.page.refresh()
        ready = tile(self.page, "Update")
        self.assertTrue(ready.lit)
        self.assertIn("9.9.9", ready.toolTip())
        QTest.mouseClick(ready, Qt.LeftButton)
        self.assertEqual(self.names()[-2:], ["panel_aside", "install_update"])

    def test_study_step(self):
        self.assertIn("No study path", self.page.step.toolTip())  # the label itself may be elided
        self.assertFalse(tile(self.page, "Step note").isEnabled())
        QTest.mouseClick(self.page.start, Qt.LeftButton)
        self.assertEqual(self.names()[-2:], ["panel_aside", "start_small"])

    def test_picking_a_theme_from_the_swatches(self):
        swatches = self.page.swatches
        self.assertEqual(len(swatches.keys), len(THEMES))
        target = swatches.keys.index("midnight")
        QTest.mouseClick(swatches, Qt.LeftButton, pos=swatches.dot_rect(target).center().toPoint())
        self.assertEqual(self.ctrl.settings.theme, "midnight")
        QTest.mouseClick(swatches, Qt.LeftButton, pos=QPoint(swatches.width() - 1, swatches.height() - 1))
        self.assertEqual(self.names().count("set_theme"), 1)  # between the dots: nothing

    def test_swatches_wrap_to_the_room_they_have(self):
        swatches = self.page.swatches
        wide, narrow = swatches.heightForWidth(600), swatches.heightForWidth(200)
        self.assertLess(wide, narrow)
        columns = swatches._columns(200)
        self.assertEqual(narrow, math.ceil(len(THEMES) / columns) * (swatches.DOT + swatches.GAP) - swatches.GAP
                         + 2 * swatches.PAD)

    def test_the_outfit_menu_shows_locked_ones_with_their_hint(self):
        menu = QMenu()
        self.page.fill_outfits(menu)
        seen = {act.text(): act.isEnabled() for act in menu.actions()}
        menu.deleteLater()
        self.assertTrue(seen[config.OUTFITS["bow"]])
        crown = [text for text in seen if text.startswith(config.OUTFITS["crown"])]
        self.assertEqual(len(crown), 1)
        self.assertFalse(seen[crown[0]])
        self.assertIn("(", crown[0])  # how to earn it


class RightClickTests(unittest.TestCase):
    def test_right_click_opens_the_pomo_tab_and_a_second_one_closes_it(self):
        opened, closed = [], []
        app = SimpleNamespace(panel=None, open_panel=lambda tab=None, attached=None: opened.append(tab))
        PomoApp._on_right_click(app, QPoint(10, 10))
        self.assertEqual(opened, ["pomo"])
        app.panel = SimpleNamespace(isVisible=lambda: True, _current="pomo", _closing=False,
                                    close_panel=lambda animate=True: closed.append(animate))
        PomoApp._on_right_click(app, QPoint(10, 10))
        self.assertEqual(closed, [True])
        app.panel._current = "music"  # open on another tab: right-click goes to the Pomo tab
        PomoApp._on_right_click(app, QPoint(10, 10))
        self.assertEqual(opened, ["pomo", "pomo"])

    def test_the_tray_keeps_a_short_menu(self):
        engine = SimpleNamespace(state=State.IDLE, toggle=lambda: None, skip=lambda: None,
                                 skip_target=lambda: Mode.SHORT)
        app = SimpleNamespace(engine=engine, settings=Settings(), update_ready=lambda: False,
                              view=SimpleNamespace(isVisible=lambda: True))
        for name in ("open_panel", "open_dashboard", "open_settings", "install_update", "hide_timer", "show_timer",
                     "quit", "_show_for_panel"):
            setattr(app, name, lambda *a, **k: None)
        menu = QMenu()
        PomoApp._populate_tray_menu(app, menu)
        texts = [a.text().split("\t")[0] for a in menu.actions() if not a.isSeparator()]
        self.assertEqual(texts, ["Start", "Skip to short break", "Pomo's menu…", "Dashboard", "Settings…",
                                 "Hide timer", "Quit Pomo"])
        menu.deleteLater()


def _luminance(hex_color):
    def channel(v):
        v /= 255
        return v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4
    h = hex_color.lstrip("#")
    r, g, b = (channel(int(h[i:i + 2], 16)) for i in (0, 2, 4))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def _contrast(a, b):
    hi, lo = sorted((_luminance(a), _luminance(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


class ThemeTests(unittest.TestCase):
    def test_twenty_themes_and_settings_know_them_all(self):
        self.assertEqual(len(THEMES), 20)
        self.assertEqual(set(config.THEME_KEYS), set(THEMES))
        for key in ("coral", "hojicha", "earlgrey", "cotton", "midnight", "ink", "deepsea", "pumpkin"):
            s = Settings()
            s.theme = key
            s.clamp()
            self.assertEqual(s.theme, key)
        self.assertEqual(sum(t.dark for t in THEMES.values()), 9)

    def test_new_themes_read_clearly(self):
        for key in ("coral", "hojicha", "earlgrey", "cotton", "midnight", "ink", "deepsea", "pumpkin"):
            t = THEMES[key]
            self.assertGreaterEqual(_contrast(t.ink, t.surface), 7, key)
            self.assertGreaterEqual(_contrast(t.ink_2, t.surface), 4.5, key)
            self.assertGreaterEqual(_contrast(t.on_accent, t.focus), 4.5, key)  # text on the accent
            self.assertGreaterEqual(_contrast(t.chart, t.surface), 3, key)      # chart marks stand out
            lum = [_luminance(h) for h in t.heat]  # the heat ramp only ever goes one way
            self.assertEqual(lum, sorted(lum, reverse=not t.dark), key)
            self.assertEqual(t.label.endswith("(dark)"), t.dark)


if __name__ == "__main__":
    unittest.main()
