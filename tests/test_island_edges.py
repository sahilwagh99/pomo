"""The island on any edge: the geometry, remembering the spot, dragging it there (without breaking clicks),
the panel and Pomo's bubble following it, and the Notes row with its quick note."""
import json
import tempfile
import unittest
from datetime import date
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from PySide6.QtCore import QCoreApplication, QEvent, QPoint, QPointF, QRect, QRectF, Qt, QVariantAnimation
from PySide6.QtGui import QCursor, QGuiApplication, QIcon, QMouseEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from pomodoro import edges, notes, panel
from pomodoro.app import PomoApp
from pomodoro.config import Settings
from pomodoro.engine import TimerEngine
from pomodoro.theme import theme_for

AREA = QRectF(0, 0, 1920, 1040)
FRACTIONS = (0.0, 0.03, 0.25, 0.5, 0.75, 0.97, 1.0)


def _close(*widgets):
    for w in widgets:
        w.close()
        w.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)


def _inside(outer: QRectF, inner: QRectF) -> bool:
    e = 1e-6
    return (inner.left() >= outer.left() - e and inner.top() >= outer.top() - e
            and inner.right() <= outer.right() + e and inner.bottom() <= outer.bottom() + e)


def _flush(rect: QRectF, edge: str, area: QRectF) -> bool:
    return {"top": abs(rect.top() - area.top()), "bottom": abs(rect.bottom() - area.bottom()),
            "left": abs(rect.left() - area.left()), "right": abs(rect.right() - area.right())}[edge] < 1e-6


