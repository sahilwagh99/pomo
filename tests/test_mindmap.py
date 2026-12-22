"""The mind map: its model, outline and Mermaid text, layout and painting, and the window driven like a user would."""
import random
import tempfile
import unittest
from pathlib import Path

from PySide6.QtCore import QPoint, QPointF, Qt
from PySide6.QtGui import QColor, QIcon
from PySide6.QtTest import QTest

from pomodoro import mindmap as mm
from pomodoro.config import Settings
from pomodoro.mindmap import MindMap, Node
from pomodoro.notes import Vault
from pomodoro.theme import theme_for


def gone(*widgets):
    """Close and delete windows now, inside the test that made them, so nothing of theirs runs in a later test."""
    from PySide6.QtCore import QCoreApplication, QEvent

    for w in widgets:
        w.close()
        w.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)

SQL = """# SQL
- Basics
  - SELECT and WHERE
  - GROUP BY
- Joins
  - INNER JOIN
  - LEFT JOIN
- Indexes
  - B-tree
- Practice
  - 10 problems
  - Explain a plan
"""


def texts(node: Node) -> list:
    """The tree as nested lists of text, to compare structure."""
    return [node.text, [texts(c) for c in node.children]]


def by_text(m: MindMap, text: str) -> Node:
    return next(n for n in m.root.walk() if n.text == text)


# ------------------------------------------------------------------ the model
class ModelTests(unittest.TestCase):
    def setUp(self):
        self.m = mm.from_markdown(SQL)

    def test_add_child_and_sibling(self):
        basics = by_text(self.m, "Basics")
        child = self.m.add_child(basics.id, "ORDER BY")
        self.assertEqual([c.text for c in basics.children], ["SELECT and WHERE", "GROUP BY", "ORDER BY"])
        sib = self.m.add_sibling(basics.children[0].id, "  LIMIT \n ")
        self.assertEqual(sib.text, "LIMIT")
        self.assertEqual(basics.children[1].id, sib.id)
        on_root = self.m.add_sibling(self.m.root.id, "Views")  # on the main idea: a new branch
        self.assertIs(self.m.parent(on_root.id), self.m.root)
        self.assertEqual(self.m.parent(child.id).id, basics.id)
        self.assertEqual(self.m.depth(child.id), 2)

    def test_add_child_unfolds_the_parent(self):
        joins = by_text(self.m, "Joins")
        self.m.set_collapsed(joins.id, True)
        self.m.add_child(joins.id, "CROSS JOIN")
        self.assertFalse(joins.collapsed)

    def test_delete_takes_the_branch_and_picks_a_neighbor(self):
        basics = by_text(self.m, "Basics")
        nxt = self.m.delete(basics.id)
        self.assertIsNone(self.m.find(basics.id))
        self.assertFalse(any(n.text == "SELECT and WHERE" for n in self.m.root.walk()))
        self.assertEqual(nxt.text, "Joins")  # the first one goes: the next one is picked
        self.assertEqual(self.m.delete(by_text(self.m, "Explain a plan").id).text, "10 problems")
        self.assertEqual(self.m.delete(by_text(self.m, "B-tree").id).text, "Indexes")  # an only child: its parent
        self.assertIsNone(self.m.delete(self.m.root.id))  # the main idea stays

    def test_move_refuses_its_own_branch(self):
        joins, inner = by_text(self.m, "Joins"), by_text(self.m, "INNER JOIN")
        self.assertFalse(self.m.move(joins.id, inner.id))
        self.assertFalse(self.m.move(joins.id, joins.id))
        self.assertFalse(self.m.move(self.m.root.id, joins.id))
        self.assertFalse(self.m.can_undo)
        practice = by_text(self.m, "Practice")
        self.m.set_collapsed(practice.id, True)
        self.assertTrue(self.m.move(inner.id, practice.id))
        self.assertIs(self.m.parent(inner.id), practice)
        self.assertEqual(practice.children[-1].id, inner.id)
        self.assertFalse(practice.collapsed)
        self.assertEqual([c.text for c in joins.children], ["LEFT JOIN"])

    def test_reorder_among_siblings(self):
        joins = by_text(self.m, "Joins")
        self.assertTrue(self.m.reorder(joins.id, -1))
        self.assertEqual([c.text for c in self.m.root.children], ["Joins", "Basics", "Indexes", "Practice"])
        self.assertFalse(self.m.reorder(joins.id, -1))
        self.assertFalse(self.m.reorder(self.m.root.id, 1))
        self.assertTrue(self.m.reorder(by_text(self.m, "Indexes").id, 1))
        self.assertEqual(self.m.root.children[-1].text, "Indexes")

    def test_collapse_and_expand(self):
        joins = by_text(self.m, "Joins")
        self.assertFalse(self.m.set_collapsed(self.m.root.id, True))
        self.assertFalse(self.m.set_collapsed(by_text(self.m, "B-tree").id, True))  # nothing under it
        self.assertTrue(self.m.toggle(joins.id))
        self.assertTrue(joins.collapsed)
        self.assertTrue(self.m.toggle(joins.id))
        self.assertFalse(joins.collapsed)
        self.assertTrue(self.m.collapse_all())
        self.assertTrue(all(c.collapsed for c in self.m.root.children))
        self.assertFalse(self.m.root.collapsed)
        self.assertTrue(self.m.expand_all())
        self.assertFalse(any(n.collapsed for n in self.m.root.walk()))
        self.assertFalse(self.m.expand_all())

    def test_undo_and_redo(self):
        before = texts(self.m.root)
        basics = by_text(self.m, "Basics")
        self.m.add_child(basics.id, "HAVING")
        self.m.rename(basics.id, "The basics")
        self.m.delete(by_text(self.m, "Joins").id)
        after = texts(self.m.root)
        self.assertTrue(self.m.undo() and self.m.undo() and self.m.undo())
        self.assertEqual(texts(self.m.root), before)
        self.assertFalse(self.m.undo())
        self.assertTrue(self.m.redo() and self.m.redo() and self.m.redo())
        self.assertEqual(texts(self.m.root), after)
        self.assertFalse(self.m.redo())
        self.m.undo()
        self.m.add_child(self.m.root.id, "Fresh")  # a new change ends the redo trail
        self.assertFalse(self.m.can_redo)
        self.assertTrue(self.m.revert())
        self.assertFalse(any(n.text == "Fresh" for n in self.m.root.walk()))
        self.assertFalse(self.m.can_redo)

    def test_ids_survive_undo(self):
        joins = by_text(self.m, "Joins")
        self.m.rename(joins.id, "Joining")
        self.m.undo()
        self.assertEqual(self.m.find(joins.id).text, "Joins")


