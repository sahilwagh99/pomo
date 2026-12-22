"""Mind maps: a tree of ideas around one main idea, laid out on both sides and drawn in Pomo's soft style.

A map saves as a plain Markdown outline (a `# Title`, then nested `- ` bullets, two spaces a level), so it's
a readable note in the vault's Mind maps folder that Obsidian or any Markdown app opens too. It also turns
into Mermaid `mindmap` text, for pasting anywhere Mermaid draws, and back.

The model and the text formats are plain Python. The layout measures text with Qt fonts, so it needs a
QGuiApplication, and painting works on any QPainter (the window, or a QImage for a PNG).
"""
from __future__ import annotations

import copy
import itertools
import math
import re
from dataclasses import dataclass, field

from PySide6.QtCore import QPointF, QRectF, QSizeF, Qt
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QImage, QPainter, QPainterPath, QPen

from .theme import FONT_FAMILY, Theme

FOLDER = "Mind maps"
PLACEHOLDER = "New idea"
MAX_TEXT_W = 220.0
UNDO_LIMIT = 200
STARTER = "# My idea\n- Why it matters\n- What I know\n- What to find out\n"

_ids = itertools.count(1)


def clean(text: str | None) -> str:
    """One tidy line: an idea's text never holds line breaks, tabs or runs of spaces."""
    return re.sub(r"\s+", " ", text or "").strip()


# ------------------------------------------------------------------ the model
@dataclass
class Node:
    text: str = ""
    children: list["Node"] = field(default_factory=list)
    collapsed: bool = False
    id: int = field(default_factory=lambda: next(_ids))

    def walk(self):
        """This node and everything under it, parents before children."""
        yield self
        for child in self.children:
            yield from child.walk()

    def count(self) -> int:
        """How many ideas sit under this one (all levels)."""
        return sum(1 for _ in self.walk()) - 1


