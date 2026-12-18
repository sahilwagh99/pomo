"""A mochi for every agent: moods, flavors, the crew's animation, and the mochis on the island, orb and panel."""
import random
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

from PySide6.QtCore import QCoreApplication, QEvent, QPointF
from PySide6.QtGui import QColor, QIcon, QImage, QPainter

from pomodoro import agent_mochi as m
from pomodoro.agents import AgentHub, AgentSession, free_flavor
from pomodoro.config import Settings
from pomodoro.engine import TimerEngine
from pomodoro.storage import Storage
from pomodoro.theme import theme_for

NOW = datetime(2026, 12, 18, 10, 0, 0)


def session(i, status="idle", ago=0.0, started_min=30):
    return AgentSession(f"s{i}", f"proj{i}", "", "claude", status, "Editing app.py",
                        started=NOW - timedelta(minutes=started_min - i), last_event=NOW - timedelta(seconds=ago),
                        flavor=i % len(m.FLAVORS))


def _close(*widgets):
    for w in widgets:
        w.close()
        w.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)


class MoodTests(unittest.TestCase):
    def test_what_each_status_looks_like(self):
        self.assertEqual(m.mood_of(session(0, "idle"), NOW), "nap")
        self.assertEqual(m.mood_of(session(0, "working", 5), NOW), "work")
        self.assertEqual(m.mood_of(session(0, "approval", 5), NOW), "ask")
        self.assertEqual(m.mood_of(session(0, "waiting", 600), NOW), "ask")
        self.assertEqual(m.mood_of(session(0, "done", 2), NOW), "wave")
        self.assertEqual(m.mood_of(session(0, "done", 60), NOW), "happy")
        self.assertEqual(m.mood_of(session(0, "done", 3600), NOW), "nap")  # dozes off after a while

    def test_a_working_agent_that_went_quiet_naps(self):
        self.assertEqual(m.mood_of(session(0, "working", 9 * 60), NOW), "work")
        self.assertEqual(m.mood_of(session(0, "working", 11 * 60), NOW), "nap")

    def test_tips_say_who_and_what(self):
        tip = m.tip(session(1, "approval", 3), NOW)
        self.assertIn("Blueberry", tip)
        self.assertIn("needs your OK", tip)
        self.assertIn("proj1 (Claude)", tip)
        self.assertIn("napping", m.tip(session(0, "idle"), NOW))
        self.assertIn("finished", m.tip(session(0, "done", 30), NOW))


class FlavorTests(unittest.TestCase):
    def test_first_free_flavor_and_repeats_past_eight(self):
        self.assertEqual(free_flavor([]), 0)
        self.assertEqual(free_flavor([0, 1, 3]), 2)
        self.assertEqual(free_flavor(range(8)), 0)
        self.assertEqual(len(m.FLAVORS), 8)
        self.assertEqual(len({f.body for f in m.FLAVORS}), 8)

    def test_the_hub_gives_each_session_its_own_flavor_and_reuses_freed_ones(self):
        with tempfile.TemporaryDirectory() as d:
            storage = Storage(Path(d) / "history.db")
            hub = AgentHub(SimpleNamespace(settings=Settings(), storage=storage))
            try:
                for sid in ("a", "b", "c"):
                    hub.handle({"v": 1, "event": "SessionStart", "session": sid, "cwd": rf"C:\code\{sid}"})
                self.assertEqual([hub.sessions[s].flavor for s in "abc"], [0, 1, 2])
                hub.handle({"v": 1, "event": "SessionEnd", "session": "b", "cwd": r"C:\code\b"})
                hub.handle({"v": 1, "event": "SessionStart", "session": "d", "cwd": r"C:\code\d"})
                self.assertEqual(hub.sessions["d"].flavor, 1)
                self.assertEqual(hub.sessions["a"].flavor, 0)  # nobody changes color while it runs
            finally:
                hub.shutdown()
                QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
                storage.close()


class ShownTests(unittest.TestCase):
    def test_in_start_order_and_all_of_them_when_they_fit(self):
        crew = [session(2, "working", 1), session(0, "idle"), session(1, "approval")]
        shown, more = m.shown(crew, 4)
        self.assertEqual([s.id for s in shown], ["s0", "s1", "s2"])
        self.assertEqual(more, 0)

    def test_too_many_the_ones_that_need_you_get_the_seats(self):
        crew = [session(0, "idle", 900), session(1, "working", 5), session(2, "idle", 800),
                session(3, "approval", 2), session(4, "done", 3), session(5, "waiting", 1)]
        shown, more = m.shown(crew, 4)
        self.assertEqual(more, 2)
        self.assertEqual([s.id for s in shown], ["s1", "s3", "s4", "s5"])  # still in start order


