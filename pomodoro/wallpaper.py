"""Focus wallpaper: while you focus, a calm landscape on your desktop, and your own wallpaper back after.

A quiet screen helps you settle in. Pomo draws a calm scene in your theme's colors (misty hills, a
mountain lake, a quiet sea, a pine forest, desert dunes, the northern lights, a city at dusk, a river
of cherry blossom, tea terraces, a bamboo grove, a snowy village, lavender fields or sky lanterns),
puts it on every monitor when a focus session starts, and puts each monitor's own wallpaper back
when the session ends, when a break starts and when Pomo quits. On "Change by itself" the scene moves
on every few minutes of focus, and each new session starts with the next one.

What it's about to change is written to a small file first (and a copy of your picture is kept if
Windows only has its own cached copy), so if Pomo or the PC stops mid-session, your wallpaper comes
back the next time Pomo starts. If you change the wallpaper yourself while you focus, Pomo leaves
your new one alone. A slideshow or Windows Spotlight is left alone too: putting one of those back
isn't reliable, so the focus wallpaper simply doesn't show.

The changes go through the shell's IDesktopWallpaper on a worker thread (Explorer can take a moment
to redraw), so the timer never stutters.
"""
from __future__ import annotations

import json
import logging
import math
import os
import queue
import random
import shutil
import sys
import threading
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, QSize, Qt
from PySide6.QtGui import (QColor, QImage, QLinearGradient, QPainter, QPainterPath, QPen, QPolygonF,
                           QRadialGradient)

log = logging.getLogger(__name__)

FILL = 4  # DWPOS_FILL: covers the monitor, cropping what doesn't fit
SPOTLIGHT_HINTS = ("irisservice", "contentdeliverymanager", "desktopspotlight")


def _mix(a: QColor, b: QColor, t: float) -> QColor:
    return QColor(round(a.red() + (b.red() - a.red()) * t), round(a.green() + (b.green() - a.green()) * t),
                  round(a.blue() + (b.blue() - a.blue()) * t))


# ------------------------------------------------------------------ the picture
def _ridge(w: float, base: float, amp: float, rng: random.Random, steps: int = 96) -> list[QPointF]:
    """A soft hill line across the width: a few slow waves added together."""
    waves = [(rng.uniform(0.6, 1.6), rng.uniform(0, 6.28), rng.uniform(0.4, 1.0)) for _ in range(3)]
    total = sum(a for _f, _p, a in waves)
    points = []
    for i in range(steps + 1):
        x = w * i / steps
        t = i / steps * 6.28
        y = base - amp * sum(a * math.sin(f * t + ph) for f, ph, a in waves) / total
        points.append(QPointF(x, y))
    return points


def _hills(p: QPainter, theme, w: int, h: int) -> None:
    """A calm landscape for while you focus: soft sky, a low sun (or the moon and a few stars on dark themes),
    and hills fading into mist. No words and no Pomo: just somewhere quiet for your eyes to rest.

    The colors come from your theme, toned down, and the scene is the same each time, so nothing jumps
    when a session starts.
    """
    page, ink = QColor(theme.page), QColor(theme.ink)
    focus, short, long_ = QColor(theme.focus), QColor(theme.short), QColor(theme.long)
    dark = theme.dark
    rng = random.Random(11)

    # the sky: from a deeper tint at the top to a warm glow at the horizon
    horizon = h * 0.62
    sky = QLinearGradient(0, 0, 0, horizon)
    if dark:
        sky.setColorAt(0, _mix(page, QColor(0, 0, 0), 0.25))
        sky.setColorAt(0.6, _mix(page, long_, 0.18))
        sky.setColorAt(1, _mix(page, short, 0.32))
    else:
        sky.setColorAt(0, _mix(long_, page, 0.45))
        sky.setColorAt(0.55, _mix(page, short, 0.22))
        sky.setColorAt(1, _mix(page, short, 0.42))
    p.fillRect(QRectF(0, 0, w, h), sky)

    if dark:  # a few faint stars
        p.setPen(Qt.NoPen)
        for _ in range(110):
            x, y = rng.uniform(0, w), rng.uniform(0, horizon * 0.75)
            star = QColor(255, 255, 255, rng.randint(25, 110))
            p.setBrush(star)
            r = rng.uniform(0.6, 1.6) * h / 1080
            p.drawEllipse(QPointF(x, y), r, r)

    # the sun (or the moon), low and soft, with a wide glow
    sun_at = QPointF(w * 0.68, horizon * 0.78)
    sun_r = h * 0.07
    glow = QRadialGradient(sun_at, sun_r * 7)
    warm = _mix(short, QColor(255, 236, 200), 0.4) if not dark else _mix(long_, QColor(255, 255, 255), 0.3)
    for stop, alpha in ((0.0, 120 if not dark else 70), (0.25, 50 if not dark else 28), (1.0, 0)):
        tint = QColor(warm)
        tint.setAlpha(alpha)
        glow.setColorAt(stop, tint)
    p.setPen(Qt.NoPen)
    p.setBrush(glow)
    p.drawEllipse(sun_at, sun_r * 7, sun_r * 7)
    disc = QColor(255, 248, 232) if not dark else _mix(QColor(240, 236, 250), long_, 0.15)
    disc.setAlpha(235 if not dark else 210)
    p.setBrush(disc)
    p.drawEllipse(sun_at, sun_r, sun_r)

    # hills, far to near: each nearer one a little deeper, with mist settling between them
    ground = _mix(focus, long_, 0.35)
    layers = 5
    for i in range(layers):
        depth = i / (layers - 1)                      # 0: the farthest, 1: the nearest
        base = horizon + h * (0.02 + 0.085 * i)
        amp = h * (0.05 + 0.03 * (1 - depth))
        if dark:  # far hills pale with haze, near ones deepening into the night
            haze_tone = _mix(page, long_, 0.35)
            tone = _mix(_mix(haze_tone, ground, 0.15 + 0.15 * depth), QColor(8, 6, 10), 0.15 + 0.55 * depth)
        else:
            tone = _mix(_mix(page, ground, 0.25 + 0.45 * depth), ink, 0.06 + 0.22 * depth)
        hill = QPainterPath(QPointF(0, h))
        for pt in _ridge(w, base, amp, rng):
            hill.lineTo(pt)
        hill.lineTo(w, h)
        hill.closeSubpath()
        shade = QLinearGradient(0, base - amp, 0, h)
        shade.setColorAt(0, tone)
        shade.setColorAt(1, _mix(tone, QColor(8, 6, 10) if dark else ink, 0.12))
        p.fillPath(hill, shade)
        if i < layers - 1:  # mist along the foot of this ridge
            mist = QLinearGradient(0, base - h * 0.02, 0, base + h * 0.09)
            haze = _mix(page, short, 0.2) if not dark else _mix(page, long_, 0.15)
            for stop, alpha in ((0.0, 0), (0.5, 90 if not dark else 60), (1.0, 0)):
                c = QColor(haze)
                c.setAlpha(alpha)
                mist.setColorAt(stop, c)
            p.fillRect(QRectF(0, base - h * 0.02, w, h * 0.11), mist)


# ------------------------------------------------------------------ more places to rest your eyes
_NIGHT = QColor(8, 6, 10)


def _sky(p: QPainter, theme, w: float, h: float, horizon: float, warm: float = 0.0) -> None:
    """The hills' sky, so every scene shares one feel: deeper at the top, a glow at the horizon."""
    page, short, long_ = QColor(theme.page), QColor(theme.short), QColor(theme.long)
    sky = QLinearGradient(0, 0, 0, horizon)
    if theme.dark:
        sky.setColorAt(0, _mix(page, QColor(0, 0, 0), 0.25))
        sky.setColorAt(0.6, _mix(page, long_, 0.18))
        sky.setColorAt(1, _mix(page, short, 0.32 + warm * 0.2))
    else:
        sky.setColorAt(0, _mix(long_, page, 0.45 - warm * 0.2))
        sky.setColorAt(0.55, _mix(page, short, 0.22 + warm * 0.15))
        sky.setColorAt(1, _mix(page, short, 0.42 + warm * 0.25))
    p.fillRect(QRectF(0, 0, w, h), sky)