class MindMap:
    """The tree, with undo and redo. Every change records a snapshot first, so Ctrl+Z puts it all back."""

    def __init__(self, root: Node | None = None, source: str = ""):
        self.root = root if root is not None else Node("Main idea")
        self.source = source  # the note this map was opened from or saved to ("" for none yet)
        self._undo: list[tuple[Node, str]] = []
        self._redo: list[tuple[Node, str]] = []

    # ------------------------------------------------------------- finding
    def nodes(self) -> list[Node]:
        return list(self.root.walk())

    def find(self, node_id: int | None) -> Node | None:
        for node in self.root.walk():
            if node.id == node_id:
                return node
        return None

    def parent(self, node_id: int) -> Node | None:
        for node in self.root.walk():
            for child in node.children:
                if child.id == node_id:
                    return node
        return None

    def ancestors(self, node_id: int) -> list[Node]:
        """Parent first, up to the root."""
        out, at = [], self.parent(node_id)
        while at is not None:
            out.append(at)
            at = self.parent(at.id)
        return out

    def depth(self, node_id: int) -> int:
        return len(self.ancestors(node_id))

    def contains(self, ancestor_id: int, node_id: int) -> bool:
        """True if node_id is ancestor_id itself or somewhere under it."""
        top = self.find(ancestor_id)
        return top is not None and any(n.id == node_id for n in top.walk())

    # ------------------------------------------------------------- history
    def checkpoint(self) -> None:
        self._undo.append((copy.deepcopy(self.root), self.source))
        del self._undo[:-UNDO_LIMIT]
        self._redo.clear()

    @property
    def can_undo(self) -> bool:
        return bool(self._undo)

    @property
    def can_redo(self) -> bool:
        return bool(self._redo)

    def undo(self) -> bool:
        if not self._undo:
            return False
        self._redo.append((copy.deepcopy(self.root), self.source))
        self.root, self.source = self._undo.pop()
        return True

    def redo(self) -> bool:
        if not self._redo:
            return False
        self._undo.append((copy.deepcopy(self.root), self.source))
        self.root, self.source = self._redo.pop()
        return True

    def revert(self) -> bool:
        """Go back to the last snapshot and forget it, as if the last change never happened."""
        if not self._undo:
            return False
        self.root, self.source = self._undo.pop()
        return True

    def clear_history(self) -> None:
        self._undo.clear()
        self._redo.clear()

    def replace(self, root: Node, source: str = "", record: bool = True) -> None:
        """A whole new tree (a new map, or one opened from a note). Undoable unless record is False."""
        if record:
            self.checkpoint()
        self.root, self.source = root, source

    # ------------------------------------------------------------- changes
    def add_child(self, parent_id: int, text: str = "", index: int | None = None) -> Node | None:
        parent = self.find(parent_id)
        if parent is None:
            return None
        self.checkpoint()
        node = Node(clean(text))
        at = len(parent.children) if index is None else max(0, min(index, len(parent.children)))
        parent.children.insert(at, node)
        parent.collapsed = False
        return node

    def add_sibling(self, node_id: int, text: str = "") -> Node | None:
        """A new idea right after this one (on the main idea: a new branch)."""
        parent = self.parent(node_id)
        if parent is None:
            return self.add_child(node_id, text) if node_id == self.root.id else None
        index = next(i for i, c in enumerate(parent.children) if c.id == node_id)
        return self.add_child(parent.id, text, index + 1)

    def rename(self, node_id: int, text: str, record: bool = True) -> bool:
        node, text = self.find(node_id), clean(text)
        if node is None or node.text == text:
            return False
        if record:
            self.checkpoint()
        node.text = text
        return True

    def delete(self, node_id: int) -> Node | None:
        """Take out an idea and everything under it. Returns the idea to select next (a sibling, or the
        parent), or None if nothing was deleted (the main idea always stays)."""
        parent = self.parent(node_id)
        if parent is None:
            return None
        self.checkpoint()
        index = next(i for i, c in enumerate(parent.children) if c.id == node_id)
        parent.children.pop(index)
        if parent.children:
            return parent.children[index - 1 if index > 0 else 0]
        return parent

    def move(self, node_id: int, new_parent_id: int, index: int | None = None) -> bool:
        """Make node_id a child of new_parent_id (last, unless index says where). Refuses the main idea,
        and moving an idea into its own branch."""
        node, target, parent = self.find(node_id), self.find(new_parent_id), self.parent(node_id)
        if node is None or target is None or parent is None or self.contains(node_id, new_parent_id):
            return False
        if parent.id == new_parent_id and index is None and parent.children[-1].id == node_id:
            return False  # already its last child
        self.checkpoint()
        old = next(i for i, c in enumerate(parent.children) if c.id == node_id)
        parent.children.pop(old)
        if index is None:
            index = len(target.children)
        elif parent is target and index > old:
            index -= 1
        target.children.insert(max(0, min(index, len(target.children))), node)
        target.collapsed = False
        return True

    def reorder(self, node_id: int, delta: int) -> bool:
        """Move an idea up (-1) or down (+1) among its siblings."""
        parent = self.parent(node_id)
        if parent is None:
            return False
        index = next(i for i, c in enumerate(parent.children) if c.id == node_id)
        to = index + delta
        if not 0 <= to < len(parent.children) or to == index:
            return False
        self.checkpoint()
        parent.children.insert(to, parent.children.pop(index))
        return True

    def set_collapsed(self, node_id: int, collapsed: bool) -> bool:
        """Fold or unfold an idea's branch. The main idea and ideas without children don't fold."""
        node = self.find(node_id)
        if node is None or node is self.root or not node.children or node.collapsed == collapsed:
            return False
        self.checkpoint()
        node.collapsed = collapsed
        return True

    def toggle(self, node_id: int) -> bool:
        node = self.find(node_id)
        return node is not None and self.set_collapsed(node_id, not node.collapsed)

    def collapse_all(self) -> bool:
        """Fold every branch, so only the main idea and its first ideas show."""
        todo = [n for n in self.root.walk() if n is not self.root and n.children and not n.collapsed]
        if not todo:
            return False
        self.checkpoint()
        for node in self.root.walk():
            if node is not self.root and node.children:
                node.collapsed = True
        return True

    def expand_all(self) -> bool:
        if not any(n.collapsed for n in self.root.walk()):
            return False
        self.checkpoint()
        for node in self.root.walk():
            node.collapsed = False
        return True


