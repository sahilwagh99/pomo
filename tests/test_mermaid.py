"""Mermaid diagrams: reading the code, placing things without overlaps, pictures, and the Diagrams window."""
import itertools
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from PySide6.QtGui import QIcon

from pomodoro import mermaid
from pomodoro.config import Settings
from pomodoro.diagram_window import DiagramWindow, extract_block, note_text, replace_block
from pomodoro.mermaid import MermaidError, layout, parse
from pomodoro.notes import Vault
from pomodoro.theme import theme_for


def gone(*widgets):
    """Close and delete windows now, inside the test that made them, so nothing of theirs runs in a later test."""
    from PySide6.QtCore import QCoreApplication, QEvent

    for w in widgets:
        w.close()
        w.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)


def overlapping(rects: dict) -> list:
    out = []
    for (a, ra), (b, rb) in itertools.combinations(rects.items(), 2):
        if ra.adjusted(1, 1, -1, -1).intersects(rb.adjusted(1, 1, -1, -1)):
            out.append((a, b))
    return out


class FlowchartParsing(unittest.TestCase):
    def test_shapes(self):
        d = parse("""flowchart TD
            a[rect] --> b(round) --> c([stadium]) --> d[[sub]] --> e[(db)] --> f((circle))
            g>flag] --> h{diamond} --> i{{hex}} --> j[/lean/] --> k[\\lean left\\]
            l[/trap\\] --> m[\\trap alt/] --> n(((double)))
        """)
        shapes = {nid: n.shape for nid, n in d.nodes.items()}
        self.assertEqual(shapes, {
            "a": "rect", "b": "round", "c": "stadium", "d": "subroutine", "e": "cylinder", "f": "circle",
            "g": "asym", "h": "rhombus", "i": "hexagon", "j": "lean_r", "k": "lean_l", "l": "trapezoid",
            "m": "trapezoid_alt", "n": "dcircle"})
        self.assertEqual(d.nodes["e"].label, "db")

    def test_labels(self):
        d = parse('graph LR\n    A["Quoted (with) [brackets]"] --> B[Line one<br>line two]\n    C(Nested (round))')
        self.assertEqual(d.direction, "LR")
        self.assertEqual(d.nodes["A"].label, "Quoted (with) [brackets]")
        self.assertEqual(d.nodes["B"].label, "Line one\nline two")
        self.assertEqual(d.nodes["C"].label, "Nested (round)")

    def test_edges(self):
        d = parse("""flowchart LR
            A --> B
            A --- C
            A -.-> D
            A -.- E
            A ==> F
            A === G
            A <--> H
            A --o I
            A --x J
            A -- text --> K
            A -->|piped| L
            A -. dotted .-> M
            A == thick ==> N
            A ---> O
        """)
        e = {x.dst: x for x in d.edges}
        self.assertEqual((e["B"].line, e["B"].head), ("solid", "arrow"))
        self.assertEqual((e["C"].line, e["C"].head), ("solid", "none"))
        self.assertEqual((e["D"].line, e["D"].head), ("dotted", "arrow"))
        self.assertEqual((e["E"].line, e["E"].head), ("dotted", "none"))
        self.assertEqual((e["F"].line, e["F"].head), ("thick", "arrow"))
        self.assertEqual((e["G"].line, e["G"].head), ("thick", "none"))
        self.assertEqual((e["H"].tail, e["H"].head), ("arrow", "arrow"))
        self.assertEqual(e["I"].head, "circle")
        self.assertEqual(e["J"].head, "cross")
        self.assertEqual((e["K"].label, e["K"].head), ("text", "arrow"))
        self.assertEqual(e["L"].label, "piped")
        self.assertEqual((e["M"].label, e["M"].line), ("dotted", "dotted"))
        self.assertEqual((e["N"].label, e["N"].line), ("thick", "thick"))
        self.assertEqual(e["O"].minlen, 2)

    def test_chains_and_ampersands(self):
        d = parse("flowchart TD\n    A --> B --> C\n    D & E --> F & G; H --> I")
        pairs = {(e.src, e.dst) for e in d.edges}
        self.assertTrue({("A", "B"), ("B", "C"), ("D", "F"), ("D", "G"), ("E", "F"), ("E", "G"), ("H", "I")} <= pairs)

    def test_subgraphs_and_styles(self):
        d = parse("""---
title: Styled
---
flowchart TB
    %% a comment
    c1-->a2
    subgraph one [The first]
        a1-->a2
        subgraph inner
            x1
        end
    end
    subgraph two
        b1-->b2
    end
    one --> two
    classDef pink fill:#f9d5e5,stroke:#c96b80
    class a1,b2 pink
    b1:::pink
    style c1 fill:#d0f0c0,stroke-width:2px
    linkStyle 0 stroke:#f00
    click a1 callback
""")
        self.assertEqual(d.title, "Styled")
        self.assertEqual(d.groups["one"].title, "The first")
        self.assertEqual(d.groups["inner"].parent, "one")
        self.assertEqual(d.nodes["a2"].group, "one")  # mentioned at the top first, then in the subgraph
        self.assertEqual(d.nodes["x1"].group, "inner")
        self.assertNotIn("one", d.nodes)  # an edge to the subgraph, not a new node
        self.assertIn(("one", "two"), {(e.src, e.dst) for e in d.edges})
        self.assertEqual(d.nodes["a1"].classes, ["pink"])
        self.assertIn("pink", d.nodes["b1"].classes)
        self.assertEqual(d.nodes["c1"].style["fill"], "#d0f0c0")
        self.assertEqual(d.edges[0].style["stroke"], "#f00")

    def test_friendly_errors_with_lines(self):
        cases = [
            ("flowchart TD\n    A --> B\n    C[never closed", 3, "never closed"),
            ("flowchart TD\n    subgraph one\n    A --> B", 2, "subgraph"),
            ("flowchart TD\n    A --> B\n    end", 3, "end"),
            ("flowchart TD\n    A -->", 2, "point to"),
            ("flowchart TD\n    A -- text B", 2, "never ends"),
            ("flowchart XY\n    A --> B", 1, "direction"),
        ]
        for code, line, words in cases:
            with self.subTest(code=code):
                with self.assertRaises(MermaidError) as ctx:
                    parse(code)
                self.assertEqual(ctx.exception.line, line)
                self.assertIn(words, ctx.exception.message)

    def test_other_diagram_types(self):
        with self.assertRaises(MermaidError) as ctx:
            parse("\n%% hi\ngantt\n    title A plan")
        self.assertEqual(ctx.exception.line, 3)
        self.assertIn("gantt chart", ctx.exception.message)
        self.assertIn("Pomo can draw flowcharts", ctx.exception.message)
        with self.assertRaises(MermaidError) as ctx:
            parse("hello there")
        self.assertIn("Start with the kind of diagram", ctx.exception.message)
        with self.assertRaises(MermaidError):
            parse("   \n")