# ------------------------------------------------------------------ text formats
class OutlineTests(unittest.TestCase):
    def test_markdown_shape(self):
        m = MindMap(Node("Root", [Node("A", [Node("A1", [Node("A1a")])]), Node("B")]))
        self.assertEqual(mm.to_markdown(m), "# Root\n- A\n  - A1\n    - A1a\n- B\n")

    def test_round_trip_is_exact(self):
        tricky = MindMap(Node("C# notes", [
            Node("- a dash", [Node("1. numbered"), Node("#tag"), Node("")]),
            Node("[ ] a box", [Node("* star", [Node("deep", [Node("deeper")])])]),
            Node("plain"),
        ]))
        out = mm.to_markdown(tricky)
        back = mm.from_markdown(out)
        self.assertEqual(texts(back.root), texts(tricky.root))
        self.assertEqual(mm.to_markdown(back), out)
        sql = mm.from_markdown(SQL)
        self.assertEqual(mm.to_markdown(sql), SQL)

    def test_tolerant_parsing(self):
        messy = ("---\ntags: [study]\n---\n\n"
                 "Cooking\n\n"
                 "* Breakfast\n"
                 "\t+ Eggs\n"
                 "\t\t1. Scrambled\n"
                 "\t\t2) Fried\n\n"
                 "    + Toast\n"
                 "* Dinner\n"
                 "```\n- not an idea\n```\n"
                 "---\n")
        m = mm.from_markdown(messy)
        self.assertEqual(texts(m.root), ["Cooking", [
            ["Breakfast", [["Eggs", [["Scrambled", []], ["Fried", []]]], ["Toast", []]]],
            ["Dinner", []]]])

    def test_headings_are_levels(self):
        m = mm.from_markdown("# Trip\n\n## Packing\n- socks\n- charger\n### Snacks\n- grapes\n"
                             "## Route\nTake the coast road\n")
        self.assertEqual(texts(m.root), ["Trip", [
            ["Packing", [["socks", []], ["charger", []], ["Snacks", [["grapes", []]]]]],
            ["Route", [["Take the coast road", []]]]]])

    def test_empty_text(self):
        self.assertEqual(mm.from_markdown("").root.text, "")
        self.assertEqual(mm.from_markdown("\n\n").root.children, [])

    def test_mermaid_export(self):
        m = mm.from_markdown("# SQL\n- Basics\n  - SELECT (all)\n- Joins\n")
        out = mm.to_mermaid(m)
        lines = out.splitlines()
        self.assertEqual(lines[0], "mindmap")
        self.assertEqual(lines[1], "  root((SQL))")
        self.assertEqual(lines[2], "    Basics")
        self.assertTrue(lines[3].startswith("      ") and lines[3].strip().endswith('["SELECT (all)"]'))
        self.assertEqual(lines[4], "    Joins")
        quoted = mm.to_mermaid(MindMap(Node('Say "hi" (twice)')))
        self.assertIn('root(("Say #quot;hi#quot; (twice)"))', quoted)

    def test_mermaid_round_trip_and_reading(self):
        m = mm.from_markdown(SQL)
        back = mm.from_mermaid(mm.to_mermaid(m))
        self.assertEqual(texts(back.root), texts(m.root))
        hand = ("mindmap\n  root((Plants))\n    Leaves\n      ::icon(fa fa-leaf)\n      id1[Green]\n"
                "      id2(Round)\n    Roots:::big\n      %% a comment\n      Deep\n")
        self.assertEqual(texts(mm.from_mermaid(hand).root),
                         ["Plants", [["Leaves", [["Green", []], ["Round", []]]], ["Roots", [["Deep", []]]]]])

    def test_from_text_finds_a_mermaid_block(self):
        note = "Some words first.\n\n```mermaid\nmindmap\n  root((Cats))\n    Naps\n```\n"
        self.assertEqual(texts(mm.from_text(note).root), ["Cats", [["Naps", []]]])
        self.assertEqual(mm.from_text("# Dogs\n- Walks\n").root.text, "Dogs")