# ------------------------------------------------------------------ Markdown outlines
HEADING_RE = re.compile(r"^\s{0,3}(#{1,6})(?:[ \t]+(.*))?$")
BULLET_RE = re.compile(r"^(\s*)(?:[-*+]|\d{1,9}[.)])(?:\s+(.*))?$")
RULE_RE = re.compile(r"^\s{0,3}([-*_])(?:\s*\1){2,}\s*$")
FENCE_RE = re.compile(r"^\s*(```|~~~)")


def to_markdown(m: MindMap) -> str:
    """`# Main idea`, then a `- ` bullet per idea, two spaces deeper per level."""
    lines = [f"# {m.root.text}".rstrip()]

    def walk(node: Node, depth: int) -> None:
        for child in node.children:
            lines.append(f"{'  ' * depth}- {child.text}".rstrip())
            walk(child, depth + 1)

    walk(m.root, 0)
    return "\n".join(lines) + "\n"


def from_markdown(text: str) -> MindMap:
    """A map from a Markdown outline, written by Pomo or by hand: `-`, `*`, `+` or numbered bullets, tabs
    or spaces, headings as levels, blank lines anywhere. Without a `#` title the first line is the main idea.
    Other lines of text become ideas where they stand."""
    root: Node | None = None
    heads: list[tuple[int, Node]] = []   # open headings: (level, node)
    items: list[tuple[int, Node]] = []   # open list items under the current heading: (indent, node)
    lines = (text or "").replace("\r\n", "\n").replace("\r", "\n").split("\n")
    fenced = False
    if lines and lines[0].strip() == "---":  # front matter
        end = next((i for i, line in enumerate(lines[1:], 1) if line.strip() in ("---", "...")), None)
        if end is not None:
            lines = lines[end + 1:]
    for raw in lines:
        line = raw.expandtabs(4).rstrip()
        if FENCE_RE.match(line):
            fenced = not fenced
            continue
        if fenced or not line.strip() or RULE_RE.match(line) or line.strip().startswith("<!--"):
            continue
        heading = HEADING_RE.match(line)
        if heading:
            level, words = len(heading.group(1)), clean(heading.group(2))
            if root is None:
                root = Node(words)
                continue
            while heads and heads[-1][0] >= level:
                heads.pop()
            node = Node(words)
            (heads[-1][1] if heads else root).children.append(node)
            heads.append((level, node))
            items = []
            continue
        bullet = BULLET_RE.match(line)
        if bullet:
            indent, words = len(bullet.group(1)), clean(bullet.group(2))
        else:
            indent, words = len(line) - len(line.lstrip()), clean(line.lstrip("> "))
        if root is None:
            root = Node(words)
            continue
        while items and items[-1][0] >= indent:
            items.pop()
        node = Node(words)
        (items[-1][1] if items else heads[-1][1] if heads else root).children.append(node)
        items.append((indent, node))
    return MindMap(root if root is not None else Node(""))


# ------------------------------------------------------------------ Mermaid
_MM_UNSAFE = re.compile(r'[()\[\]{}"`]|::|^%%')
_MM_SHAPE = re.compile(r"^(?:[\w-]+)?\s*(\(\(|\)\)|\{\{|\(-|\(|\[|\))(.*?)(\)\)|\(\(|\}\}|-\)|\)|\]|\()$")


def _mm_label(text: str) -> str:
    """Text inside a quoted Mermaid shape: double quotes become an entity Mermaid reads back."""
    return text.replace('"', "#quot;") or " "


def to_mermaid(m: MindMap) -> str:
    """Mermaid `mindmap` text: the main idea in a circle, every other idea indented under its parent."""
    root = m.root.text or "Main idea"
    shape = f"root(({root}))" if not _MM_UNSAFE.search(root) else f'root(("{_mm_label(root)}"))'
    lines, numbers = ["mindmap", f"  {shape}"], itertools.count(1)

    def walk(node: Node, depth: int) -> None:
        for child in node.children:
            words = child.text
            label = words if words and not _MM_UNSAFE.search(words) else f'n{next(numbers)}["{_mm_label(words)}"]'
            lines.append("  " * depth + label)
            walk(child, depth + 1)

    walk(m.root, 2)
    return "\n".join(lines) + "\n"