def _stars(p: QPainter, rng: random.Random, w: float, h: float, bottom: float, count: int = 110,
           brightest: int = 110) -> None:
    p.setPen(Qt.NoPen)
    for _ in range(count):
        x, y = rng.uniform(0, w), rng.uniform(0, bottom)
        p.setBrush(QColor(255, 255, 255, rng.randint(25, brightest)))
        r = rng.uniform(0.6, 1.6) * h / 1080
        p.drawEllipse(QPointF(x, y), r, r)


def _sun(p: QPainter, theme, at: QPointF, r: float, glow_scale: float = 7.0) -> None:
    """A low soft sun on light themes, the moon on dark ones, each with a wide glow."""
    short, long_ = QColor(theme.short), QColor(theme.long)
    dark = theme.dark
    warm = _mix(short, QColor(255, 236, 200), 0.4) if not dark else _mix(long_, QColor(255, 255, 255), 0.3)
    glow = QRadialGradient(at, r * glow_scale)
    for stop, alpha in ((0.0, 120 if not dark else 70), (0.25, 50 if not dark else 28), (1.0, 0)):
        tint = QColor(warm)
        tint.setAlpha(alpha)
        glow.setColorAt(stop, tint)
    p.setPen(Qt.NoPen)
    p.setBrush(glow)
    p.drawEllipse(at, r * glow_scale, r * glow_scale)
    disc = QColor(255, 248, 232) if not dark else _mix(QColor(240, 236, 250), long_, 0.15)
    disc.setAlpha(235 if not dark else 210)
    p.setBrush(disc)
    p.drawEllipse(at, r, r)


def _mist(p: QPainter, theme, w: float, y: float, height: float, strength: float = 1.0) -> None:
    page = QColor(theme.page)
    haze = _mix(page, QColor(theme.short), 0.2) if not theme.dark else _mix(page, QColor(theme.long), 0.15)
    band = QLinearGradient(0, y - height / 2, 0, y + height / 2)
    for stop, alpha in ((0.0, 0), (0.5, (90 if not theme.dark else 60) * strength), (1.0, 0)):
        c = QColor(haze)
        c.setAlpha(round(alpha))
        band.setColorAt(stop, c)
    p.fillRect(QRectF(0, y - height / 2, w, height), band)


def _layer_tone(theme, depth: float, ground: QColor) -> QColor:
    """Far layers pale with haze, near ones deeper: the same aerial perspective the hills use."""
    page, ink, long_ = QColor(theme.page), QColor(theme.ink), QColor(theme.long)
    if theme.dark:
        haze = _mix(page, long_, 0.35)
        return _mix(_mix(haze, ground, 0.15 + 0.15 * depth), _NIGHT, 0.15 + 0.55 * depth)
    return _mix(_mix(page, ground, 0.25 + 0.45 * depth), ink, 0.06 + 0.22 * depth)


def _fill_under(p: QPainter, points: list[QPointF], w: float, h: float, tone: QColor, theme, top: float) -> None:
    shape = QPainterPath(QPointF(0, h))
    for pt in points:
        shape.lineTo(pt)
    shape.lineTo(w, h)
    shape.closeSubpath()
    shade = QLinearGradient(0, top, 0, h)
    shade.setColorAt(0, tone)
    shade.setColorAt(1, _mix(tone, _NIGHT if theme.dark else QColor(theme.ink), 0.12))
    p.fillPath(shape, shade)


def _peaks(w: float, base: float, amp: float, rng: random.Random, count: int, steps: int = 240) -> list[QPointF]:
    """A mountain range: a few sharp summits over a rolling base, with a little roughness."""
    tops = [(rng.uniform(-0.05, 1.05) * w, rng.uniform(0.45, 1.0) * amp, rng.uniform(0.08, 0.2) * w)
            for _ in range(count)]
    rough = [(rng.uniform(8, 20), rng.uniform(0, 6.28)) for _ in range(2)]
    points = []
    for i in range(steps + 1):
        x = w * i / steps
        lift = max((height * max(0.0, 1 - abs(x - at) / spread) ** 1.25 for at, height, spread in tops), default=0)
        lift += amp * 0.025 * sum(math.sin(f * i / steps * 6.28 + ph) for f, ph in rough)
        points.append(QPointF(x, base - lift))
    return points


def _lake(p: QPainter, theme, w: int, h: int) -> None:
    """Mountains around a still lake, mirrored in the water, with a few slow ripples of light."""
    rng = random.Random(23)
    shore = h * 0.6
    _sky(p, theme, w, h, shore)
    if theme.dark:
        _stars(p, rng, w, h, shore * 0.6)
    _sun(p, theme, QPointF(w * 0.3, shore * 0.62), h * 0.055, 6)
    ground = _mix(QColor(theme.focus), QColor(theme.long), 0.55)
    ranges = [(_peaks(w, shore - h * 0.005, h * 0.3, rng, 5), 0.15), (_peaks(w, shore, h * 0.17, rng, 7), 0.55)]
    water = QLinearGradient(0, shore, 0, h)
    top_water = _mix(QColor(theme.page), QColor(theme.short if not theme.dark else theme.long), 0.3)
    water.setColorAt(0, top_water)
    water.setColorAt(1, _mix(top_water, _NIGHT if theme.dark else QColor(theme.long), 0.45))
    for points, depth in ranges:
        _fill_under(p, points, w, h, _layer_tone(theme, depth, ground), theme, shore - h * 0.3)
    _mist(p, theme, w, shore - h * 0.015, h * 0.06, 1.2)
    p.fillRect(QRectF(0, shore, w, h - shore), water)
    # the mountains, mirrored and softened by the water
    p.save()
    p.setClipRect(QRectF(0, shore, w, h - shore))
    p.translate(0, 2 * shore)
    p.scale(1, -1)
    p.setOpacity(0.33)
    for points, depth in ranges:
        _fill_under(p, points, w, h, _layer_tone(theme, depth, ground), theme, shore - h * 0.3)
    p.restore()
    # ripples: thin bright lines, longer toward the near shore
    p.setPen(Qt.NoPen)
    for _ in range(140):
        t = rng.random() ** 1.6
        y = shore + (h - shore) * t
        length = w * rng.uniform(0.01, 0.05) * (0.4 + t * 2)
        x = rng.uniform(-length, w)
        p.setBrush(QColor(255, 255, 255, rng.randint(10, 40)))
        p.drawRoundedRect(QRectF(x, y, length, max(1.0, h / 900)), 1, 1)
    # the near bank, low and dark
    bank = _ridge(w, h * 0.97, h * 0.03, rng)
    _fill_under(p, bank, w, h, _layer_tone(theme, 1.0, ground), theme, h * 0.93)


