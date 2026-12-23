"""Where the island sits: on any edge of a screen, anywhere along it. Pure geometry, no widgets.

A spot is an edge ("top", "bottom", "left" or "right") and a fraction along it: 0 at the left (or top) end,
1 at the other. The pill and the open card are both flush against that edge, centered on that spot and
kept inside the screen, so the card always grows out of the pill and away from the edge.

The island's outline is a rounded rectangle whose side against the edge is flat, with small concave
"ears" where it meets the edge. Each corner is described by three weights (rounded, ear on the side
coming in, ear on the side going out), so moving to another edge can blend one outline into the other.
"""
from __future__ import annotations

from PySide6.QtCore import QPoint, QPointF, QRect, QRectF
from PySide6.QtGui import QPainterPath

EDGES = ("top", "bottom", "left", "right")
SWITCH_MARGIN = 28.0  # another edge must be this much nearer than the current one before the island moves there
KAPPA = 0.5523        # a quarter circle as a cubic curve

# The corners, clockwise from the top left: the corner point (as fractions of the rect), the direction the
# outline comes in along, and the direction it goes out along.
_CORNERS = (
    ((0, 0), (0.0, -1.0), (1.0, 0.0)),   # top left: up the left side, out along the top
    ((1, 0), (1.0, 0.0), (0.0, 1.0)),    # top right
    ((1, 1), (0.0, 1.0), (-1.0, 0.0)),   # bottom right
    ((0, 1), (-1.0, 0.0), (0.0, -1.0)),  # bottom left
)
# For each edge, per corner: (rounded, ear_in, ear_out). An "in" ear means the side the outline comes in
# along is the flat one and runs on past the corner; an "out" ear, the side it goes out along.
_LOOKS = {
    "top": ((0, 0, 1), (0, 1, 0), (1, 0, 0), (1, 0, 0)),
    "bottom": ((1, 0, 0), (1, 0, 0), (0, 0, 1), (0, 1, 0)),
    "left": ((0, 1, 0), (1, 0, 0), (1, 0, 0), (0, 0, 1)),
    "right": ((1, 0, 0), (0, 0, 1), (0, 1, 0), (1, 0, 0)),
}


def clean_edge(edge: str) -> str:
    return edge if edge in EDGES else "top"


def is_side(edge: str) -> bool:
    """Left or right: the island stands up as a column there."""
    return edge in ("left", "right")


def _clamp(x: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, x))


def distances(point: QPointF, area: QRectF) -> dict[str, float]:
    """How far the point is from each edge of the area (a point outside counts as on its nearest edge)."""
    x = _clamp(point.x(), area.left(), area.right())
    y = _clamp(point.y(), area.top(), area.bottom())
    return {"top": y - area.top(), "bottom": area.bottom() - y, "left": x - area.left(), "right": area.right() - x}


def nearest_edge(point: QPointF, area: QRectF, current: str | None = None, margin: float = SWITCH_MARGIN) -> str:
    """The edge of the area nearest the point. With current, another edge wins only once it's clearly nearer,
    so the island doesn't flicker between two edges near a corner."""
    d = distances(point, area)
    best = min(EDGES, key=lambda e: d[e])
    if current in d and d[current] - d[best] < margin:
        return current
    return best


def along_of(edge: str, point: QPointF, area: QRectF) -> float:
    """How far along the edge the point is: 0 at the left or top end, 1 at the other."""
    if is_side(edge):
        return _clamp((point.y() - area.top()) / max(1.0, area.height()), 0.0, 1.0)
    return _clamp((point.x() - area.left()) / max(1.0, area.width()), 0.0, 1.0)


def spot(edge: str, along: float, area: QRectF) -> QPointF:
    """The point on the edge at that fraction."""
    along = _clamp(along, 0.0, 1.0)
    x, y = area.left() + along * area.width(), area.top() + along * area.height()
    return {"top": QPointF(x, area.top()), "bottom": QPointF(x, area.bottom()),
            "left": QPointF(area.left(), y), "right": QPointF(area.right(), y)}[clean_edge(edge)]


def docked_rect(edge: str, along: float, w: float, h: float, area: QRectF) -> QRectF:
    """A w x h rect flush against the edge, centered on the spot and kept inside the area."""
    at = spot(edge, along, area)
    if is_side(edge):
        y = _clamp(at.y() - h / 2, area.top(), max(area.top(), area.bottom() - h))
        x = area.left() if edge == "left" else area.right() - w
    else:
        x = _clamp(at.x() - w / 2, area.left(), max(area.left(), area.right() - w))
        y = area.top() if edge == "top" else area.bottom() - h
    return QRectF(x, y, w, h)


def window_origin(edge: str, room: QRectF, win_w: float, win_h: float, area: QRectF) -> QPointF:
    """Where a win_w x win_h window goes to hold room (the most the island can take up at its spot): against
    the edge, and centered on room the other way."""
    if edge == "top":
        return QPointF(room.center().x() - win_w / 2, area.top())
    if edge == "bottom":
        return QPointF(room.center().x() - win_w / 2, area.bottom() - win_h)
    if edge == "left":
        return QPointF(area.left(), room.center().y() - win_h / 2)
    return QPointF(area.right() - win_w, room.center().y() - win_h / 2)


def lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * t


def lerp_point(a: QPointF, b: QPointF, t: float) -> QPointF:
    return QPointF(lerp(a.x(), b.x(), t), lerp(a.y(), b.y(), t))


def lerp_rect(a: QRectF, b: QRectF, t: float) -> QRectF:
    return QRectF(QPointF(lerp(a.left(), b.left(), t), lerp(a.top(), b.top(), t)),
                  QPointF(lerp(a.right(), b.right(), t), lerp(a.bottom(), b.bottom(), t)))