def _mm_text(line: str) -> str:
    line = re.sub(r"\s*:::.*$", "", line.strip())
    shape = _MM_SHAPE.match(line)
    if shape:
        line = shape.group(2).strip()
        if len(line) >= 2 and line[0] == line[-1] and line[0] in "\"`":
            line = line[1:-1]
        line = line.strip("`")
    return clean(line.replace("#quot;", '"'))


def from_mermaid(text: str) -> MindMap:
    """A map from Mermaid `mindmap` text in the basic indented form (shapes, icons and classes are fine)."""
    root: Node | None = None
    root_indent = 0
    items: list[tuple[int, Node]] = []
    started = False
    for raw in (text or "").replace("\r\n", "\n").split("\n"):
        line = raw.expandtabs(4).rstrip()
        bare = line.strip()
        if not bare or bare.startswith("%%") or bare.startswith("```"):
            continue
        if not started:
            started = bare.lower() == "mindmap"
            continue
        if bare.startswith("::"):  # ::icon(...)
            continue
        indent, words = len(line) - len(line.lstrip()), _mm_text(bare)
        if root is None:
            root, root_indent = Node(words), indent
            continue
        while items and items[-1][0] >= indent:
            items.pop()
        node = Node(words)
        (items[-1][1] if items and indent > root_indent else root).children.append(node)
        items.append((max(indent, root_indent + 1), node))
    return MindMap(root if root is not None else Node(""))


def _mermaid_block(text: str) -> str | None:
    first = next((line.strip() for line in (text or "").splitlines() if line.strip()), "")
    if first.lower() == "mindmap":
        return text
    block = re.search(r"^\s*```+\s*mermaid[^\n]*\n(\s*mindmap\b.*?)^\s*```", text or "", re.S | re.M | re.I)
    return block.group(1) if block else None


def from_text(text: str) -> MindMap:
    """A map from a note: a Mermaid mindmap (bare, or in a ```mermaid block), else a Markdown outline."""
    block = _mermaid_block(text)
    return from_mermaid(block) if block is not None else from_markdown(text)


# ------------------------------------------------------------------ colors
EXTRA_HUES = ("#f3c77d", "#93c9ea", "#f4ae8e", "#9ad5c0", "#d6a9e2", "#c9d27f")  # honey, sky, peach, mint, lilac, pear
COCOA = QColor("#5b2c29")  # Pomo's line art


def mix(a: QColor | str, b: QColor | str, t: float) -> QColor:
    a, b = QColor(a), QColor(b)
    return QColor.fromRgbF(a.redF() + (b.redF() - a.redF()) * t, a.greenF() + (b.greenF() - a.greenF()) * t,
                           a.blueF() + (b.blueF() - a.blueF()) * t, a.alphaF() + (b.alphaF() - a.alphaF()) * t)


def _hue_gap(a: QColor, b: QColor) -> float:
    ha, hb = a.hslHueF(), b.hslHueF()
    if ha < 0 or hb < 0:
        return 360.0
    d = abs(ha - hb) * 360
    return min(d, 360 - d)


def branch_colors(theme: Theme) -> list[QColor]:
    """A soft color per first-level branch: the theme's own pastels, then a few more, skipping any too close
    in hue to one already in."""
    out: list[QColor] = []
    for c in (theme.short, theme.long, EXTRA_HUES[0], theme.focus, *EXTRA_HUES[1:]):
        q = QColor(c)
        if all(_hue_gap(q, o) >= 22 for o in out):
            out.append(q)
    return out


# ------------------------------------------------------------------ layout
@dataclass(frozen=True)
class Style:
    px: int            # font pixel size
    weight: QFont.Weight
    pad_x: float
    pad_y: float
    radius: float      # corner radius (-1: a pill)
    reach: float       # gap from this idea's edge to its children
    gap: float         # gap between ideas at this level


STYLES = (
    Style(21, QFont.DemiBold, 28, 15, -1, 72, 0),
    Style(15, QFont.DemiBold, 17, 10, 13, 46, 22),
    Style(13, QFont.Normal, 12, 6, 10, 34, 10),
)