def _sea(p: QPainter, theme, w: int, h: int) -> None:
    """An open sea at a low sun: a calm horizon, a path of light on the water, slow swells."""
    rng = random.Random(31)
    horizon = h * 0.56
    _sky(p, theme, w, h, horizon, warm=0.6)
    if theme.dark:
        _stars(p, rng, w, h, horizon * 0.7)
    sun_at = QPointF(w * 0.58, horizon - h * 0.07)
    _sun(p, theme, sun_at, h * 0.06, 8)
    page, long_ = QColor(theme.page), QColor(theme.long)
    sea = QLinearGradient(0, horizon, 0, h)
    near = _mix(long_, _NIGHT, 0.55) if theme.dark else _mix(long_, QColor(theme.ink), 0.25)
    sea.setColorAt(0, _mix(page, long_, 0.45))
    sea.setColorAt(1, near)
    p.fillRect(QRectF(0, horizon, w, h - horizon), sea)
    # a headland far off on the left
    land = _ridge(w * 0.34, horizon + 1, h * 0.03, rng)
    shape = QPainterPath(QPointF(0, horizon + 2))
    for pt in land:
        shape.lineTo(QPointF(pt.x(), min(pt.y(), horizon) - h * 0.012 * (1 - pt.x() / (w * 0.34))))
    shape.lineTo(w * 0.34, horizon + 2)
    shape.closeSubpath()
    p.fillPath(shape, _layer_tone(theme, 0.2, _mix(QColor(theme.focus), long_, 0.5)))
    # swells: soft lines, closer together toward the horizon
    for i in range(46):
        t = (i / 46) ** 1.9
        y = horizon + (h - horizon) * t + 2
        c = QColor(255, 255, 255, round(10 + 22 * t))
        p.setPen(Qt.NoPen)
        p.setBrush(c)
        wave = QPainterPath(QPointF(0, y))
        amp, phase = h * 0.002 * (1 + 4 * t), rng.uniform(0, 6.28)
        steps = 80
        for k in range(steps + 1):
            x = w * k / steps
            wave.lineTo(x, y + amp * math.sin(k / steps * 6.28 * 6 + phase))
        for k in range(steps, -1, -1):
            x = w * k / steps
            wave.lineTo(x, y + amp * math.sin(k / steps * 6.28 * 6 + phase) + max(1.0, h * 0.0012 * (1 + 2 * t)))
        p.drawPath(wave)
    # the path of light under the sun
    glint = _mix(QColor(theme.short), QColor(255, 244, 220), 0.6) if not theme.dark else QColor(235, 232, 250)
    for _ in range(520):
        t = rng.random() ** 1.5
        y = horizon + (h - horizon) * t
        spread = h * 0.03 * (1 + 7 * t)
        x = rng.gauss(sun_at.x(), spread)
        c = QColor(glint)
        c.setAlpha(rng.randint(40, 150 if not theme.dark else 110))
        p.setBrush(c)
        length = h * rng.uniform(0.006, 0.02) * (0.5 + 2.5 * t)
        p.drawRoundedRect(QRectF(x - length / 2, y, length, max(1.0, h * 0.0015 * (1 + t))), 1, 1)


def _pine(path: QPainterPath, x: float, ground: float, height: float, width: float, tiers: int = 4) -> None:
    top = ground - height
    right = [QPointF(x, top)]
    for k in range(1, tiers + 1):
        y = top + height * 0.88 * k / tiers
        half = width / 2 * k / tiers
        right.append(QPointF(x + half, y))
        if k < tiers:
            right.append(QPointF(x + half * 0.45, y - height * 0.03))
    right.append(QPointF(x + width * 0.04, ground - height * 0.12))
    right.append(QPointF(x + width * 0.04, ground + 2))
    left = [QPointF(2 * x - pt.x(), pt.y()) for pt in reversed(right)]
    path.addPolygon(QPolygonF(right + left[1:]))
    path.closeSubpath()


def _forest(p: QPainter, theme, w: int, h: int) -> None:
    """Rows of pines fading into morning mist, far to near."""
    rng = random.Random(47)
    horizon = h * 0.58
    _sky(p, theme, w, h, horizon)
    if theme.dark:
        _stars(p, rng, w, h, horizon * 0.7)
    _sun(p, theme, QPointF(w * 0.72, horizon * 0.62), h * 0.06)
    ground = _mix(QColor(theme.focus), QColor(theme.long), 0.25)
    layers = 4
    for i in range(layers):
        depth = i / (layers - 1)
        base = horizon + h * (0.03 + 0.11 * i)
        tone = _layer_tone(theme, depth, ground)
        line = _ridge(w, base, h * 0.025, rng)
        shape = QPainterPath(QPointF(0, h))
        for pt in line:
            shape.lineTo(pt)
        shape.lineTo(w, h)
        shape.closeSubpath()
        scale = h * (0.07 + 0.11 * depth)
        x = rng.uniform(-scale * 0.3, 0)
        while x < w + scale:
            at = line[min(len(line) - 1, max(0, round(x / w * (len(line) - 1))))].y()
            tall = scale * rng.uniform(0.7, 1.3)
            _pine(shape, x, at + scale * 0.05, tall, tall * rng.uniform(0.38, 0.5))
            x += scale * rng.uniform(0.18, 0.42)
        shape.setFillRule(Qt.WindingFill)
        shade = QLinearGradient(0, base - scale * 1.3, 0, h)
        shade.setColorAt(0, tone)
        shade.setColorAt(1, _mix(tone, _NIGHT if theme.dark else QColor(theme.ink), 0.12))
        p.fillPath(shape, shade)
        if i < layers - 1:
            _mist(p, theme, w, base + h * 0.03, h * 0.12, 1.3)


def _dunes(p: QPainter, theme, w: int, h: int) -> None:
    """Soft desert dunes under a wide sky, each with a sunlit side and a shaded one."""
    rng = random.Random(59)
    horizon = h * 0.6
    _sky(p, theme, w, h, horizon, warm=1.0)
    if theme.dark:
        _stars(p, rng, w, h, horizon * 0.75, 160, 140)
    _sun(p, theme, QPointF(w * 0.36, horizon * 0.5), h * 0.08, 6)
    sand = _mix(QColor(theme.short), QColor(232, 196, 150), 0.55)
    layers = 5
    for i in range(layers):
        depth = i / (layers - 1)
        base = horizon + h * (0.015 + 0.085 * i)
        amp = h * (0.035 + 0.045 * depth)
        line = _ridge(w, base, amp, rng, steps=160)
        tone = _layer_tone(theme, depth * 0.8, sand)
        _fill_under(p, line, w, h, tone, theme, base - amp)
        # the shaded lee side: the same crest, a little lower and to the right
        shift = QPointF(w * 0.035, amp * 0.55)
        lee = QPainterPath(line[0])
        for pt in line[1:]:
            lee.lineTo(pt)
        for pt in reversed(line):
            lee.lineTo(pt + shift)
        lee.closeSubpath()
        shadow = _mix(tone, _NIGHT if theme.dark else QColor(theme.ink), 0.16)
        shadow.setAlpha(150)
        p.fillPath(lee, shadow)
        # a thin lit edge along the crest
        crest = QPainterPath(line[0])
        for pt in line[1:]:
            crest.lineTo(pt)
        lit = QColor(255, 246, 228, 70 if not theme.dark else 30)
        p.strokePath(crest, QPen(lit, max(1.0, h / 700)))
        if i == 0:
            _mist(p, theme, w, base, h * 0.05, 0.8)


def _vivid(color: QColor, sat: float = 0.65, val: float = 0.95) -> QColor:
    h, s, v, _a = color.getHsvF()
    return QColor.fromHsvF(max(0.0, h), max(s, sat), max(v, val))