class OtherParsing(unittest.TestCase):
    def test_sequence(self):
        d = parse("""sequenceDiagram
            autonumber
            title Tea time
            participant A as Alice
            actor B as Bob
            A->>+B: Hello<br>there
            B-->>-A: Hi
            A-xB: lost
            A--)B: async
            A->A: thinking
            Note over A,B: Both
            Note right of B: Bob thinks
            loop Every minute
                A->>C: Ping
            end
            alt yes
                B->>A: Yes
            else no
                B->>A: No
            end
            par one
                A->>B: 1
            and two
                A->>B: 2
            end
            critical pay
                A->>B: card
            option declined
                B->>A: again
            end
            opt maybe
                A->>B: hm
            end
            break stop
                A->>B: bye
            end
            activate A
            deactivate A
        """)
        self.assertTrue(d.autonumber)
        self.assertEqual(d.title, "Tea time")
        self.assertEqual([p.id for p in d.participants.values()], ["A", "B", "C"])
        self.assertEqual(d.participants["B"].kind, "actor")
        self.assertEqual(d.participants["A"].label, "Alice")
        msgs = [e for e in d.events if e[0] == "msg"]
        self.assertEqual(msgs[0][1:], ("A", "B", "->>", "Hello\nthere", "+"))
        self.assertEqual(msgs[1][3], "-->>")
        self.assertEqual(msgs[2][3], "-x")
        self.assertEqual(msgs[3][3], "--)")
        kinds = [e[1] for e in d.events if e[0] == "block"]
        self.assertEqual(kinds, ["loop", "alt", "par", "critical", "opt", "break"])
        self.assertEqual(sum(1 for e in d.events if e[0] == "end"), 6)

    def test_sequence_errors(self):
        for code, line in (("sequenceDiagram\n    A->>B: hi\n    loop forever\n    A->>B: again", 3),
                           ("sequenceDiagram\n    A->>B: hi\n    end", 3),
                           ("sequenceDiagram\n    A->>B: hi\n    else nope", 3),
                           ("sequenceDiagram\n    what is this", 2)):
            with self.subTest(code=code), self.assertRaises(MermaidError) as ctx:
                parse(code)
            self.assertEqual(ctx.exception.line, line)

    def test_state(self):
        d = parse("""stateDiagram-v2
            direction LR
            [*] --> Still
            Still --> Moving : push
            Moving --> Still : stop
            Moving --> [*]
            state "Long name" as L
            L : first line
            state Moving {
                [*] --> Slow
                Slow --> Fast
            }
            state pick <<choice>>
            Still --> pick
            note right of Still : resting
        """)
        self.assertEqual(d.kind, "state")
        self.assertEqual(d.direction, "LR")
        self.assertIn("Moving", d.groups)
        self.assertNotIn("Moving", d.nodes)
        self.assertEqual(d.nodes["Slow"].group, "Moving")
        self.assertEqual(d.nodes["pick"].shape, "choice")
        self.assertEqual(d.nodes["L"].label, "Long name\nfirst line")
        self.assertEqual(d.nodes["Still"].note, ("right", "resting"))
        starts = [n for n in d.nodes.values() if n.shape == "start"]
        self.assertEqual(len(starts), 2)  # one at the top, one inside Moving
        self.assertIn("push", [e.label for e in d.edges])
        with self.assertRaises(MermaidError) as ctx:
            parse("stateDiagram-v2\n    state A {\n    B --> C")
        self.assertEqual(ctx.exception.line, 2)

    def test_pie(self):
        d = parse('pie showData title Snacks\n    "Mochi" : 42.5\n    \'Dango\' : 10\n    "None" : 0')
        self.assertTrue(d.show_data)
        self.assertEqual(d.title, "Snacks")
        self.assertEqual(d.slices, [("Mochi", 42.5), ("Dango", 10.0), ("None", 0.0)])
        for code, words in (('pie\n    "A" : -1', "less than zero"), ("pie\n    A 12", "slice looks like"),
                            ('pie\n    "A" : 0', "zero"), ("pie title Empty", "Add a slice")):
            with self.subTest(code=code), self.assertRaises(MermaidError) as ctx:
                parse(code)
            self.assertIn(words, ctx.exception.message)

    def test_mindmap(self):
        d = parse("""mindmap
  root((Big idea))
    [Square]
      (Rounded)
    ))Bang((
      ::icon(fa fa-book)
    )Cloud(
    {{Hex}}
    Plain text
      Deeper
""")
        root = d.root
        self.assertEqual((root.text, root.shape), ("Big idea", "circle"))
        self.assertEqual([(c.text, c.shape) for c in root.children],
                         [("Square", "rect"), ("Bang", "bang"), ("Cloud", "cloud"), ("Hex", "hexagon"),
                          ("Plain text", "default")])
        self.assertEqual(root.children[0].children[0].shape, "rounded")
        self.assertEqual(root.children[4].children[0].text, "Deeper")
        with self.assertRaises(MermaidError) as ctx:
            parse("mindmap\n  root\n    child\n  second root")
        self.assertEqual(ctx.exception.line, 4)

    def test_templates_all_draw(self):
        for name, code in mermaid.TEMPLATES.items():
            with self.subTest(name=name):
                scene = layout(parse(code))
                self.assertGreater(scene.size.width(), 50)


