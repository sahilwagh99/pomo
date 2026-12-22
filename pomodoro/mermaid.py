"""Mermaid diagrams, drawn by Pomo itself: no browser and no internet, the code never leaves your computer.

`parse(text)` reads Mermaid code into a Diagram (or raises MermaidError with a line number),
`layout(diagram)` places everything into a Scene, and `paint(p, scene, theme)` draws it with QPainter,
reading colors from the theme at paint time so a theme switch needs no new layout.
`render_image` and `render_svg` turn code (or a Scene) into a picture.

Pomo draws flowcharts, sequence diagrams, state diagrams, pie charts and mind maps. Flowcharts and
state diagrams use a layered layout: cycles are broken, nodes get ranks by longest path, long edges
get waypoints, a few barycenter sweeps untangle crossings, and each rank is nudged toward its
neighbors without overlaps. A subgraph is laid out on its own first and then placed as one big node,
so its box always holds its members and never covers anything else.
"""
from __future__ import annotations

import html
import math
import re
from dataclasses import dataclass, field
from pathlib import Path

from PySide6.QtCore import QBuffer, QIODevice, QPointF, QRectF, QSize, QSizeF, Qt
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QImage, QPainter, QPainterPath, QPen, QPolygonF

from .theme import FONT_FAMILY, Theme, theme_for

KINDS = ("flowchart", "sequence", "state", "pie", "mindmap")


class MermaidError(ValueError):
    """Code Pomo can't draw: `line` is 1-based, `message` is short and friendly."""

    def __init__(self, line: int, message: str):
        super().__init__(f"Line {line}: {message}")
        self.line = line
        self.message = message


# ------------------------------------------------------------------ what a diagram is
@dataclass
class Node:
    id: str
    label: str
    shape: str = "rect"
    classes: list[str] = field(default_factory=list)
    style: dict[str, str] = field(default_factory=dict)
    group: str | None = None
    note: tuple[str, str] | None = None  # (side, text), state diagrams


@dataclass
class Edge:
    src: str
    dst: str
    label: str = ""
    line: str = "solid"  # solid, dotted, thick, invisible
    head: str = "arrow"  # at dst: arrow, circle, cross, none
    tail: str = "none"   # at src
    minlen: int = 1
    style: dict[str, str] = field(default_factory=dict)


@dataclass
class Group:
    id: str
    title: str
    parent: str | None = None
    direction: str | None = None
    classes: list[str] = field(default_factory=list)
    style: dict[str, str] = field(default_factory=dict)


@dataclass
class Diagram:
    kind: str
    title: str = ""


@dataclass
class FlowDiagram(Diagram):
    """A flowchart, or a state diagram (kind "state"): nodes, edges and subgraphs."""
    direction: str = "TD"
    nodes: dict[str, Node] = field(default_factory=dict)
    edges: list[Edge] = field(default_factory=list)
    groups: dict[str, Group] = field(default_factory=dict)
    class_defs: dict[str, dict[str, str]] = field(default_factory=dict)
    order: list[tuple[str, str]] = field(default_factory=list)  # ("n", id) / ("g", id), as first seen


@dataclass
class Participant:
    id: str
    label: str
    kind: str = "participant"  # or "actor"
    box: int | None = None


@dataclass
class SequenceDiagram(Diagram):
    participants: dict[str, Participant] = field(default_factory=dict)
    events: list[tuple] = field(default_factory=list)
    autonumber: bool = False
    boxes: list[tuple[str, str]] = field(default_factory=list)  # (title, color)


@dataclass
class PieDiagram(Diagram):
    slices: list[tuple[str, float]] = field(default_factory=list)
    show_data: bool = False


@dataclass
class MindNode:
    text: str
    shape: str = "default"
    line: int = 0
    children: list["MindNode"] = field(default_factory=list)


@dataclass
class MindmapDiagram(Diagram):
    root: MindNode | None = None


# ------------------------------------------------------------------ reading the code
_UNSUPPORTED = {
    "classdiagram": "a class diagram", "classdiagram-v2": "a class diagram",
    "erdiagram": "an entity relationship diagram", "gantt": "a gantt chart", "journey": "a user journey",
    "gitgraph": "a git graph", "quadrantchart": "a quadrant chart", "requirementdiagram": "a requirement diagram",
    "timeline": "a timeline", "c4context": "a C4 diagram", "c4container": "a C4 diagram",
    "c4component": "a C4 diagram", "c4dynamic": "a C4 diagram", "c4deployment": "a C4 diagram",
    "sankey-beta": "a sankey diagram", "sankey": "a sankey diagram", "xychart-beta": "an XY chart",
    "xychart": "an XY chart", "block-beta": "a block diagram", "block": "a block diagram",
    "packet-beta": "a packet diagram", "packet": "a packet diagram", "kanban": "a kanban board",
    "architecture-beta": "an architecture diagram", "architecture": "an architecture diagram",
    "zenuml": "a ZenUML diagram", "radar-beta": "a radar chart", "treemap-beta": "a treemap",
    "treemap": "a treemap",
}
CAN_DRAW = "Pomo can draw flowcharts, sequence diagrams, state diagrams, pie charts and mind maps."

_BR = re.compile(r"<br\s*/?>", re.I)
_TAG = re.compile(r"</?[a-zA-Z][^<>]*>")
_ENTITY = re.compile(r"#(\w+);")


def _clean(text: str) -> str:
    """A label as it should read: quotes and markdown backticks off, <br> as a new line, entities decoded."""
    t = text.strip()
    if len(t) >= 2 and t[0] == t[-1] and t[0] in "\"'":
        t = t[1:-1]
    if len(t) >= 2 and t[0] == t[-1] == "`":
        t = re.sub(r"\*\*(.+?)\*\*|\*(.+?)\*|__(.+?)__", lambda m: next(g for g in m.groups() if g), t[1:-1])
    t = _BR.sub("\n", t)
    t = _TAG.sub("", t)
    t = _ENTITY.sub(lambda m: chr(int(m[1])) if m[1].isdigit() else html.unescape(f"&{m[1]};"), t)
    t = html.unescape(t)
    return "\n".join(line.strip() for line in t.split("\n"))


def _prepare(text: str) -> tuple[str, list[tuple[int, str]]]:
    """Front matter's title, and the lines that matter: (1-based number, line) without comments or blanks."""
    raw = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    title, start = "", 0
    first = next((k for k, line in enumerate(raw) if line.strip()), None)
    if first is not None and raw[first].strip() == "---":
        end = next((k for k in range(first + 1, len(raw)) if raw[k].strip() == "---"), None)
        if end is None:
            raise MermaidError(first + 1, "The --- block at the top is never closed. Add another --- line after it.")
        for k in range(first + 1, end):
            m = re.match(r"\s*title\s*:\s*(.*)$", raw[k])
            if m:
                title = _clean(m[1])
        start = end + 1
    lines = []
    for k in range(start, len(raw)):
        line = raw[k].rstrip()
        if line.strip() and not line.strip().startswith("%%"):
            lines.append((k + 1, line))
    return title, lines


def parse(text: str) -> Diagram:
    """Read Mermaid code. Raises MermaidError(line, message) for code Pomo can't draw."""
    title, lines = _prepare(text)
    if not lines:
        raise MermaidError(1, "Nothing to draw yet. Type a diagram, or pick one from Templates.")
    no, first = lines[0]
    word = first.strip().split(None, 1)[0].rstrip(";:").lower()
    if word in ("flowchart", "graph", "flowchart-elk"):
        return _parse_flow(lines, title)
    if word == "sequencediagram":
        return _parse_sequence(lines, title)
    if word in ("statediagram", "statediagram-v2"):
        return _parse_state(lines, title)
    if word == "pie":
        return _parse_pie(lines, title)
    if word == "mindmap":
        return _parse_mindmap(lines, title)
    if word in _UNSUPPORTED:
        raise MermaidError(no, f"{CAN_DRAW} This looks like {_UNSUPPORTED[word]}.")
    raise MermaidError(no, "Start with the kind of diagram: flowchart TD, sequenceDiagram, stateDiagram-v2, "
                           "pie or mindmap.")


def _split_top(text: str, sep: str) -> list[str]:
    """Split on sep, but not inside quotes or brackets."""
    out, depth, quote, cur = [], 0, "", []
    for ch in text:
        if quote:
            if ch == quote:
                quote = ""
        elif ch == '"':
            quote = ch
        elif ch in "([{":
            depth += 1
        elif ch in ")]}":
            depth = max(0, depth - 1)
        elif ch == sep and depth == 0:
            out.append("".join(cur))
            cur = []
            continue
        cur.append(ch)
    out.append("".join(cur))
    return out


def _style_dict(text: str) -> dict[str, str]:
    """`fill:#f9f,stroke:#333,stroke-width:2px` -> {"fill": "#f9f", ...}."""
    out = {}
    for part in _split_top(text.strip().rstrip(";"), ","):
        if ":" in part:
            key, value = part.split(":", 1)
            out[key.strip().lower()] = value.strip()
    return out


# ------------------------------------------------------------------ flowcharts
_ID = re.compile(r"\w+(?:[-.]\w+)*")
_SHAPES = (  # opener, closers, shapes (one per closer)
    ("(((", (")))",), ("dcircle",)),
    ("((", ("))",), ("circle",)),
    ("([", ("])",), ("stadium",)),
    ("[[", ("]]",), ("subroutine",)),
    ("[(", (")]",), ("cylinder",)),
    ("{{", ("}}",), ("hexagon",)),
    ("[/", ("/]", "\\]"), ("lean_r", "trapezoid")),
    ("[\\", ("\\]", "/]"), ("lean_l", "trapezoid_alt")),
    ("(", (")",), ("round",)),
    ("[", ("]",), ("rect",)),
    ("{", ("}",), ("rhombus",)),
    (">", ("]",), ("asym",)),
)
_EDGE = re.compile(r"(?P<tail>[<ox])?(?P<body>-{2,}|={2,}|-\.+-|~{3,})(?P<head>>|[ox](?!\w))?")
_LABEL_OPEN = re.compile(r"(?P<tail><)?(?P<open>--|==|-\.)")
_LABEL_CLOSE = {
    "--": re.compile(r"(?P<body>-{2,})(?P<head>>|[ox](?!\w))|(?P<open>-{3,})"),
    "==": re.compile(r"(?P<body>={2,})(?P<head>>|[ox](?!\w))|(?P<open>={3,})"),
    "-.": re.compile(r"(?P<body>\.-+)(?P<head>>|[ox](?!\w))?"),
}
_HEADS = {">": "arrow", "<": "arrow", "o": "circle", "x": "cross", None: "none", "": "none"}


class _Cursor:
    def __init__(self, s: str, line: int):
        self.s, self.i, self.line = s, 0, line

    def ws(self) -> None:
        while self.i < len(self.s) and self.s[self.i] in " \t":
            self.i += 1

    def done(self) -> bool:
        return self.i >= len(self.s)

    def rest(self) -> str:
        return self.s[self.i:]

    def fail(self, message: str):
        raise MermaidError(self.line, message)


def _read_label(s: str, i: int, opener: str, closers: tuple[str, ...]):
    """The label after an opening bracket: (text, index after the closer, which closer) or None."""
    j = i
    if j < len(s) and s[j] == '"':
        q = s.find('"', j + 1)
        if q < 0:
            return None
        k = q + 1
        while k < len(s) and s[k] == " ":
            k += 1
        for which, closer in enumerate(closers):
            if s.startswith(closer, k):
                return s[j:q + 1], k + len(closer), which
        return None
    best = None
    for which, closer in enumerate(closers):
        if len(opener) == len(closer) == 1:  # allow (nested (round)) brackets
            depth, k = 0, i
            pos = -1
            while k < len(s):
                if s[k] == opener and opener != closer:
                    depth += 1
                elif s[k] == closer:
                    if depth == 0:
                        pos = k
                        break
                    depth -= 1
                k += 1
        else:
            pos = s.find(closer, i)
        if pos >= 0 and (best is None or pos < best[0]):
            best = (pos, which)
    if best is None:
        return None
    pos, which = best
    return s[i:pos], pos + len(closers[which]), which


def _edge_minlen(body: str, has_head: bool) -> int:
    if body.startswith("-.") or body.startswith("."):
        n = body.count(".")
    elif body.startswith("~"):
        n = 1
    else:
        n = len(body) - (1 if has_head else 2)
    return max(1, min(4, n))