def _aurora(p: QPainter, theme, w: int, h: int) -> None:
    """Northern lights over snowy peaks: always night, curtains of color in your theme's hues."""
    rng = random.Random(71)
    horizon = h * 0.68
    long_ = QColor(theme.long)
    sky = QLinearGradient(0, 0, 0, horizon)
    base = QColor(theme.page) if theme.dark else _mix(long_, _NIGHT, 0.82)
    sky.setColorAt(0, _mix(base, QColor(0, 0, 0), 0.35))
    sky.setColorAt(1, _mix(base, long_, 0.3))
    p.fillRect(QRectF(0, 0, w, h), sky)
    _stars(p, rng, w, h, horizon, 260, 150)
    glow = QLinearGradient(0, h * 0.15, 0, horizon)
    for stop, alpha in ((0.0, 0), (0.6, 34), (1.0, 0)):
        c = _vivid(QColor(theme.focus))
        c.setAlpha(alpha)
        glow.setColorAt(stop, c)
    p.fillRect(QRectF(0, h * 0.15, w, horizon - h * 0.15), glow)
    p.setPen(Qt.NoPen)
    step = max(2, w // 760)
    for k, tint in enumerate((_vivid(QColor(theme.focus)), _vivid(long_), _vivid(QColor(theme.short), 0.5))):
        mid = h * (0.3 + 0.06 * k)
        swing, f1, f2 = h * rng.uniform(0.06, 0.11), rng.uniform(0.8, 1.6), rng.uniform(2.5, 4.5)
        p1, p2 = rng.uniform(0, 6.28), rng.uniform(0, 6.28)
        reach = h * rng.uniform(0.22, 0.32)
        strength = (105, 60, 38)[k]
        for x in range(0, w + step, step):
            t = x / w * 6.28
            y = mid + swing * math.sin(f1 * t + p1) + swing * 0.35 * math.sin(f2 * t + p2)
            flicker = 0.55 + 0.45 * math.sin(t * 9 + p2) * math.sin(t * 3.3 + p1)
            tall = reach * (0.6 + 0.4 * flicker)
            ray = QLinearGradient(0, y - tall, 0, y)
            for stop, alpha in ((0.0, 0), (0.55, strength * flicker * 0.35), (0.9, strength * flicker),
                                (1.0, strength * flicker * 0.2)):
                c = QColor(tint)
                c.setAlpha(max(0, min(255, round(alpha))))
                ray.setColorAt(stop, c)
            p.fillRect(QRectF(x, y - tall, step + 0.5, tall), ray)
    # snowy peaks, then a dark foreground
    snow = _mix(QColor(235, 238, 250), long_, 0.25)
    for points, tone, top in ((_peaks(w, horizon, h * 0.2, rng, 6), _mix(snow, _NIGHT, 0.55), horizon - h * 0.2),
                              (_peaks(w, horizon + h * 0.12, h * 0.12, rng, 8), _mix(snow, _NIGHT, 0.82),
                               horizon)):
        _fill_under(p, points, w, h, tone, theme, top)
    _mist(p, theme, w, horizon + h * 0.05, h * 0.06, 0.3)


def _city(p: QPainter, theme, w: int, h: int) -> None:
    """A city skyline at dusk: towers fading into haze, a few warm windows still lit."""
    rng = random.Random(83)
    horizon = h * 0.7
    _sky(p, theme, w, h, horizon, warm=0.7)
    if theme.dark:
        _stars(p, rng, w, h, horizon * 0.5, 70)
    _sun(p, theme, QPointF(w * 0.24, horizon * 0.62), h * 0.06)
    ground = _mix(QColor(theme.long), QColor(theme.focus), 0.2)
    window = QColor(255, 214, 150) if theme.dark else _mix(QColor(theme.short), QColor(255, 230, 180), 0.5)
    layers = 3
    for i in range(layers):
        depth = i / (layers - 1)
        tone = _layer_tone(theme, 0.15 + depth * 0.85, ground)
        floor = horizon + h * 0.12 * i
        skyline = QPainterPath()
        lit = []
        x = rng.uniform(-h * 0.05, 0)
        while x < w:
            bw = h * rng.uniform(0.04, 0.1) * (0.7 + 0.5 * depth)
            bh = h * rng.uniform(0.08, 0.3) * (1.1 - 0.35 * depth) * (1.4 if rng.random() < 0.12 else 1)
            top = floor - bh
            skyline.addRect(QRectF(x, top, bw + 1, h - top))
            if rng.random() < 0.3:  # a stepped crown or a spire
                if rng.random() < 0.5:
                    skyline.addRect(QRectF(x + bw * 0.2, top - bh * 0.08, bw * 0.6, bh * 0.08 + 1))
                else:
                    skyline.addRect(QRectF(x + bw * 0.48, top - bh * 0.18, max(1.5, bw * 0.04), bh * 0.18 + 1))
            if i > 0:
                cell = max(3.0, h * 0.009)
                for wy in range(int((h - top) / (cell * 2.2))):
                    for wx in range(int(bw / (cell * 2))):
                        if rng.random() < 0.13:
                            lit.append(QRectF(x + cell * 0.6 + wx * cell * 2, top + cell + wy * cell * 2.2, cell,
                                              cell * 1.2))
            x += bw + h * rng.uniform(0.0, 0.015)
        skyline.setFillRule(Qt.WindingFill)
        shade = QLinearGradient(0, floor - h * 0.3, 0, h)
        shade.setColorAt(0, tone)
        shade.setColorAt(1, _mix(tone, _NIGHT if theme.dark else QColor(theme.ink), 0.15))
        p.fillPath(skyline, shade)
        c = QColor(window)
        c.setAlpha(round((150 if theme.dark else 95) * (0.6 + 0.4 * depth)))
        p.setPen(Qt.NoPen)
        p.setBrush(c)
        for r in lit:
            if r.top() < h:
                p.drawRect(r)
        if i < layers - 1:
            _mist(p, theme, w, floor + h * 0.02, h * 0.1, 1.1)


# ------------------------------------------------------------------ six more (Pomo's favorite places)
def _blossom_tree(p: QPainter, x: float, ground: float, size: float, trunk: QColor, bloom: QColor,
                  rng: random.Random) -> None:
    """A little cherry tree: a leaning trunk and a soft cloud of blossom."""
    lean = rng.uniform(-0.25, 0.25) * size
    top = QPointF(x + lean, ground - size * 0.85)
    p.setPen(QPen(trunk, max(1.0, size * 0.07), Qt.SolidLine, Qt.RoundCap))
    p.drawLine(QPointF(x, ground), top)
    p.drawLine(QPointF(x + lean * 0.5, ground - size * 0.45), QPointF(x + lean + size * 0.25, ground - size * 0.75))
    p.setPen(Qt.NoPen)
    for _ in range(9):
        c = QColor(bloom)
        c.setAlpha(rng.randint(150, 235))
        p.setBrush(c)
        r = size * rng.uniform(0.16, 0.28)
        p.drawEllipse(QPointF(top.x() + rng.uniform(-0.38, 0.38) * size, top.y() + rng.uniform(-0.2, 0.2) * size),
                      r * 1.15, r)


def _sakura(p: QPainter, theme, w: int, h: int) -> None:
    """Cherry trees along a quiet river, a few petals drifting."""
    rng = random.Random(97)
    horizon = h * 0.56
    _sky(p, theme, w, h, horizon, warm=0.45)
    if theme.dark:
        _stars(p, rng, w, h, horizon * 0.7)
    _sun(p, theme, QPointF(w * 0.66, horizon * 0.55), h * 0.055)
    ground = _mix(QColor(theme.focus), QColor(theme.long), 0.3)
    for i, depth in enumerate((0.0, 0.3)):
        line = _ridge(w, horizon + h * 0.015 * i, h * (0.05 - 0.02 * i), rng)
        _fill_under(p, line, w, h, _layer_tone(theme, depth, ground), theme, horizon - h * 0.05)
    bank = horizon + h * 0.04
    _fill_under(p, _ridge(w, bank, h * 0.006, rng), w, h, _layer_tone(theme, 0.55, ground), theme, bank)
    _mist(p, theme, w, horizon + h * 0.02, h * 0.07, 1.1)

    def center(t: float) -> float:
        return w * (0.5 + 0.06 * math.sin(t * 3.4 + 0.6) * t)

    def half(t: float) -> float:
        return w * (0.012 + 0.3 * t ** 1.6)

    steps = 80
    left, right = [], []
    for i in range(steps + 1):
        t = i / steps
        y = bank + (h - bank) * t
        left.append(QPointF(center(t) - half(t), y))
        right.append(QPointF(center(t) + half(t), y))
    river = QPainterPath(left[0])
    for pt in left[1:] + list(reversed(right)):
        river.lineTo(pt)
    river.closeSubpath()
    page, long_ = QColor(theme.page), QColor(theme.long)
    water = QLinearGradient(0, bank, 0, h)
    water.setColorAt(0, _mix(page, QColor(theme.short), 0.3))
    water.setColorAt(1, _mix(_mix(page, long_, 0.35), _NIGHT, 0.45) if theme.dark else _mix(page, long_, 0.4))
    p.fillPath(river, water)
    p.setPen(QPen(QColor(255, 255, 255, 60 if not theme.dark else 30), max(1.0, h / 900)))
    for _ in range(26):  # glints on the water
        t = rng.uniform(0.1, 1.0)
        y = bank + (h - bank) * t
        length = half(t) * rng.uniform(0.1, 0.35)
        x = center(t) + rng.uniform(-0.6, 0.6) * half(t)
        p.drawLine(QPointF(x - length / 2, y), QPointF(x + length / 2, y))

    trunk = _mix(QColor(theme.page), _NIGHT, 0.55) if theme.dark else _mix(QColor(theme.ink), QColor(theme.page), 0.25)
    bloom = (_mix(QColor(theme.short), QColor(theme.page), 0.25) if theme.dark
             else _mix(QColor(theme.short), QColor(255, 240, 245), 0.3))
    trees = []
    for k in range(7):
        t = (k / 6) ** 1.4 * 0.8 + 0.03
        y = bank + (h - bank) * t
        size = h * (0.035 + 0.17 * t)
        for side in (-1, 1):
            edge = center(t) + side * (half(t) + size * rng.uniform(0.7, 1.3) + w * 0.01)
            trees.append((y, edge, size))
    for y, x, size in sorted(trees):  # far trees first
        _blossom_tree(p, x, y, size, trunk, bloom, rng)
    p.setPen(Qt.NoPen)
    for _ in range(90):  # petals on the breeze
        c = QColor(bloom)
        c.setAlpha(rng.randint(90, 200))
        p.setBrush(c)
        at = QPointF(rng.uniform(0, w), rng.uniform(h * 0.05, h))
        r = h * rng.uniform(0.0025, 0.006) * (0.6 + at.y() / h)
        p.save()
        p.translate(at)
        p.rotate(rng.uniform(0, 180))
        p.drawEllipse(QPointF(0, 0), r * 1.6, r)
        p.restore()


def _tea(p: QPainter, theme, w: int, h: int) -> None:
    """Matcha tea terraces: rolling hills striped with rows of tea, far mountains in the haze."""
    rng = random.Random(103)
    horizon = h * 0.48
    _sky(p, theme, w, h, horizon, warm=0.3)
    if theme.dark:
        _stars(p, rng, w, h, horizon * 0.7)
    _sun(p, theme, QPointF(w * 0.28, horizon * 0.58), h * 0.06)
    ground = _mix(QColor(theme.focus), QColor(132, 178, 108), 0.55)
    _fill_under(p, _peaks(w, horizon + h * 0.03, h * 0.12, rng, 5), w, h,
                _layer_tone(theme, 0.0, _mix(ground, QColor(theme.long), 0.5)), theme, horizon - h * 0.1)
    _mist(p, theme, w, horizon + h * 0.03, h * 0.08, 1.2)
    layers = 4
    for i in range(layers):
        depth = (i + 1) / layers
        base = horizon + h * (0.06 + 0.1 * i)
        amp = h * (0.04 + 0.03 * depth)
        line = _ridge(w, base, amp, rng, steps=160)
        tone = _layer_tone(theme, depth * 0.85, ground)
        hill = QPainterPath(QPointF(0, h))
        for pt in line:
            hill.lineTo(pt)
        hill.lineTo(w, h)
        hill.closeSubpath()
        _fill_under(p, line, w, h, tone, theme, base - amp)
        # the rows of tea: the hill's own curve, repeated down its slope
        p.save()
        p.setClipPath(hill)
        row = _mix(tone, _NIGHT if theme.dark else QColor(theme.ink), 0.14)
        lit = _mix(tone, QColor(255, 255, 240), 0.12 if not theme.dark else 0.04)
        gap = h * (0.016 + 0.026 * depth)
        for k in range(1, 30):
            dy = gap * k * (1 + k * 0.03)
            if base - amp + dy > h + gap:
                break
            path = QPainterPath()
            for j, pt in enumerate(line):
                at = QPointF(pt.x(), pt.y() + dy * (0.92 + 0.08 * math.sin(pt.x() / w * 4 + k * 0.7)))
                path.moveTo(at) if j == 0 else path.lineTo(at)
            p.strokePath(path, QPen(row, gap * 0.62, Qt.SolidLine, Qt.RoundCap))
            p.strokePath(path.translated(0, -gap * 0.3), QPen(lit, max(1.0, gap * 0.16), Qt.SolidLine, Qt.RoundCap))
        p.restore()
        if i < layers - 1:
            _mist(p, theme, w, base + h * 0.02, h * 0.06, 0.6)


def _bamboo(p: QPainter, theme, w: int, h: int) -> None:
    """A bamboo grove in soft morning light, stalks fading into the mist."""
    rng = random.Random(109)
    _sky(p, theme, w, h, h * 0.9, warm=0.2)
    page = QColor(theme.page)
    light = QColor(255, 250, 230, 26 if not theme.dark else 12)
    p.setPen(Qt.NoPen)
    for _ in range(5):  # light falling through the leaves
        x = rng.uniform(0.1, 0.9) * w
        beam = QPolygonF([QPointF(x, -10), QPointF(x + w * 0.06, -10), QPointF(x + w * 0.2, h), QPointF(x + w * 0.1, h)])
        p.setBrush(light)
        p.drawPolygon(beam)
    ground = _mix(QColor(theme.focus), QColor(118, 168, 104), 0.5)
    layers = 4
    for i in range(layers):
        depth = i / (layers - 1)
        tone = _layer_tone(theme, 0.1 + depth * 0.9, ground)
        node = _mix(tone, _NIGHT if theme.dark else QColor(theme.ink), 0.22)
        leaf = _mix(tone, QColor(theme.focus), 0.25)
        width = h * (0.009 + 0.03 * depth)
        x = rng.uniform(-width, width * 2)
        while x < w + width:
            lean = rng.uniform(-0.04, 0.04) * h
            stalk = QPainterPath(QPointF(x - width / 2, h + 5))
            stalk.lineTo(x - width / 2 + lean, -5)
            stalk.lineTo(x + width / 2 + lean, -5)
            stalk.lineTo(x + width / 2, h + 5)
            stalk.closeSubpath()
            shade = QLinearGradient(x - width / 2, 0, x + width / 2, 0)
            shade.setColorAt(0, _mix(tone, QColor(255, 255, 240), 0.1 if not theme.dark else 0.03))
            shade.setColorAt(1, tone)
            p.fillPath(stalk, shade)
            y = h - rng.uniform(0.05, 0.2) * h
            while y > 0:
                k = y / h
                nx = x + lean * (1 - k)
                p.setPen(QPen(node, max(1.0, width * 0.16)))
                p.drawLine(QPointF(nx - width * 0.55, y), QPointF(nx + width * 0.55, y))
                if depth > 0.3 and rng.random() < 0.35:  # a spray of leaves
                    p.setPen(Qt.NoPen)
                    p.setBrush(leaf)
                    for _ in range(rng.randint(2, 4)):
                        p.save()
                        p.translate(nx, y)
                        p.rotate(rng.choice((-1, 1)) * rng.uniform(25, 70))
                        length = h * (0.03 + 0.04 * depth)
                        p.drawEllipse(QRectF(0, -length * 0.09, length, length * 0.18))
                        p.restore()
                y -= h * rng.uniform(0.1, 0.17) * (0.8 + depth * 0.4)
            p.setPen(Qt.NoPen)
            x += width * rng.uniform(2.2, 5.5) + (1 - depth) * h * 0.02
        if i < layers - 1:  # mist between the rows
            haze = QColor(page if not theme.dark else _mix(page, QColor(theme.long), 0.15))
            haze.setAlpha(95 if not theme.dark else 70)
            p.fillRect(QRectF(0, 0, w, h), haze)
    floor = QLinearGradient(0, h * 0.85, 0, h)
    floor.setColorAt(0, QColor(0, 0, 0, 0))
    floor.setColorAt(1, _mix(ground, _NIGHT if theme.dark else QColor(theme.ink), 0.35))
    p.fillRect(QRectF(0, h * 0.85, w, h * 0.15), floor)


def _snowy_pine(p: QPainter, x: float, ground: float, height: float, width: float, tone: QColor,
                snow: QColor) -> None:
    path = QPainterPath()
    _pine(path, x, ground, height, width)
    p.fillPath(path, tone)
    top, tiers = ground - height, 4
    p.setPen(Qt.NoPen)
    p.setBrush(snow)
    for k in range(1, tiers + 1):
        start = top if k == 1 else top + height * 0.88 * (k - 1) / tiers - height * 0.03
        y = top + height * 0.88 * k / tiers
        half = width / 2 * k / tiers
        cap = QPolygonF([QPointF(x, start), QPointF(x + half * 0.62, start + (y - start) * 0.6),
                         QPointF(x, start + (y - start) * 0.42), QPointF(x - half * 0.62, start + (y - start) * 0.6)])
        p.drawPolygon(cap)


def _snow(p: QPainter, theme, w: int, h: int) -> None:
    """A snowy village: hills under fresh snow, a few cabins with warm windows, snow falling."""
    rng = random.Random(113)
    horizon = h * 0.55
    _sky(p, theme, w, h, horizon)
    if theme.dark:
        _stars(p, rng, w, h, horizon * 0.75)
    _sun(p, theme, QPointF(w * 0.78, horizon * 0.5), h * 0.05)
    long_ = QColor(theme.long)
    snow = _mix(QColor(248, 250, 255), long_, 0.12) if not theme.dark else _mix(QColor(206, 210, 232), QColor(theme.page), 0.35)
    _fill_under(p, _peaks(w, horizon, h * 0.16, rng, 5), w, h, _mix(snow, long_, 0.25 if not theme.dark else 0.1),
                theme, horizon - h * 0.16)
    _mist(p, theme, w, horizon + h * 0.01, h * 0.08, 1.0)
    pine = _layer_tone(theme, 0.75, _mix(QColor(theme.focus), long_, 0.35))
    wood = _mix(QColor(theme.short), QColor(theme.ink), 0.45) if not theme.dark else _mix(QColor(theme.short), _NIGHT, 0.6)
    window = QColor(255, 210, 140, 235)
    for i in range(3):
        depth = i / 2
        base = horizon + h * (0.05 + 0.13 * i)
        line = _ridge(w, base, h * (0.03 + 0.02 * depth), rng, steps=140)
        tone = _mix(snow, long_ if not theme.dark else _NIGHT, 0.08 + 0.1 * depth)
        _fill_under(p, line, w, h, tone, theme, base - h * 0.05)

        def ground_at(x: float) -> float:
            return line[min(len(line) - 1, max(0, round(x / w * (len(line) - 1))))].y()

        scale = h * (0.05 + 0.08 * depth)
        x = rng.uniform(0, scale)
        while x < w:
            if rng.random() < 0.55:
                tall = scale * rng.uniform(0.8, 1.3)
                _snowy_pine(p, x, ground_at(x) + scale * 0.06, tall, tall * 0.5, _mix(pine, snow, 0.35 * (1 - depth)),
                            snow)
            x += scale * rng.uniform(0.4, 1.4)
        if i == 1:  # the village
            for cx in (w * 0.2, w * 0.27, w * 0.58, w * 0.66, w * 0.86):
                size = scale * rng.uniform(0.7, 1.0)
                floor = ground_at(cx) + size * 0.1
                body = QRectF(cx - size * 0.5, floor - size * 0.55, size, size * 0.55)
                p.setPen(Qt.NoPen)
                p.setBrush(wood)
                p.drawRect(body)
                roof = QPolygonF([QPointF(cx - size * 0.66, body.top() + size * 0.04), QPointF(cx, body.top() - size * 0.42),
                                  QPointF(cx + size * 0.66, body.top() + size * 0.04)])
                p.setBrush(snow)
                p.drawPolygon(roof)
                glow = QRadialGradient(QPointF(cx - size * 0.15, floor - size * 0.28), size * 0.45)
                glow.setColorAt(0, QColor(255, 200, 120, 90))
                glow.setColorAt(1, QColor(255, 200, 120, 0))
                p.setBrush(glow)
                p.drawEllipse(QPointF(cx - size * 0.15, floor - size * 0.28), size * 0.45, size * 0.45)
                p.setBrush(window)
                p.drawRect(QRectF(cx - size * 0.24, floor - size * 0.38, size * 0.18, size * 0.16))
                p.drawRect(QRectF(cx + size * 0.12, floor - size * 0.38, size * 0.14, size * 0.24))
        if i < 2:
            _mist(p, theme, w, base + h * 0.03, h * 0.07, 0.7)
    p.setPen(Qt.NoPen)
    for _ in range(320):  # falling snow
        y = rng.uniform(0, h)
        r = h * rng.uniform(0.0012, 0.0042) * (0.5 + y / h)
        p.setBrush(QColor(255, 255, 255, rng.randint(90, 210)))
        p.drawEllipse(QPointF(rng.uniform(0, w), y), r, r)


def _lavender(p: QPainter, theme, w: int, h: int) -> None:
    """Rows of lavender running to the hills, a lone tree and a low sun."""
    rng = random.Random(127)
    horizon = h * 0.55
    _sky(p, theme, w, h, horizon, warm=0.6)
    if theme.dark:
        _stars(p, rng, w, h, horizon * 0.7)
    _sun(p, theme, QPointF(w * 0.46, horizon * 0.84), h * 0.065, 6)
    ground = _mix(QColor(theme.focus), QColor(theme.long), 0.3)
    for i, depth in enumerate((0.0, 0.25)):
        line = _ridge(w, horizon + h * 0.012 * i, h * (0.04 - 0.015 * i), rng)
        _fill_under(p, line, w, h, _layer_tone(theme, depth, ground), theme, horizon - h * 0.04)
    field_top = horizon + h * 0.03
    green = _layer_tone(theme, 0.6, ground)
    p.fillRect(QRectF(0, field_top, w, h - field_top), green)
    bloom = _mix(QColor(theme.long), QColor(170, 138, 220), 0.55)
    far = _layer_tone(theme, 0.2, bloom)
    near = _layer_tone(theme, 0.8, bloom) if theme.dark else _mix(bloom, QColor(theme.ink), 0.08)
    vanish = QPointF(w * 0.5, field_top - h * 0.12)
    rows, spread = 40, w * 0.085
    p.save()
    p.setClipRect(QRectF(0, field_top, w, h - field_top))
    for i in range(-rows, rows + 1):
        a, b = (i - 0.39) * spread, (i + 0.39) * spread
        wedge = QPolygonF([vanish, QPointF(w * 0.5 + a * 4, h + h * 0.6), QPointF(w * 0.5 + b * 4, h + h * 0.6)])
        shade = QLinearGradient(0, field_top, 0, h)
        shade.setColorAt(0, far)
        shade.setColorAt(1, near)
        path = QPainterPath()
        path.addPolygon(wedge)
        p.fillPath(path, shade)
    p.restore()
    _mist(p, theme, w, field_top, h * 0.05, 1.2)
    # a lone tree on the rise
    tree = _layer_tone(theme, 0.85, ground)
    tx, ty = w * 0.74, field_top + h * 0.005
    p.setPen(QPen(tree, h * 0.008, Qt.SolidLine, Qt.RoundCap))
    p.drawLine(QPointF(tx, ty), QPointF(tx + h * 0.004, ty - h * 0.07))
    p.setPen(Qt.NoPen)
    p.setBrush(tree)
    for _ in range(8):
        r = h * rng.uniform(0.022, 0.035)
        p.drawEllipse(QPointF(tx + rng.uniform(-0.04, 0.04) * h, ty - h * 0.09 + rng.uniform(-0.02, 0.02) * h), r * 1.2, r)


def _lanterns(p: QPainter, theme, w: int, h: int) -> None:
    """Sky lanterns drifting up over a still lake at dusk, their glow on the water."""
    rng = random.Random(131)
    horizon = h * 0.64
    long_, short = QColor(theme.long), QColor(theme.short)
    sky = QLinearGradient(0, 0, 0, horizon)
    base = QColor(theme.page) if theme.dark else _mix(long_, _NIGHT, 0.6)
    sky.setColorAt(0, _mix(base, QColor(0, 0, 0), 0.3))
    sky.setColorAt(0.7, _mix(base, long_, 0.25))
    sky.setColorAt(1, _mix(base, short, 0.45))
    p.fillRect(QRectF(0, 0, w, h), sky)
    _stars(p, rng, w, h, horizon * 0.8, 180, 120)
    hills = _mix(base, _NIGHT, 0.45)
    _fill_under(p, _ridge(w, horizon, h * 0.05, rng), w, h, hills, theme, horizon - h * 0.05)
    water = QLinearGradient(0, horizon, 0, h)
    water.setColorAt(0, _mix(base, short, 0.3))
    water.setColorAt(1, _mix(base, _NIGHT, 0.5))
    p.fillRect(QRectF(0, horizon + h * 0.01, w, h - horizon), water)
    warm, deep = QColor(255, 214, 140), QColor(240, 138, 72)
    lanterns = []
    for _ in range(46):
        y = rng.uniform(0.06, 0.92) * (horizon - h * 0.04)
        near = y / horizon
        lanterns.append((y, rng.uniform(0.02, 0.98) * w, h * (0.008 + 0.03 * near ** 1.6) * rng.uniform(0.8, 1.2)))
    p.setPen(Qt.NoPen)
    for y, x, s in sorted(lanterns):
        mirror = horizon + (horizon - y) * 0.55
        if mirror < h:  # its reflection: a soft streak on the water
            streak = QRadialGradient(QPointF(x, mirror), s * 2.2)
            streak.setColorAt(0, QColor(255, 200, 120, 70))
            streak.setColorAt(1, QColor(255, 200, 120, 0))
            p.setBrush(streak)
            p.drawEllipse(QPointF(x, mirror), s * 0.9, s * 2.4)
        glow = QRadialGradient(QPointF(x, y), s * 3.2)
        glow.setColorAt(0, QColor(255, 196, 110, 90))
        glow.setColorAt(1, QColor(255, 196, 110, 0))
        p.setBrush(glow)
        p.drawEllipse(QPointF(x, y), s * 3.2, s * 3.2)
        body = QPainterPath(QPointF(x - s * 0.55, y - s * 0.75))
        body.quadTo(x, y - s * 0.95, x + s * 0.55, y - s * 0.75)
        body.lineTo(x + s * 0.4, y + s * 0.65)
        body.quadTo(x, y + s * 0.75, x - s * 0.4, y + s * 0.65)
        body.closeSubpath()
        fill = QLinearGradient(0, y - s, 0, y + s)
        fill.setColorAt(0, deep)
        fill.setColorAt(1, warm)
        p.fillPath(body, fill)
    _mist(p, theme, w, horizon + h * 0.01, h * 0.03, 0.4)


# the scenes, in the order "Change by itself" shows them
SCENES = {
    "hills": ("Misty hills", _hills),
    "lake": ("Mountain lake", _lake),
    "sea": ("Quiet sea", _sea),
    "forest": ("Pine forest", _forest),
    "dunes": ("Desert dunes", _dunes),
    "aurora": ("Northern lights", _aurora),
    "city": ("City at dusk", _city),
    "sakura": ("Cherry blossom river", _sakura),
    "tea": ("Tea terraces", _tea),
    "bamboo": ("Bamboo grove", _bamboo),
    "snow": ("Snowy village", _snow),
    "lavender": ("Lavender fields", _lavender),
    "lanterns": ("Sky lanterns", _lanterns),
}
AUTO = "auto"


def scene_for(choice: str, start: int, elapsed_s: float, every_min: int) -> str:
    """The scene to show: the one you picked, or, on "auto", the next one every few minutes of focus.

    `start` is where this session begins in the list (each new session starts one further along), and the
    elapsed time is the session's running time, so a paused session doesn't change the picture.
    """
    if choice in SCENES:
        return choice
    keys = list(SCENES)
    step = int(max(0.0, elapsed_s) // (every_min * 60)) if every_min > 0 else 0
    return keys[(start + step) % len(keys)]


def render(theme, size: QSize, scene: str = "hills") -> QImage:
    """A calm place for your eyes to rest while you focus: no words and no Pomo.

    Every scene takes its colors from your theme, toned down, and draws the same each time (fixed seeds),
    so nothing jumps when the picture changes.
    """
    w, h = max(640, size.width()), max(400, size.height())
    image = QImage(w, h, QImage.Format_RGB32)
    p = QPainter(image)
    p.setRenderHint(QPainter.Antialiasing)
    SCENES.get(scene, SCENES["hills"])[1](p, theme, w, h)
    p.end()
    return image

def unsupported(path: str) -> bool:
    """A Windows Spotlight picture (it changes by itself, so it can't be put back as it was)."""
    low = path.casefold()
    return any(hint in low for hint in SPOTLIGHT_HINTS)


def background_type() -> int | None:
    """Windows' own note of the background: 0 picture, 1 solid color, 2 slideshow, 3 Spotlight (not always set)."""
    if sys.platform != "win32":
        return None
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Explorer\Wallpapers") as k:
            return int(winreg.QueryValueEx(k, "BackgroundType")[0])
    except (OSError, ValueError):
        return None


# ------------------------------------------------------------------ Windows' wallpaper
class WindowsWallpaper:
    """The shell's IDesktopWallpaper through ctypes. Made, used and released on the worker thread."""

    def __init__(self):
        import ctypes

        class GUID(ctypes.Structure):
            _fields_ = [("a", ctypes.c_uint32), ("b", ctypes.c_uint16), ("c", ctypes.c_uint16),
                        ("d", ctypes.c_ubyte * 8)]

        def guid(text: str) -> GUID:
            g = GUID()
            ctypes.oledll.ole32.CLSIDFromString(text, ctypes.byref(g))
            return g

        self._c = ctypes
        self.ptr = ctypes.c_void_p()
        hr = ctypes.windll.ole32.CoCreateInstance(
            ctypes.byref(guid("{C2CF3110-460E-4fc1-B9D0-8A1C0C9CC4BD}")), None, 0x17,  # CLSCTX_ALL
            ctypes.byref(guid("{B92B56A9-8B55-4E14-9A89-0199BBB6F93B}")), ctypes.byref(self.ptr))
        if hr != 0 or not self.ptr.value:
            raise OSError(f"IDesktopWallpaper isn't available ({hr:#x})")

    def _call(self, index: int, argtypes: list, *args) -> int:
        c = self._c
        vtable = c.cast(self.ptr, c.POINTER(c.POINTER(c.c_void_p))).contents
        return c.WINFUNCTYPE(c.c_long, c.c_void_p, *argtypes)(vtable[index])(self.ptr, *args)

    def _string(self, out) -> str:
        c = self._c
        text = c.wstring_at(out.value) if out.value else ""
        if out.value:
            c.windll.ole32.CoTaskMemFree(c.c_void_p(out.value))
        return text

    def monitors(self) -> list[str]:
        c = self._c
        count = c.c_uint()
        if self._call(6, [c.POINTER(c.c_uint)], c.byref(count)) != 0:
            return []
        ids = []
        for i in range(count.value):
            out = c.c_void_p()
            if self._call(5, [c.c_uint, c.POINTER(c.c_void_p)], i, c.byref(out)) == 0:
                ids.append(self._string(out))
        return [m for m in ids if m]

    def get(self, monitor: str) -> str:
        c = self._c
        out = c.c_void_p()
        self._call(4, [c.c_wchar_p, c.POINTER(c.c_void_p)], monitor, c.byref(out))
        return self._string(out)

    def set(self, monitor: str, path: str) -> bool:
        return self._call(3, [self._c.c_wchar_p, self._c.c_wchar_p], monitor, path) == 0

    def clear(self) -> None:
        """No picture: the solid color shows (SPI_SETDESKWALLPAPER with an empty path)."""
        self._c.windll.user32.SystemParametersInfoW(0x14, 0, "", 0x01 | 0x02)

    def position(self) -> int:
        c = self._c
        out = c.c_int(FILL)
        self._call(11, [c.POINTER(c.c_int)], c.byref(out))
        return out.value

    def set_position(self, value: int) -> None:
        self._call(10, [self._c.c_int], value)

    def slideshow(self) -> bool:
        c = self._c
        out = c.c_int()
        self._call(17, [c.POINTER(c.c_int)], c.byref(out))
        return bool(out.value & 1) and bool(out.value & 2)  # DSS_ENABLED and DSS_SLIDESHOW

    def close(self) -> None:
        if self.ptr.value:
            self._call(2, [])
            self.ptr = self._c.c_void_p()


# ------------------------------------------------------------------ swapping it, safely
class FocusWallpaper:
    """Shows the focus wallpaper and puts yours back. Every call returns at once; a worker thread does the rest."""

    def __init__(self, state_file: Path, image_dir: Path, make_backend=None):
        self.state_file = state_file
        self.image_dir = image_dir
        self._make = make_backend or WindowsWallpaper
        self._jobs: queue.Queue = queue.Queue()
        self._thread: threading.Thread | None = None
        self.showing = ""   # what the focus wallpaper on screen says ("" when it's yours)
        self._flip = False

    def show(self, image: QImage, key: str) -> None:
        if key == self.showing:
            return
        self.image_dir.mkdir(parents=True, exist_ok=True)
        self._flip = not self._flip  # a new file name, so Explorer doesn't reuse its cache of the old picture
        path = self.image_dir / f"focus_wallpaper_{'a' if self._flip else 'b'}.png"
        if not image.save(str(path)):
            log.warning("couldn't save the focus wallpaper to %s", path)
            return
        self.showing = key
        self._put(("show", str(path)))

    def restore(self) -> None:
        if self.showing or self.state_file.exists():
            self.showing = ""
            self._put(("restore", ""))

    def shutdown(self, wait_s: float = 4.0) -> None:
        """Pomo is quitting: your wallpaper back first, then the worker stops."""
        self.restore()
        if self._thread is not None:
            self._jobs.put(None)
            self._thread.join(wait_s)
            self._thread = None

    def wait(self, timeout: float = 5.0) -> None:
        """For tests: until the jobs so far are done."""
        done = threading.Event()
        self._put(("mark", done))
        done.wait(timeout)

    # ------------------------------------------------------------- the worker
    def _put(self, job) -> None:
        if self._thread is None or not self._thread.is_alive():
            self._thread = threading.Thread(target=self._run, name="focus-wallpaper", daemon=True)
            self._thread.start()
        self._jobs.put(job)

    def _run(self) -> None:
        com = False
        if sys.platform == "win32":
            import ctypes

            com = ctypes.windll.ole32.CoInitializeEx(None, 0x2) in (0, 1)  # its own thread, so this is ours to undo
        backend = None
        try:
            while (job := self._jobs.get()) is not None:
                kind, arg = job
                if kind == "mark":
                    arg.set()
                    continue
                try:
                    if backend is None:
                        backend = self._make()
                    if kind == "show":
                        self._show(backend, arg)
                    else:
                        self._restore(backend)
                except Exception:  # never let the wallpaper take the timer down
                    log.exception("focus wallpaper: %s failed", kind)
        finally:
            if backend is not None and hasattr(backend, "close"):
                backend.close()
            if com:
                import ctypes

                ctypes.windll.ole32.CoUninitialize()

    def _read_state(self) -> dict | None:
        try:
            state = json.loads(self.state_file.read_text(encoding="utf-8"))
            return state if isinstance(state, dict) and isinstance(state.get("monitors"), dict) else None
        except (OSError, ValueError):
            return None

    def _write_state(self, state: dict) -> None:
        tmp = self.state_file.with_suffix(".tmp")
        tmp.write_text(json.dumps(state, indent=2), encoding="utf-8")
        os.replace(tmp, self.state_file)

    def _keep_copy(self, original: str, n: int) -> str:
        """Windows' own cached copy can be overwritten by the next wallpaper: keep one of ours to put back."""
        themes = Path(os.environ.get("APPDATA", "")) / "Microsoft" / "Windows" / "Themes"
        source = Path(original) if original and Path(original).is_file() else themes / "TranscodedWallpaper"
        inside_themes = themes.as_posix().casefold() in source.as_posix().casefold()
        if not inside_themes and source == Path(original):
            return original  # a picture of yours that stays where it is
        if not source.is_file():
            return original
        copy = self.image_dir / f"your_wallpaper_{n}.jpg"
        shutil.copyfile(source, copy)
        return str(copy)

    def _show(self, backend, path: str) -> None:
        state = self._read_state()
        if state is None:  # the first focus picture since yours: note yours down before touching anything
            if background_type() in (2, 3) or backend.slideshow():
                return
            originals = {m: backend.get(m) for m in backend.monitors()}
            if not originals or any(unsupported(p) for p in originals.values()):
                return
            originals = {m: self._keep_copy(p, i) if p else "" for i, (m, p) in enumerate(originals.items())}
            state = {"monitors": originals, "position": backend.position(), "ours": []}
        state["ours"] = (state["ours"] + [path])[-4:]
        self._write_state(state)
        backend.set_position(FILL)
        for monitor in state["monitors"]:
            backend.set(monitor, path)

    def _restore(self, backend) -> None:
        state = self._read_state()
        if state is None:
            return
        ours = {p.casefold() for p in state.get("ours", [])}
        cleared = False
        for monitor, original in state["monitors"].items():
            now = backend.get(monitor)
            if now and now.casefold() not in ours:
                continue  # you picked a new wallpaper while focusing: that one stays
            if original and Path(original).is_file():
                backend.set(monitor, original)
            elif not original and not cleared:
                backend.clear()  # it was a solid color
                cleared = True
        backend.set_position(int(state.get("position", FILL)))
        self.state_file.unlink(missing_ok=True)