class Layout(unittest.TestCase):
    def test_no_overlaps(self):
        codes = [mermaid.TEMPLATES["Flowchart"], mermaid.TEMPLATES["State"], mermaid.TEMPLATES["Mind map"],
                 "flowchart LR\n    A --> B & C & D\n    B --> E\n    C --> E\n    D --> E --> A\n    E -->|again| B",
                 "graph TD\n    A --> B\n    A --> C\n    B --> D\n    C --> D\n    A --> D\n    X\n    Y --> Y"]
        for code in codes:
            with self.subTest(code=code[:30]):
                scene = layout(parse(code))
                self.assertEqual(overlapping(scene.nodes), [])

    def test_direction(self):
        for direction, check in (("TD", lambda a, b: b.top() >= a.bottom()), ("BT", lambda a, b: b.bottom() <= a.top()),
                                 ("LR", lambda a, b: b.left() >= a.right()), ("RL", lambda a, b: b.right() <= a.left())):
            with self.subTest(direction=direction):
                scene = layout(parse(f"flowchart {direction}\n    A[Start] --> B[Middle] --> C[End]"))
                n = scene.nodes
                self.assertTrue(check(n["A"], n["B"]) and check(n["B"], n["C"]))

    def test_subgraph_boxes_hold_members(self):
        d = parse("""flowchart TB
            c1-->a2
            subgraph one
                a1-->a2
                subgraph deep
                    z1 --> z2
                end
            end
            subgraph two
                b1-->b2
            end
            subgraph three
                c1-->c2
            end
            one --> two
            three --> two
            two --> c2
            outside --> b1
        """)
        scene = layout(d)
        for nid, node in d.nodes.items():
            g = node.group
            while g is not None:
                self.assertTrue(scene.groups[g].contains(scene.nodes[nid]), f"{nid} should be inside {g}")
                g = d.groups[g].parent
        self.assertTrue(scene.groups["one"].contains(scene.groups["deep"]))
        self.assertEqual(overlapping(scene.nodes), [])
        tops = {g: r for g, r in scene.groups.items() if d.groups[g].parent is None}
        self.assertEqual(overlapping(tops), [])
        self.assertFalse(any(scene.groups[g].intersects(scene.nodes["outside"]) for g in scene.groups))

    def test_labels_and_sequence_layout(self):
        scene = layout(parse("flowchart TD\n    A -->|one| B\n    A -->|two| C\n    B -- three --> D"))
        self.assertEqual(len(scene.labels), 3)
        self.assertEqual(overlapping(dict(enumerate(scene.labels))), [])
        for label in scene.labels:
            for r in scene.nodes.values():
                self.assertFalse(label.intersects(r))
        seq = layout(parse(mermaid.TEMPLATES["Sequence"]))
        self.assertEqual(seq.kind, "sequence")
        self.assertLess(seq.nodes["You"].center().x(), seq.nodes["Pomo"].center().x())