class _FlowParser:
    def __init__(self, d: FlowDiagram):
        self.d = d
        self.stack: list[tuple[str, int]] = []  # open subgraphs: (id, line)
        self.explicit: set[str] = set()
        self.class_of: list[tuple[list[str], list[str]]] = []
        self.styles: list[tuple[str, dict]] = []
        self.link_styles: list[tuple[str, dict, int]] = []

    # ------------------------------------------------------------- nodes
    def mention(self, nid: str, label: str | None = None, shape: str | None = None) -> str:
        d = self.d
        if nid in d.groups and label is None and nid not in d.nodes:
            return nid  # an edge to a subgraph
        n = d.nodes.get(nid)
        if n is None:
            n = Node(nid, nid)
            d.nodes[nid] = n
            d.order.append(("n", nid))
        if label is not None:
            n.label, n.shape = label, shape
            self.explicit.add(nid)
        if self.stack and n.group is None and nid != self.stack[-1][0]:
            n.group = self.stack[-1][0]
        return nid

    def node(self, cur: _Cursor) -> str | None:
        s = cur.s
        m = _ID.match(s, cur.i)
        if not m:
            return None
        nid = m.group()
        cur.i = m.end()
        label = shape = None
        opened = None
        for opener, closers, shapes in _SHAPES:
            if s.startswith(opener, cur.i):
                opened = opened or opener
                got = _read_label(s, cur.i + len(opener), opener, closers)
                if got:
                    text, end, which = got
                    label, shape = _clean(text), shapes[which]
                    cur.i = end
                    break
        if opened and label is None:
            cur.fail(f"The {opened} after {nid} is never closed.")
        self.mention(nid, label, shape)
        if s.startswith(":::", cur.i):
            m = re.compile(r":::([\w-]+)").match(s, cur.i)
            if m:
                cur.i = m.end()
                if nid in self.d.nodes:
                    self.d.nodes[nid].classes.append(m[1])
        return nid

    def node_group(self, cur: _Cursor) -> list[str] | None:
        ids = []
        while True:
            cur.ws()
            nid = self.node(cur)
            if nid is None:
                return ids or None
            ids.append(nid)
            cur.ws()
            if cur.s.startswith("&", cur.i):
                cur.i += 1
                continue
            return ids

    # ------------------------------------------------------------- edges
    def edge(self, cur: _Cursor) -> dict | None:
        s = cur.s
        m = _EDGE.match(s, cur.i)
        if m and not (m["body"] in ("--", "==") and not m["head"]):
            body = m["body"]
            cur.i = m.end()
            label = ""
            cur.ws()
            if s.startswith("|", cur.i):
                end = s.find("|", cur.i + 1)
                if end < 0:
                    cur.fail("This |label| is never closed. Add another | after the text.")
                label = _clean(s[cur.i + 1:end])
                cur.i = end + 1
            return self._edge_kind(body, m["tail"], m["head"], label)
        m = _LABEL_OPEN.match(s, cur.i)
        if not m:
            return None
        opener = m["open"]
        close = _LABEL_CLOSE[opener].search(s, m.end())
        if not close:
            ending = {"--": "-->", "==": "==>", "-.": ".->"}[opener]
            cur.fail(f"This arrow's text never ends. Finish it like {opener} text {ending} B")
        label = _clean(s[m.end():close.start()])
        cur.i = close.end()
        if opener == "-.":
            body = "-" + close["body"]
        else:
            body = close["body"] or close["open"]
        return self._edge_kind(body, m["tail"], close["head"], label)

    @staticmethod
    def _edge_kind(body: str, tail, head, label: str) -> dict:
        if body.startswith("~"):
            line = "invisible"
        elif "." in body:
            line = "dotted"
        elif body.startswith("="):
            line = "thick"
        else:
            line = "solid"
        return dict(label=label, line=line, head=_HEADS[head], tail=_HEADS[tail],
                    minlen=_edge_minlen(body, bool(head)))

    def chain(self, s: str, no: int) -> None:
        cur = _Cursor(s, no)
        group = self.node_group(cur)
        if group is None:
            cur.fail(f"Pomo couldn't read \"{s[:30]}\". A node looks like A[Text], an arrow like A --> B.")
        while True:
            cur.ws()
            if cur.done():
                return
            start = cur.i
            e = self.edge(cur)
            if e is None:
                cur.fail(f"Pomo couldn't read \"{s[start:start + 24]}\" here. Check the arrows and brackets.")
            nxt = self.node_group(cur)
            if nxt is None:
                cur.fail("This arrow needs something to point to, like A --> B.")
            for a in group:
                for b in nxt:
                    self.d.edges.append(Edge(a, b, **e))
            group = nxt

    # ------------------------------------------------------------- statements
    def statement(self, s: str, no: int) -> None:
        d = self.d
        if re.match(r"subgraph\b", s):
            rest = s[8:].strip()
            m = re.match(r"^([\w.-]+)\s*\[(.*)\]\s*$", rest)
            if m:
                gid, title = m[1], _clean(m[2])
            elif rest:
                title = _clean(rest)
                gid = rest if re.fullmatch(r"[\w.-]+", rest) else title
            else:
                gid, title = f"subgraph {len(d.groups) + 1}", ""
            if gid in d.groups:
                gid = f"{gid} {len(d.groups) + 1}"
            parent = self.stack[-1][0] if self.stack else None
            d.groups[gid] = Group(gid, title, parent)
            d.order.append(("g", gid))
            self.stack.append((gid, no))
        elif s == "end":
            if not self.stack:
                raise MermaidError(no, "This end has no subgraph to close.")
            self.stack.pop()
        elif m := re.match(r"direction\s+(TB|TD|BT|LR|RL)\s*$", s, re.I):
            if self.stack:
                d.groups[self.stack[-1][0]].direction = m[1].upper()
            else:
                d.direction = m[1].upper()
        elif s.startswith("classDef "):
            self.class_def(s, no)
        elif s.startswith("class "):
            self.class_line(s, no)
        elif s.startswith("style "):
            m = re.match(r"style\s+(\S+)\s+(.+)$", s)
            if not m:
                raise MermaidError(no, "A style looks like: style A fill:#fde,stroke:#c69")
            self.styles.append((m[1], _style_dict(m[2])))
        elif s.startswith("linkStyle "):
            m = re.match(r"linkStyle\s+(\S+)\s+(.+)$", s)
            if m:
                self.link_styles.append((m[1], _style_dict(m[2]), no))
        elif re.match(r"(click|accTitle|accDescr|callback|href)\b", s):
            pass
        else:
            self.chain(s, no)

    def class_def(self, s: str, no: int) -> None:
        m = re.match(r"classDef\s+(\S+)\s+(.+)$", s)
        if not m:
            raise MermaidError(no, "A classDef looks like: classDef cozy fill:#fde,stroke:#c69")
        for name in m[1].split(","):
            self.d.class_defs[name.strip()] = _style_dict(m[2])

    def class_line(self, s: str, no: int) -> None:
        m = re.match(r"class\s+(\S+)\s+(\S+)\s*$", s)
        if not m:
            raise MermaidError(no, "A class line looks like: class A,B cozy")
        self.class_of.append(([x.strip() for x in m[1].split(",")], [x.strip() for x in m[2].split(",")]))

    def finish(self, last_line: int) -> None:
        d = self.d
        if self.stack:
            gid, no = self.stack[-1]
            raise MermaidError(no, "This subgraph is never closed. Add end after its last line.")
        for nid in list(d.nodes):  # a mention of a subgraph's id is an edge to that subgraph
            if nid in d.groups and nid not in self.explicit:
                del d.nodes[nid]
                d.order.remove(("n", nid))
        for ids, names in self.class_of:
            for nid in ids:
                target = d.nodes.get(nid) or d.groups.get(nid)
                if target is not None:
                    target.classes.extend(names)
        for nid, style in self.styles:
            target = d.nodes.get(nid) or d.groups.get(nid)
            if target is not None:
                target.style.update(style)
        for which, style, no in self.link_styles:
            if which == "default":
                for e in d.edges:
                    e.style.update(style)
                continue
            for part in which.split(","):
                if part.strip().isdigit() and int(part) < len(d.edges):
                    d.edges[int(part)].style.update(style)


def _parse_flow(lines, title) -> FlowDiagram:
    no, first = lines[0]
    parts = _split_top(first.strip(), ";")
    head = parts[0].split()
    direction = head[1].upper() if len(head) > 1 else "TD"
    if direction == "TB":
        direction = "TD"
    if direction not in ("TD", "BT", "LR", "RL"):
        raise MermaidError(no, f"Pomo doesn't know the direction {head[1]}. Use TD, BT, LR or RL.")
    d = FlowDiagram("flowchart", title, direction)
    parser = _FlowParser(d)
    rest = [(no, p) for p in parts[1:]] + [(n, p) for n, line in lines[1:] for p in _split_top(line.strip(), ";")]
    for n, statement in rest:
        statement = statement.strip()
        if statement:
            parser.statement(statement, n)
    parser.finish(lines[-1][0])
    if d.direction == "TB":
        d.direction = "TD"
    for g in d.groups.values():
        if g.direction == "TB":
            g.direction = "TD"
    return d


# ------------------------------------------------------------------ state diagrams
_ST_ID = r"(?:\[\*\]|[\w.-]+?)"
_ST_TRANS = re.compile(rf"^(?P<a>{_ST_ID})(?::::(?P<ac>[\w-]+))?\s*-->\s*(?P<b>\[\*\]|[\w.-]+)"
                       rf"(?::::(?P<bc>[\w-]+))?\s*(?::\s*(?P<label>.*))?$")
_ST_AS = re.compile(r'^state\s+"(?P<label>[^"]*)"\s+as\s+(?P<id>[\w.-]+)\s*(?P<open>\{)?$')
_ST_AS2 = re.compile(r'^state\s+(?P<id>[\w.-]+)\s+as\s+"(?P<label>[^"]*)"\s*(?P<open>\{)?$')
_ST_STATE = re.compile(r"^state\s+(?P<id>[\w.-]+)\s*(?P<kind><<\w+>>)?\s*(?P<open>\{)?$")
_ST_DESC = re.compile(r"^(?P<id>[\w.-]+)\s*:\s*(?P<text>.+)$")
_ST_NOTE = re.compile(r"^note\s+(?P<side>left|right)\s+of\s+(?P<id>[\w.-]+)\s*(?::\s*(?P<text>.*))?$", re.I)


def _parse_state(lines, title) -> FlowDiagram:
    d = FlowDiagram("state", title, "TD")
    p = _FlowParser(d)
    descs: dict[str, list[str]] = {}
    named: set[str] = set()

    def state(sid: str, label: str | None = None) -> str:
        if sid in d.groups:
            return sid
        p.mention(sid)
        if label is not None:
            d.nodes[sid].label = label
            named.add(sid)
        d.nodes[sid].shape = d.nodes[sid].shape if sid in p.explicit else "state"
        return sid

    def endpoint(token: str, src: bool) -> str:
        if token != "[*]":
            return state(token)
        scope = p.stack[-1][0] if p.stack else ""
        nid = f"[*]{'start' if src else 'end'}:{scope}"
        p.mention(nid, "", "start" if src else "end")
        return nid

    def open_group(sid: str, label: str, no: int) -> None:
        if sid in d.nodes:  # it was a plain state until now
            node = d.nodes.pop(sid)
            d.order[d.order.index(("n", sid))] = ("g", sid)
            label = label or (node.label if sid in named else sid)
        else:
            d.order.append(("g", sid))
        parent = p.stack[-1][0] if p.stack else None
        d.groups[sid] = Group(sid, label or sid, parent)
        p.stack.append((sid, no))

    note_open: tuple[str, str, list[str], int] | None = None
    for no, raw in lines[1:]:
        s = raw.strip()
        if note_open is not None:
            if s.lower() == "end note":
                side, sid, body, _n = note_open
                d.nodes[state(sid)].note = (side, "\n".join(body))
                note_open = None
            else:
                body = note_open[2]
                body.append(_clean(s))
            continue
        if m := re.match(r"direction\s+(TB|TD|BT|LR|RL)\s*$", s, re.I):
            value = "TD" if m[1].upper() == "TB" else m[1].upper()
            if p.stack:
                d.groups[p.stack[-1][0]].direction = value
            else:
                d.direction = value
        elif s == "}":
            if not p.stack:
                raise MermaidError(no, "This } has no state { to close.")
            p.stack.pop()
        elif s == "--" or re.match(r"(hide|scale|accTitle|accDescr|click)\b", s):
            pass
        elif m := _ST_TRANS.match(s):
            a = endpoint(m["a"], True)
            b = endpoint(m["b"], False)
            for sid, cls in ((a, m["ac"]), (b, m["bc"])):
                if cls and sid in d.nodes:
                    d.nodes[sid].classes.append(cls)
            d.edges.append(Edge(a, b, _clean(m["label"] or "")))
        elif m := _ST_AS.match(s) or _ST_AS2.match(s):
            if m["open"]:
                open_group(m["id"], _clean(m["label"]), no)
            else:
                state(m["id"], _clean(m["label"]))
        elif m := _ST_STATE.match(s):
            sid, kind = m["id"], (m["kind"] or "").lower()
            if m["open"]:
                open_group(sid, "", no)
            else:
                state(sid)
                if kind in ("<<fork>>", "<<join>>", "<<choice>>"):
                    d.nodes[sid].shape = kind[2:-2]
                    d.nodes[sid].label = ""
                    p.explicit.add(sid)
        elif m := _ST_NOTE.match(s):
            if m["text"] is None:
                note_open = (m["side"].lower(), m["id"], [], no)
            else:
                d.nodes[state(m["id"])].note = (m["side"].lower(), _clean(m["text"]))
        elif s.startswith("classDef "):
            p.class_def(s, no)
        elif s.startswith("class "):
            p.class_line(s, no)
        elif s.startswith("style "):
            p.statement(s, no)
        elif m := re.match(r"^([\w.-]+):::([\w-]+)$", s):
            d.nodes[state(m[1])].classes.append(m[2])
        elif m := _ST_DESC.match(s):
            descs.setdefault(state(m["id"]), []).append(_clean(m["text"]))
        elif re.fullmatch(r"[\w.-]+", s):
            state(s)
        else:
            raise MermaidError(no, "Pomo couldn't read this line. A transition looks like Idle --> Running : start")
    if note_open is not None:
        raise MermaidError(note_open[3], "This note is never closed. Add end note after it.")
    if p.stack:
        raise MermaidError(p.stack[-1][1], "This state { is never closed. Add } after its last line.")
    for sid, lines_ in descs.items():
        if sid in d.nodes:
            node = d.nodes[sid]
            node.label = "\n".join(([node.label] if sid in named else []) + lines_)
    p.stack = []
    p.finish(lines[-1][0])
    return d


# ------------------------------------------------------------------ sequence diagrams
_SEQ_ARROWS = r"<<-->>|<<->>|-->>|->>|--x|-x|--\)|-\)|-->|->"
_SEQ_MSG = re.compile(rf"^(?P<a>[^:]+?)\s*(?P<arrow>{_SEQ_ARROWS})\s*(?P<act>[+-]?)\s*(?P<b>[^:]+?)\s*"
                      rf"(?::\s?(?P<text>.*))?$")
_SEQ_NOTE = re.compile(r"^note\s+(?P<pos>left of|right of|over)\s+(?P<who>[^:]+?)\s*:\s*(?P<text>.*)$", re.I)
_SEQ_PART = re.compile(r"^(?:create\s+)?(?P<kind>participant|actor)\s+(?P<id>.+?)(?:\s+as\s+(?P<label>.+))?$")
_BLOCKS = ("loop", "alt", "opt", "par", "critical", "break", "rect")
_BRANCHES = {"else": "alt", "and": "par", "option": "critical"}


def _parse_sequence(lines, title) -> SequenceDiagram:
    d = SequenceDiagram("sequence", title)
    stack: list[tuple[str, int]] = []
    box: int | None = None

    def who(name: str, no: int) -> str:
        name = name.strip()
        if not name:
            raise MermaidError(no, "A message needs someone on both ends, like Alice->>Bob: Hi")
        if name not in d.participants:
            d.participants[name] = Participant(name, _clean(name), box=box)
        return name

    for no, raw in lines[1:]:
        s = raw.strip()
        low = s.lower()
        if m := _SEQ_PART.match(s):
            pid = re.sub(r"@\{.*\}$", "", m["id"]).strip().strip('"')
            label = _clean(m["label"]) if m["label"] else _clean(pid)
            part = d.participants.get(pid)
            if part is None:
                d.participants[pid] = Participant(pid, label, m["kind"], box)
            else:
                part.label, part.kind = label, m["kind"]
        elif m := _SEQ_NOTE.match(s):
            ids = [who(x, no) for x in m["who"].split(",")][:2]
            d.events.append(("note", m["pos"].lower(), ids, _clean(m["text"])))
        elif m := re.match(r"^(activate|deactivate)\s+(.+)$", s):
            d.events.append((m[1], who(m[2], no)))
        elif m := re.match(r"^(loop|alt|opt|par|critical|break|rect)\b\s*(.*)$", s):
            stack.append((m[1], no))
            d.events.append(("block", m[1], _clean(m[2])))
        elif m := re.match(r"^(else|and|option)\b\s*(.*)$", s):
            want = _BRANCHES[m[1]]
            if not stack or stack[-1][0] != want:
                raise MermaidError(no, f"{m[1]} only goes inside an {want} block." if want == "alt"
                                   else f"{m[1]} only goes inside a {want} block.")
            d.events.append(("branch", m[1], _clean(m[2])))
        elif m := re.match(r"^box\b\s*(.*)$", s):
            words = m[1].strip()
            color = ""
            cm = re.match(r"^(rgba?\([^)]*\)|transparent|#[0-9a-fA-F]{3,8}|[a-zA-Z]+)\b\s*(.*)$", words)
            if cm and (cm[1].startswith(("rgb", "#")) or cm[1].lower() == "transparent"
                       or (QColor.isValidColorName(cm[1]) and cm[2])):
                color, words = cm[1], cm[2]
            d.boxes.append((_clean(words), color))
            box = len(d.boxes) - 1
            stack.append(("box", no))
        elif s == "end":
            if not stack:
                raise MermaidError(no, "This end has no loop, alt, opt, par, critical, break or box to close.")
            kind, _n = stack.pop()
            if kind == "box":
                box = None
            else:
                d.events.append(("end",))
        elif re.match(r"^autonumber\b", s):
            d.autonumber = True
        elif m := re.match(r"^title\s*:?\s*(.*)$", s):
            d.title = _clean(m[1])
        elif re.match(r"^(links?|properties|details|accTitle|accDescr|destroy)\b", s):
            pass
        elif m := _SEQ_MSG.match(s):
            a, b = who(m["a"], no), who(m["b"], no)
            d.events.append(("msg", a, b, m["arrow"], _clean(m["text"] or ""), m["act"]))
        else:
            raise MermaidError(no, "Pomo couldn't read this line. A message looks like Alice->>Bob: Hi there")
        _ = low
    if stack:
        kind, no = stack[-1]
        raise MermaidError(no, f"This {kind} is never closed. Add end after its last line.")
    if not d.participants:
        raise MermaidError(lines[-1][0], "Add a message, like Alice->>Bob: Hi there")
    return d


