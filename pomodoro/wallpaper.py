"""Focus wallpaper: while you focus, a calm landscape on your desktop, and your own wallpaper back after.

A quiet screen helps you settle in. Pomo draws a calm scene in your theme's colors (misty hills, a
mountain lake, a quiet sea, a pine forest, desert dunes, the northern lights or a city at dusk),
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


# the scenes, in the order "Change by itself" shows them
SCENES = {
    "hills": ("Misty hills", _hills),
    "lake": ("Mountain lake", _lake),
    "sea": ("Quiet sea", _sea),
    "forest": ("Pine forest", _forest),
    "dunes": ("Desert dunes", _dunes),
    "aurora": ("Northern lights", _aurora),
    "city": ("City at dusk", _city),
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