def style(level: int) -> Style:
    return STYLES[min(level, len(STYLES) - 1)]


def font_for(level: int) -> QFont:
    st = style(level)
    font = QFont(FONT_FAMILY)
    font.setPixelSize(st.px)
    font.setWeight(st.weight)
    return font


@dataclass
class Box:
    """Where one visible idea sits, and how it looks."""
    node_id: int
    text: str
    level: int
    side: int                  # 1 right, -1 left, 0 the main idea
    rect: QRectF
    text_rect: QRectF
    flags: int                 # text wrap flags
    font: QFont
    color: QColor              # its branch's color
    branch: int                # which first-level branch (-1 for the main idea)
    parent_id: int | None
    child_ids: list[int]       # visible children
    hidden: int = 0            # ideas folded away under it
    has_children: bool = False


@dataclass
class Layout:
    boxes: dict[int, Box]      # in tree order, parents first
    bounds: QRectF
    root_id: int

    def node_at(self, point: QPointF, slack: float = 2.0) -> int | None:
        for box in reversed(list(self.boxes.values())):
            if box.rect.adjusted(-slack, -slack, slack, slack).contains(point):
                return box.node_id
        return None

    def knob_at(self, point: QPointF, selected_id: int | None = None) -> int | None:
        """The idea whose fold badge (or, when selected, fold button) is at point."""
        for box in self.boxes.values():
            if (box.hidden or (box.node_id == selected_id and box.child_ids)) and box.level > 0:
                if knob_rect(box).adjusted(-3, -3, 3, 3).contains(point):
                    return box.node_id
        return None

    def subtree(self, node_id: int) -> set[int]:
        out, todo = set(), [node_id]
        while todo:
            nid = todo.pop()
            if nid in self.boxes and nid not in out:
                out.add(nid)
                todo += self.boxes[nid].child_ids
        return out


def _measure(text: str, font: QFont) -> tuple[QSizeF, int]:
    fm = QFontMetricsF(font)
    flags = int(Qt.TextWordWrap)
    r = fm.boundingRect(QRectF(0, 0, MAX_TEXT_W, 1e5), flags | int(Qt.AlignHCenter), text)
    if r.width() > MAX_TEXT_W + 0.5:  # one very long word: break it anywhere
        flags = int(Qt.TextWrapAnywhere)
        r = fm.boundingRect(QRectF(0, 0, MAX_TEXT_W, 1e5), flags | int(Qt.AlignHCenter), text)
    return QSizeF(math.ceil(r.width()) + 2, math.ceil(r.height())), flags


def knob_rect(box: Box) -> QRectF:
    """The little circle just outside an idea: a count of folded ideas, or the fold button."""
    if box.hidden:
        label = str(box.hidden) if box.hidden < 100 else "99+"
        w, h = max(19.0, 7.0 * len(label) + 11), 19.0
    else:
        w = h = 16.0
    side = box.side or 1
    x = box.rect.right() + 5 if side > 0 else box.rect.left() - 5 - w
    return QRectF(x, box.rect.center().y() - h / 2, w, h)