class GeometryTests(unittest.TestCase):
    def test_the_nearest_edge(self):
        self.assertEqual(edges.nearest_edge(QPointF(900, 4), AREA), "top")
        self.assertEqual(edges.nearest_edge(QPointF(900, 1030), AREA), "bottom")
        self.assertEqual(edges.nearest_edge(QPointF(10, 500), AREA), "left")
        self.assertEqual(edges.nearest_edge(QPointF(1900, 500), AREA), "right")
        self.assertEqual(edges.nearest_edge(QPointF(-300, 500), AREA), "left")  # past the edge counts too
        self.assertEqual(edges.nearest_edge(QPointF(900, 2000), AREA), "bottom")

    def test_it_doesnt_flicker_between_two_edges_near_a_corner(self):
        near_both = QPointF(60, 70)  # a little nearer the left than the top
        self.assertEqual(edges.nearest_edge(near_both, AREA), "left")
        self.assertEqual(edges.nearest_edge(near_both, AREA, current="top"), "top")  # not clearly nearer: stays
        self.assertEqual(edges.nearest_edge(QPointF(20, 120), AREA, current="top"), "left")  # clearly nearer: moves

    def test_how_far_along(self):
        self.assertAlmostEqual(edges.along_of("top", QPointF(960, 0), AREA), 0.5)
        self.assertAlmostEqual(edges.along_of("left", QPointF(0, 260), AREA), 0.25)
        self.assertEqual(edges.along_of("bottom", QPointF(-50, 0), AREA), 0.0)
        self.assertEqual(edges.along_of("right", QPointF(0, 5000), AREA), 1.0)
        spot = edges.spot("right", 0.25, AREA)
        self.assertEqual((spot.x(), spot.y()), (1920, 260))

    def test_every_edge_and_fraction_stays_on_screen(self):
        for area in (AREA, QRectF(1920, -200, 1280, 1024)):  # a second screen, above and to the right
            for edge in edges.EDGES:
                for along in FRACTIONS:
                    for w, h in ((212, 38), (52, 240), (392, 262), (110, 8)):
                        rect = edges.docked_rect(edge, along, w, h, area)
                        self.assertTrue(_inside(area, rect), (edge, along, w, h, rect))
                        self.assertTrue(_flush(rect, edge, area), (edge, along, rect))
                        self.assertEqual((rect.width(), rect.height()), (w, h))

    def test_centered_on_its_spot_until_a_corner_stops_it(self):
        rect = edges.docked_rect("bottom", 0.5, 212, 38, AREA)
        self.assertEqual((rect.center().x(), rect.bottom()), (960, 1040))
        corner = edges.docked_rect("bottom", 0.0, 212, 38, AREA)
        self.assertEqual(corner.left(), 0)  # tucked into the corner, not half off the screen

    def test_the_open_card_grows_out_of_the_pill_and_away_from_the_edge(self):
        for edge in edges.EDGES:
            for along in FRACTIONS:
                side = edges.is_side(edge)
                pill = edges.docked_rect(edge, along, *((52, 140) if side else (212, 38)), AREA)
                card = edges.docked_rect(edge, along, 392, 262, AREA)
                self.assertTrue(_flush(card, edge, AREA))
                if edge == "top":
                    self.assertGreater(card.bottom(), pill.bottom())
                elif edge == "bottom":
                    self.assertLess(card.top(), pill.top())
                elif edge == "left":
                    self.assertGreater(card.right(), pill.right())
                else:
                    self.assertLess(card.left(), pill.left())
                # and it overlaps the pill along the edge: it opens out of it, not somewhere else
                if side:
                    self.assertTrue(card.top() <= pill.top() + 1e-6 and card.bottom() >= pill.bottom() - 1e-6)
                else:
                    self.assertTrue(card.left() <= pill.left() + 1e-6 and card.right() >= pill.right() - 1e-6)

    def test_the_window_holds_the_most_the_island_takes_up(self):
        from pomodoro.island import CARD_MAX_H, EXPANDED, SIDE_ROOM, WIN_H, WIN_W

        for edge in edges.EDGES:
            for along in FRACTIONS:
                w, h = (EXPANDED[0], SIDE_ROOM) if edges.is_side(edge) else (EXPANDED[0], CARD_MAX_H)
                room = edges.docked_rect(edge, along, w, h, AREA)
                o = edges.window_origin(edge, room, WIN_W, WIN_H, AREA)
                self.assertTrue(_inside(QRectF(o.x(), o.y(), WIN_W, WIN_H), room), (edge, along))

    def test_the_outline_is_flat_on_its_edge_and_tucks_into_corners(self):
        for edge in edges.EDGES:
            rect = edges.docked_rect(edge, 0.5, 300, 120, AREA)
            path = edges.shape_path(rect, 28, 10, edges.look(edge), AREA)
            bounds = path.boundingRect()
            self.assertTrue(_flush(bounds, edge, AREA), edge)
            # the ears stick out along the edge, the far corners are rounded
            if edges.is_side(edge):
                self.assertAlmostEqual(bounds.height(), 140, delta=0.5)
            else:
                self.assertAlmostEqual(bounds.width(), 320, delta=0.5)
            corner = edges.docked_rect(edge, 0.0, 300, 120, AREA)
            self.assertTrue(_inside(AREA, edges.shape_path(corner, 28, 10, edges.look(edge), AREA).boundingRect()))

    def test_the_look_blends_through_mid_air(self):
        top, left = edges.look("top"), edges.look("left")
        self.assertEqual(edges.blend_looks(top, left, 0.0), top)
        self.assertEqual(edges.blend_looks(top, left, 1.0), left)
        self.assertEqual(edges.blend_looks(top, left, 0.5), edges.AFLOAT)
        for t in [i / 40 for i in range(41)]:
            for rounded, ear_in, ear_out in edges.blend_looks(top, left, t):
                self.assertFalse(rounded > 1e-9 and (ear_in > 1e-9 or ear_out > 1e-9), t)  # never both at once

    def test_cards_go_beside_the_island_on_the_other_edges(self):
        area = QRect(0, 0, 1920, 1040)
        bottom = QRect(764, 778, 392, 262)
        spot = edges.beside_island(bottom, 300, 200, area, 10, 14)
        self.assertLess(spot.y() + 200 - 14, bottom.top())  # above it
        left = QRect(0, 400, 392, 262)
        self.assertGreater(edges.beside_island(left, 300, 200, area, 10, 14).x() + 14, left.right())
        right = QRect(1528, 400, 392, 262)
        self.assertLess(edges.beside_island(right, 300, 200, area, 10, 14).x() + 300 - 14, right.left())
        self.assertIsNone(edges.beside_island(QRect(764, 0, 392, 262), 300, 200, area, 10, 14))  # the top: as before
        self.assertIsNone(edges.beside_island(QRect(1600, 700, 190, 190), 300, 200, area, 10, 14))  # the orb