class CrewTests(unittest.TestCase):
    def test_each_mochi_has_its_own_clock_and_is_forgotten_when_gone(self):
        crew = m.Crew(random.Random(1))
        a, b = session(0, "working", 1), session(1, "working", 1)
        crew.update(0.1, [a, b])
        self.assertNotEqual(crew.phase("s0"), crew.phase("s1"))
        crew.update(0.1, [a])
        self.assertEqual(crew.phase("s1"), crew.t)  # forgotten

    def test_pops_in_and_hops_when_clicked(self):
        crew = m.Crew(random.Random(1))
        a = session(0, "idle")
        crew.update(0.0, [a])
        self.assertLess(crew.appear("s0"), 0.1)
        crew.update(1.0, [a])
        self.assertAlmostEqual(crew.appear("s0"), 1.0)
        self.assertTrue(crew.calm([a], NOW))  # napping: few frames
        crew.hop("s0")
        crew.update(0.2, [a])
        self.assertGreater(crew.lift("s0"), 0.5)
        self.assertFalse(crew.calm([a], NOW))
        crew.update(0.5, [a])
        self.assertEqual(crew.lift("s0"), 0.0)

    def test_working_mochis_need_frames(self):
        crew = m.Crew(random.Random(1))
        a = session(0, "working", 1)
        crew.update(1.0, [a])
        self.assertFalse(crew.calm([a], NOW))


class PaintTests(unittest.TestCase):
    def test_every_flavor_and_mood_draws(self):
        for flavor in range(len(m.FLAVORS)):
            for mood in m.MOODS:
                img = QImage(40, 40, QImage.Format_ARGB32)
                img.fill(0)
                p = QPainter(img)
                m.paint(p, QPointF(20, 22), 24, flavor, mood, 0.7)
                p.end()
                center = QColor(img.pixel(20, 24))
                self.assertGreater(center.alpha(), 200, (flavor, mood))

    def test_the_flavor_colors_the_body(self):
        img = QImage(60, 60, QImage.Format_ARGB32)
        img.fill(0)
        p = QPainter(img)
        m.paint(p, QPointF(30, 32), 40, 1, "nap", 0.0)  # blueberry
        p.end()
        body = QColor(img.pixel(30, 36))
        self.assertGreater(body.blue(), body.red())

    def test_pixmap_for_lists(self):
        pm = m.pixmap(2, "work", 26, 2.0)
        self.assertEqual(pm.width(), 52)
        self.assertEqual(pm.deviceIndependentSize().width(), 26)


class _Ctrl:
    """Just enough of the controller for the timer views."""

    def __init__(self, sessions=()):
        self.settings, self.theme, self.icon = Settings(), theme_for("light"), QIcon()
        self.engine = TimerEngine(self.settings)
        self.today_count, self.track, self.whisper, self.panel = 0, None, None, None
        self.habit_standing, self.habit_ticks = None, {}
        self.gaming = SimpleNamespace(active=False, reading=None)
        self.opened = []
        self.set_sessions(sessions)

    def set_sessions(self, sessions):
        d = {s.id: s for s in sessions}
        self.agents = SimpleNamespace(sessions=d, pending={}, signal=lambda: "busy" if d else None,
                                      headline=lambda: "proj0: Working" if d else "",
                                      live_sessions=lambda: list(d.values()))

    def idle_seconds(self): return 0.0
    def agent_signal(self): return self.agents.signal()
    def current_outfit(self): return "blossom"
    def pomo_listening(self): return False
    def music_playing(self): return False
    def mode_label(self, mode=None): return (mode or self.engine.mode).label
    def mode_dot(self, mode=None): return None
    def open_panel(self, tab=None, attached=None): self.opened.append((tab, attached))


def live(i, status="working"):
    now = datetime.now()
    return AgentSession(f"s{i}", f"proj{i}", "", "claude", status, "Editing app.py",
                        started=now - timedelta(minutes=30 - i), last_event=now, flavor=i)