def layout(m: MindMap, theme: Theme) -> Layout:
    """The main idea in the middle, first-level branches split between the right and the left so the two
    sides come out about as tall, each branch's ideas stacked evenly beside their parent."""
    fonts = [font_for(level) for level in range(len(STYLES))]
    colors = branch_colors(theme)
    measured: dict[int, tuple[QSizeF, QSizeF, int]] = {}
    block: dict[int, float] = {}
    root = m.root

    def kids(node: Node, level: int) -> list[Node]:
        return node.children if level == 0 or not node.collapsed else []

    def measure(node: Node, level: int) -> float:
        st = style(level)
        text_size, flags = _measure(node.text or PLACEHOLDER, fonts[min(level, len(fonts) - 1)])
        w, h = text_size.width() + 2 * st.pad_x, text_size.height() + 2 * st.pad_y
        if level == 0:
            w = max(w, h * 2.4)
        elif level == 1:
            w = max(w, 64)
        measured[node.id] = (QSizeF(w, h), text_size, flags)
        children = kids(node, level)
        span = 0.0
        if children:
            span = sum(measure(c, level + 1) for c in children) + style(level + 1).gap * (len(children) - 1)
        block[node.id] = max(h, span)
        return block[node.id]

    measure(root, 0)
    boxes: dict[int, Box] = {}

    def make(node: Node, level: int, side: int, rect: QRectF, color: QColor, branch: int,
             parent_id: int | None) -> Box:
        size, text_size, flags = measured[node.id]
        c = rect.center()
        text_rect = QRectF(c.x() - text_size.width() / 2, c.y() - text_size.height() / 2,
                           text_size.width(), text_size.height())
        children = kids(node, level)
        box = Box(node.id, node.text, level, side, rect, text_rect, flags, fonts[min(level, len(fonts) - 1)],
                  color, branch, parent_id, [c.id for c in children],
                  node.count() if level and node.collapsed and node.children else 0, bool(node.children))
        boxes[node.id] = box
        return box

    def place(node: Node, level: int, side: int, edge: float, top: float, color: QColor, branch: int,
              parent_id: int) -> None:
        size = measured[node.id][0]
        cy = top + block[node.id] / 2
        x = edge if side > 0 else edge - size.width()
        rect = QRectF(x, cy - size.height() / 2, size.width(), size.height())
        box = make(node, level, side, rect, color, branch, parent_id)
        children = kids(node, level)
        if not children:
            return
        gap = style(level + 1).gap
        y = cy - (sum(block[c.id] for c in children) + gap * (len(children) - 1)) / 2
        reach = style(level).reach
        child_edge = rect.right() + reach if side > 0 else rect.left() - reach
        for child in children:
            place(child, level + 1, side, child_edge, y, color, branch, box.node_id)
            y += block[child.id] + gap

    size = measured[root.id][0]
    root_rect = QRectF(-size.width() / 2, -size.height() / 2, size.width(), size.height())
    make(root, 0, 0, root_rect, QColor(theme.focus), -1, None)
    first = root.children
    heights = [block[c.id] for c in first]
    gap1 = style(1).gap

    def tall(hs: list[float]) -> float:
        return sum(hs) + gap1 * max(0, len(hs) - 1)

    split = min(range(len(first) + 1), key=lambda k: (abs(tall(heights[:k]) - tall(heights[k:])), -k))
    for side, start, group in ((1, 0, first[:split]), (-1, split, first[split:])):
        y = -tall(heights[start:start + len(group)]) / 2
        edge = root_rect.right() + style(0).reach if side > 0 else root_rect.left() - style(0).reach
        for i, child in enumerate(group):
            n = start + i
            place(child, 1, side, edge, y, colors[n % len(colors)], n, root.id)
            y += block[child.id] + gap1

    bounds = QRectF(root_rect)
    for box in boxes.values():
        bounds = bounds.united(box.rect)
        if box.level and box.has_children:
            bounds = bounds.united(knob_rect(box))
    return Layout(boxes, bounds, root.id)


# ------------------------------------------------------------------ painting
def _alpha(color: QColor, a: float) -> QColor:
    c = QColor(color)
    c.setAlphaF(max(0.0, min(1.0, a)))
    return c


def node_colors(box: Box, theme: Theme) -> tuple[QColor, QColor, QColor]:
    """(fill, outline, text) for an idea."""
    t = theme
    if box.level == 0:
        line = mix(t.focus, t.page, 0.35) if t.dark else mix(COCOA, t.ink, 0.35)
        return QColor(t.focus), line, QColor(t.on_accent)
    if box.level == 1:
        fill = mix(t.surface, box.color, 0.34 if t.dark else 0.5)
        line = mix(box.color, t.page, 0.05) if t.dark else mix(box.color, mix(COCOA, t.ink, 0.5), 0.5)
        return fill, line, QColor(t.ink)
    fill = mix(t.surface, box.color, 0.16 if t.dark else 0.2)
    line = mix(box.color, t.surface, 0.25) if t.dark else mix(box.color, t.ink, 0.3)
    return fill, line, QColor(t.ink)