class SettingsTests(unittest.TestCase):
    def test_the_spot_is_remembered(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "settings.json"
            s = Settings()
            s.island_edge, s.island_along, s.island_screen = "left", 0.3, "\\\\.\\DISPLAY2"
            s.save(path)
            back = Settings.load(path)
            self.assertEqual((back.island_edge, back.island_along, back.island_screen), ("left", 0.3, "\\\\.\\DISPLAY2"))

    def test_old_settings_keep_top_center_and_odd_values_are_put_right(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "settings.json"
            path.write_text(json.dumps({"daily_goal": 6}), encoding="utf-8")
            old = Settings.load(path)
            self.assertEqual((old.island_edge, old.island_along, old.island_screen), ("top", 0.5, ""))
            path.write_text(json.dumps({"island_edge": "diagonal", "island_along": 7}), encoding="utf-8")
            odd = Settings.load(path)
            self.assertEqual((odd.island_edge, odd.island_along), ("top", 1.0))
            self.assertIsInstance(odd.island_along, float)
            path.write_text(json.dumps({"island_along": "middle"}), encoding="utf-8")
            self.assertEqual(Settings.load(path).island_along, 0.5)


class _Ctrl:
    """Just enough of the controller for the island."""

    def __init__(self, **settings):
        self.settings, self.theme, self.icon = Settings(), theme_for("light"), QIcon()
        for key, value in settings.items():
            setattr(self.settings, key, value)
        self.engine = TimerEngine(self.settings)
        self.today_count, self.track, self.whisper, self.panel = 0, None, None, None
        self.habit_standing, self.habit_ticks = None, {}
        self.gaming = SimpleNamespace(active=False, reading=None)
        self.agents = SimpleNamespace(sessions={}, pending={}, signal=lambda: None, headline=lambda: "",
                                      live_sessions=lambda: [])
        self.opened, self.saved, self.asides, self.notes_opened, self.jotted = [], 0, 0, 0, []

    def idle_seconds(self): return 0.0
    def agent_connections(self): return {}
    def agent_signal(self): return None
    def current_outfit(self): return "blossom"
    def pomo_listening(self): return False
    def music_playing(self): return False
    def mode_label(self, mode=None): return (mode or self.engine.mode).label
    def mode_dot(self, mode=None): return None
    def open_panel(self, tab=None, attached=None): self.opened.append((tab, attached))
    def save_settings(self): self.saved += 1
    def panel_aside(self): self.asides += 1
    def open_notes(self, path=None): self.notes_opened += 1

    def add_to_daily_note(self, text):
        self.jotted.append(text)
        return True


def _send(widget, kind, global_pos: QPointF, button=Qt.LeftButton, buttons=Qt.LeftButton):
    local = QPointF(widget.mapFromGlobal(global_pos.toPoint()))
    QApplication.sendEvent(widget, QMouseEvent(kind, local, global_pos, button, buttons, Qt.NoModifier))


def _press(widget, at: QPointF):
    _send(widget, QEvent.MouseButtonPress, at)


def _move(widget, at: QPointF, buttons=Qt.LeftButton):
    _send(widget, QEvent.MouseMove, at, Qt.NoButton, buttons)


def _release(widget, at: QPointF):
    _send(widget, QEvent.MouseButtonRelease, at, Qt.LeftButton, Qt.NoButton)


def _settle_panel(pnl):
    """The panel fully grown, its pages laid out where they'll be."""
    pnl._grow.stop()
    pnl._set_morph(1.0)
    pnl._grown()  # the real cards again, not the picture of them it grows with
    QTest.qWait(50)


def _settled(isl, expand: float = 0.0):
    for anim in (isl._presence_anim, isl._expand_anim, isl._crew_anim, isl._music_anim, isl._shift_anim):
        anim.stop()
    isl._presence, isl._expand, isl._shift, isl._glide = 1.0, expand, 1.0, None
    isl._crew_w = isl._crew_width()


class IslandTests(unittest.TestCase):
    def make(self, **settings):
        from pomodoro.island import IslandWidget

        ctrl = _Ctrl(**settings)
        isl = IslandWidget(ctrl)
        isl.show()
        _settled(isl)
        self.addCleanup(_close, isl)
        return isl

    def area(self) -> QRectF:
        return QRectF(QGuiApplication.primaryScreen().availableGeometry())

    def test_new_and_old_users_get_top_center(self):
        isl = self.make()
        pill, area = QRectF(isl.pill_rect_global()), self.area()
        self.assertEqual(isl.edge, "top")
        self.assertEqual(pill.top(), area.top())
        self.assertAlmostEqual(pill.center().x(), area.center().x(), delta=1.0)
        self.assertEqual(isl.pos(), isl._origin)

    def test_it_comes_back_where_you_left_it_on_every_edge(self):
        area = self.area()
        for edge in edges.EDGES:
            for along in (0.0, 0.3, 1.0):
                isl = self.make(island_edge=edge, island_along=along, island_screen="a screen that's gone")
                self.assertEqual((isl.edge, isl.along), (edge, along))
                pill = QRectF(isl.pill_rect_global())
                self.assertTrue(_flush(pill, edge, area), (edge, along))
                self.assertTrue(_inside(area, pill))
                _settled(isl, 1.0)
                card = QRectF(isl.anchor_rect_global())
                self.assertTrue(_flush(card, edge, area) and _inside(area, card), (edge, along, card))
                window = QRectF(isl.geometry())
                self.assertTrue(_inside(window, card), (edge, along))  # the whole card fits in the window
                self.assertFalse(isl.grab().isNull())

    def test_upright_on_the_sides(self):
        isl = self.make(island_edge="left", island_along=0.5)
        pill = isl.pill_rect_global()
        self.assertGreater(pill.height(), pill.width())  # a column, not a pill on its side
        pomo, _size = isl._pomo_place()
        rect, _r = isl._pill()
        self.assertLess(pomo.y(), rect.center().y())  # Pomo on top
        self.assertAlmostEqual(pomo.x(), rect.center().x(), delta=1.0)
        flat = self.make(island_edge="bottom")
        pill = flat.pill_rect_global()
        self.assertGreater(pill.width(), pill.height())

    def test_a_click_is_still_a_click(self):
        isl = self.make(panel_on=True)
        center = QPointF(isl.pill_rect_global().center())
        _press(isl, center)
        _move(isl, center + QPointF(1, 1))  # a wobble, well under the drag distance
        _release(isl, center + QPointF(1, 1))
        self.assertEqual(isl.ctrl.opened, [(None, "island")])
        self.assertFalse(isl._dragging)
        self.assertEqual((isl.edge, isl.ctrl.saved), ("top", 0))

    def test_poking_pomo_is_still_a_poke(self):
        isl = self.make()
        pomo, size = isl._pomo_place()
        body = QPointF(isl.mapToGlobal(isl.pomo.body_center(pomo, size).toPoint()))
        with mock.patch.object(isl.pomo, "poke") as poke:
            _press(isl, body)
            _release(isl, body)
        poke.assert_called_once()
        self.assertFalse(isl._dragging)

    def test_drag_it_to_the_left_edge(self):
        isl = self.make()
        isl._hover = True
        area = self.area()
        start = QPointF(isl.pill_rect_global().center())
        _press(isl, start)
        step = start + QPointF(QApplication.startDragDistance() + 2, 0)
        _move(isl, step)
        self.assertTrue(isl._dragging)
        self.assertFalse(isl._hover)  # the open card tucks away while you drag
        self.assertEqual(isl.ctrl.asides, 1)  # and the panel steps aside
        self.assertEqual(isl.edge, "top")
        self.assertAlmostEqual(QRectF(isl.pill_rect_global()).center().x(), step.x(), delta=1.5)  # held where grabbed
        target = QPointF(area.left() + 6, area.top() + area.height() * 0.7)
        _move(isl, target)
        self.assertEqual(isl.edge, "left")
        self.assertIsNotNone(isl._glide)  # it glides round the corner, not jumps
        self.assertLess(isl._shift, 1.0)
        self.assertAlmostEqual(isl.along, 0.7, delta=0.01)
        _release(isl, target)
        self.assertFalse(isl._dragging)
        self.assertEqual(isl.ctrl.opened, [])  # a drag isn't a click
        s = isl.ctrl.settings
        self.assertEqual((s.island_edge, round(s.island_along, 2), isl.ctrl.saved), ("left", 0.7, 1))
        QTest.qWait(500)
        self.assertIsNone(isl._glide)
        self.assertTrue(_flush(QRectF(isl.pill_rect_global()), "left", area))
        self.assertEqual(isl.pos(), isl._origin)

    def test_a_button_never_starts_a_drag(self):
        isl = self.make()
        _settled(isl, 1.0)
        center, _radius = isl._buttons()["toggle"]
        at = QPointF(isl.mapToGlobal(center.toPoint()))
        _press(isl, at)
        _move(isl, at + QPointF(40, 30))
        _release(isl, at + QPointF(40, 30))
        self.assertFalse(isl._dragging)
        self.assertEqual(isl.edge, "top")

    def test_not_while_typing_a_time(self):
        isl = self.make()
        _settled(isl, 1.0)
        isl.begin_edit()
        at = QPointF(isl.mapToGlobal(isl._expanded_rect().center().toPoint())) + QPointF(0, 30)
        _press(isl, at)
        _move(isl, at + QPointF(0, 300))
        self.assertFalse(isl._dragging)
        isl._end_edit()

    def test_from_the_panel(self):
        isl = self.make()
        start = QPointF(isl.pill_rect_global().center())
        isl.drag_from_panel(start, start + QPointF(-200, 0))
        self.assertTrue(isl._dragging and isl._grabbed)
        self.assertLess(isl.pill_rect_global().center().x(), start.x() - 150)
        _release(isl, start + QPointF(-200, 0))
        self.assertFalse(isl._dragging or isl._grabbed)
        self.assertEqual(isl.ctrl.saved, 1)

    def test_from_the_panel_it_follows_the_mouse_until_the_button_comes_up(self):
        # the press went to the panel, so the island can't count on hearing the moves or the release
        from pomodoro import island as island_mod

        held = [True]
        with mock.patch.object(island_mod, "primary_down", lambda: held[0]):
            isl = self.make()
            area = self.area()
            start = QPointF(isl.pill_rect_global().center())
            isl.drag_from_panel(start, start + QPointF(0, 5))
            QCursor.setPos(QPoint(int(area.left()) + 4, int(area.center().y())))
            QTest.qWait(120)
            self.assertEqual(isl.edge, "left")
            self.assertTrue(isl._dragging)
            held[0] = False  # let go, wherever that is
            QTest.qWait(120)
        self.assertFalse(isl._dragging or isl._grabbed)
        self.assertEqual((isl.ctrl.settings.island_edge, isl.ctrl.saved), ("left", 1))

    def test_holding_the_button_on_it_doesnt_open_the_panel(self):
        isl = self.make(panel_on=True)
        at = QPointF(isl.pill_rect_global().center())
        _move(isl, at)
        self.assertTrue(isl._open_timer.isActive())
        _press(isl, at)
        self.assertFalse(isl._open_timer.isActive())  # you may be about to drag it
        _release(isl, at)

    def test_the_pill_shows_it_can_be_grabbed(self):
        isl = self.make()
        _move(isl, QPointF(isl.pill_rect_global().center()) + QPointF(isl.pill_rect_global().width() * 0.3, 0))
        self.assertEqual(isl.cursor().shape(), Qt.OpenHandCursor)

    def test_a_glide_passes_through_the_middle(self):
        isl = self.make(island_edge="top", island_along=0.1)
        before = QRectF(isl.pill_rect_global())
        isl._begin_drag(before.center())
        isl._drag_to(QPointF(self.area().left() + 3, before.center().y() + 200))
        isl._shift_anim.stop()
        isl._set_shift(0.5)
        o = QPointF(isl._origin)
        mid = isl._frame().rect.translated(o)
        after = QRectF(isl.pill_rect_global())
        self.assertTrue(min(before.left(), after.left()) - 1 <= mid.left() <= max(before.left(), after.left()) + 1)
        self.assertTrue(min(before.top(), after.top()) - 1 <= mid.top() <= max(before.top(), after.top()) + 1)
        self.assertFalse(isl.grab().isNull())
        isl._set_shift(1.0)
        isl._glided()
        isl._end_drag()

    def test_screens_changing_keep_it_on_its_edge(self):
        isl = self.make(island_edge="right", island_along=0.9)
        isl._area = QRectF(0, 0, 640, 480)  # as if the screen had shrunk...
        isl.ensure_on_screen()  # ...and was measured again
        self.assertEqual((isl.edge, isl.along), ("right", 0.9))
        self.assertTrue(_flush(QRectF(isl.pill_rect_global()), "right", self.area()))

    def test_pomos_bubble_goes_beside_him_on_a_side(self):
        from pomodoro.cheer import Whisper

        for edge, side in (("left", "left"), ("right", "right"), ("top", ""), ("bottom", "")):
            isl = self.make(island_edge=edge, island_along=0.5)
            bubble = Whisper(isl.ctrl)
            self.addCleanup(_close, bubble)
            anchor = isl.whisper_anchor()
            bubble.say("Halfway there!", anchor)
            self.assertEqual(bubble.tail_side, side)
            if side == "left":
                self.assertGreater(bubble.x(), anchor.right())
            elif side == "right":
                self.assertLess(bubble.x() + bubble.width(), anchor.left())
            elif edge == "bottom":
                self.assertLess(bubble.y() + bubble.height(), anchor.top() + 1)  # above him
            self.assertFalse(bubble.grab().isNull())


class NotesRowTests(unittest.TestCase):
    def make(self, edge="top"):
        from pomodoro.island import IslandWidget

        isl = IslandWidget(_Ctrl(island_edge=edge, panel_on=True))
        isl.show()
        _settled(isl, 1.0)
        self.addCleanup(_close, isl)
        return isl

    def test_a_labelled_notes_button_and_no_tiny_one(self):
        isl = self.make()
        self.assertNotIn("notes", isl._buttons())
        button = isl._notes_row()["notes"]
        self.assertEqual(isl._button_at(button.center()), "notes")
        at = QPointF(isl.mapToGlobal(button.center().toPoint()))
        _press(isl, at)
        _release(isl, at)
        self.assertEqual(isl.ctrl.notes_opened, 1)

    def test_a_quick_note_lands_in_todays_note(self):
        with tempfile.TemporaryDirectory() as folder:
            vault = notes.Vault(Path(folder) / "Notes")
            vault.ensure()
            app = SimpleNamespace(notes_window=None, notes_vault=lambda: vault)
            for edge in edges.EDGES:
                isl = self.make(edge)
                isl.ctrl.add_to_daily_note = lambda text: PomoApp.add_to_daily_note(app, text)
                box = isl._notes_row()["quicknote"]
                self.assertTrue(isl._expanded_rect().contains(box), edge)
                at = QPointF(isl.mapToGlobal(box.center().toPoint()))
                _press(isl, at)
                _release(isl, at)
                self.assertTrue(isl._noting and isl._note_edit.isVisible(), edge)
                self.assertTrue(QRectF(isl._note_edit.geometry()).intersects(box))
                isl._hover = False
                isl._update_targets()  # the pointer has gone, but you're typing: it stays open
                self.assertNotEqual(isl._expand_anim.state(), QVariantAnimation.Running)
                self.assertEqual(isl._expand, 1.0)
                QTest.keyClicks(isl._note_edit, f"a thought from the {edge}")
                QTest.keyClick(isl._note_edit, Qt.Key_Return)
                self.assertFalse(isl._noting)
                self.assertEqual(isl._said_text(), ("Added to today's note", True))
                self.assertEqual(isl._note_edit.text(), "")
                self.assertFalse(isl.grab().isNull())
            lines = vault.read(notes.daily_path(vault, date.today())).strip().splitlines()
            self.assertEqual([line.split(" ", 2)[2] for line in lines],
                             [f"a thought from the {edge}" for edge in edges.EDGES])

    def test_esc_lets_it_go(self):
        isl = self.make("left")
        isl.begin_note()
        QTest.keyClicks(isl._note_edit, "never mind")
        QTest.keyClick(isl._note_edit, Qt.Key_Escape)
        self.assertFalse(isl._noting)
        self.assertEqual((isl._note_edit.text(), isl.ctrl.jotted), ("", []))

    def test_an_empty_note_adds_nothing(self):
        isl = self.make()
        isl.begin_note()
        QTest.keyClick(isl._note_edit, Qt.Key_Return)
        self.assertFalse(isl._noting)
        self.assertEqual(isl.ctrl.jotted, [])

    def test_the_panel_doesnt_take_over_while_you_type(self):
        isl = self.make()
        isl.begin_note()
        isl._set_hover(True)
        self.assertEqual(isl.ctrl.opened, [])
        isl._end_note()


class _Blank(panel.Page):
    pass


class PanelOnEveryEdgeTests(unittest.TestCase):
    def setUp(self):
        self._pages = list(panel.PAGES)
        panel.PAGES.clear()
        panel.register("home", "Home", "home", _Blank)
        self.island = SimpleNamespace(dragged=[], drag_from_panel=lambda a, b: self.island.dragged.append((a, b)))
        self.ctrl = SimpleNamespace(theme=theme_for("light"), settings=Settings(), save_settings=lambda: None,
                                    island=self.island, stickies=SimpleNamespace(new_note=lambda: None),
                                    engine=SimpleNamespace(mode=None, state=None))
        self.panel = panel.Panel(self.ctrl)

    def tearDown(self):
        _close(self.panel)
        panel.PAGES[:] = self._pages

    def test_it_opens_away_from_the_edge(self):
        area = QGuiApplication.primaryScreen().availableGeometry()
        for edge, pill in (("left", QRect(area.left(), 300, 52, 140)), ("right", QRect(area.right() - 51, 300, 52, 140)),
                           ("bottom", QRect(300, area.bottom() - 37, 212, 38))):
            self.panel.open_at(pill, "island", edge=edge)
            geo, card = self.panel.geometry(), self.panel._card_rect()
            self.assertTrue(area.contains(geo), edge)
            if edge == "left":
                self.assertEqual((geo.left(), card.left()), (area.left(), 0))
            elif edge == "right":
                self.assertEqual(geo.right(), area.right())
                self.assertEqual(card.right(), geo.width())
            else:
                self.assertEqual(geo.bottom(), area.bottom())
                self.assertEqual(card.bottom(), geo.height())
            self.panel._set_morph(0.0)  # it grows out of the pill, on the pill's edge
            start, _r = self.panel._grown_rect()
            self.assertEqual(start.toRect().size(), pill.size())
            self.assertFalse(self.panel.grab().isNull())
            self.panel.close_panel(animate=False)

    def test_dragging_on_the_pill_moves_the_island(self):
        pill = QRect(500, 0, 212, 38)
        self.panel.open_at(pill, "island")
        start = QPointF(pill.center())
        _press(self.panel.content, start)
        _move(self.panel.content, start + QPointF(3, 0))  # not yet: it might be a click on a tab
        self.assertEqual(self.island.dragged, [])
        _move(self.panel.content, start + QPointF(80, 0))
        self.assertEqual(len(self.island.dragged), 1)
        self.assertEqual(self.island.dragged[0][0], start)
        self.assertFalse(self.panel.isVisible())

    def test_dragging_anywhere_on_the_panel_moves_the_island(self):
        # the panel is what you see when you reach for the island: grab it anywhere (1.18.0 only took the pill)
        from PySide6.QtWidgets import QLabel

        self.panel.open_at(QRect(500, 0, 212, 38), "island")
        card = panel.Card(self.ctrl, "Clock")
        card.body.addWidget(QLabel("12:54"))
        self.panel._pages["home"].add(card)
        _settle_panel(self.panel)
        start = QPointF(card.mapToGlobal(card.rect().center()))
        _press(card, start)
        _move(card, start + QPointF(-4, 0))  # not yet: it might be a click
        self.assertEqual(self.island.dragged, [])
        _move(card, start + QPointF(-120, 40))
        self.assertEqual([d[0] for d in self.island.dragged], [start])
        self.assertFalse(self.panel.isVisible())

    def test_choosing_text_or_moving_a_slider_isnt_a_drag(self):
        from PySide6.QtWidgets import QPlainTextEdit, QSlider

        self.panel.open_at(QRect(500, 0, 212, 38), "island")
        jot, slider = QPlainTextEdit("a thought to select"), QSlider(Qt.Horizontal)
        self.panel._pages["home"].add(jot)
        self.panel._pages["home"].add(slider)
        _settle_panel(self.panel)
        for widget in (jot.viewport(), slider):
            start = QPointF(widget.mapToGlobal(widget.rect().center()))
            _press(widget, start)
            _move(widget, start + QPointF(80, 0))
            _release(widget, start + QPointF(80, 0))
        self.assertEqual(self.island.dragged, [])
        self.assertTrue(self.panel.isVisible())
        self.panel.close_panel(animate=False)


if __name__ == "__main__":
    unittest.main()