# ------------------------------------------------------------------ pie charts
_PIE_SLICE = re.compile(r"""^(?P<q>["'])(?P<label>.*?)(?P=q)\s*:\s*(?P<value>[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?)\s*$""")


def _parse_pie(lines, title) -> PieDiagram:
    no, first = lines[0]
    d = PieDiagram("pie", title)
    m = re.match(r"^\s*pie\b\s*(showData)?\s*(?:title\s+(.*))?$", first, re.I)
    if not m:
        raise MermaidError(no, "Start a pie chart with pie, or pie showData.")
    d.show_data = bool(m[1])
    if m[2]:
        d.title = _clean(m[2])
    for no, raw in lines[1:]:
        s = raw.strip()
        if s.lower() == "showdata":
            d.show_data = True
        elif mt := re.match(r"^title\s+(.*)$", s):
            d.title = _clean(mt[1])
        elif re.match(r"^(accTitle|accDescr)\b", s):
            pass
        elif ms := _PIE_SLICE.match(s):
            value = float(ms["value"])
            if value < 0:
                raise MermaidError(no, "A slice can't be less than zero.")
            d.slices.append((_clean(ms["label"]), value))
        else:
            raise MermaidError(no, 'A slice looks like "Reading" : 42')
    if not d.slices:
        raise MermaidError(lines[-1][0], 'Add a slice, like "Reading" : 42')
    if sum(v for _l, v in d.slices) <= 0:
        raise MermaidError(lines[-1][0], "Every slice is zero. Give at least one a number above zero.")
    return d


# ------------------------------------------------------------------ mind maps
_MIND_SHAPES = (
    (re.compile(r"^([^\s(\[{)]*)\(\((.*)\)\)$"), "circle"),
    (re.compile(r"^([^\s(\[{)]*)\)\)(.*)\(\($"), "bang"),
    (re.compile(r"^([^\s(\[{)]*)\{\{(.*)\}\}$"), "hexagon"),
    (re.compile(r"^([^\s(\[{)]*)\)(.*)\($"), "cloud"),
    (re.compile(r"^([^\s(\[{)]*)\[(.*)\]$"), "rect"),
    (re.compile(r"^([^\s(\[{)]*)\((.*)\)$"), "rounded"),
)


def _mind_node(s: str) -> tuple[str, str]:
    for pattern, shape in _MIND_SHAPES:
        m = pattern.match(s)
        if m:
            return shape, _clean(m[2])
    return "default", _clean(s)


def _parse_mindmap(lines, title) -> MindmapDiagram:
    d = MindmapDiagram("mindmap", title)
    stack: list[tuple[int, MindNode]] = []
    for no, raw in lines[1:]:
        expanded = raw.expandtabs(4)
        indent = len(expanded) - len(expanded.lstrip())
        s = expanded.strip()
        if s.startswith("::icon(") or s.startswith(":::"):
            continue
        s = re.sub(r"\s*:::[\w\s-]*$", "", s)
        s = re.sub(r"\s*::icon\([^)]*\)\s*$", "", s)
        if not s:
            continue
        shape, text = _mind_node(s)
        node = MindNode(text, shape, no)
        if d.root is None:
            d.root = node
            stack = [(indent, node)]
            continue
        while stack and stack[-1][0] >= indent:
            stack.pop()
        if not stack:
            raise MermaidError(no, "A mind map has one root. Indent this line so it sits under the root.")
        stack[-1][1].children.append(node)
        stack.append((indent, node))
    if d.root is None:
        raise MermaidError(lines[0][0], "Add a root idea under mindmap, like root((My idea))")
    return d


# ------------------------------------------------------------------ text and colors
_FONTS: dict[tuple[int, int], tuple[QFont, QFontMetricsF]] = {}
NORMAL, BOLD = QFont.Weight.Normal, QFont.Weight.DemiBold


def _font(px: int = 14, weight=NORMAL) -> QFont:
    return _metrics(px, weight)[0]


def _metrics(px: int, weight=NORMAL) -> tuple[QFont, QFontMetricsF]:
    key = (px, int(weight.value) if hasattr(weight, "value") else int(weight))
    got = _FONTS.get(key)
    if got is None:
        f = QFont(FONT_FAMILY)
        f.setPixelSize(px)
        f.setWeight(weight)
        got = _FONTS[key] = (f, QFontMetricsF(f))
    return got


def _wrap(text: str, px: int, weight, max_w: float) -> str:
    fm = _metrics(px, weight)[1]
    out = []
    for para in text.split("\n"):
        line = ""
        for word in para.split(" "):
            cand = word if not line else f"{line} {word}"
            if line and fm.horizontalAdvance(cand) > max_w:
                out.append(line)
                line = word
            else:
                line = cand
        out.append(line)
    return "\n".join(out)


def _measure(text: str, px: int, weight=NORMAL) -> tuple[float, float]:
    if not text:
        return 0.0, 0.0
    fm = _metrics(px, weight)[1]
    lines = text.split("\n")
    return max(fm.horizontalAdvance(line) for line in lines) + 1, len(lines) * fm.lineSpacing()


def _mix(a, b, t: float) -> QColor:
    a, b = QColor(a), QColor(b)
    return QColor.fromRgbF(a.redF() + (b.redF() - a.redF()) * t, a.greenF() + (b.greenF() - a.greenF()) * t,
                           a.blueF() + (b.blueF() - a.blueF()) * t, a.alphaF() + (b.alphaF() - a.alphaF()) * t)


def _alpha(color, a: int) -> QColor:
    c = QColor(color)
    c.setAlpha(a)
    return c


def _lum(c: QColor) -> float:
    return 0.2126 * c.redF() + 0.7152 * c.greenF() + 0.0722 * c.blueF()


def _css_color(value: str | None) -> QColor | None:
    """A CSS color from a style: #f9f, #ffccee, pink, rgb(1, 2, 3), rgba(1, 2, 3, 0.5)."""
    if not value:
        return None
    v = value.strip().rstrip(";").strip()
    m = re.match(r"rgba?\(([^)]*)\)$", v, re.I)
    if m:
        nums = [x for x in re.split(r"[\s,/]+", m[1].strip()) if x]
        try:
            r, g, b = (int(float(x.rstrip("%")) * (2.55 if x.endswith("%") else 1)) for x in nums[:3])
            a = float(nums[3]) if len(nums) > 3 else 1.0
        except (ValueError, IndexError):
            return None
        return QColor(max(0, min(255, r)), max(0, min(255, g)), max(0, min(255, b)),
                      int(max(0.0, min(1.0, a if a <= 1 else a / 255)) * 255))
    if v.lower() == "transparent":
        return QColor(0, 0, 0, 0)
    if QColor.isValidColorName(v):
        return QColor(v)
    return None


def _css_px(value: str | None, default: float) -> float:
    if not value:
        return default
    m = re.match(r"\s*([\d.]+)", value)
    return float(m[1]) if m else default


_PASTELS = ("#f6c89f", "#9fd9c9", "#f3dc8f", "#a9cdef", "#d9b8e8", "#f4b2a5", "#c3dc95", "#e9c3a0")


class Colors:
    """Diagram colors from a theme, worked out when painting so a theme switch just repaints."""

    def __init__(self, t: Theme):
        self.theme = t
        self.dark = t.dark
        self.bg = QColor(t.surface)
        self.node_fill = QColor(t.raised)
        self.node_stroke = QColor(t.chart)
        self.text = QColor(t.ink)
        self.text_2 = QColor(t.ink_2)
        self.muted = QColor(t.muted)
        self.edge = QColor(t.ink_2)
        self.group_fill = _alpha(t.hover, 150)
        self.group_stroke = QColor(t.axis)
        self.label_bg = QColor(t.surface)
        self.label_stroke = t.border
        self.lifeline = QColor(t.axis)
        self.frame = _mix(t.muted, t.surface, 0.15)
        self.tab_fill = QColor(t.hover)
        self.accent = QColor(t.chart)
        self.on_accent = self.ink_on(QColor(t.chart))
        self.note_fill = _mix(t.surface, "#f8df92", 0.5) if not t.dark else _mix(t.raised, "#f3dc8f", 0.22)
        self.note_stroke = _mix(self.note_fill, t.ink, 0.22)
        self.shadow = t.shadow(max(10, int(t.shadow_alpha * 0.35)))
        self.pastels = [QColor(x) for x in (t.focus, t.short, t.long, *_PASTELS)]

    def pastel(self, i: int) -> QColor:
        return QColor(self.pastels[i % len(self.pastels)])

    def deep(self, i: int) -> QColor:
        """The pastel deep enough to draw lines with on this background."""
        c = self.pastel(i)
        return c if self.dark else c.darker(122)

    def ink_on(self, fill: QColor) -> QColor:
        t = self.theme
        if _lum(fill) > 0.55:
            return QColor(t.on_accent if t.dark else t.ink)
        return QColor(t.ink if t.dark else t.surface)


def _resolve(c: Colors, v) -> QColor:
    return QColor(getattr(c, v)) if isinstance(v, str) else QColor(v)


# ------------------------------------------------------------------ drawing steps
class _Op:
    def paint(self, p: QPainter, c: Colors) -> None:  # pragma: no cover
        raise NotImplementedError


class _TextOp(_Op):
    def __init__(self, rect: QRectF, text: str, px=14, weight=NORMAL, color="text", align=Qt.AlignCenter,
                 italic=False):
        self.rect, self.text, self.px, self.weight = rect, text, px, weight
        self.color, self.align, self.italic = color, align, italic

    def paint(self, p, c):
        f = QFont(_font(self.px, self.weight))
        f.setItalic(self.italic)
        p.setFont(f)
        p.setPen(_resolve(c, self.color))
        p.drawText(self.rect, int(self.align), self.text)


class _RectOp(_Op):
    def __init__(self, rect: QRectF, radius=8.0, fill=None, stroke=None, width=1.2, dash=None, shadow=False):
        self.rect, self.radius, self.fill, self.stroke = rect, radius, fill, stroke
        self.width, self.dash, self.shadow = width, dash, shadow

    def paint(self, p, c):
        if self.shadow:
            p.setPen(Qt.NoPen)
            p.setBrush(c.shadow)
            p.drawRoundedRect(self.rect.translated(0, 2), self.radius, self.radius)
        p.setBrush(_resolve(c, self.fill) if self.fill is not None else Qt.NoBrush)
        if self.stroke is None:
            p.setPen(Qt.NoPen)
        else:
            pen = QPen(_resolve(c, self.stroke), self.width)
            if self.dash:
                pen.setDashPattern(self.dash)
            p.setPen(pen)
        p.drawRoundedRect(self.rect, self.radius, self.radius)