def line_color(box: Box, theme: Theme) -> QColor:
    """The connector into an idea: its branch color, a little deeper on light themes so it reads on cream."""
    return QColor(box.color) if theme.dark else mix(box.color, theme.ink, 0.16)


def _radius(box: Box) -> float:
    st = style(box.level)
    return box.rect.height() / 2 if st.radius < 0 else min(st.radius, box.rect.height() / 2)


def _bezier(p0: QPointF, p1: QPointF, p2: QPointF, p3: QPointF, t: float) -> tuple[QPointF, QPointF]:
    u = 1 - t
    point = p0 * (u * u * u) + p1 * (3 * u * u * t) + p2 * (3 * u * t * t) + p3 * (t * t * t)
    tangent = (p1 - p0) * (3 * u * u) + (p2 - p1) * (6 * u * t) + (p3 - p2) * (3 * t * t)
    return point, tangent


def _tapered(p: QPainter, p0: QPointF, p1: QPointF, p2: QPointF, p3: QPointF, w0: float, w1: float,
             color: QColor) -> None:
    """A curve drawn as a filled ribbon that thins from w0 to w1, like a brush stroke."""
    steps = 24
    left, right = [], []
    for i in range(steps + 1):
        t = i / steps
        point, tangent = _bezier(p0, p1, p2, p3, t)
        length = math.hypot(tangent.x(), tangent.y()) or 1.0
        normal = QPointF(-tangent.y() / length, tangent.x() / length)
        half = (w0 + (w1 - w0) * t) / 2
        left.append(point + normal * half)
        right.append(point - normal * half)
    path = QPainterPath(left[0])
    for q in left[1:]:
        path.lineTo(q)
    for q in reversed(right):
        path.lineTo(q)
    path.closeSubpath()
    p.setPen(Qt.NoPen)
    p.setBrush(color)
    p.drawPath(path)
    p.drawEllipse(p0, w0 / 2, w0 / 2)
    p.drawEllipse(p3, w1 / 2, w1 / 2)


def paint_connector(p: QPainter, parent: Box, child: Box, theme: Theme) -> None:
    side = child.side
    pr = parent.rect
    if parent.level == 0:  # out of the pill's rounded end, so the branches fan out of it
        cap = pr.height() / 2
        start = QPointF(pr.center().x() + side * max(0.0, pr.width() / 2 - cap * 0.9), pr.center().y())
        w0, w1 = 7.0, 3.2
    else:
        start = QPointF(pr.right() if side > 0 else pr.left(), pr.center().y())
        w0, w1 = (3.4, 2.1) if parent.level == 1 else (2.2, 1.5)
    end = QPointF(child.rect.left() if side > 0 else child.rect.right(), child.rect.center().y())
    dx = end.x() - start.x()
    _tapered(p, start, QPointF(start.x() + dx * 0.55, start.y()), QPointF(end.x() - dx * 0.5, end.y()), end,
             w0, w1, line_color(child, theme))


def paint_node(p: QPainter, box: Box, theme: Theme, selected: bool = False, drop: bool = False,
               hide_text: bool = False) -> None:
    fill, line, ink = node_colors(box, theme)
    r, rad = box.rect, _radius(box)
    p.setPen(Qt.NoPen)
    if box.level <= 1:  # a soft warm shadow under the bigger ideas
        p.setBrush(theme.shadow(70 if theme.dark else 26))
        p.drawRoundedRect(r.translated(0, 3 if box.level == 0 else 2), rad, rad)
    if selected or drop:  # a soft halo all round, a hair away from the edge
        glow = QColor(theme.focus) if box.level == 0 else QColor(box.color)
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(_alpha(glow, 0.8 if theme.dark else 0.6), 4.5))
        p.drawRoundedRect(r.adjusted(-5.75, -5.75, 5.75, 5.75), rad + 5.75, rad + 5.75)
    p.setBrush(fill)
    width = 2.0 if box.level == 0 else 1.6 if box.level == 1 else 1.3
    if selected and box.level:
        line, width = mix(line, theme.ink, 0.35), width + 0.6
    p.setPen(QPen(line, width))
    p.drawRoundedRect(r, rad, rad)
    if box.level == 0:  # a little shine, like Pomo's
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(255, 255, 255, 170))
        h = r.height()
        p.drawEllipse(QPointF(r.left() + h * 0.42, r.top() + h * 0.3), h * 0.12, h * 0.075)
    if drop:  # "it lands here": a dashed ring
        ring = QColor(theme.ink) if box.level == 0 else mix(box.color, theme.ink, 0.45 if not theme.dark else 0.1)
        pen = QPen(_alpha(ring, 0.9), 2.0, Qt.CustomDashLine, Qt.RoundCap)
        pen.setDashPattern([2.5, 2.5])
        p.setPen(pen)
        p.setBrush(Qt.NoBrush)
        p.drawRoundedRect(r.adjusted(-8.5, -8.5, 8.5, 8.5), rad + 8.5, rad + 8.5)
    if hide_text:
        return
    p.setFont(box.font)
    if box.text:
        p.setPen(ink)
    else:
        p.setPen(_alpha(ink, 0.45))
    p.drawText(box.text_rect.adjusted(-1, 0, 1, 0), int(Qt.AlignCenter) | box.flags, box.text or PLACEHOLDER)