# ------------------------------------------------------------------ layout and painting
def random_map(seed: int, count: int) -> MindMap:
    rng = random.Random(seed)
    words = "idea plan read notes join index loop graph tree cache test build ship rest walk tea".split()
    root = Node("Main idea")
    nodes = [root]
    for _ in range(count):
        parent = rng.choice(nodes[: max(1, len(nodes))])
        n = rng.choice((1, 1, 2, 3, 5, 14))
        node = Node(" ".join(rng.choice(words) for _ in range(n)) if rng.random() > 0.03 else "")
        parent.children.append(node)
        nodes.append(node)
    for node in nodes[1:]:
        if node.children and rng.random() < 0.08:
            node.collapsed = True
    return MindMap(root)


class LayoutTests(unittest.TestCase):
    theme = theme_for("light")

    def test_sides_balance(self):
        m = mm.from_markdown(SQL)
        for i, size in enumerate((6, 1, 3, 2, 5)):
            branch = m.add_child(m.root.id, f"More {i}")
            for j in range(size):
                m.add_child(branch.id, f"leaf {j}")
        lay = mm.layout(m, self.theme)
        first = [lay.boxes[c.id] for c in m.root.children]
        self.assertTrue(any(b.side == 1 for b in first) and any(b.side == -1 for b in first))

        def extent(side):
            rs = [b.rect for b in lay.boxes.values() if b.side == side]
            return max(r.bottom() for r in rs) - min(r.top() for r in rs)

        tallest = max(max(b.rect.bottom() for b in lay.boxes.values() if b.node_id in lay.subtree(f.node_id))
                      - min(b.rect.top() for b in lay.boxes.values() if b.node_id in lay.subtree(f.node_id))
                      for f in first)
        self.assertLessEqual(abs(extent(1) - extent(-1)), tallest)
        root = lay.boxes[m.root.id].rect
        self.assertAlmostEqual(root.center().x(), 0)
        for box in lay.boxes.values():
            if box.side > 0:
                self.assertGreater(box.rect.left(), root.right())
            elif box.side < 0:
                self.assertLess(box.rect.right(), root.left())

    def test_right_side_first_and_in_order(self):
        m = mm.from_markdown("# X\n- a\n- b\n- c\n")
        lay = mm.layout(m, self.theme)
        sides = [lay.boxes[c.id].side for c in m.root.children]
        self.assertEqual(sides, [1, 1, -1])
        a, b = (lay.boxes[c.id].rect for c in m.root.children[:2])
        self.assertLess(a.top(), b.top())

    def test_no_overlaps_on_a_big_map(self):
        for seed in (1, 2):
            m = random_map(seed, 260)
            lay = mm.layout(m, self.theme)
            rects = [b.rect for b in lay.boxes.values()]
            self.assertGreater(len(rects), 100)
            for i, a in enumerate(rects):
                for b in rects[i + 1:]:
                    self.assertFalse(a.adjusted(0.5, 0.5, -0.5, -0.5).intersects(b), f"{a} overlaps {b}")
            for box in lay.boxes.values():
                self.assertLessEqual(box.text_rect.width(), mm.MAX_TEXT_W + 4)

    def test_folded_branches_hide_and_count(self):
        m = mm.from_markdown(SQL)
        joins = by_text(m, "Joins")
        m.add_child(joins.children[0].id, "ON clause")
        m.set_collapsed(joins.id, True)
        lay = mm.layout(m, self.theme)
        self.assertIn(joins.id, lay.boxes)
        self.assertEqual(lay.boxes[joins.id].hidden, 3)
        for node in joins.walk():
            if node is not joins:
                self.assertNotIn(node.id, lay.boxes)
        self.assertTrue(lay.bounds.contains(mm.knob_rect(lay.boxes[joins.id])))
        knob = mm.knob_rect(lay.boxes[joins.id]).center()
        self.assertEqual(lay.knob_at(knob), joins.id)

    def test_branches_keep_their_color(self):
        m = mm.from_markdown(SQL)
        lay = mm.layout(m, self.theme)
        colors = [lay.boxes[c.id].color.name() for c in m.root.children]
        self.assertEqual(len(set(colors)), len(colors))
        for branch in m.root.children:
            for node in branch.walk():
                self.assertEqual(lay.boxes[node.id].color.name(), lay.boxes[branch.id].color.name())
        for key in ("light", "dark", "sakura", "midnight"):
            self.assertGreaterEqual(len(mm.branch_colors(theme_for(key))), 6)

    def test_hit_testing(self):
        m = mm.from_markdown(SQL)
        lay = mm.layout(m, self.theme)
        basics = by_text(m, "Basics")
        self.assertEqual(lay.node_at(lay.boxes[basics.id].rect.center()), basics.id)
        self.assertEqual(lay.node_at(QPointF(0, 0)), m.root.id)
        self.assertIsNone(lay.node_at(QPointF(0, 9999)))
        self.assertEqual(lay.subtree(basics.id), {basics.id} | {c.id for c in basics.children})

    def test_render_image(self):
        for key in ("light", "dark"):
            theme = theme_for(key)
            img = mm.render_image(mm.from_markdown(SQL), theme, scale=1.0)
            self.assertFalse(img.isNull())
            self.assertGreater(img.width(), 300)
            page = QColor(theme.page).rgb()
            self.assertEqual(img.pixel(1, 1), page)
            center = img.pixelColor(img.width() // 2, img.height() // 2)
            self.assertNotEqual(center.rgb(), page)  # the main idea is drawn in the middle


# ------------------------------------------------------------------ the window
class Ctrl:
    """Just enough of the app for the window."""

    def __init__(self, root: Path):
        self.settings = Settings()
        self.theme = theme_for("light")
        self.icon = QIcon()
        self.vault = Vault(root)
        self.saves = 0

    def notes_vault(self):
        return self.vault

    def save_settings(self):
        self.saves += 1


class FakeClipboard:
    text = ""

    def setText(self, text):
        self.text = text


class WindowTests(unittest.TestCase):
    def setUp(self):
        from pomodoro.mindmap_window import MindMapWindow

        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.ctrl = Ctrl(self.root / "vault")
        self.win = MindMapWindow(self.ctrl)
        self.win.resize(1000, 640)
        self.win.show()
        self.canvas = self.win.canvas

    def tearDown(self):
        gone(self.win)
        self.tmp.cleanup()

    def key(self, key, mods=Qt.NoModifier):
        QTest.keyClick(self.canvas, key, mods)

    def type_in_editor(self, text, enter=True):
        self.assertIsNotNone(self.canvas.editing)
        QTest.keyClicks(self.canvas.editor, text)
        if enter:
            QTest.keyClick(self.canvas.editor, Qt.Key_Return)

    def test_starts_with_a_starter_map(self):
        self.assertEqual(self.win.map.root.text, "My idea")
        self.assertEqual(len(self.win.map.root.children), 3)
        self.assertEqual(self.win.title.text(), "My idea")
        self.assertEqual(self.win.selected_id, self.win.map.root.id)

    def test_starts_from_the_draft(self):
        from pomodoro.mindmap_window import MindMapWindow

        ctrl = Ctrl(self.root / "vault")
        ctrl.settings.mindmap_draft = SQL
        win = MindMapWindow(ctrl)
        self.assertEqual(win.outline(), SQL)
        self.assertFalse(win.map.can_undo)
        gone(win)

    def test_tab_enter_and_typing(self):
        self.key(Qt.Key_Tab)  # a new idea under the main one, straight into editing
        self.type_in_editor("Plan")
        plan = self.win.selected_node()
        self.assertEqual(plan.text, "Plan")
        self.assertIs(self.win.map.parent(plan.id), self.win.map.root)
        self.key(Qt.Key_Tab)
        self.type_in_editor("Step one")
        self.key(Qt.Key_Return)  # a sibling
        self.type_in_editor("Step two")
        self.assertEqual([c.text for c in plan.children], ["Step one", "Step two"])
        self.assertIn("- Plan\n  - Step one\n  - Step two\n", self.win.outline())
        self.key(Qt.Key_Z, Qt.ControlModifier)  # each new idea, typed name and all, is one undo step
        plan = self.win.map.find(plan.id)  # undo brings back a copy of the tree: look ideas up by id
        self.assertEqual([c.text for c in plan.children], ["Step one"])
        self.key(Qt.Key_Y, Qt.ControlModifier)
        plan = self.win.map.find(plan.id)
        self.assertEqual([c.text for c in plan.children], ["Step one", "Step two"])

    def test_tab_while_typing_names_then_goes_deeper(self):
        self.key(Qt.Key_Tab)
        self.type_in_editor("Outer", enter=False)
        QTest.keyClick(self.canvas.editor, Qt.Key_Tab)
        self.type_in_editor("Inner")
        outer = by_text(self.win.map, "Outer")
        self.assertEqual([c.text for c in outer.children], ["Inner"])

    def test_an_empty_new_idea_goes_away(self):
        count = len(self.win.map.nodes())
        self.key(Qt.Key_Tab)
        QTest.keyClick(self.canvas.editor, Qt.Key_Escape)
        self.assertEqual(len(self.win.map.nodes()), count)
        self.key(Qt.Key_Tab)
        QTest.keyClick(self.canvas.editor, Qt.Key_Return)
        self.assertEqual(len(self.win.map.nodes()), count)
        self.assertEqual(self.win.selected_id, self.win.map.root.id)
        self.assertIsNone(self.canvas.editing)
        self.assertFalse(self.canvas.editor.isVisible())

    def test_rename_in_place(self):
        first = self.win.map.root.children[0]
        self.canvas.select(first.id)
        self.key(Qt.Key_F2)
        self.assertTrue(self.canvas.editor.isVisible())
        self.assertEqual(self.canvas.editor.selectedText(), first.text)
        self.type_in_editor("Why I care")
        self.assertEqual(first.text, "Why I care")
        QTest.keyClicks(self.canvas, "W")  # typing on a selected idea starts over with what you type
        self.type_in_editor("ow")
        self.assertEqual(first.text, "Wow")
        self.key(Qt.Key_F2)
        self.type_in_editor("nope", enter=False)
        QTest.keyClick(self.canvas.editor, Qt.Key_Escape)  # Esc puts it back
        self.assertEqual(first.text, "Wow")
        self.key(Qt.Key_Z, Qt.ControlModifier)
        self.assertEqual(self.win.map.find(first.id).text, "Why I care")

    def test_double_click_edits(self):
        first = self.win.map.root.children[0]
        point = self.canvas.to_screen(self.canvas.lay.boxes[first.id].rect).center().toPoint()
        QTest.mouseDClick(self.canvas, Qt.LeftButton, Qt.NoModifier, point)
        self.assertEqual(self.canvas.editing, first.id)
        self.canvas.cancel_edit()

    def test_delete_fold_and_undo(self):
        self.win.set_outline(SQL, record=False)
        joins = by_text(self.win.map, "Joins")
        self.canvas.select(joins.id)
        self.key(Qt.Key_Space)
        self.assertTrue(joins.collapsed)
        self.assertNotIn(joins.children[0].id, self.canvas.lay.boxes)
        self.key(Qt.Key_Space)
        self.assertFalse(joins.collapsed)
        self.key(Qt.Key_Delete)
        self.assertIsNone(self.win.map.find(joins.id))
        self.assertEqual(self.win.selected_node().text, "Basics")
        self.key(Qt.Key_Backspace)
        self.assertEqual([c.text for c in self.win.map.root.children], ["Indexes", "Practice"])
        self.key(Qt.Key_Z, Qt.ControlModifier)
        self.key(Qt.Key_Z, Qt.ControlModifier)
        self.assertEqual(self.win.outline(), SQL)
        self.canvas.select(self.win.map.root.id)
        self.key(Qt.Key_Delete)  # the main idea stays
        self.assertEqual(self.win.outline(), SQL)

    def test_buttons(self):
        self.win.set_outline(SQL, record=False)
        self.win.collapse_btn.click()
        self.assertTrue(all(c.collapsed for c in self.win.map.root.children))
        self.win.expand_btn.click()
        self.assertFalse(any(n.collapsed for n in self.win.map.root.walk()))
        self.canvas.select(by_text(self.win.map, "Indexes").id)
        self.win.child_btn.click()
        self.type_in_editor("Hash")
        self.win.sibling_btn.click()
        self.type_in_editor("GiST")
        self.assertEqual([c.text for c in by_text(self.win.map, "Indexes").children], ["B-tree", "Hash", "GiST"])
        self.win.delete_btn.click()
        self.assertEqual(self.win.selected_node().text, "Hash")
        self.win.undo_btn.click()
        self.assertIsNotNone(by_text(self.win.map, "GiST"))
        self.win.fit_btn.click()
        self.assertTrue(self.canvas.auto_fit)

    def test_arrow_keys_walk_the_map(self):
        self.win.set_outline(SQL, record=False)
        m, lay = self.win.map, self.canvas.lay
        self.key(Qt.Key_Right)
        right = self.win.selected_node()
        self.assertEqual(lay.boxes[right.id].side, 1)
        self.assertIs(m.parent(right.id), m.root)
        self.key(Qt.Key_Right)
        self.assertIs(m.parent(self.win.selected_id), right)
        self.key(Qt.Key_Left)
        self.assertEqual(self.win.selected_id, right.id)
        self.key(Qt.Key_Left)
        self.assertEqual(self.win.selected_id, m.root.id)
        self.key(Qt.Key_Left)
        left = self.win.selected_node()
        self.assertEqual(self.canvas.lay.boxes[left.id].side, -1)
        self.key(Qt.Key_Left)
        self.assertIs(m.parent(self.win.selected_id), left)
        self.key(Qt.Key_Right)
        self.assertEqual(self.win.selected_id, left.id)
        self.canvas.select(by_text(m, "Basics").id)
        self.key(Qt.Key_Down)
        self.assertEqual(self.win.selected_node().text, "Joins")
        self.key(Qt.Key_Up)
        self.assertEqual(self.win.selected_node().text, "Basics")
        self.key(Qt.Key_Down, Qt.AltModifier)  # Alt moves it instead
        self.assertEqual([c.text for c in m.root.children][:2], ["Joins", "Basics"])

    def test_drag_onto_another_idea(self):
        self.win.set_outline(SQL, record=False)
        m, c = self.win.map, self.canvas
        inner, practice = by_text(m, "INNER JOIN"), by_text(m, "Practice")
        start = c.to_screen(c.lay.boxes[inner.id].rect).center().toPoint()
        end = c.to_screen(c.lay.boxes[practice.id].rect).center().toPoint()
        QTest.mousePress(c, Qt.LeftButton, Qt.NoModifier, start)
        QTest.mouseMove(c, start + (end - start) / 2)
        QTest.mouseMove(c, end)
        self.assertEqual(c._drop, practice.id)
        QTest.mouseRelease(c, Qt.LeftButton, Qt.NoModifier, end)
        self.assertIs(m.parent(inner.id), practice)
        self.assertEqual(self.win.selected_id, inner.id)
        joins = by_text(m, "Joins")  # an idea can't go into its own branch
        start = c.to_screen(c.lay.boxes[joins.id].rect).center().toPoint()
        end = c.to_screen(c.lay.boxes[joins.children[0].id].rect).center().toPoint()
        QTest.mousePress(c, Qt.LeftButton, Qt.NoModifier, start)
        QTest.mouseMove(c, start + (end - start) / 2)
        QTest.mouseMove(c, end)
        self.assertIsNone(c._drop)
        QTest.mouseRelease(c, Qt.LeftButton, Qt.NoModifier, end)
        self.assertIs(m.parent(joins.id), m.root)

    def test_click_selects_and_drag_on_empty_space_pans(self):
        first = self.win.map.root.children[0]
        point = self.canvas.to_screen(self.canvas.lay.boxes[first.id].rect).center().toPoint()
        QTest.mouseClick(self.canvas, Qt.LeftButton, Qt.NoModifier, point)
        self.assertEqual(self.win.selected_id, first.id)
        pan = QPointF(self.canvas.pan)
        QTest.mousePress(self.canvas, Qt.LeftButton, Qt.NoModifier, QPoint(20, 20))  # empty space in a corner
        QTest.mouseMove(self.canvas, QPoint(80, 60))
        QTest.mouseRelease(self.canvas, Qt.LeftButton, Qt.NoModifier, QPoint(80, 60))
        self.assertEqual(self.canvas.pan, pan + QPointF(60, 40))
        self.assertFalse(self.canvas.auto_fit)
        self.assertEqual(self.win.selected_id, first.id)

    def test_zoom_keeps_the_point_under_the_cursor(self):
        c = self.canvas
        at = QPointF(300, 200)
        before = c.to_map(at)
        c.zoom_at(at, 1.5)
        after = c.to_map(at)
        self.assertAlmostEqual(before.x(), after.x(), places=6)
        self.assertAlmostEqual(before.y(), after.y(), places=6)
        self.assertEqual(self.win.zoom_label.text(), f"{round(c.zoom * 100)}%")

    def test_save_and_open(self):
        self.win.set_outline(SQL, record=False)
        path = self.win.save()
        self.assertEqual(path, self.ctrl.vault.root / mm.FOLDER / "SQL.md")
        self.assertEqual(path.read_text(encoding="utf-8"), SQL)
        self.assertEqual(self.win.state.text(), f"Saved in {mm.FOLDER}")
        self.canvas.select(by_text(self.win.map, "Basics").id)
        self.canvas.add_child()
        self.type_in_editor("HAVING")
        self.assertEqual(self.win.save(), path)  # the same note again
        self.assertIn("  - HAVING\n", path.read_text(encoding="utf-8"))
        self.canvas.select(self.win.map.root.id)
        self.key(Qt.Key_F2)
        self.type_in_editor("SQL: the basics")
        renamed = self.win.save()
        self.assertEqual(renamed.name, "SQL the basics.md")
        self.assertFalse(path.exists())
        self.assertEqual([p.name for p in self.win.maps()], ["SQL the basics.md"])
        saved = self.win.outline()
        self.win.new_map()
        self.canvas.cancel_edit()
        self.assertEqual(self.win.map.root.text, "Main idea")
        self.assertTrue(self.win.open_note(renamed))
        self.assertEqual(self.win.outline(), saved)
        self.assertEqual(self.win.map.source, str(renamed))

    def test_next_time_it_saves_to_the_same_note(self):
        from pomodoro.mindmap_window import MindMapWindow

        self.win.set_outline(SQL, record=False)
        path = self.win.save()
        self.canvas.select(by_text(self.win.map, "Joins").id)
        self.canvas.add_child()
        self.type_in_editor("CROSS JOIN")
        self.win.flush_draft()
        again = MindMapWindow(self.ctrl)  # what the app shows after a restart
        self.assertEqual(again.outline(), self.win.outline())
        self.assertEqual(again.state.text(), "Changes not saved yet · your draft is kept")
        self.assertEqual(again.save(), path)
        self.assertEqual(len(again.maps()), 1)
        gone(again)

    def test_save_never_writes_over_another_map(self):
        folder = self.ctrl.vault.root / mm.FOLDER
        folder.mkdir(parents=True)
        (folder / "My idea.md").write_text("# My idea\n- someone else's\n", encoding="utf-8")
        path = self.win.save()
        self.assertEqual(path.name, "My idea 1.md")
        self.assertIn("someone else's", (folder / "My idea.md").read_text(encoding="utf-8"))

    def test_other_notes_are_left_alone(self):
        note = self.ctrl.vault.root / "Trip.md"
        note.parent.mkdir(parents=True)
        note.write_text("Trip\n\n- Packing\n  - socks\n", encoding="utf-8")
        self.assertTrue(self.win.open_note(note))
        self.assertEqual(texts(self.win.map.root), ["Trip", [["Packing", [["socks", []]]]]])
        path = self.win.save()
        self.assertEqual(path.parent.name, mm.FOLDER)
        self.assertEqual(note.read_text(encoding="utf-8"), "Trip\n\n- Packing\n  - socks\n")
        self.key(Qt.Key_Z, Qt.ControlModifier)  # opening is undoable too
        self.assertEqual(self.win.map.root.text, "My idea")

    def test_draft_kept_in_settings(self):
        self.key(Qt.Key_Tab)
        self.type_in_editor("Kept")
        QTest.qWait(650)
        self.assertIn("- Kept\n", self.ctrl.settings.mindmap_draft)
        self.assertEqual(self.ctrl.settings.mindmap_draft, self.win.outline())
        self.assertGreater(self.ctrl.saves, 0)

    def test_copy_and_export(self):
        self.win.set_outline(SQL, record=False)
        clip = FakeClipboard()
        text = self.win.copy_mermaid(clip)
        self.assertEqual(clip.text, text)
        self.assertTrue(text.startswith("mindmap\n  root((SQL))\n"))
        png = self.root / "map.png"
        self.assertTrue(self.win.export_png(png))
        self.assertGreater(png.stat().st_size, 1000)

    def test_retheme(self):
        self.ctrl.theme = theme_for("dark")
        self.win.retheme()
        box = self.canvas.lay.boxes[self.win.map.root.children[0].id]
        self.assertIn(box.color.name(), [c.name() for c in mm.branch_colors(theme_for("dark"))])
        self.win.grab()  # paints without trouble



class DrawCardTests(unittest.TestCase):
    """The Notes tab's Draw card opens both builders, and recent diagrams and mind maps open in them."""

    def test_tiles_and_recent_notes_open_the_right_builder(self):
        from types import SimpleNamespace

        from pomodoro.panel_pages import NotesPage
        from pomodoro.panel_pomo import Tile

        calls = []
        ctrl = SimpleNamespace(settings=Settings(), theme=theme_for("light"), icon=QIcon(), notes_window=None,
                               stickies=SimpleNamespace(notes=[], count=lambda: 0, new_note=lambda: None,
                                                        show_all=lambda: None))
        ctrl.panel_aside = lambda: calls.append("aside")
        ctrl.open_diagrams = lambda path=None: calls.append(("diagram", path))
        ctrl.open_mindmap = lambda path=None: calls.append(("mindmap", path))
        ctrl.open_notes = lambda path=None: calls.append(("notes", path))
        ctrl.open_daily_note = lambda: None
        page = NotesPage(ctrl)
        try:
            names = {t.name: t for t in page.findChildren(Tile)}
            names["Diagram"].click()
            names["Mind map"].click()
            self.assertEqual(calls, ["aside", ("diagram", None), "aside", ("mindmap", None)])
            calls.clear()
            root = Path("C:/vault")
            page._open(root / "Diagrams" / "Flow.md")
            page._open(root / "Mind maps" / "SQL.md")
            page._open(root / "SQL basics.md")
            self.assertEqual([c for c in calls if c != "aside"],
                             [("diagram", root / "Diagrams" / "Flow.md"), ("mindmap", root / "Mind maps" / "SQL.md"),
                              ("notes", root / "SQL basics.md")])
        finally:
            gone(page)


if __name__ == "__main__":
    unittest.main()