class _PathOp(_Op):
    def __init__(self, path: QPainterPath, stroke="edge", width=1.5, fill=None, dash=None):
        self.path, self.stroke, self.width, self.fill, self.dash = path, stroke, width, fill, dash

    def paint(self, p, c):
        if self.stroke is None:
            p.setPen(Qt.NoPen)
        else:
            pen = QPen(_resolve(c, self.stroke), self.width, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
            if self.dash:
                pen.setDashPattern(self.dash)
            p.setPen(pen)
        p.setBrush(_resolve(c, self.fill) if self.fill is not None else Qt.NoBrush)
        p.drawPath(self.path)


def _unit(dx: float, dy: float, fallback=(0.0, 1.0)) -> tuple[float, float]:
    n = math.hypot(dx, dy)
    return (dx / n, dy / n) if n > 1e-6 else fallback


_RETREAT = {"arrow": 7.5, "circle": 8.0, "cross": 1.0, "open": 1.0, "none": 0.0}


def _draw_head(p: QPainter, kind: str, tip: QPointF, d: tuple[float, float], color: QColor, width: float,
               bg: QColor) -> None:
    dx, dy = d
    nx, ny = -dy, dx
    if kind == "arrow":
        length, half = 8.5 + width, 4.0 + width * 0.6
        bx, by = tip.x() - dx * length, tip.y() - dy * length
        poly = QPolygonF([tip, QPointF(bx + nx * half, by + ny * half), QPointF(bx - nx * half, by - ny * half)])
        p.setPen(QPen(color, 1.0, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.setBrush(color)
        p.drawPolygon(poly)
    elif kind == "open":
        length, half = 9.0, 5.0
        bx, by = tip.x() - dx * length, tip.y() - dy * length
        path = QPainterPath(QPointF(bx + nx * half, by + ny * half))
        path.lineTo(tip)
        path.lineTo(QPointF(bx - nx * half, by - ny * half))
        p.setPen(QPen(color, max(1.4, width), Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.setBrush(Qt.NoBrush)
        p.drawPath(path)
    elif kind == "circle":
        r = 4.0
        center = QPointF(tip.x() - dx * r, tip.y() - dy * r)
        p.setPen(QPen(color, 1.5))
        p.setBrush(bg)
        p.drawEllipse(center, r, r)
    elif kind == "cross":
        s = 4.2
        cx, cy = tip.x() - dx * 5, tip.y() - dy * 5
        p.setPen(QPen(color, 1.8, Qt.SolidLine, Qt.RoundCap))
        for sx, sy in ((1, 1), (1, -1)):
            ax, ay = (dx * sx - nx * sy) * s * 0.75, (dy * sx - ny * sy) * s * 0.75
            p.drawLine(QPointF(cx - ax, cy - ay), QPointF(cx + ax, cy + ay))


class _EdgeOp(_Op):
    def __init__(self, path: QPainterPath, line: str, heads: list[tuple[str, QPointF, tuple]], style=None,
                 color="edge"):
        self.path, self.line, self.heads, self.style, self.color = path, line, heads, style or {}, color

    def paint(self, p, c):
        color = _css_color(self.style.get("stroke")) or _resolve(c, self.color)
        width = _css_px(self.style.get("stroke-width"), 3.0 if self.line == "thick" else 1.5)
        pen = QPen(color, width, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
        if self.line == "dotted":
            pen.setDashPattern([2.2, 2.6])
        p.setPen(pen)
        p.setBrush(Qt.NoBrush)
        p.drawPath(self.path)
        for kind, tip, d in self.heads:
            _draw_head(p, kind, tip, d, color, width, c.bg)


class _PillOp(_Op):
    """An edge label on a small soft pill."""

    def __init__(self, center: QPointF, text: str, px=12):
        w, h = _measure(text, px)
        self.text, self.px = text, px
        self.rect = QRectF(center.x() - w / 2 - 7, center.y() - h / 2 - 3, w + 14, h + 6)

    def paint(self, p, c):
        p.setPen(QPen(c.label_stroke, 1))
        p.setBrush(c.label_bg)
        r = min(self.rect.height() / 2, 10)
        p.drawRoundedRect(self.rect, r, r)
        p.setFont(_font(self.px))
        p.setPen(c.text_2)
        p.drawText(self.rect, int(Qt.AlignCenter), self.text)


# ------------------------------------------------------------------ node shapes
def _shape_size(shape: str, tw: float, th: float, vertical: bool) -> tuple[float, float]:
    if shape == "start":
        return 16.0, 16.0
    if shape == "end":
        return 20.0, 20.0
    if shape in ("fork", "join"):
        return (78.0, 8.0) if vertical else (8.0, 78.0)
    if shape == "choice":
        return 30.0, 30.0
    if shape == "note":
        return max(tw + 22, 60), max(th + 16, 34)
    w, h = tw + 32, th + 20
    if shape == "rhombus":
        w = tw + th * 1.6 + 34
        h = max(th / max(0.2, 1 - tw / w) + 14, w * 0.5, 54)
    elif shape in ("circle", "dcircle"):
        dia = max(math.hypot(tw, th) + 16, 48) + (10 if shape == "dcircle" else 0)
        return math.ceil(dia), math.ceil(dia)
    elif shape == "hexagon":
        w += max(h, 40) * 0.5
    elif shape in ("lean_r", "lean_l", "trapezoid", "trapezoid_alt"):
        w += max(h, 40) * 0.7
    elif shape == "stadium":
        w += max(h, 40) * 0.4
    elif shape == "subroutine":
        w += 16
    elif shape == "cylinder":
        h += 2 * min(max(w, 64) * 0.09, 9)
    elif shape == "asym":
        w += max(h, 40) * 0.35
    elif shape == "state":
        w, h = tw + 34, th + 20
    return math.ceil(max(w, 64 if shape != "state" else 70)), math.ceil(max(h, 40))


def _shape_path(shape: str, r: QRectF) -> QPainterPath:
    path = QPainterPath()
    x, y, w, h = r.x(), r.y(), r.width(), r.height()
    cx, cy = r.center().x(), r.center().y()

    def poly(*pts):
        path.addPolygon(QPolygonF([QPointF(a, b) for a, b in pts]))
        path.closeSubpath()

    if shape in ("rect", "note"):
        path.addRoundedRect(r, 6, 6)
    elif shape == "subroutine":
        path.addRoundedRect(r, 4, 4)
    elif shape in ("round", "state"):
        rr = min(14.0, h / 2)
        path.addRoundedRect(r, rr, rr)
    elif shape == "stadium":
        path.addRoundedRect(r, h / 2, h / 2)
    elif shape in ("circle", "dcircle", "start", "end"):
        path.addEllipse(r)
    elif shape in ("rhombus", "choice"):
        poly((cx, y), (x + w, cy), (cx, y + h), (x, cy))
    elif shape == "hexagon":
        k = min(h * 0.5, w * 0.25)
        poly((x + k, y), (x + w - k, y), (x + w, cy), (x + w - k, y + h), (x + k, y + h), (x, cy))
    elif shape in ("lean_r", "lean_l", "trapezoid", "trapezoid_alt"):
        k = min(h * 0.35, w * 0.2)
        pts = {"lean_r": ((x + k, y), (x + w, y), (x + w - k, y + h), (x, y + h)),
               "lean_l": ((x, y), (x + w - k, y), (x + w, y + h), (x + k, y + h)),
               "trapezoid": ((x + k, y), (x + w - k, y), (x + w, y + h), (x, y + h)),
               "trapezoid_alt": ((x, y), (x + w, y), (x + w - k, y + h), (x + k, y + h))}[shape]
        poly(*pts)
    elif shape == "asym":
        k = min(h * 0.35, w * 0.2)
        poly((x, y), (x + w, y), (x + w, y + h), (x, y + h), (x + k, cy))
    elif shape == "cylinder":
        ry = min(w * 0.09, 9)
        path.moveTo(x, y + ry)
        path.arcTo(QRectF(x, y, w, 2 * ry), 180, -180)
        path.lineTo(x + w, y + h - ry)
        path.arcTo(QRectF(x, y + h - 2 * ry, w, 2 * ry), 0, -180)
        path.closeSubpath()
    elif shape in ("fork", "join"):
        path.addRoundedRect(r, 3, 3)
    else:
        path.addRoundedRect(r, 6, 6)
    return path


class _NodeOp(_Op):
    def __init__(self, shape: str, rect: QRectF, label: str, style: dict, px=14):
        self.shape, self.rect, self.label, self.style, self.px = shape, rect, label, style, px

    def paint(self, p, c):
        st, r, shape = self.style, self.rect, self.shape
        if shape in ("start", "fork", "join"):
            p.setPen(Qt.NoPen)
            p.setBrush(_css_color(st.get("fill")) or c.edge)
            p.drawPath(_shape_path(shape, r))
            return
        if shape == "end":
            ink = _css_color(st.get("fill")) or c.edge
            p.setPen(QPen(ink, 1.6))
            p.setBrush(c.bg)
            p.drawEllipse(r)
            p.setPen(Qt.NoPen)
            p.setBrush(ink)
            p.drawEllipse(r.center(), r.width() * 0.27, r.height() * 0.27)
            return
        fill = _css_color(st.get("fill")) or (c.note_fill if shape == "note" else c.node_fill)
        stroke = _css_color(st.get("stroke")) or (c.note_stroke if shape == "note" else c.node_stroke)
        ink = _css_color(st.get("color")) or c.text
        width = _css_px(st.get("stroke-width"), 1.0 if shape == "note" else 1.5)
        path = _shape_path(shape, r)
        if fill.alpha() > 0:
            p.setPen(Qt.NoPen)
            p.setBrush(c.shadow)
            p.drawPath(path.translated(0, 2))
        pen = QPen(stroke, width, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
        dash = st.get("stroke-dasharray")
        if dash:
            nums = [float(x) / max(width, 0.5) for x in re.findall(r"[\d.]+", dash)]
            if len(nums) >= 2:
                pen.setDashPattern(nums[:2] if len(nums) % 2 else nums)
        p.setPen(pen)
        p.setBrush(fill)
        p.drawPath(path)
        p.setBrush(Qt.NoBrush)
        text_rect = QRectF(r)
        if shape == "subroutine":
            p.drawLine(QPointF(r.x() + 8, r.y()), QPointF(r.x() + 8, r.bottom()))
            p.drawLine(QPointF(r.right() - 8, r.y()), QPointF(r.right() - 8, r.bottom()))
        elif shape == "dcircle":
            p.drawEllipse(r.adjusted(5, 5, -5, -5))
        elif shape == "cylinder":
            ry = min(r.width() * 0.09, 9)
            arc = QPainterPath()
            arc.moveTo(r.x(), r.y() + ry)
            arc.arcTo(QRectF(r.x(), r.y(), r.width(), 2 * ry), 180, 180)
            p.drawPath(arc)
            text_rect.adjust(0, ry, 0, 0)
        elif shape == "asym":
            text_rect.adjust(min(r.height() * 0.35, r.width() * 0.2) * 0.6, 0, 0, 0)
        if self.label:
            weight = BOLD if st.get("font-weight", "").strip() in ("bold", "600", "700", "800") else NORMAL
            f = QFont(_font(self.px, weight))
            if st.get("font-style", "").strip() == "italic":
                f.setItalic(True)
            p.setFont(f)
            p.setPen(ink)
            p.drawText(text_rect, int(Qt.AlignCenter), self.label)


class _GroupOp(_Op):
    def __init__(self, rect: QRectF, title: str, style: dict):
        self.rect, self.title, self.style = rect, title, style

    def paint(self, p, c):
        st = self.style
        fill = _css_color(st.get("fill")) or c.group_fill
        stroke = _css_color(st.get("stroke")) or c.group_stroke
        p.setPen(QPen(stroke, _css_px(st.get("stroke-width"), 1.0)))
        p.setBrush(fill)
        p.drawRoundedRect(self.rect, 14, 14)
        if self.title:
            p.setFont(_font(13, BOLD))
            p.setPen(_css_color(st.get("color")) or c.text_2)
            p.drawText(QRectF(self.rect.x() + 10, self.rect.y() + 6, self.rect.width() - 20, 20),
                       int(Qt.AlignHCenter | Qt.AlignVCenter), self.title)


# ------------------------------------------------------------------ the scene
@dataclass
class Scene:
    kind: str
    size: QSizeF
    ops: list = field(default_factory=list)
    title: str = ""
    nodes: dict[str, QRectF] = field(default_factory=dict)   # node id -> where it was drawn
    groups: dict[str, QRectF] = field(default_factory=dict)  # subgraph id -> its box
    labels: list[QRectF] = field(default_factory=list)       # edge label pills


_MARGIN = 22.0
_RANK_SEP = 54.0
_NODE_SEP = 34.0
_DUMMY_SEP = 14.0
_GROUP_PAD = 16.0
_GROUP_TITLE = 26.0


def layout(diagram: Diagram, theme: Theme | None = None) -> Scene:
    """Place a parsed diagram. The theme isn't needed: colors are read when painting."""
    if isinstance(diagram, FlowDiagram):
        scene = _layout_flow(diagram)
    elif isinstance(diagram, SequenceDiagram):
        scene = _layout_sequence(diagram)
    elif isinstance(diagram, PieDiagram):
        scene = _layout_pie(diagram)
    elif isinstance(diagram, MindmapDiagram):
        scene = _layout_mindmap(diagram)
    else:
        raise TypeError(f"Not a diagram: {diagram!r}")
    return scene


def _title_op(title: str, width: float) -> tuple[list[_Op], float, float]:
    """The diagram's title on top: (ops, height it takes, width it needs)."""
    if not title:
        return [], 0.0, 0.0
    text = _wrap(title, 17, BOLD, 560)
    tw, th = _measure(text, 17, BOLD)
    return [_TextOp(QRectF(0, _MARGIN - 4, width, th), text, 17, BOLD)], th + 10, tw


# ------------------------------------------------------------------ layered layout
def _pava(targets: list[float], weights: list[float], seps: list[float]) -> list[float]:
    """Positions closest to targets (weighted least squares) that keep order and the gaps in seps."""
    offs = [0.0]
    for s in seps:
        offs.append(offs[-1] + s)
    blocks: list[list[float]] = []
    for t, w, off in zip(targets, weights, offs):
        blocks.append([t - off, w, 1])
        while len(blocks) > 1 and blocks[-2][0] > blocks[-1][0]:
            m2, w2, n2 = blocks.pop()
            m1, w1, n1 = blocks.pop()
            blocks.append([(m1 * w1 + m2 * w2) / (w1 + w2), w1 + w2, n1 + n2])
    out, i = [], 0
    for m, _w, n in blocks:
        for _ in range(int(n)):
            out.append(m + offs[i])
            i += 1
    return out


@dataclass
class _Layered:
    pos: list[tuple[float, float]]           # item centers
    chains: dict[int, list[tuple[float, float]]]  # edge index -> points from its src to its dst
    labels: dict[int, tuple[float, float]]   # edge index -> label center
    width: float
    height: float


def _layered(items: list[tuple[float, float, float, float]], edges: list[tuple[int, int, int, tuple | None, int]],
             direction: str) -> _Layered:
    """Lay out a flat graph.

    items: (width, height, extra before, extra after) per item; the extras widen it across the flow
    (to the right in TD, below in LR) for self loops and notes. edges: (src, dst, minlen, label size or
    None, key). Returns item centers and each edge's waypoints, in the final direction.
    """
    n = len(items)
    horizontal = direction in ("LR", "RL")
    if n == 0:
        return _Layered([], {}, {}, 0.0, 0.0)
    real_edges = [(u, v, ml, lab, key) for u, v, ml, lab, key in edges if u != v]

    # 1. break cycles: reverse the edges a depth-first walk finds going back up
    out: list[list[tuple[int, int]]] = [[] for _ in range(n)]
    has_in = [False] * n
    for k, (u, v, *_r) in enumerate(real_edges):
        out[u].append((v, k))
        has_in[v] = True
    flipped: set[int] = set()
    state = [0] * n
    for root in sorted(range(n), key=lambda i: (has_in[i], i)):
        if state[root]:
            continue
        state[root] = 1
        stack = [(root, iter(out[root]))]
        while stack:
            node, it = stack[-1]
            for v, k in it:
                if state[v] == 1:
                    flipped.add(k)
                elif state[v] == 0:
                    state[v] = 1
                    stack.append((v, iter(out[v])))
                    break
            else:
                state[node] = 2
                stack.pop()
    dag = []
    for k, (u, v, ml, lab, key) in enumerate(real_edges):
        dag.append((v, u, ml, lab, key, True) if k in flipped else (u, v, ml, lab, key, False))

    # 2. ranks by longest path, then sources pulled down next to what they point at
    factor = 2 if any(lab for *_x, lab, _k, _f in dag) else 1
    succ: list[list[tuple[int, int]]] = [[] for _ in range(n)]
    pred: list[list[tuple[int, int]]] = [[] for _ in range(n)]
    for u, v, ml, *_r in dag:
        succ[u].append((v, ml * factor))
        pred[v].append((u, ml * factor))
    indeg = [len(pred[i]) for i in range(n)]
    queue = [i for i in range(n) if indeg[i] == 0]
    topo = []
    while queue:
        u = queue.pop(0)
        topo.append(u)
        for v, _ml in succ[u]:
            indeg[v] -= 1
            if indeg[v] == 0:
                queue.append(v)
    rank = [0] * n
    for u in topo:
        for v, ml in succ[u]:
            rank[v] = max(rank[v], rank[u] + ml)
    for u in reversed(topo):
        if not pred[u] and succ[u]:
            rank[u] = min(rank[v] - ml for v, ml in succ[u])
    low = min(rank)
    rank = [r - low for r in rank]

    # 3. layer nodes: the items, plus waypoints on edges that skip ranks (one carries the label)
    b_lo, b_hi, depth, real, lrank = [], [], [], [], []
    for i, (w, h, ex_lo, ex_hi) in enumerate(items):
        b = h if horizontal else w
        b_lo.append(b / 2 + ex_lo)
        b_hi.append(b / 2 + ex_hi)
        depth.append(w if horizontal else h)
        real.append(True)
        lrank.append(rank[i])
    chains: dict[int, list[int]] = {}
    label_node: dict[int, int] = {}
    for idx, (u, v, _ml, lab, key, flip) in enumerate(dag):
        chain = [u]
        span = rank[v] - rank[u]
        mid = rank[u] + span // 2
        for r in range(rank[u] + 1, rank[v]):
            node = len(real)
            if lab and r == mid:
                lw, lh = lab
                b, dd = (lh, lw) if horizontal else (lw, lh)
                b_lo.append(b / 2 + 4)
                b_hi.append(b / 2 + 4)
                depth.append(dd + 4)
                label_node[idx] = node
            else:
                b_lo.append(1.0)
                b_hi.append(1.0)
                depth.append(0.0)
            real.append(False)
            lrank.append(r)
            chain.append(node)
        chain.append(v)
        chains[idx] = chain
    total = len(real)
    down: list[list[tuple[int, float]]] = [[] for _ in range(total)]
    up: list[list[tuple[int, float]]] = [[] for _ in range(total)]
    for chain in chains.values():
        for a, b in zip(chain, chain[1:]):
            w = 1.0 if real[a] and real[b] else (8.0 if not real[a] and not real[b] else 2.0)
            down[a].append((b, w))
            up[b].append((a, w))
    nranks = max(lrank) + 1
    layers: list[list[int]] = [[] for _ in range(nranks)]
    seen = [False] * total
    for start in list(range(n)) + list(range(n, total)):
        if seen[start]:
            continue
        stack = [start]
        while stack:
            v = stack.pop()
            if seen[v]:
                continue
            seen[v] = True
            layers[lrank[v]].append(v)
            stack.extend(b for b, _w in reversed(down[v]) if not seen[b])

    # 4. fewer crossings: barycenter sweeps, then swapping neighbors
    _order(layers, up, down)

    # 5. across the flow: pack, then nudge toward neighbors without overlaps
    def sep(a: int, b: int) -> float:
        gap = _NODE_SEP if real[a] and real[b] else (_DUMMY_SEP if not real[a] and not real[b] else 20.0)
        return b_hi[a] + b_lo[b] + gap

    x = [0.0] * total
    for layer in layers:
        cur = 0.0
        for i, v in enumerate(layer):
            if i:
                cur += sep(layer[i - 1], v)
            x[v] = cur
        if layer:
            mid = (x[layer[0]] - b_lo[layer[0]] + x[layer[-1]] + b_hi[layer[-1]]) / 2
            for v in layer:
                x[v] -= mid
    rounds = 14
    for it in range(rounds):
        both = it >= rounds - 4
        downward = it % 2 == 0
        order = layers if downward else layers[::-1]
        for layer in order:
            if not layer:
                continue
            targets, weights = [], []
            for v in layer:
                ns = (up[v] + down[v]) if both else (up[v] if downward else down[v])
                if ns:
                    wsum = sum(w for _m, w in ns)
                    targets.append(sum(x[m] * w for m, w in ns) / wsum)
                    weights.append(wsum)
                else:
                    targets.append(x[v])
                    weights.append(0.05)
            new = _pava(targets, weights, [sep(layer[i], layer[i + 1]) for i in range(len(layer) - 1)])
            for v, nx in zip(layer, new):
                x[v] = nx

    # straighten one-to-one links where there's room, so chains and long edges run straight
    where = {v: (r, i) for r, layer in enumerate(layers) for i, v in enumerate(layer)}

    def fits(v: int, want: float) -> bool:
        r, i = where[v]
        layer = layers[r]
        if i > 0 and x[layer[i - 1]] + sep(layer[i - 1], v) > want + 1e-6:
            return False
        return not (i < len(layer) - 1 and want + sep(v, layer[i + 1]) > x[layer[i + 1]] + 1e-6)

    for _round in range(2):
        for layer in layers:
            for v in layer:
                if len(up[v]) == 1 and len(down[up[v][0][0]]) == 1:
                    a = up[v][0][0]
                    if abs(x[a] - x[v]) < 1e-6:
                        continue
                    if fits(v, x[a]) and (not real[v] or len(down[v]) <= 1 or not real[a]):
                        x[v] = x[a]
                    elif fits(a, x[v]):
                        x[a] = x[v]
    left = min(x[v] - b_lo[v] for v in range(total))
    x = [xv - left for xv in x]
    breadth = max(x[v] + b_hi[v] for v in range(total))

    # 6. along the flow: each rank as thick as its deepest node
    thick = [0.0] * nranks
    for v in range(total):
        thick[lrank[v]] = max(thick[lrank[v]], depth[v])
    gap = _RANK_SEP / factor
    tops, cur = [], 0.0
    for r in range(nranks):
        tops.append(cur)
        cur += thick[r] + gap
    full = cur - gap

    def final(v: int) -> tuple[float, float]:
        d = tops[lrank[v]] + thick[lrank[v]] / 2
        if direction == "BT" or direction == "RL":
            d = full - d
        return (d, x[v]) if horizontal else (x[v], d)

    def through(v: int) -> list[tuple[float, float]]:
        """A waypoint runs straight through its rank's band, so bends happen between ranks."""
        if real[v] or thick[lrank[v]] < 1:
            return [final(v)]
        r = lrank[v]
        out = []
        for d in (tops[r], tops[r] + thick[r]):
            if direction == "BT" or direction == "RL":
                d = full - d
            out.append((d, x[v]) if horizontal else (x[v], d))
        return out

    pos = [final(i) for i in range(n)]
    out_chains: dict[int, list[tuple[float, float]]] = {}
    out_labels: dict[int, tuple[float, float]] = {}
    for idx, (u, v, _ml, lab, key, flip) in enumerate(dag):
        pts = [pt for node in chains[idx] for pt in through(node)]
        if flip:
            pts.reverse()
        out_chains[key] = pts
        if idx in label_node:
            out_labels[key] = final(label_node[idx])
    w, h = (full, breadth) if horizontal else (breadth, full)
    return _Layered(pos, out_chains, out_labels, w, h)


def _crossings(layers: list[list[int]], down) -> int:
    pos = {v: i for layer in layers for i, v in enumerate(layer)}
    total = 0
    for layer in layers:
        segs = sorted((pos[a], pos[b]) for a in layer for b, _w in down[a])
        for i in range(len(segs)):
            a1, b1 = segs[i]
            for j in range(i + 1, len(segs)):
                if segs[j][0] > a1 and segs[j][1] < b1:
                    total += 1
    return total


def _order(layers: list[list[int]], up, down) -> None:
    if len(layers) < 2:
        return
    best = [layer[:] for layer in layers]
    best_c = _crossings(layers, down)
    pos = {v: i for layer in layers for i, v in enumerate(layer)}
    for it in range(10):
        if best_c == 0:
            break
        downward = it % 2 == 0
        rng = range(1, len(layers)) if downward else range(len(layers) - 2, -1, -1)
        adj = up if downward else down
        for r in rng:
            layer = layers[r]
            movable = [v for v in layer if adj[v]]
            keyed = sorted(movable, key=lambda v: (sum(pos[m] for m, _w in adj[v]) / len(adj[v]), pos[v]))
            it_keyed = iter(keyed)
            layers[r] = [next(it_keyed) if adj[v] else v for v in layer]
            for i, v in enumerate(layers[r]):
                pos[v] = i
        c = _crossings(layers, down)
        if c < best_c:
            best, best_c = [layer[:] for layer in layers], c
    layers[:] = best
    pos = {v: i for layer in layers for i, v in enumerate(layer)}
    for _round in range(4):
        improved = False
        for layer in layers:
            for i in range(len(layer) - 1):
                u, v = layer[i], layer[i + 1]

                def cross(a, b):
                    total = 0
                    for adj in (up, down):
                        for m, _w in adj[a]:
                            for k, _w2 in adj[b]:
                                if pos[m] > pos[k]:
                                    total += 1
                    return total

                if cross(v, u) < cross(u, v):
                    layer[i], layer[i + 1] = v, u
                    pos[u], pos[v] = i + 1, i
                    improved = True
        if not improved:
            break


# ------------------------------------------------------------------ edges as curves
def _half(shape: str, w: float, h: float, off: float, vertical: bool, sign: int = 1) -> float:
    """From a node's center to its outline: down (sign 1) or up (-1) at a sideways offset when vertical,
    right (1) or left (-1) at an up/down offset otherwise (offsets grow right and down)."""
    if vertical:
        a, b = h / 2, w / 2
    else:
        a, b = w / 2, h / 2
    t = off / max(h, 1)  # signed, for the slanted sides
    if not vertical and shape in ("lean_r", "lean_l", "trapezoid", "trapezoid_alt"):
        k = min(h * 0.35, w * 0.2)
        narrow_top = {("lean_r", -1), ("lean_l", 1), ("trapezoid", -1), ("trapezoid", 1)}
        return a - k * (0.5 - t if (shape, sign) in narrow_top else 0.5 + t)
    if not vertical and shape == "asym" and sign < 0:
        return a - min(h * 0.35, w * 0.2) * max(0.0, 1 - 2 * abs(off) / max(h, 1))
    off = abs(off)
    if shape in ("rhombus", "choice"):
        return a * max(0.0, 1 - off / max(b, 1))
    if shape in ("circle", "dcircle", "start", "end"):
        r = w / 2
        return math.sqrt(max(r * r - off * off, 0.0))
    if not vertical and shape == "hexagon":
        return a - min(h * 0.5, w * 0.25) * min(1.0, off / max(b, 1))
    if not vertical and shape == "stadium" and off < h / 2:
        r = h / 2
        return a - r + math.sqrt(max(r * r - off * off, 0.0))
    return a


def _spread_limit(shape: str, w: float, h: float, vertical: bool) -> float:
    b = w if vertical else h
    if shape in ("start", "end", "choice", "fork", "join"):
        return 0.0 if shape not in ("fork", "join") else b * 0.3
    if shape == "rhombus":
        return b * 0.1
    if shape in ("circle", "dcircle"):
        return b * 0.18
    return min(b * 0.24, 30.0)


def _side(r: QRectF, toward: QPointF, vertical: bool) -> str:
    """Which side of a node an edge heading for `toward` leaves from: top, bottom, left or right."""
    c = r.center()
    if vertical:
        if abs(toward.y() - c.y()) > r.height() / 2 - 1:
            return "bottom" if toward.y() > c.y() else "top"
        return "right" if toward.x() > c.x() else "left"
    if abs(toward.x() - c.x()) > r.width() / 2 - 1:
        return "right" if toward.x() > c.x() else "left"
    return "bottom" if toward.y() > c.y() else "top"


def _attach(shape: str, r: QRectF, side: str, off: float) -> tuple[QPointF, str]:
    """The point on a node's outline on `side`, `off` pixels from the middle, and the axis it leaves along."""
    cx, cy = r.center().x(), r.center().y()
    w, h = r.width(), r.height()
    if side in ("top", "bottom"):
        sign = 1 if side == "bottom" else -1
        return QPointF(cx + off, cy + sign * _half(shape, w, h, off, True, sign)), "v"
    sign = 1 if side == "right" else -1
    return QPointF(cx + sign * _half(shape, w, h, off, False, sign), cy + off), "h"


def _port_offsets(shape: str, r: QRectF, side: str, towards: list[float]) -> list[float]:
    """Spread the edges meeting one side of a node so they don't share a point (in the order they head off)."""
    along = side in ("top", "bottom")
    lim = _spread_limit(shape, r.width(), r.height(), along)
    center = r.center().x() if along else r.center().y()
    if len(towards) == 1:
        return [max(-lim, min(lim, (towards[0] - center) * 0.3))]
    spread = min(2 * lim, 22.0 * (len(towards) - 1))
    order = sorted(range(len(towards)), key=lambda k: towards[k])
    out = [0.0] * len(towards)
    for rank, k in enumerate(order):
        out[k] = -spread / 2 + spread * rank / (len(towards) - 1)
    return out


def _curve(pts: list[QPointF], axes: list[str], tail: str, head: str):
    """A smooth path through the points, leaving each along its axis; heads at the ends.

    Returns (path, heads) where heads are (kind, tip, unit direction toward the tip)."""

    def ctrl(a: QPointF, b: QPointF, axis: str) -> QPointF:
        if axis == "v":
            return QPointF(a.x(), a.y() + (b.y() - a.y()) * 0.5)
        return QPointF(a.x() + (b.x() - a.x()) * 0.5, a.y())

    pts = [QPointF(p) for p in pts]
    segs = []
    for i in range(len(pts) - 1):
        segs.append([pts[i], ctrl(pts[i], pts[i + 1], axes[i]), ctrl(pts[i + 1], pts[i], axes[i + 1]), pts[i + 1]])
    heads = []
    for at_end, kind in ((False, tail), (True, head)):
        if kind == "none":
            continue
        seg = segs[-1] if at_end else segs[0]
        tip, near, far = (seg[3], seg[2], seg[0]) if at_end else (seg[0], seg[1], seg[3])
        ref = near if math.hypot(tip.x() - near.x(), tip.y() - near.y()) > 0.5 else far
        d = _unit(tip.x() - ref.x(), tip.y() - ref.y())
        back = _RETREAT.get(kind, 0.0)
        shift = QPointF(-d[0] * back, -d[1] * back)
        if at_end:
            seg[3] = tip + shift
            seg[2] = seg[2] + shift
        else:
            seg[0] = tip + shift
            seg[1] = seg[1] + shift
        heads.append((kind, QPointF(tip), d))
    path = QPainterPath(segs[0][0])
    for a, c1, c2, b in segs:
        path.cubicTo(c1, c2, b)
    return path, heads


def _box_port(box: QRectF, inner: QPointF, toward: QPointF, vertical: bool) -> tuple[QPointF, str]:
    """Where an edge from (or to) a node inside a subgraph crosses the subgraph's box."""
    if vertical:
        y = box.bottom() if toward.y() >= box.center().y() else box.top()
        x = max(box.left() + 14, min(box.right() - 14, inner.x()))
        return QPointF(x, y), "v"
    x = box.right() if toward.x() >= box.center().x() else box.left()
    y = max(box.top() + 14, min(box.bottom() - 14, inner.y()))
    return QPointF(x, y), "h"


# ------------------------------------------------------------------ flowcharts and state diagrams
def _resolved_style(d: FlowDiagram, obj) -> dict[str, str]:
    style = dict(d.class_defs.get("default", {})) if isinstance(obj, Node) else {}
    for name in obj.classes:
        style.update(d.class_defs.get(name, {}))
    style.update(obj.style)
    return style


def _layout_flow(d: FlowDiagram) -> Scene:
    label_px = 14
    wrap_w = 200.0
    groups = d.groups

    def container(key: tuple[str, str]) -> str | None:
        return d.nodes[key[1]].group if key[0] == "n" else groups[key[1]].parent

    def ancestors(key) -> list[str | None]:
        out, g = [], container(key)
        while g is not None:
            out.append(g)
            g = groups[g].parent
        out.append(None)
        return out

    def rep(key, scope):
        while container(key) != scope:
            key = ("g", container(key))
        return key

    def key_of(nid: str) -> tuple[str, str]:
        return ("n", nid) if nid in d.nodes else ("g", nid)

    def direction_of(scope: str | None) -> str:
        while scope is not None:
            if groups[scope].direction:
                return groups[scope].direction
            scope = groups[scope].parent
        return d.direction

    members: dict[str | None, list[tuple[str, str]]] = {None: []}
    for gid in groups:
        members[gid] = []
    for key in d.order:
        if (key[0] == "n" and key[1] in d.nodes) or (key[0] == "g" and key[1] in groups):
            members[container(key)].append(key)

    # node sizes, with room for notes and self loops
    labels: dict[str, str] = {}
    size: dict[tuple[str, str], tuple[float, float]] = {}
    note_size: dict[str, tuple[float, float, str]] = {}
    for nid, node in d.nodes.items():
        text = _wrap(node.label, label_px, NORMAL, wrap_w)
        labels[nid] = text
        tw, th = _measure(text, label_px)
        vertical = direction_of(node.group) not in ("LR", "RL")
        size[("n", nid)] = _shape_size(node.shape, tw, th, vertical)
        if node.note:
            ntext = _wrap(node.note[1], 13, NORMAL, 180)
            nw, nh = _measure(ntext, 13)
            note_size[nid] = (nw + 22, nh + 16, ntext)
    loops: dict[str, list[int]] = {}
    for ei, e in enumerate(d.edges):
        if e.src == e.dst and e.src in d.nodes:
            loops.setdefault(e.src, []).append(ei)

    scope_edges: dict[str | None, list[int]] = {s: [] for s in members}
    edge_scope: dict[int, str | None] = {}
    for ei, e in enumerate(d.edges):
        if e.src == e.dst:
            continue
        a, b = key_of(e.src), key_of(e.dst)
        anc_b = ancestors(b)
        scope = next(g for g in ancestors(a) if g in anc_b)
        edge_scope[ei] = scope
        scope_edges[scope].append(ei)

    results: dict[str | None, _Layered] = {}
    extras: dict[str, tuple[float, float]] = {}

    def lay_scope(scope: str | None) -> None:
        keys = members[scope]
        for key in keys:
            if key[0] == "g":
                lay_scope(key[1])
                res = results[key[1]]
                g = groups[key[1]]
                tw = _measure(g.title, 13, BOLD)[0] if g.title else 0
                w = max(res.width + 2 * _GROUP_PAD, tw + 2 * _GROUP_PAD + 8, 96)
                h = res.height + 2 * _GROUP_PAD + (_GROUP_TITLE if g.title else 4)
                size[key] = (w, h)
        index = {key: i for i, key in enumerate(keys)}
        direction = direction_of(scope)
        vertical = direction not in ("LR", "RL")
        items = []
        for key in keys:
            w, h = size[key]
            lo = hi = 0.0
            if key[0] == "n":
                nid = key[1]
                if nid in note_size:
                    nw, nh, _t = note_size[nid]
                    side = d.nodes[nid].note[0]
                    across = (nw if vertical else nh) + 18
                    if side == "left":
                        lo += across
                    else:
                        hi += across
                    if vertical:
                        h = max(h, nh)
                    else:
                        w = max(w, nw)
                if nid in loops:
                    lab = max((_measure(d.edges[ei].label, 12)[0] if vertical else _measure(d.edges[ei].label, 12)[1])
                              for ei in loops[nid])
                    hi += 30 + (lab + 10 if lab else 0)
                extras[nid] = (lo, hi)
            items.append((w, h, lo, hi))
        edges = []
        for ei in scope_edges[scope]:
            e = d.edges[ei]
            u, v = index[rep(key_of(e.src), scope)], index[rep(key_of(e.dst), scope)]
            if u == v:
                continue
            lab = None
            if e.label:
                lw, lh = _measure(_wrap(e.label, 12, NORMAL, 160), 12)
                lab = (lw + 14, lh + 6)
            edges.append((u, v, e.minlen, lab, ei))
        results[scope] = _layered(items, edges, direction)

    lay_scope(None)

    title_ops, title_h, title_w = _title_op(d.title, 0)
    centers: dict[tuple[str, str], QPointF] = {}
    origin: dict[str | None, QPointF] = {}
    boxes: dict[str, QRectF] = {}
    depth_of: dict[str, int] = {}

    def place(scope: str | None, ox: float, oy: float, depth: int) -> None:
        origin[scope] = QPointF(ox, oy)
        res = results[scope]
        for key, (cx, cy) in zip(members[scope], res.pos):
            c = QPointF(ox + cx, oy + cy)
            centers[key] = c
            if key[0] == "g":
                w, h = size[key]
                box = QRectF(c.x() - w / 2, c.y() - h / 2, w, h)
                boxes[key[1]] = box
                depth_of[key[1]] = depth
                inner = results[key[1]]
                top = _GROUP_TITLE if groups[key[1]].title else 4
                place(key[1], box.x() + (w - inner.width) / 2, box.y() + top + _GROUP_PAD, depth + 1)

    top_res = results[None]
    content_w = max(top_res.width, title_w)
    place(None, _MARGIN + (content_w - top_res.width) / 2, _MARGIN + title_h, 0)
    scene = Scene(d.kind, QSizeF(0, 0), title=d.title)

    def node_rect(nid: str) -> QRectF:
        c = centers[("n", nid)]
        w, h = size[("n", nid)]
        return QRectF(c.x() - w / 2, c.y() - h / 2, w, h)

    def rect_of(key) -> tuple[QRectF, str]:
        if key[0] == "n":
            return node_rect(key[1]), d.nodes[key[1]].shape
        return boxes[key[1]], "rect"

    group_ops = []
    for gid, box in sorted(boxes.items(), key=lambda kv: depth_of[kv[0]]):
        group_ops.append(_GroupOp(box, groups[gid].title, _resolved_style(d, groups[gid])))
        scene.groups[gid] = box

    edge_ops, label_ops, note_ops = [], [], []
    pairs: dict[tuple, list[int]] = {}
    for ei, scope in edge_scope.items():
        e = d.edges[ei]
        ra, rb = rep(key_of(e.src), scope), rep(key_of(e.dst), scope)
        chain = results[scope].chains.get(ei)
        if chain is not None and len(chain) == 2:
            pairs.setdefault((scope, min(ra, rb), max(ra, rb)), []).append(ei)
    bow: dict[int, float] = {}
    for eis in pairs.values():
        if len(eis) > 1:
            for k, ei in enumerate(eis):
                bow[ei] = (k - (len(eis) - 1) / 2) * 26.0

    def box_route(box: QRectF, inner_key, toward: QPointF, vertical: bool):
        """Waypoints from outside a subgraph's box to a node inside it (outside first). Straight in
        through the near side, or round to the box's side when other members are in the way."""
        r = rect_of(inner_key)[0]
        c = r.center()
        port, axis = _box_port(box, c, toward, vertical)
        if vertical:
            lane = QRectF(port.x() - 8, min(port.y(), c.y()), 16, abs(port.y() - c.y()))
        else:
            lane = QRectF(min(port.x(), c.x()), port.y() - 8, abs(port.x() - c.x()), 16)
        if not any(nid != inner_key[1] and node_rect(nid).intersects(lane) for nid in d.nodes):
            return [port], [axis]
        if vertical:
            left = toward.x() < box.center().x()
            sx = box.left() if left else box.right()
            corner = QPointF(sx - 14 if left else sx + 14, port.y())
            return [corner, QPointF(sx, c.y())], ["v", "h"]
        up_side = toward.y() < box.center().y()
        sy = box.top() if up_side else box.bottom()
        corner = QPointF(port.x(), sy - 14 if up_side else sy + 14)
        return [corner, QPointF(c.x(), sy)], ["h", "v"]

    plans: list[dict] = []
    ports: dict[tuple, list[tuple[float, int, int]]] = {}
    for ei, scope in edge_scope.items():
        e = d.edges[ei]
        if e.line == "invisible":
            continue
        a, b = key_of(e.src), key_of(e.dst)
        ra, rb = rep(a, scope), rep(b, scope)
        vertical = direction_of(scope) not in ("LR", "RL")
        axis = "v" if vertical else "h"
        o = origin[scope]
        chain = results[scope].chains.get(ei)
        if chain is None:  # an edge between a subgraph and something inside it
            ca, cb = rect_of(a)[0].center(), rect_of(b)[0].center()
            mids, mid_axes = [], []
        else:
            pts = [QPointF(o.x() + px, o.y() + py) for px, py in chain]
            ca, cb = pts[0], pts[-1]
            mids, mid_axes = pts[1:-1], [axis] * (len(pts) - 2)
            if ei in bow:
                m = QPointF((ca.x() + cb.x()) / 2, (ca.y() + cb.y()) / 2)
                mids = [QPointF(m.x() + bow[ei], m.y()) if vertical else QPointF(m.x(), m.y() + bow[ei])]
                mid_axes = [axis]
        start_pts, start_axes, end_pts, end_axes = [], [], [], []
        if a != ra:  # the edge starts inside a subgraph: cross its box first
            inner = rect_of(a)[0].center()
            nxt = mids[0] if mids else cb
            start_pts, start_axes = box_route(boxes[ra[1]], a, nxt, vertical)
            start_pts.reverse()
            start_axes.reverse()
            ca = inner
        if b != rb:
            inner = rect_of(b)[0].center()
            prev = mids[-1] if mids else (start_pts[-1] if start_pts else ca)
            end_pts, end_axes = box_route(boxes[rb[1]], b, prev, vertical)
            cb = inner
        middle = start_pts + mids + end_pts
        middle_axes = start_axes + mid_axes + end_axes
        first_toward = middle[0] if middle else cb
        last_toward = middle[-1] if middle else ca
        plan = {"ei": ei, "middle": middle, "axes": middle_axes, "ends": [None, None]}
        for end, key, toward in ((0, a, first_toward), (1, b, last_toward)):
            r = rect_of(key)[0]
            side = _side(r, toward, vertical)
            along = toward.x() if side in ("top", "bottom") else toward.y()
            ports.setdefault((key, side), []).append((along, len(plans), end))
            plan["ends"][end] = [key, side, 0.0]
        plans.append(plan)

    for (key, side), entries in ports.items():
        r, shape = rect_of(key)
        offsets = _port_offsets(shape, r, side, [along for along, _p, _e in entries])
        for (along, pi, end), off in zip(entries, offsets):
            plans[pi]["ends"][end][2] = off

    for plan in plans:
        e = d.edges[plan["ei"]]
        (ka, sa, oa), (kb, sb, ob) = plan["ends"]
        p0, ax0 = _attach(rect_of(ka)[1], rect_of(ka)[0], sa, oa)
        p1, ax1 = _attach(rect_of(kb)[1], rect_of(kb)[0], sb, ob)
        path, heads = _curve([p0] + plan["middle"] + [p1], [ax0] + plan["axes"] + [ax1], e.tail, e.head)
        edge_ops.append(_EdgeOp(path, e.line, heads, e.style))
        if e.label:
            text = _wrap(e.label, 12, NORMAL, 160)
            scope = edge_scope[plan["ei"]]
            local = results[scope].labels.get(plan["ei"])
            if local is not None:
                o = origin[scope]
                center = QPointF(o.x() + local[0], o.y() + local[1])
            else:
                center = path.pointAtPercent(0.5)
            pill = _PillOp(center, text)
            label_ops.append(pill)
            scene.labels.append(pill.rect)

    for nid, eis in loops.items():
        r = node_rect(nid)
        vertical = direction_of(d.nodes[nid].group) not in ("LR", "RL")
        for k, ei in enumerate(eis):
            e = d.edges[ei]
            reach = 28 + k * 10
            if vertical:
                x = r.right() - (r.width() * 0.5 - _half(d.nodes[nid].shape, r.width(), r.height(), 0, False))
                p0, p1 = QPointF(x, r.center().y() - 7), QPointF(x, r.center().y() + 7)
                path = QPainterPath(p0)
                path.cubicTo(QPointF(x + reach, p0.y() - 22), QPointF(x + reach, p1.y() + 22), p1)
                d_end = _unit(p1.x() - (x + reach), p1.y() - (p1.y() + 22))
                label_at = QPointF(x + reach * 0.75 + 4, r.center().y())
            else:
                y = r.bottom()
                p0, p1 = QPointF(r.center().x() - 7, y), QPointF(r.center().x() + 7, y)
                path = QPainterPath(p0)
                path.cubicTo(QPointF(p0.x() - 22, y + reach), QPointF(p1.x() + 22, y + reach), p1)
                d_end = _unit(p1.x() - (p1.x() + 22), p1.y() - (y + reach))
                label_at = QPointF(r.center().x(), y + reach * 0.75 + 4)
            heads = [] if e.head == "none" else [(e.head, p1, d_end)]
            edge_ops.append(_EdgeOp(path, e.line, heads, e.style))
            if e.label:
                text = _wrap(e.label, 12, NORMAL, 160)
                lw, lh = _measure(text, 12)
                center = (QPointF(label_at.x() + lw / 2 + 7, label_at.y()) if vertical
                          else QPointF(label_at.x(), label_at.y() + lh / 2 + 3))
                pill = _PillOp(center, text)
                label_ops.append(pill)
                scene.labels.append(pill.rect)

    node_ops = []
    for nid, node in d.nodes.items():
        r = node_rect(nid)
        scene.nodes[nid] = r
        node_ops.append(_NodeOp(node.shape, r, labels[nid], _resolved_style(d, node), label_px))
        if nid in note_size:
            nw, nh, ntext = note_size[nid]
            side = node.note[0]
            vertical = direction_of(node.group) not in ("LR", "RL")
            lo, hi = extras.get(nid, (0.0, 0.0))
            c = r.center()
            if vertical:
                x = c.x() - r.width() / 2 - 18 - nw if side == "left" else c.x() + r.width() / 2 + 18
                if side != "left" and nid in loops:
                    x = c.x() + r.width() / 2 + hi - nw
                note = QRectF(x, c.y() - nh / 2, nw, nh)
            else:
                y = c.y() - r.height() / 2 - 18 - nh if side == "left" else c.y() + r.height() / 2 + 18
                note = QRectF(c.x() - nw / 2, y, nw, nh)
            link = QPainterPath(r.center())
            link.lineTo(note.center())
            note_ops.append(_PathOp(link, "muted", 1.0, dash=[3, 3]))
            note_ops.append(_NodeOp("note", note, ntext, {}, 13))
            scene.nodes[f"{nid} (note)"] = note

    # Behind the nodes: boxes, note links, edges; on top: labels
    scene.ops = title_ops + group_ops + note_ops[0::2] + edge_ops + node_ops + note_ops[1::2] + label_ops
    bounds = QRectF()
    for r in list(scene.nodes.values()) + list(scene.groups.values()) + scene.labels:
        bounds = bounds.united(r)
    for op in edge_ops:
        bounds = bounds.united(op.path.controlPointRect().intersected(bounds.adjusted(-60, -60, 60, 60)))
    width = max(bounds.right() + _MARGIN, content_w + 2 * _MARGIN)
    height = bounds.bottom() + _MARGIN
    shift_x = max(0.0, _MARGIN - bounds.left())
    if shift_x:
        _shift(scene, shift_x, 0)
        width += shift_x
    for op in title_ops:
        op.rect = QRectF(0, op.rect.y(), width, op.rect.height())
    scene.size = QSizeF(math.ceil(width), math.ceil(height))
    return scene


def _shift(scene: Scene, dx: float, dy: float) -> None:
    for op in scene.ops:
        for attr in ("rect",):
            if hasattr(op, attr):
                setattr(op, attr, getattr(op, attr).translated(dx, dy))
        if hasattr(op, "path"):
            op.path.translate(dx, dy)
        if hasattr(op, "heads"):
            op.heads = [(k, tip + QPointF(dx, dy), d) for k, tip, d in op.heads]
    scene.nodes = {k: r.translated(dx, dy) for k, r in scene.nodes.items()}
    scene.groups = {k: r.translated(dx, dy) for k, r in scene.groups.items()}
    scene.labels = [r.translated(dx, dy) for r in scene.labels]


# ------------------------------------------------------------------ sequence diagrams
class _ActorOp(_Op):
    def __init__(self, rect: QRectF, label: str):
        self.rect, self.label = rect, label

    def paint(self, p, c):
        r = self.rect
        cx, top = r.center().x(), r.y()
        pen = QPen(c.node_stroke, 1.8, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
        p.setPen(pen)
        p.setBrush(c.node_fill)
        p.drawEllipse(QPointF(cx, top + 8), 7.5, 7.5)
        body = QPainterPath(QPointF(cx, top + 15.5))
        body.lineTo(cx, top + 29)
        body.moveTo(cx - 11, top + 20)
        body.lineTo(cx + 11, top + 20)
        body.moveTo(cx - 9, top + 40)
        body.lineTo(cx, top + 29)
        body.lineTo(cx + 9, top + 40)
        p.setBrush(Qt.NoBrush)
        p.drawPath(body)
        p.setFont(_font(14))
        p.setPen(c.text)
        p.drawText(QRectF(r.x() - 20, top + 44, r.width() + 40, r.height() - 44), int(Qt.AlignHCenter | Qt.AlignTop),
                   self.label)


class _NumberOp(_Op):
    def __init__(self, center: QPointF, n: int):
        self.center, self.n = center, n

    def paint(self, p, c):
        p.setPen(Qt.NoPen)
        p.setBrush(c.accent)
        p.drawEllipse(self.center, 9, 9)
        p.setFont(_font(10, BOLD))
        p.setPen(c.on_accent)
        p.drawText(QRectF(self.center.x() - 9, self.center.y() - 9, 18, 18), int(Qt.AlignCenter), str(self.n))


class _HeadOp(_Op):
    def __init__(self, kind: str, tip: QPointF, d, color="edge", width=1.5):
        self.kind, self.tip, self.d, self.color, self.width = kind, tip, d, color, width

    def paint(self, p, c):
        _draw_head(p, self.kind, self.tip, self.d, _resolve(c, self.color), self.width, c.bg)


class _FrameOp(_Op):
    """A loop / alt / opt... block: an outline with a little tab for its kind and the condition beside it."""

    def __init__(self, rect: QRectF, kind: str, text: str, seps: list[tuple[float, str]], color=None):
        self.rect, self.kind, self.text, self.seps, self.color = rect, kind, text, seps, color

    def paint(self, p, c):
        r = self.rect
        if self.kind == "rect":
            fill = _css_color(self.color) or c.group_fill
            if fill.alpha() == 255:
                fill.setAlpha(110)
            p.setPen(Qt.NoPen)
            p.setBrush(fill)
            p.drawRoundedRect(r, 8, 8)
            return
        p.setPen(QPen(c.frame, 1.2))
        p.setBrush(Qt.NoBrush)
        p.drawRoundedRect(r, 8, 8)
        f = _font(12, BOLD)
        tab_w = QFontMetricsF(f).horizontalAdvance(self.kind) + 18
        tab = QPainterPath(QPointF(r.x() + 8, r.y()))
        tab.lineTo(r.x() + tab_w, r.y())
        tab.lineTo(r.x() + tab_w, r.y() + 14)
        tab.lineTo(r.x() + tab_w - 6, r.y() + 20)
        tab.lineTo(r.x(), r.y() + 20)
        tab.lineTo(r.x(), r.y() + 8)
        tab.quadTo(r.x(), r.y(), r.x() + 8, r.y())
        p.setPen(QPen(c.frame, 1.2))
        p.setBrush(c.tab_fill)
        p.drawPath(tab)
        p.setFont(f)
        p.setPen(c.text)
        p.drawText(QRectF(r.x(), r.y(), tab_w - 4, 20), int(Qt.AlignCenter), self.kind)
        p.setFont(_font(12))
        p.setPen(c.text_2)
        if self.text:
            p.drawText(QRectF(r.x() + tab_w + 8, r.y() + 1, r.width() - tab_w - 14, 18),
                       int(Qt.AlignLeft | Qt.AlignVCenter), f"[{self.text}]")
        for y, text in self.seps:
            pen = QPen(c.frame, 1.2)
            pen.setDashPattern([4, 3])
            p.setPen(pen)
            p.drawLine(QPointF(r.x(), y), QPointF(r.right(), y))
            if text:
                p.setPen(c.text_2)
                p.drawText(QRectF(r.x(), y + 2, r.width(), 18), int(Qt.AlignCenter), f"[{text}]")


def _layout_sequence(d: SequenceDiagram) -> Scene:
    parts = list(d.participants.values())
    idx = {pt.id: i for i, pt in enumerate(parts)}
    n = len(parts)
    labels, pw, ph = [], [], []
    for pt in parts:
        text = _wrap(pt.label, 14, NORMAL, 160)
        tw, th = _measure(text, 14)
        labels.append(text)
        if pt.kind == "actor":
            pw.append(max(tw + 12, 64))
            ph.append(44 + th + 2)
        else:
            pw.append(max(tw + 32, 96))
            ph.append(max(th + 20, 42))
    head_h = max(ph)
    gaps = [pw[i] / 2 + pw[i + 1] / 2 + 40 for i in range(n - 1)]
    need_left, need_right = pw[0] / 2, pw[-1] / 2
    cons: list[tuple[int, int, float]] = []
    msg_text: dict[int, tuple[str, float, float]] = {}
    for k, ev in enumerate(d.events):
        if ev[0] == "msg":
            _m, a, b, _arrow, text, _act = ev
            t = _wrap(text, 13, NORMAL, 260)
            tw, th = _measure(t, 13)
            msg_text[k] = (t, tw, th)
            i, j = idx[a], idx[b]
            if i == j:
                need = 40 + tw + 12
                if i < n - 1:
                    cons.append((i, i + 1, need))
                else:
                    need_right = max(need_right, need)
            else:
                cons.append((min(i, j), max(i, j), tw + 44 + (18 if d.autonumber else 0)))
        elif ev[0] == "note":
            _n, pos, ids, text = ev
            t = _wrap(text, 13, NORMAL, 220)
            tw, th = _measure(t, 13)
            nw = max(tw + 22, 70)
            msg_text[k] = (t, nw, th + 16)
            ii = sorted(idx[x] for x in ids)
            if pos == "over":
                if len(ii) > 1 and ii[0] != ii[-1]:
                    cons.append((ii[0], ii[-1], nw - 32))
                else:
                    i = ii[0]
                    if i > 0:
                        cons.append((i - 1, i, nw / 2 + 16))
                    else:
                        need_left = max(need_left, nw / 2)
                    if i < n - 1:
                        cons.append((i, i + 1, nw / 2 + 16))
                    else:
                        need_right = max(need_right, nw / 2)
            elif pos == "right of":
                i = ii[-1]
                if i < n - 1:
                    cons.append((i, i + 1, nw + 28))
                else:
                    need_right = max(need_right, nw + 14)
            else:
                i = ii[0]
                if i > 0:
                    cons.append((i - 1, i, nw + 28))
                else:
                    need_left = max(need_left, nw + 14)
    for i, j, need in sorted(cons, key=lambda c: c[1] - c[0]):
        cur = sum(gaps[i:j])
        if cur < need:
            add = (need - cur) / (j - i)
            for k in range(i, j):
                gaps[k] += add
    xs = [_MARGIN + need_left]
    for g in gaps:
        xs.append(xs[-1] + g)
    width = xs[-1] + need_right + _MARGIN

    title_ops, title_h, title_w = _title_op(d.title, 0)
    box_label = 24.0 if any(pt.box is not None for pt in parts) else 0.0
    top = _MARGIN + title_h + box_label
    y = top + head_h + 26
    last_arrow = y
    act: dict[int, list[float]] = {i: [] for i in range(n)}
    act_ops: list[_Op] = []
    frame_ops: list[_Op] = []
    msg_ops: list[_Op] = []
    note_ops: list[_Op] = []
    frames: list[dict] = []
    max_x = width - _MARGIN
    number = 0

    def edge_x(i: int, toward: float) -> float:
        level = len(act[i])
        if not level:
            return xs[i]
        return xs[i] + (5 + 5 * (level - 1) if toward > 0 else -5 + 5 * (level - 1))

    def extend(x0: float, x1: float) -> None:
        if frames:
            f = frames[-1]
            f["ext"][0] = min(f["ext"][0], x0)
            f["ext"][1] = max(f["ext"][1], x1)

    def close_act(i: int, end: float) -> None:
        start = act[i].pop()
        level = len(act[i])
        r = QRectF(xs[i] - 5 + 5 * level, start, 10, max(end - start, 12))
        act_ops.append(_RectOp(r, 2, "node_fill", "node_stroke", 1.2))

    for k, ev in enumerate(d.events):
        kind = ev[0]
        if kind == "msg":
            _m, a, b, arrow, _text, actflag = ev
            text, tw, th = msg_text[k]
            i, j = idx[a], idx[b]
            dotted = arrow.startswith("--") or arrow.startswith("<<--")
            head = {"x": "cross", ")": "open", ">": "arrow"}.get(arrow[-1], "arrow")
            if arrow in ("->", "-->"):
                head = "none"
            if text:
                y += th
            arrow_y = y + 6
            if actflag == "+" and i != j:
                act[j].append(arrow_y)
            if i != j:
                direction = 1.0 if j > i else -1.0
                sx, tx = edge_x(i, direction), edge_x(j, -direction)
                line = QPainterPath(QPointF(sx, arrow_y))
                tip = QPointF(tx, arrow_y)
                back = _RETREAT.get(head, 0.0)
                line.lineTo(tx - direction * back, arrow_y)
                heads = [] if head == "none" else [(head, tip, (direction, 0.0))]
                if arrow.startswith("<<"):
                    heads.append(("arrow", QPointF(sx, arrow_y), (-direction, 0.0)))
                    line = QPainterPath(QPointF(sx + direction * _RETREAT["arrow"], arrow_y))
                    line.lineTo(tx - direction * back, arrow_y)
                msg_ops.append(_EdgeOp(line, "dotted" if dotted else "solid", heads))
                if text:
                    mid = (sx + tx) / 2
                    msg_ops.append(_TextOp(QRectF(mid - tw / 2 - 4, arrow_y - 5 - th, tw + 8, th), text, 13))
                if d.autonumber:
                    number += 1
                    msg_ops.append(_NumberOp(QPointF(sx + direction * 2, arrow_y), number))
                extend(min(xs[i], xs[j]), max(xs[i], xs[j]))
                y = arrow_y + 22
            else:
                if actflag == "+":
                    act[i].append(arrow_y + 18)
                x = edge_x(i, 1)
                path = QPainterPath(QPointF(x, arrow_y))
                path.cubicTo(QPointF(x + 44, arrow_y - 2), QPointF(x + 44, arrow_y + 20), QPointF(x + 2, arrow_y + 18))
                heads = [] if head == "none" else [(head, QPointF(x, arrow_y + 18), (-1.0, 0.0))]
                msg_ops.append(_EdgeOp(path, "dotted" if dotted else "solid", heads))
                if text:
                    tx0 = x + (16 if d.autonumber else 8)
                    msg_ops.append(_TextOp(QRectF(tx0, arrow_y - 7 - th, tw + 8, th), text, 13,
                                           align=Qt.AlignLeft | Qt.AlignVCenter))
                if d.autonumber:
                    number += 1
                    msg_ops.append(_NumberOp(QPointF(x + 2, arrow_y), number))
                extend(xs[i], x + max(44, tw + 20))
                max_x = max(max_x, x + max(44, tw + 24))
                y = arrow_y + 18 + 22
            if actflag == "-" and act[i]:
                close_act(i, arrow_y)
            last_arrow = arrow_y
        elif kind == "note":
            _n, pos, ids, _text = ev
            text, nw, nh = msg_text[k]
            ii = sorted(idx[x] for x in ids)
            if pos == "over":
                if len(ii) > 1 and ii[0] != ii[-1]:
                    x0, x1 = xs[ii[0]] - 16, xs[ii[-1]] + 16
                    if x1 - x0 < nw:
                        x0 -= (nw - (x1 - x0)) / 2
                        x1 = x0 + nw
                else:
                    x0, x1 = xs[ii[0]] - nw / 2, xs[ii[0]] + nw / 2
            elif pos == "right of":
                x0 = edge_x(ii[-1], 1) + 12
                x1 = x0 + nw
            else:
                x1 = edge_x(ii[0], -1) - 12
                x0 = x1 - nw
            r = QRectF(x0, y, x1 - x0, nh)
            note_ops.append(_NodeOp("note", r, text, {}, 13))
            extend(x0, x1)
            max_x = max(max_x, x1)
            y += nh + 16
        elif kind == "block":
            _b, bkind, text = ev
            color = text if bkind == "rect" else None
            frames.append({"kind": bkind, "text": "" if bkind == "rect" else text, "y": y, "seps": [],
                           "ext": [math.inf, -math.inf], "color": color})
            y += 12 if bkind == "rect" else 34
        elif kind == "branch":
            if frames:
                frames[-1]["seps"].append((y, ev[2]))
            y += 30 if ev[2] else 16
        elif kind == "end":
            f = frames.pop()
            ext = f["ext"]
            if ext[0] == math.inf:
                ext = [xs[0], xs[-1]]
            x0, x1 = ext[0] - 16, ext[1] + 16
            label_w = (_measure(f["kind"], 12, BOLD)[0] + 30 +
                       (_measure(f"[{f['text']}]", 12)[0] + 12 if f["text"] else 0))
            for _y, t in f["seps"]:
                label_w = max(label_w, _measure(f"[{t}]", 12)[0] + 24)
            if x1 - x0 < label_w:
                x1 = x0 + label_w
            r = QRectF(x0, f["y"], x1 - x0, y - f["y"] + 2)
            frame_ops.insert(0, _FrameOp(r, f["kind"], f["text"], f["seps"], f["color"]))
            max_x = max(max_x, x1)
            if frames:
                pf = frames[-1]
                pf["ext"][0] = min(pf["ext"][0], x0)
                pf["ext"][1] = max(pf["ext"][1], x1)
            y += 18
        elif kind == "activate":
            act[idx[ev[1]]].append(last_arrow)
        elif kind == "deactivate":
            i = idx[ev[1]]
            if act[i]:
                close_act(i, max(last_arrow, act[i][-1] + 14))
    y_end = y + 4
    for i in range(n):
        while act[i]:
            close_act(i, y_end - 6)

    back_ops: list[_Op] = []
    for bi, (btitle, bcolor) in enumerate(d.boxes):
        cols = [i for i, pt in enumerate(parts) if pt.box == bi]
        if not cols:
            continue
        x0 = xs[cols[0]] - pw[cols[0]] / 2 - 10
        x1 = xs[cols[-1]] + pw[cols[-1]] / 2 + 10
        r = QRectF(x0, top - box_label - 6, x1 - x0, y_end + head_h - top + box_label + 14)
        fill = _css_color(bcolor) if bcolor else None
        if fill is not None and fill.alpha() == 255:
            fill.setAlpha(70)
        back_ops.append(_RectOp(r, 12, fill if fill is not None else "group_fill", "group_stroke", 1.0))
        if btitle:
            back_ops.append(_TextOp(QRectF(x0, r.y() + 4, x1 - x0, 18), btitle, 13, BOLD, "text_2"))
    life_ops: list[_Op] = []
    head_ops: list[_Op] = []
    scene = Scene("sequence", QSizeF(0, 0), title=d.title)
    for i, pt in enumerate(parts):
        dash = QPainterPath(QPointF(xs[i], top + head_h))
        dash.lineTo(xs[i], y_end)
        life_ops.append(_PathOp(dash, "lifeline", 1.3, dash=[3, 3]))
        for yy in (top, y_end):
            r = QRectF(xs[i] - pw[i] / 2, yy, pw[i], head_h)
            if pt.kind == "actor":
                head_ops.append(_ActorOp(r, labels[i]))
            else:
                head_ops.append(_RectOp(r, 10, "node_fill", "node_stroke", 1.5, shadow=True))
                head_ops.append(_TextOp(r, labels[i], 14))
            scene.nodes.setdefault(pt.id, r)
    scene.ops = title_ops + back_ops + frame_ops + life_ops + act_ops + msg_ops + note_ops + head_ops
    width = max(width, max_x + _MARGIN, title_w + 2 * _MARGIN)
    for op in title_ops:
        op.rect = QRectF(0, op.rect.y(), width, op.rect.height())
    scene.size = QSizeF(math.ceil(width), math.ceil(y_end + head_h + _MARGIN + (8 if d.boxes else 0)))
    return scene


# ------------------------------------------------------------------ pie charts
class _SliceOp(_Op):
    def __init__(self, center: QPointF, r: float, start: float, sweep: float, color: int, pct: str):
        self.center, self.r, self.start, self.sweep, self.color, self.pct = center, r, start, sweep, color, pct

    def paint(self, p, c):
        cx, cy, r = self.center.x(), self.center.y(), self.r
        box = QRectF(cx - r, cy - r, 2 * r, 2 * r)
        fill = c.pastel(self.color)
        p.setPen(QPen(c.bg, 2.5, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.setBrush(fill)
        if self.sweep >= 359.99:
            p.drawEllipse(box)
        else:
            path = QPainterPath(self.center)
            path.arcTo(box, self.start, -self.sweep)
            path.closeSubpath()
            p.drawPath(path)
        if self.pct:
            mid = math.radians(self.start - self.sweep / 2)
            tx, ty = cx + math.cos(mid) * r * 0.64, cy - math.sin(mid) * r * 0.64
            if self.sweep >= 359.99:
                tx, ty = cx, cy
            p.setFont(_font(13, BOLD))
            p.setPen(c.ink_on(fill))
            p.drawText(QRectF(tx - 30, ty - 10, 60, 20), int(Qt.AlignCenter), self.pct)


class _SwatchOp(_Op):
    def __init__(self, rect: QRectF, color: int):
        self.rect, self.color = rect, color

    def paint(self, p, c):
        p.setPen(Qt.NoPen)
        p.setBrush(c.pastel(self.color))
        p.drawRoundedRect(self.rect, 4, 4)


def _layout_pie(d: PieDiagram) -> Scene:
    total = sum(v for _l, v in d.slices)
    r = 118.0
    rows = []
    for label, value in d.slices:
        text = label + (f"  {value:g}" if d.show_data else "")
        rows.append(_wrap(text, 14, NORMAL, 240))
    sizes = [_measure(t, 14) for t in rows]
    legend_w = max(w for w, _h in sizes) + 26
    row_hs = [max(h, 18) + 8 for _w, h in sizes]
    legend_h = sum(row_hs)
    title_ops, title_h, title_w = _title_op(d.title, 0)
    top = _MARGIN + title_h + 6
    content_h = max(2 * r, legend_h)
    width = max(_MARGIN + 2 * r + 44 + legend_w + _MARGIN, title_w + 2 * _MARGIN)
    left = (width - (2 * r + 44 + legend_w)) / 2
    center = QPointF(left + r, top + content_h / 2)
    ops: list[_Op] = []
    angle = 90.0
    for i, (_label, value) in enumerate(d.slices):
        sweep = 360.0 * value / total
        pct = value / total * 100
        text = "" if pct < 4 else (f"{pct:.0f}%" if pct >= 10 or pct == int(pct) else f"{pct:.1f}%")
        if sweep > 0:
            ops.append(_SliceOp(center, r, angle, sweep, i, text))
        angle -= sweep
    ly = top + (content_h - legend_h) / 2
    lx = left + 2 * r + 44
    scene = Scene("pie", QSizeF(0, 0), title=d.title)
    for i, (text, (tw, th), rh) in enumerate(zip(rows, sizes, row_hs)):
        ops.append(_SwatchOp(QRectF(lx, ly + rh / 2 - 7, 14, 14), i))
        rect = QRectF(lx + 24, ly, tw + 2, rh)
        ops.append(_TextOp(rect, text, 14, align=Qt.AlignLeft | Qt.AlignVCenter))
        scene.nodes[d.slices[i][0] or f"slice {i + 1}"] = rect
        ly += rh
    for op in title_ops:
        op.rect = QRectF(0, op.rect.y(), width, op.rect.height())
    scene.ops = title_ops + ops
    scene.size = QSizeF(math.ceil(width), math.ceil(top + content_h + _MARGIN))
    return scene


# ------------------------------------------------------------------ mind maps
class _MindNodeOp(_Op):
    def __init__(self, shape: str, rect: QRectF, text: str, depth: int, branch: int, px: int, weight):
        self.shape, self.rect, self.text, self.depth, self.branch = shape, rect, text, depth, branch
        self.px, self.weight = px, weight

    def outline(self) -> QPainterPath:
        r, shape = self.rect, self.shape
        path = QPainterPath()
        if shape == "rect":
            path.addRoundedRect(r, 4, 4)
        elif shape == "rounded":
            path.addRoundedRect(r, 12, 12)
        elif shape == "circle":
            path.addEllipse(r)
        elif shape == "hexagon":
            return _shape_path("hexagon", r)
        elif shape == "bang":
            cx, cy = r.center().x(), r.center().y()
            rx, ry = r.width() / 2, r.height() / 2
            spikes = 16
            poly = QPolygonF()
            for k in range(spikes * 2):
                a = math.pi * k / spikes
                f = 1.0 if k % 2 == 0 else 0.84
                poly.append(QPointF(cx + math.cos(a) * rx * f, cy + math.sin(a) * ry * f))
            path.addPolygon(poly)
            path.closeSubpath()
        elif shape == "cloud":
            cx, cy = r.center().x(), r.center().y()
            rx, ry = r.width() / 2 - 8, r.height() / 2 - 7
            path.addEllipse(QPointF(cx, cy), rx, ry)
            bumps = 10
            for k in range(bumps):
                a = 2 * math.pi * k / bumps
                br = min(r.height(), r.width()) * 0.22
                path = path.united(_ellipse(QPointF(cx + math.cos(a) * rx, cy + math.sin(a) * ry), br))
        else:
            rr = min(r.height() / 2, 14)
            path.addRoundedRect(r, rr, rr)
        return path

    def paint(self, p, c):
        if self.depth == 0:
            fill = QColor(c.accent)
            stroke = None
        elif self.depth == 1:
            fill = c.pastel(self.branch)
            stroke = c.deep(self.branch) if self.shape != "default" else None
        else:
            fill = _mix(c.bg, c.pastel(self.branch), 0.4 if not c.dark else 0.3)
            stroke = c.deep(self.branch) if self.shape != "default" else None
        path = self.outline()
        p.setPen(Qt.NoPen)
        p.setBrush(c.shadow)
        p.drawPath(path.translated(0, 2))
        p.setPen(QPen(stroke, 1.5) if stroke is not None else Qt.NoPen)
        p.setBrush(fill)
        p.drawPath(path)
        p.setFont(_font(self.px, self.weight))
        p.setPen(c.ink_on(fill))
        p.drawText(self.rect, int(Qt.AlignCenter), self.text)


def _ellipse(center: QPointF, r: float) -> QPainterPath:
    path = QPainterPath()
    path.addEllipse(center, r, r)
    return path


class _BranchOp(_Op):
    def __init__(self, path: QPainterPath, branch: int, width: float):
        self.path, self.branch, self.width = path, branch, width

    def paint(self, p, c):
        color = c.deep(self.branch)
        p.setPen(QPen(color, self.width, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.setBrush(Qt.NoBrush)
        p.drawPath(self.path)


def _mind_size(node: MindNode, depth: int) -> tuple[float, float, str, int, object]:
    px, weight = (17, BOLD) if depth == 0 else ((15, BOLD) if depth == 1 else (14, NORMAL))
    text = _wrap(node.text, px, weight, 190 if depth else 220)
    tw, th = _measure(text, px, weight)
    shape = node.shape
    if shape == "circle":
        dia = max(math.hypot(tw, th) + 18, 52)
        w = h = dia
    elif shape == "bang":
        w, h = tw + 48, th + 36
    elif shape == "cloud":
        w, h = tw + 44, th + 30
    elif shape == "hexagon":
        w, h = tw + 24 + (th + 16) * 0.6, th + 16
    elif shape == "rect":
        w, h = tw + 24, th + 14
    else:
        w, h = tw + 30, th + 16
    if depth == 0:
        w, h = max(w, 96), max(h, 50)
    return math.ceil(w), math.ceil(h), text, px, weight


def _layout_mindmap(d: MindmapDiagram) -> Scene:
    info: dict[int, tuple] = {}
    span: dict[int, float] = {}

    def measure(node: MindNode, depth: int) -> None:
        info[id(node)] = _mind_size(node, depth)
        for ch in node.children:
            measure(ch, depth + 1)
        vgap = 16 if depth == 0 else 8
        kids = sum(span[id(ch)] for ch in node.children) + vgap * max(0, len(node.children) - 1)
        span[id(node)] = max(info[id(node)][1], kids)

    root = d.root
    measure(root, 0)
    kids = root.children
    total = sum(span[id(ch)] for ch in kids)
    best_k, best_diff = len(kids), math.inf
    run = 0.0
    for k in range(len(kids) + 1):
        diff = abs(run - (total - run))
        if diff < best_diff - 1e-6 and (k > 0 or not kids):
            best_k, best_diff = k, diff
        if k < len(kids):
            run += span[id(kids[k])]
    right = kids[:best_k]
    left = list(reversed(kids[best_k:]))  # clockwise: the left side reads bottom to top
    branch_of = {id(ch): i for i, ch in enumerate(kids)}

    ops_nodes: list[_Op] = []
    ops_lines: list[_Op] = []
    rects: dict[str, QRectF] = {}
    rw, rh = info[id(root)][0], info[id(root)][1]
    root_rect = QRectF(-rw / 2, -rh / 2, rw, rh)
    ops_nodes.append(_MindNodeOp(root.shape if root.shape != "default" else "rounded", root_rect,
                                 info[id(root)][2], 0, 0, info[id(root)][3], info[id(root)][4]))
    rects[root.text] = root_rect
    count = [0]

    def place(node: MindNode, side: int, parent_rect: QRectF, cy: float, depth: int, branch: int) -> None:
        w, h, text, px, weight = info[id(node)]
        hgap = 54 if depth == 1 else 34
        if side > 0:
            x0 = parent_rect.right() + hgap
        else:
            x0 = parent_rect.left() - hgap - w
        rect = QRectF(x0, cy - h / 2, w, h)
        ops_nodes.append(_MindNodeOp(node.shape, rect, text, depth, branch, px, weight))
        count[0] += 1
        rects[f"{node.text} #{count[0]}"] = rect
        if depth == 1:
            start = QPointF(parent_rect.center().x() + side * parent_rect.width() * 0.36, parent_rect.center().y())
        else:
            start = QPointF(parent_rect.right() if side > 0 else parent_rect.left(), parent_rect.center().y())
        end = QPointF(rect.left() if side > 0 else rect.right(), cy)
        dx = end.x() - start.x()
        path = QPainterPath(start)
        path.cubicTo(QPointF(start.x() + dx * 0.55, start.y()), QPointF(end.x() - dx * 0.45, end.y()), end)
        ops_lines.append(_BranchOp(path, branch, 3.4 if depth == 1 else (2.4 if depth == 2 else 1.8)))
        vgap = 8
        total_kids = sum(span[id(ch)] for ch in node.children) + vgap * max(0, len(node.children) - 1)
        y = cy - total_kids / 2
        for ch in node.children:
            place(ch, side, rect, y + span[id(ch)] / 2, depth + 1, branch)
            y += span[id(ch)] + vgap

    for side, group in ((1, right), (-1, left)):
        tot = sum(span[id(ch)] for ch in group) + 16 * max(0, len(group) - 1)
        y = -tot / 2
        for ch in group:
            place(ch, side, root_rect, y + span[id(ch)] / 2, 1, branch_of[id(ch)])
            y += span[id(ch)] + 16

    bounds = QRectF()
    for r in rects.values():
        bounds = bounds.united(r)
    title_ops, title_h, title_w = _title_op(d.title, 0)
    width = max(bounds.width() + 2 * _MARGIN, title_w + 2 * _MARGIN)
    dx = (width - bounds.width()) / 2 - bounds.left()
    dy = _MARGIN + title_h - bounds.top()
    scene = Scene("mindmap", QSizeF(math.ceil(width), math.ceil(bounds.height() + 2 * _MARGIN + title_h)),
                  ops=ops_lines + ops_nodes, title=d.title, nodes=rects)
    _shift(scene, dx, dy)
    for op in title_ops:
        op.rect = QRectF(0, op.rect.y(), width, op.rect.height())
    scene.ops = title_ops + scene.ops
    return scene


# ------------------------------------------------------------------ painting and pictures
def paint(p: QPainter, scene: Scene, theme: Theme | None = None) -> None:
    """Draw the scene at the origin (no background: the caller decides what it sits on)."""
    c = Colors(theme or theme_for("light"))
    p.save()
    p.setRenderHint(QPainter.Antialiasing)
    p.setRenderHint(QPainter.TextAntialiasing)
    for op in scene.ops:
        op.paint(p, c)
    p.restore()


def scene_for(source, theme: Theme | None = None) -> Scene:
    """A Scene from Mermaid code, a parsed Diagram, or a Scene (returned as is)."""
    if isinstance(source, Scene):
        return source
    if isinstance(source, Diagram):
        return layout(source, theme)
    return layout(parse(str(source)), theme)


def render_image(source, theme: Theme | None = None, scale: float = 2.0, background: bool = True) -> QImage:
    """A picture of the diagram, `scale` times its size (2.0 looks sharp on most screens)."""
    theme = theme or theme_for("light")
    scene = scene_for(source, theme)
    w = max(1, math.ceil(scene.size.width() * scale))
    h = max(1, math.ceil(scene.size.height() * scale))
    img = QImage(w, h, QImage.Format_ARGB32_Premultiplied)
    img.fill(QColor(theme.surface) if background else QColor(0, 0, 0, 0))
    p = QPainter(img)
    p.scale(scale, scale)
    paint(p, scene, theme)
    p.end()
    return img


def render_svg(source, theme: Theme | None = None, background: bool = True) -> bytes:
    """The diagram as an SVG file's bytes."""
    from PySide6.QtSvg import QSvgGenerator

    theme = theme or theme_for("light")
    scene = scene_for(source, theme)
    w, h = math.ceil(scene.size.width()), math.ceil(scene.size.height())
    buf = QBuffer()
    buf.open(QIODevice.WriteOnly)
    gen = QSvgGenerator()
    gen.setOutputDevice(buf)
    gen.setSize(QSize(w, h))
    gen.setViewBox(QRectF(0, 0, w, h))
    gen.setTitle(scene.title or "Diagram")
    gen.setDescription("Drawn by Pomo")
    p = QPainter(gen)
    if background:
        p.fillRect(QRectF(0, 0, w, h), QColor(theme.surface))
    paint(p, scene, theme)
    p.end()
    buf.close()
    return bytes(buf.data())


def save_png(source, path, theme: Theme | None = None, scale: float = 2.0) -> Path:
    path = Path(path)
    if not render_image(source, theme, scale).save(str(path), "PNG"):
        raise OSError(f"Couldn't save {path.name}.")
    return path


def save_svg(source, path, theme: Theme | None = None) -> Path:
    path = Path(path)
    path.write_bytes(render_svg(source, theme))
    return path


# ------------------------------------------------------------------ starting points
TEMPLATES: dict[str, str] = {
    "Flowchart": """flowchart TD
    A([Wake up]) --> B{Coffee or tea?}
    B -->|Coffee| C[Brew a cup]
    B -->|Tea| D[Steep some matcha]
    C --> E[Start a pomodoro]
    D --> E
    E --> F((Focus!))
""",
    "Sequence": """sequenceDiagram
    actor You
    participant Pomo
    participant Notes
    You->>+Pomo: Start a focus session
    Pomo-->>You: 25 minutes, you've got this
    loop Every pomodoro
        You->>Notes: Write what you learned
    end
    Pomo->>-You: Time for a little break
    Note over You,Pomo: Stretch and sip some water
""",
    "State": """stateDiagram-v2
    [*] --> Focus
    Focus --> ShortBreak : timer ends
    ShortBreak --> Focus : back to it
    Focus --> LongBreak : after 4 rounds
    LongBreak --> Focus : refreshed
    Focus --> [*] : done for today
""",
    "Pie": """pie showData
    title Where my study time went
    "Reading" : 42
    "Practice" : 31
    "Notes" : 17
    "Daydreaming" : 10
""",
    "Mind map": """mindmap
  root((Learn Python))
    Basics
      Variables
      Loops
      Functions
    Projects
      A tiny game
      A Pomo plugin
    Practice
      Daily puzzles
      Read other people's code
    Tools
      VS Code
      Git
""",
}