def paint_knob(p: QPainter, box: Box, theme: Theme) -> None:
    """A count of the folded ideas, or (on the selected idea) a little button to fold it."""
    r = knob_rect(box)
    _fill, line, _ink = node_colors(box, theme)
    if box.hidden:
        p.setPen(QPen(line, 1.2))
        p.setBrush(QColor(box.color))
        p.drawRoundedRect(r, r.height() / 2, r.height() / 2)
        font = QFont(FONT_FAMILY)
        font.setPixelSize(11)
        font.setWeight(QFont.DemiBold)
        p.setFont(font)
        p.setPen(QColor(theme.on_accent))
        p.drawText(r, int(Qt.AlignCenter), str(box.hidden) if box.hidden < 100 else "99+")
        return
    p.setPen(QPen(line, 1.2))
    p.setBrush(QColor(theme.surface))
    p.drawEllipse(r)
    p.setPen(QPen(line, 1.6, Qt.SolidLine, Qt.RoundCap))
    c = r.center()
    p.drawLine(QPointF(c.x() - 3.5, c.y()), QPointF(c.x() + 3.5, c.y()))


def paint(p: QPainter, lay: Layout, theme: Theme, selected_id: int | None = None, drop_id: int | None = None,
          editing_id: int | None = None, dragging_id: int | None = None) -> None:
    """Draw a laid-out map in map coordinates (the main idea's center is 0, 0)."""
    p.save()
    p.setRenderHint(QPainter.Antialiasing)
    p.setRenderHint(QPainter.TextAntialiasing)
    faded = lay.subtree(dragging_id) if dragging_id is not None else set()
    for box in lay.boxes.values():
        if box.parent_id is not None:
            p.setOpacity(0.35 if box.node_id in faded else 1.0)
            paint_connector(p, lay.boxes[box.parent_id], box, theme)
    for box in lay.boxes.values():
        p.setOpacity(0.35 if box.node_id in faded else 1.0)
        paint_node(p, box, theme, selected=box.node_id == selected_id, drop=box.node_id == drop_id,
                   hide_text=box.node_id == editing_id)
    p.setOpacity(1.0)
    for box in lay.boxes.values():
        if box.level and (box.hidden or (box.node_id == selected_id and box.child_ids and box.node_id != editing_id)):
            paint_knob(p, box, theme)
    p.restore()


def render_image(m: MindMap, theme: Theme, scale: float = 2.0, margin: float = 36.0) -> QImage:
    """The whole map as a picture on the theme's page color, for a PNG."""
    lay = layout(m, theme)
    area = lay.bounds.adjusted(-margin, -margin, margin, margin)
    scale = min(scale, 16000 / max(area.width(), area.height()))
    img = QImage(max(1, math.ceil(area.width() * scale)), max(1, math.ceil(area.height() * scale)),
                 QImage.Format_ARGB32_Premultiplied)
    img.fill(QColor(theme.page))
    p = QPainter(img)
    p.scale(scale, scale)
    p.translate(-area.left(), -area.top())
    paint(p, lay, theme)
    p.end()
    return img