class Pictures(unittest.TestCase):
    def test_png_and_svg(self):
        for key in ("light", "dark", "sakura"):
            theme = theme_for(key)
            for name, code in mermaid.TEMPLATES.items():
                with self.subTest(theme=key, name=name):
                    img = mermaid.render_image(code, theme, scale=1.0)
                    self.assertFalse(img.isNull())
                    self.assertGreater(img.width(), 50)
                    colors = {img.pixel(x, y) for x in range(0, img.width(), 7) for y in range(0, img.height(), 7)}
                    self.assertGreater(len(colors), 3)  # something was drawn on the background
        svg = mermaid.render_svg(mermaid.TEMPLATES["Flowchart"], theme_for("light"))
        self.assertIn(b"<svg", svg)
        self.assertIn(b"Coffee", svg)
        with tempfile.TemporaryDirectory() as tmp:
            png = mermaid.save_png(mermaid.TEMPLATES["Pie"], Path(tmp) / "pie.png")
            self.assertTrue(png.read_bytes().startswith(b"\x89PNG"))


class NoteBlocks(unittest.TestCase):
    def test_blocks(self):
        text = note_text("My flow", "flowchart TD\n    A --> B")
        self.assertTrue(text.startswith("# My flow\n"))
        self.assertEqual(extract_block(text), "flowchart TD\n    A --> B\n")
        more = "# Notes\n\nSome words.\n\n```mermaid\nold\n```\n\nAfter."
        swapped = replace_block(more, "pie\n    \"A\" : 1")
        self.assertIn("Some words.", swapped)
        self.assertIn("After.", swapped)
        self.assertEqual(extract_block(swapped), "pie\n    \"A\" : 1\n")
        self.assertIsNone(extract_block("no diagram here"))
        self.assertEqual(extract_block(replace_block("Just text", "mindmap\n  root")), "mindmap\n  root\n")


class WindowTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.saved = 0
        self.vault = Vault(root / "vault")
        self.vault.ensure()
        self.ctrl = SimpleNamespace(settings=Settings(), theme=theme_for("light"), icon=QIcon(),
                                    notes_vault=lambda: self.vault, save_settings=self._saved)
        self.window = DiagramWindow(self.ctrl)
        self.window.resize(1000, 640)

    def _saved(self):
        self.saved += 1

    def tearDown(self):
        self.window.render_timer.stop()
        self.window.draft_timer.stop()
        gone(self.window)
        self.tmp.cleanup()

    def test_starts_with_a_template_and_draws_it(self):
        self.assertEqual(self.window.text(), mermaid.TEMPLATES["Flowchart"])
        self.assertIsNotNone(self.window.scene)
        self.assertIsNone(self.window.error)

    def test_draft_is_kept(self):
        self.ctrl.settings.diagram_draft = "pie\n    \"Tea\" : 3"
        w = DiagramWindow(self.ctrl)
        self.assertEqual(w.text(), "pie\n    \"Tea\" : 3")
        self.assertEqual(w.scene.kind, "pie")
        w.set_text("mindmap\n  root((Hi))")
        w._save_draft()
        self.assertEqual(self.ctrl.settings.diagram_draft, "mindmap\n  root((Hi))")
        self.assertGreaterEqual(self.saved, 1)
        gone(w)

    def test_rerenders_and_shows_errors(self):
        w = self.window
        w.set_text(mermaid.TEMPLATES["Sequence"])
        self.assertEqual(w.scene.kind, "sequence")
        good = w.scene
        w.set_text("flowchart TD\n    A --> B\n    C[oops")
        self.assertIsNotNone(w.error)
        self.assertEqual(w.error.line, 3)
        self.assertIn("Line 3", w.message.text())
        self.assertIs(w.canvas.scene, good)  # the last good diagram stays, faded
        self.assertTrue(w.canvas.faded)
        self.assertEqual(w.editor.error_line, 3)
        w.set_text("flowchart LR\n    A --> B")
        self.assertIsNone(w.error)
        self.assertFalse(w.canvas.faded)
        self.assertEqual(w.editor.error_line, 0)

    def test_typing_renders_after_a_pause(self):
        w = self.window
        w.editor.setPlainText("pie\n    \"A\" : 1")
        self.assertTrue(w.render_timer.isActive())
        w.render_timer.timeout.emit()
        self.assertEqual(w.scene.kind, "pie")

    def test_save_and_reopen(self):
        w = self.window
        w.title.setText("Morning routine")
        w.set_text(mermaid.TEMPLATES["State"])
        path = w.save()
        self.assertEqual(path, self.vault.root / "Diagrams" / "Morning routine.md")
        text = path.read_text(encoding="utf-8")
        self.assertTrue(text.startswith("# Morning routine"))
        self.assertIn("```mermaid\nstateDiagram-v2", text)
        w.set_text(mermaid.TEMPLATES["Pie"])
        self.assertEqual(w.save(), path)  # saving again updates the same note
        self.assertEqual(extract_block(path.read_text(encoding="utf-8")).strip(), mermaid.TEMPLATES["Pie"].strip())
        self.assertEqual(w.saved_diagrams(), [path])
        w.new()
        self.assertEqual(w.title.text(), "")
        w.title.setText("Morning routine")
        other = w.save()
        self.assertNotEqual(other, path)  # a new diagram with the same name doesn't overwrite the old one
        w.new()
        self.assertTrue(w.open_note(path))
        self.assertEqual(w.title.text(), "Morning routine")
        self.assertEqual(w.text().strip(), mermaid.TEMPLATES["Pie"].strip())
        self.assertEqual(w.scene.kind, "pie")
        plain = self.vault.create("Just words", "Diagrams", "Nothing to draw.")
        self.assertFalse(w.open_note(plain))
        self.assertNotIn(plain, w.saved_diagrams())

    def test_exports_and_retheme(self):
        w = self.window
        with tempfile.TemporaryDirectory() as tmp:
            png = w.export_png(Path(tmp) / "flow.png")
            svg = w.export_svg(Path(tmp) / "flow.svg")
            self.assertTrue(png.read_bytes().startswith(b"\x89PNG"))
            self.assertIn(b"<svg", svg.read_bytes())
            w.set_text("flowchart TD\n    A[oops")
            self.assertIsNone(w.export_png(Path(tmp) / "bad.png"))
        self.ctrl.theme = theme_for("dark")
        w.retheme()
        w.canvas.zoom_by(2.0)
        self.assertFalse(w.canvas.auto_fit)
        w.canvas.fit()
        self.assertTrue(w.canvas.auto_fit)
        w.grab()  # paints without trouble

    def test_templates_replace_the_code(self):
        w = self.window
        for name in mermaid.TEMPLATES:
            w.use_template(name)
            self.assertIsNone(w.error, name)
            self.assertIsNotNone(w.scene)


if __name__ == "__main__":
    unittest.main()