# ------------------------------------------------------------------ the outline
def look(edge: str) -> tuple:
    """The corner weights of an outline flat against this edge."""
    return _LOOKS[clean_edge(edge)]


AFLOAT = ((1, 0, 0),) * 4  # every corner rounded: the island in mid-air, between two edges


def _toward(a: tuple, b: tuple, t: float) -> tuple:
    """What goes away does so in the first half and what comes in, in the second, so a corner is never
    rounded and eared at once."""
    out_shrink, in_grow = max(0.0, 1.0 - 2.0 * t), max(0.0, 2.0 * t - 1.0)

    def mix(x: float, y: float) -> float:
        if x > y:
            return y + (x - y) * out_shrink
        return x + (y - x) * in_grow

    return tuple(tuple(mix(x, y) for x, y in zip(ca, cb)) for ca, cb in zip(a, b))


def blend_looks(a: tuple, b: tuple, t: float) -> tuple:
    """From look a to look b: it lifts off its edge as a little rounded bubble, then lands on the new one."""
    t = max(0.0, min(1.0, t))
    return _toward(a, AFLOAT, 2.0 * t) if t < 0.5 else _toward(AFLOAT, b, 2.0 * t - 1.0)


def _room(corner: QPointF, d: tuple[float, float], area: QRectF | None) -> float:
    """How far the outline may run from the corner in direction d before it leaves the area."""
    if area is None:
        return 1e9
    dx, dy = d
    if dx > 0:
        return area.right() - corner.x()
    if dx < 0:
        return corner.x() - area.left()
    if dy > 0:
        return area.bottom() - corner.y()
    return corner.y() - area.top()


def shape_path(rect: QRectF, radius: float, flare: float, corners: tuple, area: QRectF | None = None) -> QPainterPath:
    """The outline: rect with each corner rounded (radius) or eared (flare) by its weights. Ears never run
    past the area, so in a screen corner the island tucks in square instead of spilling onto the next one."""
    w, h = rect.width(), rect.height()
    pts = []
    for (fx, fy), d_in, d_out in _CORNERS:
        pts.append(QPointF(rect.left() + fx * w, rect.top() + fy * h))
    sizes = []
    for (corner, (_f, d_in, d_out)), (round_w, in_w, out_w) in zip(zip(pts, _CORNERS), corners):
        ear_in = min(flare * in_w, max(0.0, _room(corner, d_in, area)))
        ear_out = min(flare * out_w, max(0.0, _room(corner, (-d_out[0], -d_out[1]), area)))
        sizes.append([radius * round_w, ear_in, ear_out])
    # Everything a corner takes from each side must fit in that side: shrink it all together if not.
    # Along the side coming in, a corner takes its radius or its "out" ear; along the side going out,
    # its radius or its "in" ear.
    k = 1.0
    for i in range(4):
        side = w if i % 2 == 0 else h  # top side (0 -> 1), right side (1 -> 2), bottom (2 -> 3), left (3 -> 0)
        a, b = sizes[i], sizes[(i + 1) % 4]
        need = max(a[0], a[1]) + max(b[0], b[2])
        if need > side > 0:
            k = min(k, side / need)
    path = QPainterPath()
    for i, (corner, (_f, d_in, d_out)) in enumerate(zip(pts, _CORNERS)):
        r, ear_in, ear_out = (v * k for v in sizes[i])
        din, dout = QPointF(*d_in), QPointF(*d_out)
        if ear_in > 0.01:
            start, ctrl, end = corner + din * ear_in, corner, corner + dout * ear_in
            curve = ("quad", ctrl, end)
        elif ear_out > 0.01:
            start, ctrl, end = corner - din * ear_out, corner, corner - dout * ear_out
            curve = ("quad", ctrl, end)
        elif r > 0.01:
            start, end = corner - din * r, corner + dout * r
            curve = ("cubic", start + din * (r * KAPPA), end - dout * (r * KAPPA), end)
        else:
            start, curve = corner, None
        if i == 0:
            path.moveTo(start)
        else:
            path.lineTo(start)
        if curve is not None and curve[0] == "quad":
            path.quadTo(curve[1], curve[2])
        elif curve is not None:
            path.cubicTo(curve[1], curve[2], curve[3])
    path.closeSubpath()
    return path


def grown(rect: QRectF, edge: str, side: float, away: float) -> QRectF:
    """rect grown by side on the two sides beside the edge, and by side + away on the side facing away from it
    (for a shadow, or a little slack around the pill). It stays flush against the edge."""
    s, a = side, side + away
    return {"top": rect.adjusted(-s, 0, s, a), "bottom": rect.adjusted(-s, -a, s, 0),
            "left": rect.adjusted(0, -s, a, s), "right": rect.adjusted(-a, -s, 0, s)}[clean_edge(edge)]


# ------------------------------------------------------------------ cards next to the island
def beside_island(anchor: QRect, w: int, h: int, area: QRect, gap: int, shadow: int) -> QPoint | None:
    """Where a w x h card (with its shadow margin) goes next to the island when it's on the bottom, left or right
    edge: above it, or beside it, centered. None when the anchor isn't against one of those edges (the island at
    the top, or the orb), so the card goes where it always has."""
    if anchor.bottom() >= area.bottom() - 1 and anchor.top() - area.top() >= 60:
        return QPoint(anchor.center().x() - w // 2, anchor.top() - gap - h + shadow)
    if anchor.left() <= area.left() + 1:
        return QPoint(anchor.right() + gap - shadow, anchor.center().y() - h // 2)
    if anchor.right() >= area.right() - 1:
        return QPoint(anchor.left() - gap - w + shadow, anchor.center().y() - h // 2)
    return None