class IslandTests(unittest.TestCase):
    def setUp(self):
        from pomodoro.island import IslandWidget

        self.ctrl = _Ctrl()
        self.isl = IslandWidget(self.ctrl)
        self.isl._presence, self.isl._expand = 1.0, 0.0

    def tearDown(self):
        _close(self.isl)

    def settle_width(self):
        self.isl._update_targets()
        self.isl._crew_anim.stop()
        self.isl._crew_w = self.isl._crew_width()

    def test_the_pill_widens_for_each_mochi_and_shrinks_back(self):
        base = self.isl._pill()[0].width()
        self.ctrl.set_sessions([live(0)])
        self.settle_width()
        one = self.isl._pill()[0].width()
        self.ctrl.set_sessions([live(i) for i in range(4)])
        self.settle_width()
        four = self.isl._pill()[0].width()
        self.ctrl.set_sessions([live(i) for i in range(6)])
        self.settle_width()
        six = self.isl._pill()[0].width()
        self.assertLess(base, one)
        self.assertLess(one, four)
        self.assertLess(four, six)  # the "+2"
        self.assertEqual(len(self.isl._mochi_places()), 4)
        self.assertEqual(self.isl.pill_rect_global().width(), round(six))
        self.ctrl.set_sessions([])
        self.settle_width()
        self.assertEqual(self.isl._pill()[0].width(), base)
        self.assertFalse(self.isl.grab().isNull())

    def test_mochis_sit_after_pomo_and_before_the_time(self):
        self.ctrl.set_sessions([live(0), live(1)])
        self.settle_width()
        places = self.isl._mochi_places()
        pomo, size = self.isl._pomo_place()
        self.assertGreater(places[0][1].x() - places[0][2] / 2, pomo.x() + size / 2 - 2)
        self.assertLess(places[0][1].x(), places[1][1].x())
        self.assertFalse(self.isl.grab().isNull())

    def test_hover_shows_its_tip_and_a_click_opens_your_agents(self):
        self.ctrl.set_sessions([live(0), live(1, "approval")])
        self.settle_width()
        _session, anchor, _size = self.isl._mochi_places()[1]
        self.assertEqual(self.isl._mochi_at(anchor), "mochi:s1")
        self.assertIsNone(self.isl._mochi_at(QPointF(anchor.x(), anchor.y() + 30)))
        self.isl.open_mochi("s1")
        self.assertEqual(self.ctrl.opened, [("agents", "island")])
        self.assertGreater(self.isl.crew.lift("s1") + 1, 1.0 - 1e-9)  # the jump started
        self.isl._hot = "mochi:s1"
        self.ctrl.settings.panel_on = True
        self.isl._set_hover(True)
        self.assertEqual(self.ctrl.opened[-1], ("agents", "island"))

    def test_the_open_island_puts_them_on_the_agent_line(self):
        self.ctrl.set_sessions([live(0), live(1, "done")])
        self.isl._expand = 1.0
        places = self.isl._mochi_places()
        r = self.isl._expanded_rect()
        self.assertTrue(all(r.contains(anchor) for _s, anchor, _size in places))
        self.assertFalse(self.isl.grab().isNull())

    def test_turned_off_they_go_and_the_little_dot_is_back(self):
        self.ctrl.set_sessions([live(0)])
        self.ctrl.settings.agent_mochis = False
        self.settle_width()
        self.assertEqual(self.isl._crew_width(), 0.0)
        self.assertEqual(self.isl._mochi_places(), [])

    def test_not_in_gaming_mode(self):
        self.ctrl.set_sessions([live(0)])
        self.ctrl.gaming.active = True
        self.assertEqual(self.isl._crew_width(), 0.0)


class OrbTests(unittest.TestCase):
    def test_they_sit_on_the_rim_beside_pomo_clear_of_the_badges(self):
        from pomodoro.orb import OrbWidget

        ctrl = _Ctrl([live(i) for i in range(5)])
        ctrl.settings.focus_sound = "rain"  # the sounds badge shows on the upper-right rim
        orb = OrbWidget(ctrl)
        try:
            places = orb._mochi_places()
            self.assertEqual(len(places), 4)
            pomo = orb._pomo_anchor()
            pomo_half = 50 * orb._k() / 2
            sounds, radius, _ = orb._badges()["sounds"]
            for _s, anchor, size in places:
                self.assertGreater(abs(anchor.x() - pomo.x()), pomo_half + size / 2 - 1)
                self.assertGreater(abs(anchor.x() - sounds.x()), radius + size / 2 - 1)
            self.assertGreater(places[0][1].x(), pomo.x())  # the first agent sits on Pomo's right
            self.assertLess(places[1][1].x(), pomo.x())
            hot = orb._mochi_at(places[0][1])
            self.assertEqual(hot, f"mochi:{places[0][0].id}")
            self.assertTrue(orb._hit(places[0][1]))
            self.assertFalse(orb.grab().isNull())
        finally:
            _close(orb)

    def test_mochis_keep_frames_running_even_without_pomo(self):
        from pomodoro.orb import OrbWidget

        ctrl = _Ctrl()
        ctrl.settings.show_buddy = False
        orb = OrbWidget(ctrl)
        try:
            orb.show()
            self.assertFalse(orb._frames.isActive())
            ctrl.set_sessions([live(0)])
            orb.on_agents_changed()
            self.assertTrue(orb._frames.isActive())
        finally:
            _close(orb)


class AgentsTabTests(unittest.TestCase):
    def test_each_agent_has_its_mochi_in_the_list(self):
        from pomodoro.panel_pages import AgentsCard

        ctrl = _Ctrl([live(0), live(1, "approval")])
        ctrl.open_settings = lambda *_: None
        card = AgentsCard(ctrl)
        try:
            card.refresh()
            self.assertEqual(card.list.count(), 2)
            self.assertFalse(card.list.item(0).icon().isNull())
            self.assertIn("Strawberry", card.list.item(0).toolTip() + card.list.item(1).toolTip())
            ctrl.settings.agent_mochis = False
            card.refresh()
            self.assertTrue(card.list.item(0).icon().isNull())
        finally:
            _close(card)


if __name__ == "__main__":
    unittest.main()
