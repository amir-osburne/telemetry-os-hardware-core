#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""TELEMETRY_OS // HARDWARE CORE v9.2 - Cyber-HUD desktop system monitor widget.

Vertical tactical-glass widget modeled after the reference mock-up:
header (title / status + power + spectrum / privacy pills), 4 section cards
(big % + ring gauge on the left, spec + graph + micro metrics on the right)
and a network / core-temp / top-process footer.  Pure tkinter + Pillow +
psutil; packaged as a standalone Windows exe.
"""

import base64
import ctypes
import ctypes.wintypes as wt
import json
import math
import os
import re
import subprocess
import threading
import time
import tkinter as tk
import winreg
from collections import deque
from tkinter import font as tkfont

import psutil
from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont, ImageTk

try:
    ctypes.windll.shcore.SetProcessDpiAwareness(1)
except Exception:
    try:
        ctypes.windll.user32.SetProcessDPIAware()
    except Exception:
        pass

GB = float(1024 ** 3)
MB = float(1024 ** 2)

# ------------------------------------------------------------------ theme
W, H = 356, 812
S = 2
TRANSP = "#010203"
KEY = (1, 2, 3)

ALERT = (239, 68, 68)
WHITE = (255, 255, 255)
C_MICRO = "#a7b6cd"
C_DIM = "#6c7e9a"
C_STATUS_GREEN = "#34d399"
C_STATUS_WARN = "#fbbf24"
C_STATUS_BAD = "#f87171"
C_UP = "#38bdf8"
C_DOWN = "#fb7185"

ACCENTS = {
    "cpu": (0, 240, 255),
    "gpu": (168, 85, 247),
    "ram": (16, 185, 129),
    "disk": (245, 158, 11),
}
CARDS = [("cpu", "CPU"), ("gpu", "GPU"), ("ram", "RAM"), ("disk", "DISK")]
KEYS = [k for k, _ in CARDS]
SECTION_TITLES = {"cpu": "CPU SECTION", "gpu": "GPU SECTION", "ram": "RAM SECTION", "disk": "DISK SECTION"}
SECTION_TAGS = {"cpu": "PKG SENSORS", "gpu": "VRAM ACCESS", "ram": "CACHE ARRAY", "disk": "STORAGE I/O"}
RGB_OF = {"cpu": (0, 240, 255), "gpu": (168, 85, 247), "ram": (16, 185, 129), "disk": (245, 158, 11)}

# layout (logical px @96dpi)
PANEL = (4, 4, W - 4, H - 4)
TITLE_Y = 22
STATUS_Y = 46
PILL_Y0, PILL_H = 62, 24
PILL_W = 130
PILL_GAP = 7
PILL_X0 = 16
PILL_X1 = PILL_X0 + PILL_W + PILL_GAP
PILL_RADIUS = 8
CARDS_Y0 = 96
CARD_X0, CARD_X1 = 10, W - 10
CARD_H = 166
CARD_GAP = 6
HS = 18
TAB_TOP = 84
TAB_BOT = 95
RING_CX = CARD_X0 + 50
RING_CY_OFF = 108
GX0, GX1 = CARD_X0 + 98, CARD_X1 - 6
SPEC_Y = 35
MICRO_Y = 150
DISK_SPEC_Y = 31
DISK_RW_Y = 46
BOX_Y0, BOX_Y1 = 47, 69
GRAPH_OFF = {"cpu": (76, 136), "gpu": (48, 136), "ram": (48, 136), "disk": (56, 136)}
BIG_PCT_X = CARD_X0 + 10
BIG_PCT_BASE = 57
FOOTER_Y = 795
CLOSE_X, CLOSE_Y, CLOSE_D = W - 43, 10, 19
OSC_W = 64

FONTS_DIR = r"C:\Windows\Fonts"


def card_y0(i):
    return CARDS_Y0 + i * (CARD_H + CARD_GAP)


def graph_rect(i, key):
    y0 = card_y0(i)
    a, b = GRAPH_OFF[key]
    return GX0, y0 + a, GX1, y0 + b


def mix(a, b, t):
    t = max(0.0, min(1.0, t))
    return tuple(int(round(a[i] + (b[i] - a[i]) * t)) for i in range(3))


def clamp(v, lo, hi):
    return lo if v < lo else hi if v > hi else v


def rgba(c, a=255):
    return (int(c[0]), int(c[1]), int(c[2]), int(clamp(a, 0, 255)))


def hexc(c):
    return "#%02x%02x%02x" % (int(c[0]), int(c[1]), int(c[2]))


ACCENT_TINT = {k: mix(v, WHITE, 0.42) for k, v in ACCENTS.items()}


def chamfer_pts(x0, y0, x1, y1, tl=0, tr=0, br=0, bl=0):
    return [
        (x0 + tl, y0), (x1 - tr, y0), (x1, y0 + tr), (x1, y1 - br),
        (x1 - br, y1), (x0 + bl, y1), (x0, y1 - bl), (x0, y0 + tl),
    ]


def pf(name, size, variation=None):
    try:
        f = ImageFont.truetype(os.path.join(FONTS_DIR, name), size)
        if variation:
            try:
                f.set_variation_by_name(variation)
            except Exception:
                pass
        return f
    except Exception:
        return ImageFont.load_default()


P_TITLE = pf("consolab.ttf", 24)
P_PILL = pf("consolab.ttf", 18)
P_NUM = pf("bahnschrift.ttf", 76, "SemiBold")
P_PCT = pf("bahnschrift.ttf", 42, "SemiBold")
P_RNUM = pf("bahnschrift.ttf", 40, "SemiBold")
P_RPCT = pf("bahnschrift.ttf", 24, "SemiBold")
P_TINY = pf("consolab.ttf", 14)

# ------------------------------------------------------------------ PIL helpers


def _vgrad(w, h, stops, alpha=255):
    img = Image.new("RGBA", (max(1, w), max(1, h)))
    d = ImageDraw.Draw(img)
    for y in range(max(1, h)):
        t = y / max(1, h - 1)
        r = g = b = 0
        for i in range(len(stops) - 1):
            t0, c0 = stops[i]
            t1, c1 = stops[i + 1]
            if t0 <= t <= t1:
                k = (t - t0) / max(1e-9, t1 - t0)
                r, g, b = (int(round(c0[j] + (c1[j] - c0[j]) * k)) for j in range(3))
                break
        d.line([(0, y), (w, y)], fill=(r, g, b, alpha))
    return img


def _hgrad(w, h, c0, c1, a0=255, a1=255):
    img = Image.new("RGBA", (max(1, w), max(1, h)))
    d = ImageDraw.Draw(img)
    for x in range(max(1, w)):
        t = x / max(1, w - 1)
        c = mix(c0, c1, t)
        d.line([(x, 0), (x, h)], fill=(c[0], c[1], c[2], int(round(a0 + (a1 - a0) * t))))
    return img


def _radial(diameter, rgb, peak=255, power=2.0):
    size = max(8, int(diameter))
    small = 40
    g = Image.new("L", (small, small), 0)
    p = g.load()
    c = (small - 1) / 2.0
    for y in range(small):
        for x in range(small):
            dist = math.hypot(x - c, y - c) / c
            v = max(0.0, 1.0 - dist)
            p[x, y] = int(round(peak * (v ** power)))
    g = g.resize((size, size), Image.LANCZOS)
    img = Image.new("RGBA", (size, size), rgb + (0,))
    img.putalpha(g)
    return img


def _paste_at(dst, src, cx, cy):
    bx = int(round(cx - src.width / 2.0))
    by = int(round(cy - src.height / 2.0))
    sx0 = max(0, -bx)
    sy0 = max(0, -by)
    sx1 = min(src.width, dst.width - bx)
    sy1 = min(src.height, dst.height - by)
    if sx1 <= sx0 or sy1 <= sy0:
        return
    dst.alpha_composite(src.crop((sx0, sy0, sx1, sy1)), dest=(bx + sx0, by + sy0))


def _arc_l(d, cx, cy, r, width, a0, a1, fill):
    """Arc helper; coordinates in logical px (scaled by S)."""
    if a1 <= a0:
        return
    d.arc([(cx - r) * S, (cy - r) * S, (cx + r) * S, (cy + r) * S], a0, a1,
          fill=fill, width=max(1, int(round(width * S))))


def _pt(d, cx, cy, col, a=255):
    d.ellipse([(cx - 1.1) * S, (cy - 1.1) * S, (cx + 1.1) * S, (cy + 1.1) * S], fill=rgba(col, a))


def _line_l(d, pts, col, width=1.0, alpha=200, glow=None, closed=False):
    P = [(x * S, y * S) for x, y in pts]
    if closed:
        P = P + [P[0]]
    w2 = max(1, int(round(width * S)))
    if glow is not None:
        d.line(P, fill=rgba(glow, 28), width=w2 + int(round(4.6 * S)), joint="curve")
        d.line(P, fill=rgba(glow, 42), width=w2 + int(round(2.2 * S)), joint="curve")
    d.line(P, fill=rgba(col, alpha), width=w2, joint="curve")


def _rrect_pts(x0, y0, x1, y1, r, step=0.55):
    pts = []
    r = max(0.0, min(r, (x1 - x0) / 2.0, (y1 - y0) / 2.0))

    def line(ax, ay, bx, by):
        n = max(1, int(math.hypot(bx - ax, by - ay) / step))
        for i in range(n):
            t = i / float(n)
            pts.append((ax + (bx - ax) * t, ay + (by - ay) * t))

    def arc(cx, cy, a0, a1):
        if r <= 0.05:
            return
        n = max(2, int(abs(a1 - a0) / 180.0 * math.pi * r / step))
        for i in range(n):
            a = math.radians(a0 + (a1 - a0) * i / float(n))
            pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))

    line(x0 + r, y0, x1 - r, y0)
    arc(x1 - r, y0 + r, -90, 0)
    line(x1, y0 + r, x1, y1 - r)
    arc(x1 - r, y1 - r, 0, 90)
    line(x1 - r, y1, x0 + r, y1)
    arc(x0 + r, y1 - r, 90, 180)
    line(x0, y1 - r, x0, y0 + r)
    arc(x0 + r, y0 + r, 180, 270)
    return pts


def _dashed_path(dd, pts, col, width, dash=2.0, gap=1.5, closed=True):
    k = max(1, int(round(width * S)))
    period = dash + gap
    seq = list(pts) + ([pts[0]] if closed else [])
    acc = 0.0
    for (ax, ay), (bx, by) in zip(seq, seq[1:]):
        seg = math.hypot(bx - ax, by - ay)
        if seg <= 1e-6:
            continue
        t = 0.0
        while t < seg:
            ph = (acc + t) % period
            if ph < dash:
                run = min(dash - ph, seg - t)
                xa = ax + (bx - ax) * t / seg
                ya = ay + (by - ay) * t / seg
                xb = ax + (bx - ax) * (t + run) / seg
                yb = ay + (by - ay) * (t + run) / seg
                dd.line([(xa * S, ya * S), (xb * S, yb * S)], fill=col, width=k)
                t += run
            else:
                t += min(period - ph, seg - t)
        acc += seg


def box_rects(y0, n):
    area = float(GX1 - GX0)
    n = max(1, int(n))
    gap = 5.0 if n <= 8 else (3.0 if n <= 12 else 2.0)
    bw = (area - (n - 1) * gap) / n
    return [(GX0 + k * (bw + gap), y0 + BOX_Y0, GX0 + k * (bw + gap) + bw, y0 + BOX_Y1) for k in range(n)]


def box_cells(bx0, by0, bx1, by1, n):
    cols = 4 if n <= 8 else (3 if n <= 16 else 2)
    rows = 3 if n <= 8 else 2
    pad = 2.6
    gap = 1.3
    cw = (bx1 - bx0 - 2 * pad - (cols - 1) * gap) / cols
    ch = (by1 - by0 - 2 * pad - (rows - 1) * gap) / rows
    cells = []
    for r in range(rows):
        for c in range(cols):
            x = bx0 + pad + c * (cw + gap)
            y = by1 - pad - (r + 1) * ch - r * gap
            cells.append((x, y, x + cw, y + ch))
    return cells, cols, rows


def card_path(y0, tag_w):
    """Closed chamfered card outline incl. section tab, trace riser and label notch."""
    x0, x1 = CARD_X0, CARD_X1
    y1 = y0 + CARD_H
    lx = x1 - 13 - tag_w
    dot_x = lx - 6.0
    rise2_x = dot_x - 22.0
    rise1_x = rise2_x - 11.0
    return [
        (x0, y0), (x0 + TAB_TOP, y0), (x0 + TAB_BOT, y0 + HS), (rise1_x, y0 + HS),
        (rise2_x, y0 + 9.0), (dot_x, y0 + 9.0), (dot_x, y0 + HS), (lx - 4.0, y0 + HS),
        (lx - 4.0, y0 + 9.0), (x1 - 12, y0 + 9.0), (x1, y0 + 21.0), (x1, y1 - 12),
        (x1 - 12, y1), (x0 + 12, y1), (x0, y1 - 12),
    ]


def _orbit_pts(cx, cy, rx, ry, rot_deg, n=72, a0=0.0, a1=360.0):
    rot = math.radians(rot_deg)
    cr, sr = math.cos(rot), math.sin(rot)
    out = []
    for k in range(n + 1):
        t = math.radians(a0 + (a1 - a0) * k / float(n))
        ex, ey = rx * math.cos(t), ry * math.sin(t)
        out.append((cx + ex * cr - ey * sr, cy + ex * sr + ey * cr))
    return out


def draw_ring_static(dd, key, cx, cy, acc):
    lw = max(1, int(round(1.0 * S)))

    def ticks(r0, r1, n, major_every, a_minor, a_major, w=1.1, r_big0=None, r_big1=None):
        for k in range(n):
            a = math.radians(-90 + k * 360.0 / n)
            major = major_every and k % major_every == 0
            ra, rb = ((r_big0, r_big1) if (major and r_big0 is not None) else ((r0, r1) if major else (r0 + 0.8, r1 - 0.5)))
            dd.line([((cx + ra * math.cos(a)) * S, (cy + ra * math.sin(a)) * S),
                     ((cx + rb * math.cos(a)) * S, (cy + rb * math.sin(a)) * S)],
                    fill=rgba(acc, a_major if major else a_minor), width=max(1, int(round((w + 0.4 if major else w) * S))))

    if key == "cpu":
        for k in range(24):
            a0 = -90 + k * 15 + 1.5
            _arc_l(dd, cx, cy, 30.0, 7.0, a0, a0 + 12.0, rgba(acc, 36))
        ticks(36.0, 38.4, 24, 3, 80, 170)
        _arc_l(dd, cx, cy, 41.5, 1.0, -78, -24, rgba(acc, 95))
        _arc_l(dd, cx, cy, 41.5, 1.0, 24, 78, rgba(acc, 95))
        dd.ellipse([(cx - 22.5) * S, (cy - 22.5) * S, (cx + 22.5) * S, (cy + 22.5) * S], fill=(8, 14, 25, 255))
        _arc_l(dd, cx, cy, 22.5, 1.3, 0, 359.9, rgba(acc, 90))
        _dashed_path(dd, _rrect_pts(cx - 18.4, cy - 18.4, cx + 18.4, cy + 18.4, 18.4, 0.5), rgba(acc, 46), 1.0, 1.7, 1.8)
    elif key == "gpu":
        _arc_l(dd, cx, cy, 31.5, 1.2, 0, 359.9, rgba(acc, 110))
        _arc_l(dd, cx, cy, 26.0, 1.0, 0, 359.9, rgba(acc, 70))
        _dashed_path(dd, _rrect_pts(cx - 20.0, cy - 20.0, cx + 20.0, cy + 20.0, 20.0, 0.5), rgba(acc, 48), 1.0, 1.5, 1.9)
        for k in range(12):
            a = math.radians(-90 + k * 30.0)
            dd.line([((cx + 32.2 * math.cos(a)) * S, (cy + 32.2 * math.sin(a)) * S),
                     ((cx + 35.6 * math.cos(a)) * S, (cy + 35.6 * math.sin(a)) * S)],
                    fill=rgba(acc, 150 if k % 3 == 0 else 70), width=max(1, int(round(1.1 * S))))
        dd.ellipse([(cx - 11.5) * S, (cy - 11.5) * S, (cx + 11.5) * S, (cy + 11.5) * S], fill=(9, 13, 26, 255))
        _arc_l(dd, cx, cy, 11.5, 1.1, 0, 359.9, rgba(acc, 110))
        p2 = _orbit_pts(cx, cy, 41.0, 12.0, 38.0, 64)
        _dashed_path(dd, p2, rgba(acc, 80), 1.0, 2.2, 1.8)
        p1 = _orbit_pts(cx, cy, 42.5, 14.5, -27.0, 80)
        dd.line([(x * S, y * S) for x, y in p1], fill=rgba(acc, 165), width=max(1, int(round(1.35 * S))), joint="curve")
    elif key == "ram":
        for k in range(24):
            a0 = -90 + k * 15 + 1.5
            _arc_l(dd, cx, cy, 34.0, 6.5, a0, a0 + 12.0, rgba(acc, 36))
        _arc_l(dd, cx, cy, 27.5, 1.2, 0, 359.9, rgba(acc, 80))
        for k in range(36):
            a0 = -90 + k * 10 + 1.2
            _arc_l(dd, cx, cy, 22.5, 4.0, a0, a0 + 7.6, rgba(acc, 36))
        _arc_l(dd, cx, cy, 17.5, 1.0, 0, 359.9, rgba(acc, 65))
        dd.ellipse([(cx - 14.5) * S, (cy - 14.5) * S, (cx + 14.5) * S, (cy + 14.5) * S], fill=(8, 14, 25, 255))
        _arc_l(dd, cx, cy, 14.5, 1.1, 0, 359.9, rgba(acc, 75))
        _dashed_path(dd, _rrect_pts(cx - 11.0, cy - 11.0, cx + 11.0, cy + 11.0, 11.0, 0.5), rgba(acc, 40), 1.0, 1.5, 1.7)
    else:
        for k in range(60):
            major = k % 5 == 0
            a = math.radians(-90 + k * 6.0)
            ra, rb = (35.6, 39.9) if major else (37.2, 39.9)
            dd.line([((cx + ra * math.cos(a)) * S, (cy + ra * math.sin(a)) * S),
                     ((cx + rb * math.cos(a)) * S, (cy + rb * math.sin(a)) * S)],
                    fill=rgba(acc, 170 if major else 78), width=max(1, int(round((1.6 if major else 1.1) * S))))
        for k in range(36):
            a0 = -90 + k * 10 + 1.4
            _arc_l(dd, cx, cy, 30.0, 5.0, a0, a0 + 7.8, rgba(acc, 38))
        _arc_l(dd, cx, cy, 24.2, 1.2, 0, 359.9, rgba(acc, 85))
        dd.ellipse([(cx - 21.3) * S, (cy - 21.3) * S, (cx + 21.3) * S, (cy + 21.3) * S], fill=(8, 14, 25, 255))
        _arc_l(dd, cx, cy, 21.3, 1.3, 0, 359.9, rgba(acc, 100))
        for txt, ang, rad in (("MAX", -40.0, 45.5), ("0", 140.0, 45.5)):
            a = math.radians(ang)
            dd.text(((cx + rad * math.cos(a)) * S, (cy + rad * math.sin(a)) * S), txt, font=P_TINY,
                    fill=rgba(acc, 200), anchor="mm")


def build_static(layout):
    w2, h2 = W * S, H * S
    cv = Image.new("RGBA", (w2, h2), (0, 0, 0, 0))
    px0, py0, px1, py1 = PANEL
    ppts = [(x * S, y * S) for x, y in chamfer_pts(px0, py0, px1, py1, 8, 18, 10, 16)]
    panel_mask = Image.new("L", (w2, h2), 0)
    ImageDraw.Draw(panel_mask).polygon(ppts, fill=255)

    # soft outer glow behind the panel
    glow = Image.new("RGBA", (w2, h2), (0, 0, 0, 0))
    ImageDraw.Draw(glow).line(ppts + [ppts[0]], fill=(36, 140, 220, 115), width=3 * S, joint="curve")
    cv.alpha_composite(glow.filter(ImageFilter.GaussianBlur(2.4 * S)))

    inner = Image.new("RGBA", (w2, h2), (0, 0, 0, 0))
    fill = _vgrad(w2, h2, [(0.0, (12, 22, 37)), (0.32, (9, 16, 29)), (0.70, (7, 13, 24)), (1.0, (5, 10, 19))])
    fill.putalpha(panel_mask)
    inner.alpha_composite(fill)
    _paste_at(inner, _radial(300 * S, (0, 160, 220), peak=24, power=2.6), 50 * S, 4 * S)
    _paste_at(inner, _radial(280 * S, (130, 65, 220), peak=16, power=2.6), (W - 20) * S, (H - 30) * S)

    tag_w = layout["tag_w"]
    lw = max(1, int(round(1.0 * S)))

    # card glass fills (chamfered, with tab + trace notch)
    for i, key in enumerate(KEYS):
        y0 = card_y0(i)
        acc = ACCENTS[key]
        pts = card_path(y0, tag_w)
        cpath = [(x * S, y * S) for x, y in pts]
        cmask = Image.new("L", (w2, h2), 0)
        ImageDraw.Draw(cmask).polygon(cpath, fill=255)
        card = _vgrad(w2, h2, [(0.0, mix((15, 25, 42), acc, 0.07)), (0.45, (11, 19, 33)), (1.0, (8, 14, 25))])
        cg = Image.new("RGBA", (w2, h2), (0, 0, 0, 0))
        _paste_at(cg, _radial(150 * S, acc, peak=30, power=2.6), (CARD_X0 + 42) * S, (y0 + 30) * S)
        _paste_at(cg, _radial(150 * S, acc, peak=12, power=2.4), (CARD_X1 - 24) * S, (y0 + CARD_H - 22) * S)
        cg.putalpha(ImageChops.multiply(cg.getchannel("A"), cmask))
        card.putalpha(cmask)
        inner.alpha_composite(card)
        inner.alpha_composite(cg)

    # subtle hex micro-pattern across the whole panel
    hexl = Image.new("RGBA", (w2, h2), (0, 0, 0, 0))
    hd = ImageDraw.Draw(hexl)
    R = 17.0
    dx = math.sqrt(3.0) * R
    dy = 1.5 * R
    row = 0
    y = -R * 0.6
    while y < H + R:
        x = -dx + (dx / 2.0 if (row % 2) else 0.0)
        while x < W + dx:
            hp = [((x + R * math.cos(math.radians(60 * k + 30))) * S,
                   (y + R * math.sin(math.radians(60 * k + 30))) * S) for k in range(6)]
            hd.line(hp + [hp[0]], fill=(120, 178, 240, 12), width=max(1, int(round(1.0 * S))), joint="curve")
            x += dx
        y += dy
        row += 1
    inner.alpha_composite(hexl)

    # details layer: title, icons, borders, grids, static rings, tabs
    det = Image.new("RGBA", (w2, h2), (0, 0, 0, 0))
    dd = ImageDraw.Draw(det)

    # warning / tech triangle icon
    tx, ty = 20.0, TITLE_Y
    tri = [(tx, ty - 6.4), (tx + 6.9, ty + 5.6), (tx - 6.9, ty + 5.6)]
    dd.line([(x * S, y * S) for x, y in tri + [tri[0]]], fill=(150, 234, 250, 245),
            width=max(1, int(round(1.5 * S))), joint="curve")
    dd.line([(tx * S, (ty - 2.2) * S), (tx * S, (ty + 1.8) * S)], fill=(150, 234, 250, 250),
            width=max(1, int(round(1.5 * S))))
    dd.ellipse([(tx - 0.85) * S, (ty + 3.0) * S, (tx + 0.85) * S, (ty + 4.7) * S], fill=(150, 234, 250, 250))

    # tracked title (PIL for letter-spacing)
    xt = 30.0 * S
    yt = TITLE_Y * S
    track = 1.5
    for text, col in (("TELEMETRY_OS", (180, 242, 253)), (" // ", (104, 124, 154)),
                      ("HARDWARE CORE", (232, 240, 252)), (" v9.2", (255, 206, 112))):
        for ch in text:
            dd.text((xt, yt), ch, font=P_TITLE, fill=rgba(col, 255), anchor="lm")
            xt += P_TITLE.getlength(ch) + track

    # status dot + separators + lightning bolt
    _paste_at(det, _radial(22 * S, (52, 211, 153), peak=150, power=2.2), 19 * S, STATUS_Y * S)
    dd.ellipse([(19 - 3.0) * S, (STATUS_Y - 3.0) * S, (19 + 3.0) * S, (STATUS_Y + 3.0) * S], fill=(132, 250, 200, 255))
    for sx in (layout["sep1_x"], layout["sep2_x"]):
        dd.line([(sx * S, (STATUS_Y - 8) * S), (sx * S, (STATUS_Y + 8) * S)], fill=(92, 110, 140, 150), width=lw)
    bx, by = layout["bolt_x"], STATUS_Y
    _paste_at(det, _radial(28 * S, (255, 180, 60), peak=64, power=2.2), bx * S, by * S)
    bolt = [(bx + 1.2, by - 6.4), (bx - 3.1, by + 0.8), (bx - 0.2, by + 0.8),
            (bx - 1.8, by + 6.4), (bx + 3.2, by - 1.0), (bx + 0.4, by - 1.0)]
    dd.polygon([(x_ * S, y_ * S) for x_, y_ in bolt], fill=(255, 198, 96, 248))

    # cards: borders, tabs, accents, graphs, rings, core boxes
    for i, key in enumerate(KEYS):
        y0 = card_y0(i)
        y1 = y0 + CARD_H
        acc = ACCENTS[key]
        bright = mix(acc, WHITE, 0.30)
        pts = card_path(y0, tag_w)
        P = [(x * S, y * S) for x, y in pts]
        dd.line(P + [P[0]], fill=rgba(acc, 102), width=lw, joint="curve")

        # tab fill (horizontal gradient) with light top edge / dark lower edge
        tabw, tabh = int(round(TAB_BOT * S)), int(round(HS * S))
        tab = Image.new("RGBA", (tabw, tabh), (0, 0, 0, 0))
        tab.alpha_composite(_hgrad(tabw, tabh, mix(acc, WHITE, 0.36), mix(acc, (14, 22, 36), 0.40)))
        tab.alpha_composite(_vgrad(tabw, tabh, [(0.0, (255, 255, 255)), (0.42, (255, 255, 255)), (1.0, (0, 0, 0))],
                                   alpha=0))
        tmask = Image.new("L", (tabw, tabh), 0)
        ImageDraw.Draw(tmask).polygon([((x - CARD_X0) * S, (y - y0) * S) for x, y in pts[:4]], fill=255)
        tab.putalpha(ImageChops.multiply(tab.getchannel("A"), tmask))
        det.alpha_composite(tab, dest=(CARD_X0 * S, y0 * S))

        # header trace: bright line after tab, slanted bars, fading streak, riser + dot
        lx = CARD_X1 - 13 - tag_w
        dot_x = lx - 6.0
        rise2_x = dot_x - 22.0
        rise1_x = rise2_x - 11.0
        dd.line([((CARD_X0 + TAB_BOT) * S, (y0 + HS) * S), (rise1_x * S, (y0 + HS) * S)],
                fill=rgba(acc, 150), width=max(1, int(round(1.25 * S))))
        dd.line([(rise1_x * S, (y0 + HS) * S), (rise2_x * S, (y0 + 9) * S)],
                fill=rgba(acc, 170), width=max(1, int(round(1.25 * S))))
        dd.line([(rise2_x * S, (y0 + 9) * S), (dot_x * S, (y0 + 9) * S)],
                fill=rgba(bright, 210), width=max(1, int(round(1.3 * S))))
        dd.ellipse([(dot_x - 2.1) * S, (y0 + 9 - 2.1) * S, (dot_x + 2.1) * S, (y0 + 9 + 2.1) * S],
                   fill=rgba(mix(acc, WHITE, 0.45), 250))
        bar_x = CARD_X0 + TAB_BOT + 11.0
        for k, a_ in enumerate((236, 168, 102)):
            bxx = bar_x + k * 11.0
            dd.polygon([(bxx * S, (y0 + 15.4) * S), ((bxx + 4.6) * S, (y0 + 4.0) * S),
                        ((bxx + 9.2) * S, (y0 + 4.0) * S), ((bxx + 4.6) * S, (y0 + 15.4) * S)],
                       fill=rgba(mix(acc, WHITE, 0.18), a_))
        sx0 = bar_x + 3 * 11.0 + 5.0
        sx1 = rise1_x - 10.0
        if sx1 > sx0 + 10.0:
            sw = int(round((sx1 - sx0) * S))
            sh = int(round(9.0 * S))
            det.alpha_composite(_hgrad(sw, sh, acc, acc, 92, 0), dest=(int(round(sx0 * S)), int(round((y0 + 5.8) * S))))

        # bright left bar + bottom-left bracket + top-right chamfer highlight
        dd.line([(CARD_X0 * S, (y0 + 2) * S), (CARD_X0 * S, (y0 + 60) * S)], fill=rgba(acc, 62),
                width=max(1, int(round(4.4 * S))))
        dd.line([(CARD_X0 * S, (y0 + 2) * S), (CARD_X0 * S, (y0 + 60) * S)], fill=rgba(mix(acc, WHITE, 0.18), 242),
                width=max(1, int(round(2.0 * S))))
        blp = [(CARD_X0, y1 - 24), (CARD_X0, y1 - 12), (CARD_X0 + 12, y1), (CARD_X0 + 36, y1)]
        dd.line([(x * S, y * S) for x, y in blp], fill=rgba(acc, 62), width=max(1, int(round(4.6 * S))), joint="curve")
        dd.line([(x * S, y * S) for x, y in blp], fill=rgba(mix(acc, WHITE, 0.18), 242),
                width=max(1, int(round(2.0 * S))), joint="curve")
        dd.line([((CARD_X1 - 12) * S, (y0 + 9) * S), (CARD_X1 * S, (y0 + 21) * S)],
                fill=rgba(bright, 215), width=max(1, int(round(1.5 * S))))

        # graph frame + grid
        gx0, gy0, gx1, gy1 = graph_rect(i, key)
        dd.rectangle([gx0 * S, gy0 * S, gx1 * S, gy1 * S], fill=rgba(mix((8, 14, 25), acc, 0.05), 110),
                     outline=rgba(acc, 100), width=lw)
        for c in range(1, 8):
            xx = gx0 + (gx1 - gx0) * c / 8.0
            dd.line([(xx * S, (gy0 + 1) * S), (xx * S, (gy1 - 1) * S)], fill=rgba(acc, 17), width=2)
        for r in range(1, 4):
            yy = gy0 + (gy1 - gy0) * r / 4.0
            dd.line([((gx0 + 1) * S, yy * S), ((gx1 - 1) * S, yy * S)], fill=rgba(acc, 17), width=2)
        if key == "cpu":
            ym = (gy0 + gy1) / 2.0
            dd.line([((gx0 + 1) * S, ym * S), ((gx1 - 1) * S, ym * S)], fill=rgba(acc, 34), width=2)
        elif key == "disk":
            # thin data zero line near the bottom
            pass

        draw_ring_static(dd, key, RING_CX, y0 + RING_CY_OFF, acc)

        if key == "cpu":
            for (bx0, by0, bx1, by1) in box_rects(y0, layout["cores"]):
                rp = _rrect_pts(bx0, by0, bx1, by1, 3.2)
                dd.polygon([(x * S, y * S) for x, y in rp], fill=rgba(mix((11, 18, 31), acc, 0.10), 225))
                _dashed_path(dd, rp, rgba(acc, 175), 1.0, dash=2.1, gap=1.3)
                cells, cols, rows = box_cells(bx0, by0, bx1, by1, layout["cores"])
                for (cx0, cy0, cx1, cy1) in cells:
                    dd.rectangle([cx0 * S, cy0 * S, cx1 * S - 1, cy1 * S - 1], fill=rgba(acc, 22))

    inner.alpha_composite(det)
    inner.putalpha(ImageChops.multiply(inner.getchannel("A"), panel_mask))
    cv.alpha_composite(inner)

    # gradient technical border
    om = Image.new("L", (w2, h2), 0)
    ImageDraw.Draw(om).line(ppts + [ppts[0]], fill=255, width=max(1, int(round(1.25 * S))), joint="curve")
    bg = _vgrad(w2, h2, [(0.0, (142, 228, 250)), (0.3, (86, 132, 194)), (0.72, (48, 74, 120)), (1.0, (36, 54, 90))])
    bg.putalpha(om.point(lambda v: int(v * 0.84)))
    cv.alpha_composite(bg)

    hi = Image.new("RGBA", (w2, h2), (0, 0, 0, 0))
    hdraw = ImageDraw.Draw(hi)
    hw = max(1, int(round(1.3 * S)))
    hdraw.line([((px0 + 8) * S, py0 * S), ((px0 + 62) * S, py0 * S)], fill=(160, 240, 255, 240), width=hw)
    hdraw.line([((px1 - 34) * S, py0 * S), ((px1 - 18) * S, py0 * S)], fill=rgba(mix(ACCENTS["gpu"], WHITE, 0.3), 225), width=hw)
    hdraw.line([((px1 - 18) * S, py0 * S), (px1 * S, (py0 + 18) * S)], fill=rgba(mix(ACCENTS["gpu"], WHITE, 0.25), 220), width=hw)
    hdraw.line([(px0 * S, (py1 - 16) * S), ((px0 + 16) * S, py1 * S)], fill=(160, 240, 255, 225), width=hw)
    hdraw.line([((px0 + 16) * S, py1 * S), ((px0 + 70) * S, py1 * S)], fill=(120, 210, 250, 180), width=hw)
    cv.alpha_composite(hi)

    static = cv.reduce(2)
    key_bg = Image.new("RGBA", (W, H), KEY + (255,))
    return Image.alpha_composite(key_bg, static).convert("RGB")


# ------------------------------------------------------------------ small sprites
def _pill_sprite(kind, active):
    col = (16, 185, 129) if kind == "cam" else (245, 158, 11)
    w2, h2 = PILL_W * S, PILL_H * S
    im = Image.new("RGBA", (w2, h2), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    rad = int(round(PILL_RADIUS * S))
    box = [1.5 * S, 1.5 * S, w2 - 1.5 * S - 1, h2 - 1.5 * S - 1]
    if active:
        g = Image.new("RGBA", (w2, h2), (0, 0, 0, 0))
        ImageDraw.Draw(g).rounded_rectangle(box, radius=rad, outline=rgba(col, 215),
                                            width=int(round(1.8 * S)))
        im.alpha_composite(g.filter(ImageFilter.GaussianBlur(2.2 * S)))
    fill = mix((15, 22, 36), col, 0.20) if active else (16, 23, 37)
    border = rgba(col, 248) if active else (88, 104, 132, 105)
    d.rounded_rectangle(box, radius=rad, fill=rgba(fill, 250), outline=border,
                        width=max(1, int(round(1.0 * S))))
    text = ("CAM: " if kind == "cam" else "MIC: ") + ("ACTIVE" if active else "OFF")
    tcol = mix(col, WHITE, 0.60) if active else (122, 135, 158)
    icon_col = mix(col, WHITE, 0.36) if active else (104, 118, 142)
    tf = P_PILL
    track = 1.1
    tw = sum(tf.getlength(ch) + track for ch in text) - track
    dot_w, gap, iw = 6.0 * S, 3.6 * S, 12.0 * S
    total = dot_w + gap + iw + gap + tw
    x = (w2 - total) / 2.0
    cy = h2 / 2.0
    if active:
        dcx = x + dot_w / 2.0
        _paste_at(im, _radial(17 * S, col, peak=200, power=2.2), dcx, cy)
        rr = 3.0 * S
        d.ellipse([dcx - rr, cy - rr, dcx + rr, cy + rr], fill=rgba(mix(col, WHITE, 0.42), 255))
    else:
        rr = 2.4 * S
        d.ellipse([x, cy - rr, x + 2 * rr, cy + rr], fill=rgba((96, 108, 128), 225))
    ix = x + dot_w + gap
    iy = cy - 5.8 * S
    if kind == "cam":
        d.rounded_rectangle([ix + 0.5 * S, iy + 2.4 * S, ix + 11.3 * S, iy + 9.6 * S],
                            radius=int(round(1.7 * S)), fill=rgba(icon_col, 250))
        d.rounded_rectangle([ix + 3.3 * S, iy + 0.6 * S, ix + 8.3 * S, iy + 3.3 * S],
                            radius=int(round(1.0 * S)), fill=rgba(icon_col, 250))
        cx_, cy_ = ix + 5.9 * S, iy + 6.0 * S
        r1 = 2.5 * S
        d.ellipse([cx_ - r1, cy_ - r1, cx_ + r1, cy_ + r1], fill=rgba((9, 15, 24), 255))
        r2 = 1.2 * S
        d.ellipse([cx_ - r2, cy_ - r2, cx_ + r2, cy_ + r2], fill=rgba(icon_col, 255))
    else:
        d.rounded_rectangle([ix + 4.0 * S, iy + 0.0 * S, ix + 8.8 * S, iy + 6.8 * S],
                            radius=int(round(2.3 * S)), fill=rgba(icon_col, 250))
        d.arc([ix + 1.2 * S, iy + 2.4 * S, ix + 11.6 * S, iy + 10.4 * S], 0, 180,
              fill=rgba(icon_col, 250), width=max(1, int(round(1.6 * S))))
        d.line([(ix + 6.4 * S, iy + 9.0 * S), (ix + 6.4 * S, iy + 11.2 * S)],
               fill=rgba(icon_col, 250), width=max(1, int(round(1.6 * S))))
    tx = ix + iw + gap
    for ch in text:
        d.text((tx, cy + 0.4 * S), ch, font=tf, fill=rgba(tcol, 255), anchor="lm")
        tx += tf.getlength(ch) + track
    return im.reduce(2)


POP_W, POP_H = 184, 84


def make_popup_sprite(hover, on):
    w2, h2 = POP_W * S, POP_H * S
    cv = Image.new("RGBA", (w2, h2), (0, 0, 0, 0))
    ppts = [(x * S, y * S) for x, y in chamfer_pts(3, 3, POP_W - 3, POP_H - 3, 4, 10, 4, 10)]
    pm = Image.new("L", (w2, h2), 0)
    ImageDraw.Draw(pm).polygon(ppts, fill=255)
    g = _vgrad(w2, h2, [(0.0, (22, 31, 50)), (1.0, (10, 15, 26))])
    g.putalpha(pm)
    cv.alpha_composite(g)
    d = ImageDraw.Draw(cv)
    d.line(ppts + [ppts[0]], fill=(0, 225, 245, 160), width=max(1, int(round(1.0 * S))), joint="curve")
    d.line([((POP_W - 13) * S, 3 * S), ((POP_W - 3) * S, 13 * S)], fill=(170, 235, 250, 230), width=S)
    d.line([(3 * S, (POP_H - 13) * S), (13 * S, (POP_H - 3) * S)], fill=(170, 235, 250, 230), width=S)
    if hover == 0:
        d.rounded_rectangle([8 * S, 9 * S, (POP_W - 8) * S - 1, 39 * S], radius=5 * S, fill=(0, 225, 245, 24))
    elif hover == 1:
        d.rounded_rectangle([8 * S, 45 * S, (POP_W - 8) * S - 1, 75 * S], radius=5 * S, fill=(255, 90, 90, 42))
    f = pf("consolab.ttf", 21)
    d.text((16 * S, 24 * S), "Always on top", font=f, fill=(232, 239, 250, 255), anchor="lm")
    d.text((16 * S, 60 * S), "Exit", font=f, fill=(255, 140, 140, 255) if hover == 1 else (232, 239, 250, 255), anchor="lm")
    px0, px1, py0, py1 = 148 * S, 176 * S, 17 * S, 31 * S
    if on:
        d.rounded_rectangle([px0, py0, px1, py1], radius=7 * S, fill=(0, 205, 230, 255))
        kx, kc = 168 * S, (8, 16, 26, 255)
    else:
        d.rounded_rectangle([px0, py0, px1, py1], radius=7 * S, fill=(42, 54, 80, 255))
        kx, kc = 156 * S, (150, 164, 188, 255)
    kr = 5 * S
    d.ellipse([kx - kr, 24 * S - kr, kx + kr, 24 * S + kr], fill=kc)
    return cv.reduce(2)


def make_close_sprite(hover):
    d = CLOSE_D * S
    img = Image.new("RGBA", (d, d), (0, 0, 0, 0))
    dr = ImageDraw.Draw(img)
    if hover:
        bg, border, col = (62, 30, 38, 250), (255, 120, 120, 190), (255, 225, 225, 255)
    else:
        bg, border, col = (20, 29, 46, 238), (0, 225, 245, 90), (150, 172, 196, 255)
    dr.ellipse([1, 1, d - 2, d - 2], fill=bg, outline=border, width=max(1, S))
    c = (d - 1) / 2.0
    r = 4.0 * S
    wdt = max(2, int(round(1.6 * S)))
    dr.line([(c - r, c - r), (c + r, c + r)], fill=col, width=wdt)
    dr.line([(c - r, c + r), (c + r, c - r)], fill=col, width=wdt)
    return img.reduce(2)


# ------------------------------------------------------------------ tooltip
TIP_W, TIP_H = 256, 110
TIP_TITLES = {"cpu": "CPU LOAD", "gpu": "GPU VRAM", "ram": "RAM USAGE", "disk": "DISK I/O"}
TIP_ROWS_Y = (48, 68, 88)


def build_tooltip_bg(key):
    acc = ACCENTS[key]
    tint = mix(acc, WHITE, 0.38)
    w2, h2 = TIP_W * S, TIP_H * S
    img = Image.new("RGBA", (w2, h2), (0, 0, 0, 0))
    ppts = [(x * S, y * S) for x, y in chamfer_pts(2, 2, TIP_W - 2, TIP_H - 2, 4, 10, 4, 10)]
    pm = Image.new("L", (w2, h2), 0)
    ImageDraw.Draw(pm).polygon(ppts, fill=255)
    g = _vgrad(w2, h2, [(0.0, mix((16, 23, 37), acc, 0.08)), (1.0, (7, 11, 19))])
    g.putalpha(pm)
    img.alpha_composite(g)
    _paste_at(img, _radial(180 * S, acc, peak=24, power=2.5), 30 * S, 4 * S)
    det = Image.new("RGBA", (w2, h2), (0, 0, 0, 0))
    dd = ImageDraw.Draw(det)
    dd.line(ppts + [ppts[0]], fill=rgba(acc, 190), width=max(1, int(round(1.1 * S))), joint="curve")
    dd.line([((TIP_W - 12) * S, 2 * S), ((TIP_W - 2) * S, 12 * S)], fill=rgba(tint, 230), width=max(1, int(round(1.4 * S))))
    dd.line([(2 * S, (TIP_H - 12) * S), (12 * S, (TIP_H - 2) * S)], fill=rgba(tint, 230), width=max(1, int(round(1.4 * S))))
    tf = pf("consolab.ttf", 17)
    x = 12.0 * S
    y = 17.0 * S
    for text, col in (("TOP PROCESSES // ", (138, 156, 182)), (TIP_TITLES[key], tint)):
        for ch in text:
            dd.text((x, y), ch, font=tf, fill=rgba(col, 255), anchor="lm")
            x += tf.getlength(ch) + 0.9
    dd.line([(10 * S, 30 * S), ((TIP_W - 10) * S, 30 * S)], fill=rgba(acc, 90), width=max(1, int(round(1.0 * S))))
    for sy in (58.0, 78.0):
        dd.line([(12 * S, sy * S), ((TIP_W - 12) * S, sy * S)], fill=(120, 145, 185, 24), width=2)
    img.alpha_composite(det)
    inner_mask = ImageChops.multiply(img.getchannel("A"), pm)
    img.putalpha(inner_mask)
    base = Image.new("RGBA", (w2, h2), KEY + (255,))
    base.alpha_composite(img)
    return base.reduce(2).convert("RGB")


import shutil
import sys
import zlib

# ------------------------------------------------------------------ hardware sensor service
# Installed builds read real CPU/GPU temperatures, clocks, fan and package power
# from the TelemetryOS Sensor Service (a LocalSystem Windows service).  The widget
# holds a lightweight named-pipe lease and reads a tiny JSON snapshot from
# ProgramData, so it never needs administrator rights (no UAC prompts).  Running
# from source (development) keeps a legacy elevated helper as a fallback.
_APP_DATA = os.path.join(os.environ.get("LOCALAPPDATA") or os.path.expanduser("~"), "TelemetryOS")
LEGACY_SENSOR_JSON = os.path.join(_APP_DATA, "sensors.json")
_PROGRAM_DATA = os.environ.get("PROGRAMDATA") or r"C:\ProgramData"
SERVICE_DATA_DIR = os.path.join(_PROGRAM_DATA, "TelemetryOS")
SERVICE_JSON = os.path.join(SERVICE_DATA_DIR, "sensors.json")
SENSOR_JSON = SERVICE_JSON
SERVICE_PIPE_NAME = r"\\.\pipe\TelemetryOS.Sensors.v1"
SENSOR_FILES = ("SystemMonitorSensors.exe", "LibreHardwareMonitorLib.dll", "HidSharp.dll", "System.CodeDom.dll")
SENSOR_MAX_AGE = 4.0
SENSOR_INTERVAL_MS = 700
_SENSOR_STATE = {"tried": False, "next_retry": 0.0, "service": False, "legacy": False, "tick": 0.0}
_SERVICE_PIPE = [None]
_SERVICE_PIPE_PING = [0.0]


def _read_json_snapshot(path):
    try:
        with open(path, "r", encoding="utf-8") as f:
            d = json.load(f)
        t = float(d.get("t", 0.0))
        age = time.time() - t
        if age < -5.0 or age > SENSOR_MAX_AGE:
            return None
        return d
    except Exception:
        return None


def read_sensor_helper():
    d = _read_json_snapshot(SERVICE_JSON)
    if d is not None:
        return d
    return _read_json_snapshot(LEGACY_SENSOR_JSON)


def _k32():
    k = getattr(_k32, "_dll", None)
    if k is None:
        k = ctypes.WinDLL("kernel32", use_last_error=True)
        k.CreateFileW.argtypes = [wt.LPCWSTR, wt.DWORD, wt.DWORD, ctypes.c_void_p, wt.DWORD, wt.DWORD, ctypes.c_void_p]
        k.CreateFileW.restype = ctypes.c_void_p
        k.WriteFile.argtypes = [ctypes.c_void_p, ctypes.c_void_p, wt.DWORD, ctypes.POINTER(wt.DWORD), ctypes.c_void_p]
        k.WriteFile.restype = wt.BOOL
        k.CloseHandle.argtypes = [ctypes.c_void_p]
        k.CloseHandle.restype = wt.BOOL
        _k32._dll = k
    return k


def _service_installed():
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\TelemetryOS") as k:
            winreg.QueryValueEx(k, "InstallDir")
            return True
    except OSError:
        return False


def _close_service_pipe():
    h = _SERVICE_PIPE[0]
    _SERVICE_PIPE[0] = None
    if h is not None:
        try:
            _k32().CloseHandle(h)
        except Exception:
            pass


def _connect_sensor_service():
    if _SERVICE_PIPE[0] is not None:
        return True
    try:
        k = _k32()
        h = k.CreateFileW(SERVICE_PIPE_NAME, 0x40000000, 0, None, 3, 0, None)
        if not h or h == 2 ** 64 - 1 or h == -1:
            return False
        _SERVICE_PIPE[0] = h
        _SERVICE_PIPE_PING[0] = time.time()
        return True
    except Exception:
        return False


def maintain_sensor_link():
    """Keep the named-pipe lease to the sensor service alive; reconnect if it restarts."""
    h = _SERVICE_PIPE[0]
    if h is not None:
        now = time.time()
        if now - _SERVICE_PIPE_PING[0] >= 1.5:
            _SERVICE_PIPE_PING[0] = now
            try:
                buf = ctypes.create_string_buffer(b"\0", 1)
                written = wt.DWORD(0)
                ok = _k32().WriteFile(h, buf, 1, ctypes.byref(written), None)
                if not ok:
                    _close_service_pipe()
            except Exception:
                _close_service_pipe()
        if _SERVICE_PIPE[0] is not None:
            return True
    if _SENSOR_STATE.get("legacy"):
        return False
    now = time.time()
    if now < _SENSOR_STATE.get("next_retry", 0.0):
        return False
    _SENSOR_STATE["next_retry"] = now + 3.0
    if _connect_sensor_service():
        _SENSOR_STATE["service"] = True
        return True
    return False


def ensure_sensor_helper():
    """Copy the bundled sensor helper + its libraries to %LOCALAPPDATA%/TelemetryOS/sensors."""
    src = None
    base_dir = getattr(sys, "_MEIPASS", None)
    if base_dir:
        src = os.path.join(base_dir, "sensors")
    if not src or not os.path.isdir(src):
        src = os.path.join(os.path.dirname(os.path.abspath(__file__)), "sensors")
    if not os.path.isdir(src):
        return None
    dst = os.path.join(_APP_DATA, "sensors")
    try:
        os.makedirs(dst, exist_ok=True)
        names = []
        try:
            for fn in sorted(os.listdir(src)):
                if fn.startswith("."):
                    continue
                if os.path.isfile(os.path.join(src, fn)):
                    names.append(fn)
        except Exception:
            names = []
        if not names:
            names = [fn for fn in SENSOR_FILES if os.path.isfile(os.path.join(src, fn))]
        if not names:
            return None
        stamp_parts = []
        for fn in names:
            fp = os.path.join(src, fn)
            try:
                with open(fp, "rb") as fh:
                    stamp_parts.append("%s:%d:%08x" % (fn, os.path.getsize(fp), zlib.crc32(fh.read()) & 0xffffffff))
            except Exception:
                pass
        stamp = "|".join(stamp_parts)
        marker = os.path.join(dst, ".ver")
        cur = ""
        try:
            with open(marker, "r", encoding="utf-8") as f:
                cur = f.read().strip()
        except Exception:
            pass
        need = (cur != stamp)
        # Remove stale files from older helper versions (e.g. old DLL set)
        if need:
            keep = set(n.lower() for n in names) | {".ver"}
            try:
                for fn in os.listdir(dst):
                    if fn.lower() not in keep and os.path.isfile(os.path.join(dst, fn)):
                        try:
                            os.remove(os.path.join(dst, fn))
                        except Exception:
                            pass
            except Exception:
                pass
        for fn in names:
            sp, dp = os.path.join(src, fn), os.path.join(dst, fn)
            if need or not os.path.isfile(dp) or os.path.getsize(dp) != os.path.getsize(sp):
                for attempt in range(3):
                    try:
                        shutil.copy2(sp, dp)
                        break
                    except Exception:
                        time.sleep(0.15)
        if need:
            try:
                with open(marker, "w", encoding="utf-8") as f:
                    f.write(stamp)
            except Exception:
                pass
        exe = os.path.join(dst, SENSOR_FILES[0])
        return exe if os.path.isfile(exe) else None
    except Exception:
        return None


def launch_sensor_helper(force=False):
    """Connect to the installed sensor service (no UAC). Development runs from source
    fall back to the legacy elevated helper; installed builds never prompt for UAC."""
    if _SENSOR_STATE["tried"] and not force:
        return False
    _SENSOR_STATE["tried"] = True
    if maintain_sensor_link():
        return True
    if _service_installed() or getattr(sys, "frozen", False):
        # The Windows service starts on its own; maintain_sensor_link() reconnects when ready.
        _SENSOR_STATE["service"] = True
        return False
    if not force and read_sensor_helper() is not None:
        return True
    exe = ensure_sensor_helper()
    if not exe:
        return False
    try:
        sh = ctypes.WinDLL("shell32", use_last_error=True)
        sh.ShellExecuteW.argtypes = [wt.HWND, wt.LPCWSTR, wt.LPCWSTR, wt.LPCWSTR, wt.LPCWSTR, ctypes.c_int]
        sh.ShellExecuteW.restype = ctypes.c_void_p
        args = '%d "%s" %d' % (SENSOR_INTERVAL_MS, LEGACY_SENSOR_JSON, os.getpid())
        r = sh.ShellExecuteW(None, "runas", exe, args, os.path.dirname(exe), 0)
        if r and int(r) > 32:
            _SENSOR_STATE["legacy"] = True
            return True
        return False
    except Exception:
        return False


# ------------------------------------------------------------------ PDH counters
class _COUNTERVALUE(ctypes.Structure):
    class _U(ctypes.Union):
        _fields_ = [("longValue", wt.LONG), ("doubleValue", ctypes.c_double),
                    ("largeValue", ctypes.c_longlong), ("WideStringValue", wt.LPWSTR)]
    _anonymous_ = ("u",)
    _fields_ = [("CStatus", wt.DWORD), ("u", _U)]


class _ITEM(ctypes.Structure):
    _fields_ = [("szName", wt.LPWSTR), ("FmtValue", _COUNTERVALUE)]


def _pdh_setup(pdh):
    pdh.PdhOpenQueryW.argtypes = [wt.LPCWSTR, ctypes.c_size_t, ctypes.POINTER(ctypes.c_void_p)]
    pdh.PdhAddEnglishCounterW.argtypes = [ctypes.c_void_p, wt.LPCWSTR, ctypes.c_size_t, ctypes.POINTER(ctypes.c_void_p)]
    pdh.PdhCollectQueryData.argtypes = [ctypes.c_void_p]
    pdh.PdhGetFormattedCounterValue.argtypes = [ctypes.c_void_p, wt.DWORD, ctypes.POINTER(wt.DWORD), ctypes.POINTER(_COUNTERVALUE)]
    pdh.PdhGetFormattedCounterArrayW.argtypes = [ctypes.c_void_p, wt.DWORD, ctypes.POINTER(wt.DWORD),
                                                 ctypes.POINTER(wt.DWORD), ctypes.c_void_p]
    pdh.PdhGetFormattedCounterArrayW.restype = wt.LONG
    pdh.PdhGetFormattedCounterValue.restype = wt.LONG


def _read_array(pdh, counter):
    if not counter:
        return []
    bs = wt.DWORD(0)
    cnt = wt.DWORD(0)
    pdh.PdhGetFormattedCounterArrayW(counter, 0x200, ctypes.byref(bs), ctypes.byref(cnt), None)
    if not bs.value:
        return []
    buf = (ctypes.c_byte * bs.value)()
    st = pdh.PdhGetFormattedCounterArrayW(counter, 0x200, ctypes.byref(bs), ctypes.byref(cnt), buf)
    if st != 0:
        return []
    arr = ctypes.cast(buf, ctypes.POINTER(_ITEM))
    out = []
    for i in range(cnt.value):
        item = arr[i]
        if item.FmtValue.CStatus == 0:
            out.append((item.szName or "", item.FmtValue.doubleValue))
    return out


def _pid_from_instance(name):
    if name.startswith("pid_"):
        try:
            return int(name.split("_", 2)[1])
        except Exception:
            return None
    return None


def _etype(name):
    return name.rsplit("engtype_", 1)[-1].lower() if "engtype_" in name else "other"


class AdlTemp:
    """Non-elevated real AMD GPU temperature (ATI ADL OverdriveN edge sensor)."""
    def __init__(self):
        self.lib = None
        self.ctx = None
        self.idx = -1
        try:
            lib = ctypes.WinDLL("atiadlxx.dll")
            MALLOC = ctypes.CFUNCTYPE(ctypes.c_void_p, ctypes.c_int)
            keep = []

            def _malloc(size):
                buf = ctypes.create_string_buffer(max(1, int(size)))
                keep.append(buf)
                return ctypes.cast(buf, ctypes.c_void_p)

            self._cb = MALLOC(_malloc)
            self._keep = keep
            ctx = ctypes.c_void_p()
            rc = lib.ADL2_Main_Control_Create(self._cb, 1, ctypes.byref(ctx))
            if rc == 0 and ctx.value:
                self.lib, self.ctx = lib, ctx
        except Exception:
            self.lib = None

    def sample(self):
        if self.lib is None or self.ctx is None:
            return None
        try:
            lib = self.lib
            for i in ([self.idx] if self.idx >= 0 else [0, 1, 2]):
                t = ctypes.c_int(0)
                rc = lib.ADL2_OverdriveN_Temperature_Get(self.ctx, i, 1, ctypes.byref(t))
                if rc == 0:
                    v = t.value / 1000.0
                    if 5.0 < v < 125.0:
                        self.idx = i
                        return v
            return None
        except Exception:
            return None


class GpuSampler:
    def __init__(self):
        self.ok = False
        self.ok_eng = False
        self.ok_mem = False
        self.ok_pm = False
        try:
            pdh = ctypes.WinDLL("pdh")
            _pdh_setup(pdh)
            self.pdh = pdh
            self.q = ctypes.c_void_p()
            if pdh.PdhOpenQueryW(None, 0, ctypes.byref(self.q)) != 0:
                raise OSError("PdhOpenQueryW failed")

            def add(path):
                c = ctypes.c_void_p()
                return c if pdh.PdhAddEnglishCounterW(self.q, path, 0, ctypes.byref(c)) == 0 else None

            self.c_eng = add(r"\GPU Engine(*)\Utilization Percentage")
            self.c_mem = add(r"\GPU Adapter Memory(*)\Dedicated Usage")
            self.c_pm = add(r"\GPU Process Memory(*)\Dedicated Usage")
            self.ok_eng = bool(self.c_eng)
            self.ok_mem = bool(self.c_mem)
            self.ok_pm = bool(self.c_pm)
            self.ok = self.ok_eng or self.ok_mem
            pdh.PdhCollectQueryData(self.q)
        except Exception:
            self.ok = False

    def sample(self):
        if not self.ok:
            return 0.0, 0.0, {}, {}
        self.pdh.PdhCollectQueryData(self.q)
        util = 0.0
        pid_util = {}
        if self.ok_eng:
            by_engine = {}
            by_pid = {}
            for name, val in _read_array(self.pdh, self.c_eng):
                et = _etype(name)
                if val <= 0:
                    continue
                by_engine[et] = by_engine.get(et, 0.0) + val
                pid = _pid_from_instance(name)
                if pid is not None:
                    d = by_pid.setdefault(pid, {})
                    d[et] = d.get(et, 0.0) + val
            util = max(by_engine.values(), default=0.0)
            pid_util = {pid: max(d.values()) for pid, d in by_pid.items()}
        vram = 0.0
        if self.ok_mem:
            vram = sum(max(v, 0.0) for _, v in _read_array(self.pdh, self.c_mem))
        pid_mem = {}
        if self.ok_pm:
            for name, val in _read_array(self.pdh, self.c_pm):
                pid = _pid_from_instance(name)
                if pid is not None and val > 0:
                    pid_mem[pid] = pid_mem.get(pid, 0.0) + val
        return clamp(util, 0.0, 100.0), vram, pid_util, pid_mem


def total_vram_bytes():
    try:
        base = r"SYSTEM\CurrentControlSet\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}"
        k = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, base)
        best = 0
        i = 0
        while True:
            try:
                sub = winreg.EnumKey(k, i)
                i += 1
            except OSError:
                break
            try:
                sk = winreg.OpenKey(k, sub)
                mem, _ = winreg.QueryValueEx(sk, "HardwareInformation.qwMemorySize")
                best = max(best, int(mem))
            except OSError:
                pass
        return best
    except Exception:
        return 0


class PdhAux:
    def __init__(self):
        self.ok = False
        try:
            pdh = ctypes.WinDLL("pdh")
            _pdh_setup(pdh)
            self.pdh = pdh
            self.q = ctypes.c_void_p()
            if pdh.PdhOpenQueryW(None, 0, ctypes.byref(self.q)) != 0:
                raise OSError("PdhOpenQueryW failed")

            def add(path):
                c = ctypes.c_void_p()
                return c if pdh.PdhAddEnglishCounterW(self.q, path, 0, ctypes.byref(c)) == 0 else None

            self.c_perf = add(r"\Processor Information(_Total)\% Processor Performance")
            self.c_standby = [add(r"\Memory\Standby Cache Normal Priority Bytes"),
                              add(r"\Memory\Standby Cache Reserve Bytes"),
                              add(r"\Memory\Standby Cache Core Bytes")]
            self.c_disk = add(r"\PhysicalDisk(*)\% Disk Time")
            self.c_io_rd = add(r"\Process(*)\IO Read Bytes/sec")
            self.c_io_wr = add(r"\Process(*)\IO Write Bytes/sec")
            self.c_pcpu = add(r"\Process(*)\% Processor Time")
            self.c_pws = add(r"\Process(*)\Working Set")
            pdh.PdhCollectQueryData(self.q)
            self.ok = True
        except Exception:
            self.ok = False

    def collect(self):
        if self.ok:
            self.pdh.PdhCollectQueryData(self.q)

    def single(self, c):
        if not c:
            return 0.0
        cv = _COUNTERVALUE()
        st = self.pdh.PdhGetFormattedCounterValue(c, 0x200, None, ctypes.byref(cv))
        if st == 0 and cv.CStatus == 0:
            return max(0.0, float(cv.doubleValue))
        return 0.0

    def perf(self):
        return self.single(self.c_perf)

    def standby_bytes(self):
        return sum(self.single(c) for c in self.c_standby if c)

    def disk_active(self):
        rows = _read_array(self.pdh, self.c_disk)
        for name, val in rows:
            if name.strip().upper() == "C:":
                return clamp(val, 0.0, 100.0)
        for name, val in rows:
            if name.strip() == "_Total":
                return clamp(val, 0.0, 100.0)
        return 0.0

    def proc_arrays(self):
        if not (self.c_pcpu and self.c_pws):
            return None, None
        return _read_array(self.pdh, self.c_pcpu), _read_array(self.pdh, self.c_pws)

    def io_top(self):
        if not (self.c_io_rd or self.c_io_wr):
            return []
        combine = {}
        for c in (self.c_io_rd, self.c_io_wr):
            for name, val in _read_array(self.pdh, c):
                base = name.split("#")[0]
                if not base or base in ("_Total", "Idle"):
                    continue
                if val > 0:
                    combine[base] = combine.get(base, 0.0) + val
        items = sorted(combine.items(), key=lambda kv: kv[1], reverse=True)
        return [(n, v / MB) for n, v in items if v > 2048.0][:3]


MEM_TYPES = {20: "DDR", 21: "DDR2", 22: "DDR2", 24: "DDR3", 26: "DDR4", 27: "LPDDR",
             28: "LPDDR2", 29: "LPDDR3", 30: "LPDDR4", 34: "DDR5", 35: "LPDDR5"}


class Sensors:
    def __init__(self):
        self.cores = psutil.cpu_count(logical=True) or 1
        self.cpu_name, self.cpu_base_ghz, self.cpu_tdp = self._cpu_info()
        self.gpu_name, self.vram_total, self.vram_type, self.gpu_tdp = self._gpu_info()
        self.mem_type = ""
        self.mem_speed = 0
        self.disk_type = ""
        self.disk_health = 100.0
        self.gpu = GpuSampler()
        self.pdh = PdhAux()
        self.adl = AdlTemp()
        try:
            self.prev_disk = psutil.disk_io_counters()
        except Exception:
            self.prev_disk = None
        try:
            self.prev_net = psutil.net_io_counters()
        except Exception:
            self.prev_net = None
        self.prev_t = time.perf_counter()
        self.poll_n = 0
        self.tops = {k: [] for k in KEYS}
        self.top_ram = ("", 0.0)
        self.pid_names = {}
        self.gpu_pid_mem = {}
        self.gpu_pid_util = {}
        self._probe_res = None
        self._probe_applied = False
        self.latest = None
        self.ver = 0
        psutil.cpu_percent(None)
        try:
            for _ in psutil.process_iter(["pid", "cpu_percent"]):
                pass
        except Exception:
            pass
        threading.Thread(target=self._probe_worker, daemon=True).start()

    # ---- static hardware info
    def _cpu_info(self):
        name = ""
        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,
                                r"HARDWARE\DESCRIPTION\System\CentralProcessor\0") as k:
                name = str(winreg.QueryValueEx(k, "ProcessorNameString")[0])
        except Exception:
            pass
        base = 0.0
        m = re.search(r"@\s*([0-9.]+)\s*GHz", name, re.I)
        if m:
            try:
                base = float(m.group(1))
            except Exception:
                base = 0.0
        if base <= 0.0:
            try:
                f = psutil.cpu_freq()
                base = (f.max or f.current or 0.0) / 1000.0 if f else 0.0
            except Exception:
                base = 0.0
        if base <= 0.0:
            base = 2.5
        tdp = 65.0
        up = name.upper()
        if "I9" in up or "RYZEN 9" in up or "THREADRIPPER" in up:
            tdp = 105.0
        elif re.search(r"\b(I7|I5)-\d{4,5}[KX]\b", up) or "KF " in up:
            tdp = 95.0
        return name, base, tdp

    def _gpu_info(self):
        name = ""
        best = 0
        base = r"SYSTEM\CurrentControlSet\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}"
        try:
            k = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, base)
            i = 0
            while True:
                try:
                    sub = winreg.EnumKey(k, i)
                    i += 1
                except OSError:
                    break
                try:
                    sk = winreg.OpenKey(k, sub)
                    desc = str(winreg.QueryValueEx(sk, "DriverDesc")[0])
                    try:
                        mem = int(winreg.QueryValueEx(sk, "HardwareInformation.qwMemorySize")[0])
                    except Exception:
                        mem = 0
                    if mem > best and desc:
                        best, name = mem, desc
                    elif not name and desc:
                        name = desc
                except OSError:
                    pass
        except Exception:
            pass
        if best <= 0:
            best = total_vram_bytes()
        short = name or "GPU"
        for token in ("AMD ", "NVIDIA ", "Radeon ", "GeForce ", "Intel(R) ", "Series", " Graphics", "(R)", "(TM)"):
            short = short.replace(token, "")
        short = " ".join(short.split()) or "GPU"
        low = name.lower()
        vtype = ""
        if any(k_ in low for k_ in ("rx 580", "rx 570", "rx 480", "rx 470", "rx 590", "rx 560", "rx 550", "rx 460")):
            vtype = "GDDR5"
        elif "rx 6" in low or "rx 7" in low or "rx 9" in low or "rx 5" in low:
            vtype = "GDDR6"
        elif "rtx 50" in low:
            vtype = "GDDR7"
        elif "rtx 40" in low:
            vtype = "GDDR6X" if any(m in low for m in ("4070", "4080", "4090")) else "GDDR6"
        elif "rtx" in low or "gtx 16" in low or "gtx 10" in low:
            vtype = "GDDR5" if "gtx 10" in low else "GDDR6"
        elif "arc" in low:
            vtype = "GDDR6"
        tdp = 160.0
        if "rx 580" in low:
            tdp = 185.0
        elif "rx 570" in low:
            tdp = 150.0
        elif "rx 590" in low:
            tdp = 225.0
        elif "rtx 40" in low:
            tdp = 250.0
        elif "rtx 30" in low:
            tdp = 220.0
        elif "gtx" in low:
            tdp = 150.0
        return short, best, vtype, tdp

    # ---- optional WMI probe (memory type/speed, disk media) in a background thread
    def _probe_worker(self):
        ps = r"""
$ProgressPreference='SilentlyContinue'
$ErrorActionPreference='SilentlyContinue'
$m = Get-CimInstance Win32_PhysicalMemory | Select-Object -First 1 Capacity,SMBIOSMemoryType,ConfiguredClockSpeed,Speed
$dl = [Environment]::GetFolderPath('Windows').Substring(0,1)
$part = Get-Partition -DriveLetter $dl | Select-Object -First 1
$pd = Get-PhysicalDisk -DeviceNumber $part.DiskNumber | Select-Object MediaType,BusType,HealthStatus
$spd = $m.ConfiguredClockSpeed
if (-not $spd) { $spd = $m.Speed }
@{ memType=$m.SMBIOSMemoryType; memSpeed=$spd; diskMedia=[string]$pd.MediaType; diskBus=[string]$pd.BusType; diskHealth=[string]$pd.HealthStatus } | ConvertTo-Json -Compress
"""
        try:
            enc = base64.b64encode(ps.encode("utf-16le")).decode("ascii")
            si = subprocess.STARTUPINFO()
            si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
            si.wShowWindow = 0
            r = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
                                "-EncodedCommand", enc], capture_output=True, text=True, timeout=25,
                               creationflags=0x08000000, startupinfo=si, stdin=subprocess.DEVNULL)
            out = (r.stdout or "").strip()
            if "{" in out:
                data = json.loads(out[out.index("{"):out.rindex("}") + 1])
                if isinstance(data, dict):
                    self._probe_res = data
                    return
        except Exception:
            pass
        self._probe_res = {}

    def _apply_probe(self):
        if self._probe_applied or self._probe_res is None:
            return
        self._probe_applied = True
        d = self._probe_res
        if not isinstance(d, dict):
            return
        try:
            mt = int(d.get("memType") or 0)
            self.mem_type = MEM_TYPES.get(mt, "")
        except Exception:
            pass
        try:
            self.mem_speed = int(d.get("memSpeed") or 0)
        except Exception:
            self.mem_speed = 0
        health = str(d.get("diskHealth", "")).strip().lower()
        if health in ("healthy", "0", "ok", "true"):
            self.disk_health = 100.0
        elif "warn" in health:
            self.disk_health = 60.0
        elif health and health not in ("unknown", "unspecified"):
            self.disk_health = 0.0
        media = str(d.get("diskMedia", "")).strip()
        bus = str(d.get("diskBus", "")).strip()
        ml = media.lower()
        if ml == "ssd":
            self.disk_type = "NVMe" if bus.lower() == "nvme" else "SSD"
        elif ml == "hdd":
            self.disk_type = "HDD"
        elif ml and ml not in ("unspecified", "unknown", "0", "none"):
            self.disk_type = media

    # ---- top processes (tooltip + footer)
    def _collect_tops(self):
        top = {}
        cpu_rows, ws_rows = self.pdh.proc_arrays() if self.pdh.ok else (None, None)
        if cpu_rows is not None and ws_rows:
            agg_cpu, agg_ws = {}, {}
            for name, val in cpu_rows:
                base = name.split("#")[0]
                if not base or base in ("_Total", "Idle") or val <= 0:
                    continue
                agg_cpu[base] = agg_cpu.get(base, 0.0) + val
            for name, val in ws_rows:
                base = name.split("#")[0]
                if not base or base in ("_Total", "Idle") or val <= 0:
                    continue
                agg_ws[base] = agg_ws.get(base, 0.0) + val
            cpu = sorted(((v, n) for n, v in agg_cpu.items()), reverse=True)
            ram = sorted(((v, n) for n, v in agg_ws.items()), reverse=True)
            top["cpu"] = [(n, "%.1f%%" % min(v, 100.0)) for v, n in cpu[:3]]
            top["ram"] = [(n, "%.2f GB" % (v / GB)) for v, n in ram[:3]]
            if ram:
                self.top_ram = (ram[0][1], ram[0][0] / GB)
            self.pid_names = {}
        else:
            cpu, ram, names = [], [], {}
            try:
                for p in psutil.process_iter(["pid", "name", "cpu_percent", "memory_info"]):
                    info = p.info
                    pid = info.get("pid")
                    name = info.get("name") or ("PID %s" % pid)
                    names[pid] = name
                    if pid == 0:
                        continue
                    cp = info.get("cpu_percent") or 0.0
                    mi = info.get("memory_info")
                    rss = mi.rss if mi is not None else 0
                    cpu.append((cp, name, pid))
                    ram.append((rss, name, pid))
            except Exception:
                pass
            cpu.sort(key=lambda x: x[0], reverse=True)
            ram.sort(key=lambda x: x[0], reverse=True)
            self.pid_names = names
            top["cpu"] = [(n, "%.1f%%" % max(cp, 0.0)) for cp, n, pid in cpu[:3]] if cpu else []
            top["ram"] = [(n, "%.2f GB" % (rss / GB)) for rss, n, pid in ram[:3]] if ram else []
            if ram:
                self.top_ram = (ram[0][1], ram[0][0] / GB)

        def gname(pid):
            n = self.pid_names.get(pid)
            if n:
                return n
            try:
                return psutil.Process(pid).name()
            except Exception:
                return "PID %d" % pid

        gitems = sorted(self.gpu_pid_mem.items(), key=lambda kv: kv[1], reverse=True)[:3]
        top["gpu"] = [(gname(pid), "%.2f GB" % (mem / GB)) for pid, mem in gitems if mem > 0]
        if not top["gpu"]:
            uitems = sorted(self.gpu_pid_util.items(), key=lambda kv: kv[1], reverse=True)[:3]
            top["gpu"] = [(gname(pid), "%.1f%%" % val) for pid, val in uitems if val > 0.2]
        io = self.pdh.io_top() if self.pdh.ok else []
        top["disk"] = [(n, ("%.2f MB/s" % v) if v < 10 else ("%.1f MB/s" % v)) for n, v in io[:3]]
        self.tops = top

    def start(self):
        threading.Thread(target=self._worker, daemon=True).start()

    def _worker(self):
        while True:
            time.sleep(1.0)
            try:
                snap = self.poll()
                self.latest = snap
                self.ver += 1
            except Exception:
                pass


    def poll(self):
        now = time.perf_counter()
        dt = max(0.05, now - self.prev_t)
        self.prev_t = now
        self._apply_probe()
        if self.pdh.ok:
            self.pdh.collect()

        cpu_pct = psutil.cpu_percent(None)
        try:
            cores = list(psutil.cpu_percent(percpu=True))
        except Exception:
            cores = [cpu_pct] * self.cores
        if len(cores) != self.cores:
            cores = (cores + [0.0] * self.cores)[:self.cores]

        vm = psutil.virtual_memory()
        ram_total_gb = vm.total / GB
        ram_used_gb = (vm.total - vm.available) / GB
        ram_free_gb = vm.available / GB
        used_pct = clamp((vm.total - vm.available) / max(vm.total, 1) * 100.0, 0.0, 100.0)
        standby = self.pdh.standby_bytes() if self.pdh.ok else 0.0
        cached_gb = clamp(standby / GB, 0.0, ram_total_gb)
        cached_pct = clamp(cached_gb / max(ram_total_gb, 1e-6) * 100.0, 0.0, 100.0)

        gpu_util, vram_used, pid_util, pid_mem = self.gpu.sample()
        self.gpu_pid_util = pid_util
        self.gpu_pid_mem = pid_mem
        vram_total_gb = self.vram_total / GB if self.vram_total else 0.0
        vram_pct = clamp(vram_used / self.vram_total * 100.0, 0.0, 100.0) if self.vram_total else 0.0

        try:
            du = psutil.disk_usage("C:\\")
            disk_pct = float(du.percent)
        except Exception:
            du = None
            disk_pct = 0.0

        rd = wr = iops = 0.0
        try:
            dio = psutil.disk_io_counters()
            if dio is not None and self.prev_disk is not None:
                rd = max(0.0, (dio.read_bytes - self.prev_disk.read_bytes) / dt / MB)
                wr = max(0.0, (dio.write_bytes - self.prev_disk.write_bytes) / dt / MB)
                iops = max(0.0, ((dio.read_count - self.prev_disk.read_count) +
                                 (dio.write_count - self.prev_disk.write_count)) / dt / 1000.0)
            if dio is not None:
                self.prev_disk = dio
        except Exception:
            pass

        up = down = 0.0
        try:
            net = psutil.net_io_counters()
            if net is not None and self.prev_net is not None:
                up = max(0.0, (net.bytes_sent - self.prev_net.bytes_sent) / dt / MB)
                down = max(0.0, (net.bytes_recv - self.prev_net.bytes_recv) / dt / MB)
            if net is not None:
                self.prev_net = net
        except Exception:
            pass

        active = self.pdh.disk_active() if self.pdh.ok else 0.0
        perf = self.pdh.perf() if self.pdh.ok else 0.0
        if perf > 3.0:
            ghz_cpu = clamp(self.cpu_base_ghz * perf / 100.0, 0.4, self.cpu_base_ghz * 1.7)
        else:
            try:
                f = psutil.cpu_freq()
                ghz_cpu = ((f.current if f and f.current else self.cpu_base_ghz * 1000.0) / 1000.0)
            except Exception:
                ghz_cpu = self.cpu_base_ghz
        ghz_gpu = 0.30 + 1.04 * clamp(gpu_util / 100.0 * 1.35, 0.0, 1.0)

        # Fallback estimators (used only when the real hardware sensor is unavailable)
        temp_cpu = clamp(36.0 + 34.0 * (cpu_pct / 100.0) ** 1.12 +
                         max(0.0, ghz_cpu - self.cpu_base_ghz) * 4.0, 30.0, 99.0)
        temp_gpu = clamp(37.0 + 35.0 * (gpu_util / 100.0) ** 1.05, 30.0, 99.0)
        fan_gpu = clamp(27.0 + 45.0 * (gpu_util / 100.0) ** 0.9, 20.0, 100.0)
        pwr_cpu = 8.0 + (self.cpu_tdp - 8.0) * (cpu_pct / 100.0) ** 1.2
        pwr_gpu = 20.0 + (self.gpu_tdp - 20.0) * (gpu_util / 100.0) ** 1.08
        pwr_ram = 5.6 + 0.8 * clamp(ram_used_gb / max(ram_total_gb, 1.0), 0.0, 1.0)
        ssd_like = ("SSD" in self.disk_type) or ("NVMe" in self.disk_type) or (self.disk_type == "")
        pwr_disk = (1.1 + 3.2 * active / 100.0) if ssd_like else (5.2 + 4.0 * active / 100.0)

        # Real hardware sensors: elevated helper (CPU + GPU), else ADL GPU edge temp
        hs = read_sensor_helper()
        if not hs or not isinstance(hs.get("temp_gpu"), (int, float)):
            adl_t = self.adl.sample()
            if adl_t is not None:
                temp_gpu = adl_t
        if hs:
            def _num(key, lo, hi, default):
                try:
                    v = float(hs.get(key))
                except Exception:
                    return default
                return v if lo <= v <= hi else default
            temp_cpu = _num("temp_cpu", 5.0, 125.0, temp_cpu)
            temp_gpu = _num("temp_gpu", 5.0, 125.0, temp_gpu)
            fan_gpu = _num("fan_gpu", 0.0, 100.0, fan_gpu)
            pwr_cpu = _num("pwr_cpu", 0.5, 600.0, pwr_cpu)
            pwr_gpu = _num("pwr_gpu", 0.5, 800.0, pwr_gpu)
            ghz_cpu = _num("ghz_cpu", 0.2, 7.0, ghz_cpu)
            ghz_gpu = _num("ghz_gpu", 0.05, 5.0, ghz_gpu)

        pwr_total = pwr_cpu + pwr_gpu + pwr_ram + pwr_disk

        if self.mem_speed:
            bus_mhz = self.mem_speed / 2.0
        else:
            bus_mhz = 0.0

        self.poll_n += 1
        if self.poll_n == 1 or self.poll_n % 4 == 0:
            self._collect_tops()

        return {
            "cpu": cpu_pct, "gpu": gpu_util, "ram": used_pct, "disk": disk_pct,
            "cores": cores,
            "temp_cpu": temp_cpu, "temp_gpu": temp_gpu, "fan_gpu": fan_gpu,
            "ghz_cpu": ghz_cpu, "ghz_gpu": ghz_gpu,
            "pwr_cpu": pwr_cpu, "pwr_gpu": pwr_gpu, "pwr_ram": pwr_ram,
            "pwr_disk": pwr_disk, "pwr_total": pwr_total,
            "rd": rd, "wr": wr, "iops": iops, "active": active, "health": self.disk_health,
            "cached_pct": cached_pct, "cached_gb": cached_gb,
            "ram_used_gb": ram_used_gb, "ram_total_gb": ram_total_gb, "ram_free_gb": ram_free_gb,
            "bus_mhz": bus_mhz,
            "vram_pct": vram_pct, "vram_used": vram_used, "vram_total": vram_total_gb,
            "up": up, "down": down,
            "disk_used_gb": (du.used / GB) if du else 0.0,
            "disk_total_gb": (du.total / GB) if du else 0.0,
            "cores_n": self.cores, "gpu_name": self.gpu_name, "vram_type": self.vram_type,
            "mem_type": self.mem_type, "mem_speed": self.mem_speed, "disk_type": self.disk_type,
            "tops": self.tops, "top_ram": self.top_ram,
        }


NUM_KEYS = ["cpu", "gpu", "ram", "disk", "temp_cpu", "temp_gpu", "fan_gpu", "ghz_cpu", "ghz_gpu",
            "pwr_cpu", "pwr_gpu", "pwr_ram", "pwr_disk", "pwr_total", "rd", "wr", "iops", "active",
            "health", "cached_pct", "cached_gb", "ram_used_gb", "ram_total_gb", "ram_free_gb",
            "bus_mhz", "vram_pct", "vram_used", "vram_total", "up", "down",
            "disk_used_gb", "disk_total_gb"]
SMOOTH = {k: 0.16 for k in NUM_KEYS}
SMOOTH.update({"temp_cpu": 0.10, "temp_gpu": 0.10, "fan_gpu": 0.10, "pwr_cpu": 0.12, "pwr_gpu": 0.12,
               "pwr_ram": 0.12, "pwr_disk": 0.18, "pwr_total": 0.12, "ghz_cpu": 0.14, "ghz_gpu": 0.14,
               "rd": 0.24, "wr": 0.24, "up": 0.28, "down": 0.28, "active": 0.22, "iops": 0.22,
               "health": 1.0, "ram_total_gb": 1.0, "vram_total": 1.0, "bus_mhz": 1.0,
               "disk_used_gb": 1.0, "disk_total_gb": 1.0})
HIST_N = 40


def _reg_ts(k, name):
    try:
        v, _ = winreg.QueryValueEx(k, name)
    except OSError:
        return 0
    if isinstance(v, bytes):
        return int.from_bytes(v, "little") if v else 0
    try:
        return int(v)
    except Exception:
        return 0


def _consent_active(kind):
    """True while a packaged or desktop app is actively using the webcam/microphone."""
    base = r"Software\Microsoft\Windows\CurrentVersion\CapabilityAccessManager\ConsentStore\\" + kind
    active = False

    def check(path):
        nonlocal active
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path) as k:
                st = _reg_ts(k, "LastUsedTimeStart")
                sp = _reg_ts(k, "LastUsedTimeStop")
                if st > 0 and sp == 0:
                    active = True
        except OSError:
            pass

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, base) as root:
            i = 0
            while True:
                try:
                    sub = winreg.EnumKey(root, i)
                    i += 1
                except OSError:
                    break
                check(base + "\\" + sub)
                if sub.lower() == "nonpackaged":
                    try:
                        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, base + "\\NonPackaged") as npk:
                            j = 0
                            while True:
                                try:
                                    child = winreg.EnumKey(npk, j)
                                    j += 1
                                except OSError:
                                    break
                                check(base + "\\NonPackaged\\" + child)
                    except OSError:
                        pass
    except OSError:
        pass
    return active


def short_name(nm, n=11):
    if len(nm) <= n:
        return nm
    return nm[:max(1, n - 1)] + "…"


# ------------------------------------------------------------------ dynamic light rendering
TAG_W = 55
_CPU_SEGS = [(-90.0 + k * 15.0 + 1.5, -90.0 + k * 15.0 + 13.5) for k in range(24)]
_RAMC_SEGS = [(-90.0 + k * 10.0 + 1.4, -90.0 + k * 10.0 + 8.8) for k in range(36)]
_DISK_SEGS = [(-90.0 + k * 10.0 + 1.4, -90.0 + k * 10.0 + 9.2) for k in range(36)]


def _seg_poly(cx, cy, r, w, a0, a1):
    ro, ri = r + w * 0.5, r - w * 0.5
    span = a1 - a0
    steps = 1 if span <= 13.5 else (2 if span <= 30.0 else max(2, int(span / 12.0)))
    po, pi = [], []
    st = span / float(steps)
    for j in range(steps + 1):
        a = math.radians(a0 + st * j)
        ca, sa = math.cos(a), math.sin(a)
        po.append(((cx + ro * ca) * S, (cy + ro * sa) * S))
        pi.append(((cx + ri * ca) * S, (cy + ri * sa) * S))
    return po + pi[::-1]


def _seg_fill(d, cx, cy, r, w, a0, a1, col):
    if a1 - a0 < 0.05:
        return
    d.polygon(_seg_poly(cx, cy, r, w, a0, a1), fill=col)


def _draw_tip_l(d, x, y, col, glow=None, core=1.8):
    glow = glow or col
    for rad, a in ((6.0, 28), (3.8, 60)):
        d.ellipse([(x - rad) * S, (y - rad) * S, (x + rad) * S, (y + rad) * S], fill=rgba(glow, a))
    r = core
    d.ellipse([(x - r) * S, (y - r) * S, (x + r) * S, (y + r) * S], fill=rgba(mix(col, WHITE, 0.65), 255))


def _grad_arc_l(d, cx, cy, r, width, a0, a1, c0, c1, alpha=255, steps=12, glow=None):
    if a1 - a0 < 0.5:
        return
    if glow is not None:
        _arc_l(d, cx, cy, r, width + 6.0, a0, a1, rgba(glow, 26))
        _arc_l(d, cx, cy, r, width + 2.6, a0, a1, rgba(glow, 40))
    span = (a1 - a0) / float(steps)
    for k in range(steps):
        col = mix(c0, c1, (k + 0.5) / float(steps))
        _seg_fill(d, cx, cy, r, width, a0 + k * span, a0 + (k + 1) * span + 0.25, rgba(col, alpha))


def draw_ring_light(d, key, cx, cy, p, alert, now, cached_p=0.0):
    acc = mix(ACCENTS[key], ALERT, alert)
    hot = mix(acc, WHITE, 0.55)
    p = clamp(p, 0.0, 1.0)
    if key == "cpu":
        nseg, w = 24, 7.0
        if p > 0.004:
            _arc_l(d, cx, cy, 30.0, w + 6.0, -90, -90 + 360.0 * p, rgba(acc, 24))
            _arc_l(d, cx, cy, 30.0, w + 2.0, -90, -90 + 360.0 * p, rgba(acc, 30))
        for k in range(nseg):
            frac = clamp(p * nseg - k, 0.0, 1.0)
            if frac <= 0.001:
                break
            a0, a1 = _CPU_SEGS[k]
            if frac < 1.0:
                a1 = a0 + (a1 - a0) * frac
            col = mix(acc, hot, 0.06 + 0.55 * (k / float(nseg - 1)))
            _seg_fill(d, cx, cy, 30.0, w, a0, a1, rgba(col, 246))
        if p > 0.01:
            ang = math.radians(-90 + 360.0 * p)
            _draw_tip_l(d, cx + 30.0 * math.cos(ang), cy + 30.0 * math.sin(ang), hot, acc, core=2.0)
    elif key == "gpu":
        if p > 0.004:
            a1 = -90 + 360.0 * p
            _grad_arc_l(d, cx, cy, 30.0, 5.0, -90, a1, mix(acc, (28, 10, 48), 0.28), hot, steps=14, glow=acc)
            ang = math.radians(a1)
            _draw_tip_l(d, cx + 30.0 * math.cos(ang), cy + 30.0 * math.sin(ang), hot, acc, core=2.2)
        # central orb
        for rad, a in ((17.0, 22), (13.0, 42), (10.4, 66)):
            d.ellipse([(cx - rad) * S, (cy - rad) * S, (cx + rad) * S, (cy + rad) * S], fill=rgba(acc, a))
        r = 8.2
        d.ellipse([(cx - r) * S, (cy - r) * S, (cx + r) * S, (cy + r) * S],
                  fill=rgba(mix(acc, (120, 64, 230), 0.35), 238))
        r = 6.1
        d.ellipse([(cx - r) * S, (cy - r) * S, (cx + r) * S, (cy + r) * S], fill=rgba(mix(acc, WHITE, 0.16), 250))
        d.ellipse([(cx - 4.2) * S, (cy - 4.4) * S, (cx - 1.6) * S, (cy - 1.6) * S], fill=rgba(WHITE, 175))
        oa = (now * 52.0) % 360.0
        _arc_l(d, cx, cy, 31.5, 2.0, oa - 46.0, oa, rgba(acc, 75))
        _arc_l(d, cx, cy, 31.5, 2.0, oa - 15.0, oa, rgba(hot, 160))
        ang = math.radians(oa)
        _draw_tip_l(d, cx + 31.5 * math.cos(ang), cy + 31.5 * math.sin(ang), hot, acc, core=1.9)
        # satellites on the two tilted orbits
        for (rx, ry, rot, dr, speed, ph, core, tdt) in ((42.5, 14.5, -27.0, 1.0, 0.85, 0.0, 2.2, 0.17),
                                                        (41.0, 12.0, 38.0, -1.0, 0.62, 2.1, 1.6, 0.24)):
            cr, sr = math.cos(math.radians(rot)), math.sin(math.radians(rot))
            for j, al in enumerate((255, 120, 60)):
                tt = dr * now * speed + ph - dr * tdt * j
                ex, ey = rx * math.cos(tt), ry * math.sin(tt)
                sx_, sy_ = cx + ex * cr - ey * sr, cy + ex * sr + ey * cr
                if j == 0:
                    _draw_tip_l(d, sx_, sy_, hot, acc, core=core)
                else:
                    r_ = core * (0.72 - 0.2 * j)
                    d.ellipse([(sx_ - r_) * S, (sy_ - r_) * S, (sx_ + r_) * S, (sy_ + r_) * S], fill=rgba(acc, al))
    elif key == "ram":
        nseg, w = 24, 6.5
        if p > 0.004:
            _arc_l(d, cx, cy, 34.0, w + 6.0, -90, -90 + 360.0 * p, rgba(acc, 24))
            _arc_l(d, cx, cy, 34.0, w + 2.0, -90, -90 + 360.0 * p, rgba(acc, 30))
        for k in range(nseg):
            frac = clamp(p * nseg - k, 0.0, 1.0)
            if frac <= 0.001:
                break
            a0, a1 = _CPU_SEGS[k]
            if frac < 1.0:
                a1 = a0 + (a1 - a0) * frac
            col = mix(acc, hot, 0.06 + 0.55 * (k / float(nseg - 1)))
            _seg_fill(d, cx, cy, 34.0, w, a0, a1, rgba(col, 246))
        if p > 0.01:
            ang = math.radians(-90 + 360.0 * p)
            _draw_tip_l(d, cx + 34.0 * math.cos(ang), cy + 34.0 * math.sin(ang), hot, acc, core=2.0)
        # cached ring (inner blocks)
        teal = mix((64, 220, 240), ALERT, alert * 0.5)
        cp = clamp(cached_p, 0.0, 1.0)
        nb = 36
        for k in range(nb):
            frac = clamp(cp * nb - k, 0.0, 1.0)
            if frac <= 0.001:
                break
            a0, a1 = _RAMC_SEGS[k]
            a1 = a0 + (a1 - a0) * frac
            col = mix(teal, mix(teal, WHITE, 0.55), 0.10 + 0.5 * (k / float(nb - 1)))
            _seg_fill(d, cx, cy, 22.5, 4.0, a0, a1, rgba(col, 238))
        dd_ = clamp(cp, 0, 1)
        if dd_ > 0.01:
            ang = math.radians(-90 + 360.0 * dd_)
            _draw_tip_l(d, cx + 22.5 * math.cos(ang), cy + 22.5 * math.sin(ang), mix(teal, WHITE, 0.6), teal, core=1.5)
        # small central core
        d.ellipse([(cx - 4.5) * S, (cy - 4.5) * S, (cx + 4.5) * S, (cy + 4.5) * S], fill=rgba(acc, 28))
        d.ellipse([(cx - 2.0) * S, (cy - 2.0) * S, (cx + 2.0) * S, (cy + 2.0) * S], fill=rgba(mix(acc, WHITE, 0.4), 210))
    else:
        nseg, w = 36, 5.0
        if p > 0.004:
            _arc_l(d, cx, cy, 30.0, w + 6.0, -90, -90 + 360.0 * p, rgba(acc, 26))
            _arc_l(d, cx, cy, 30.0, w + 2.0, -90, -90 + 360.0 * p, rgba(acc, 32))
        for k in range(nseg):
            frac = clamp(p * nseg - k, 0.0, 1.0)
            if frac <= 0.001:
                break
            a0, a1 = _DISK_SEGS[k]
            if frac < 1.0:
                a1 = a0 + (a1 - a0) * frac
            col = mix(acc, hot, 0.10 + 0.6 * (k / float(nseg - 1)))
            _seg_fill(d, cx, cy, 30.0, w, a0, a1, rgba(col, 246))
        if p > 0.01:
            ang = math.radians(-90 + 360.0 * p)
            _draw_tip_l(d, cx + 30.0 * math.cos(ang), cy + 30.0 * math.sin(ang), hot, acc, core=2.1)


def draw_disk_pct(d, cx, cy, val, alert):
    acc = mix(ACCENTS["disk"], ALERT, alert)
    col = mix(acc, WHITE, 0.26)
    s = str(int(round(clamp(val, 0.0, 100.0))))
    wn = P_RNUM.getlength(s)
    wp = P_RPCT.getlength("%")
    gap = 1.5
    x2 = cx * S - (wn + gap + wp) / 2.0
    base = cy * S + 14.0
    d.text((x2, base), s, font=P_RNUM, fill=rgba(col, 255), anchor="ls")
    d.text((x2 + wn + gap, base), "%", font=P_RPCT, fill=rgba(mix(acc, WHITE, 0.45), 255), anchor="ls")


def draw_big_pct(d, y0, val, key, alert):
    acc = mix(ACCENTS[key], ALERT, alert)
    col = mix(acc, WHITE, 0.06)
    s = str(int(round(clamp(val, 0.0, 100.0))))
    x2 = BIG_PCT_X * S
    yb = (y0 + BIG_PCT_BASE) * S
    d.text((x2, yb), s, font=P_NUM, fill=rgba(col, 255), anchor="ls")
    nw = P_NUM.getlength(s)
    pct_y = yb - 54.0 + 30.0
    d.text((x2 + nw + 2.0, pct_y), "%", font=P_PCT, fill=rgba(mix(acc, WHITE, 0.24), 255), anchor="ls")


def draw_core_boxes_light(d, y0, cores):
    n = len(cores)
    rects = box_rects(y0, n)
    for (bx0, by0, bx1, by1), v in zip(rects, cores):
        vv = clamp(v / 100.0, 0.0, 1.0)
        cells, cols, rows = box_cells(bx0, by0, bx1, by1, n)
        total = len(cells)
        lit = int(round(vv * total))
        if vv > 0.02 and lit < 1:
            lit = 1
        acc = ACCENTS["cpu"] if v < 85.0 else ALERT
        for idx, (cx0, cy0, cx1, cy1) in enumerate(cells):
            if idx >= lit:
                continue
            rr = rows - 1 - idx // cols
            cc = idx % cols
            col = mix(acc, mix(acc, WHITE, 0.62), clamp(0.24 + 0.22 * rr + 0.09 * cc, 0.0, 1.0))
            d.rectangle([(cx0 - 0.7) * S, (cy0 - 0.7) * S, (cx1 + 0.7) * S, (cy1 + 0.7) * S], fill=rgba(acc, 46))
            d.rectangle([cx0 * S, cy0 * S, cx1 * S - 1, cy1 * S - 1], fill=rgba(col, 248))


def draw_alert_border(d, i, al, now):
    if al < 0.02:
        return
    pulse = 0.58 + 0.42 * math.sin(now * 5.65)
    a = clamp(al * pulse, 0.0, 1.0)
    y0 = card_y0(i)
    P = [(x * S, y * S) for x, y in card_path(y0, TAG_W)]
    P.append(P[0])
    w2 = max(1, int(round(2.3 * S)))
    d.line(P, fill=rgba(ALERT, int(44 * a)), width=w2 + 6)
    d.line(P, fill=rgba(ALERT, int(98 * a)), width=w2 + 2)
    d.line(P, fill=rgba(mix(ALERT, WHITE, 0.22), int(238 * a)), width=w2, joint="curve")


def draw_osc(d, load, now, x0, x1):
    n = 17
    cy = STATUS_Y
    a = 0.55 + 0.45 * clamp(load / 100.0, 0.0, 1.0)
    for k in range(n):
        t = k / float(n - 1)
        env = (math.sin(math.pi * t) ** 1.4) * 0.78 + 0.22
        mod = 0.40 + 0.60 * abs(math.sin(t * 6.283 * 2.6 + now * 2.3 + 0.6)) * \
            (0.55 + 0.45 * abs(math.sin(t * 6.283 * 1.3 - now * 1.4)))
        h = max(1.3, 7.4 * a * env * mod + 0.8)
        xk = x0 + t * (x1 - x0)
        col = mix((0, 225, 245), (196, 246, 255), clamp(h / 7.5, 0.0, 1.0) * 0.7)
        d.rectangle([(xk - 2.6) * S, (cy - h - 1.8) * S, (xk + 2.6) * S, (cy + h + 1.8) * S],
                    fill=rgba((0, 214, 240), 36))
        d.rounded_rectangle([xk * S - 2, (cy - h) * S, xk * S + 2, (cy + h) * S], radius=2, fill=rgba(col, 246))


def _catmull(pts, sub=2):
    n = len(pts)
    if n < 2:
        return list(pts)
    out = []
    for i in range(n - 1):
        p0 = pts[max(0, i - 1)]
        p1 = pts[i]
        p2 = pts[i + 1]
        p3 = pts[min(n - 1, i + 2)]
        for j in range(sub):
            t = j / float(sub)
            t2 = t * t
            t3 = t2 * t
            x = 0.5 * (2 * p1[0] + (-p0[0] + p2[0]) * t +
                       (2 * p0[0] - 5 * p1[0] + 4 * p2[0] - p3[0]) * t2 +
                       (-p0[0] + 3 * p1[0] - 3 * p2[0] + p3[0]) * t3)
            y = 0.5 * (2 * p1[1] + (-p0[1] + p2[1]) * t +
                       (2 * p0[1] - 5 * p1[1] + 4 * p2[1] - p3[1]) * t2 +
                       (-p0[1] + 3 * p1[1] - 3 * p2[1] + p3[1]) * t3)
            out.append((x, y))
    out.append(pts[-1])
    return out


def _curve_points(vals, x0, x1, ytop, ybot, vmax, sub=2):
    vals = list(vals)
    n = len(vals)
    ptop, pbot = 4.0, 3.0
    pts = []
    for k, v in enumerate(vals):
        x = x0 + (x1 - x0) * k / float(max(1, n - 1))
        vv = clamp(v / vmax, 0.0, 1.0)
        y = ybot - pbot - vv * ((ybot - ytop) - ptop - pbot)
        pts.append((x, y))
    pts = _catmull(pts, sub)
    return [(x, clamp(y, ytop + 1.5, ybot - 1.5)) for x, y in pts]


def _area_fill(d, pts, base_y, col, alpha=32):
    if len(pts) < 2:
        return
    poly = [(pts[0][0] * S, base_y * S)] + [(x * S, y * S) for x, y in pts] + \
           [(pts[-1][0] * S, base_y * S)]
    d.polygon(poly, fill=rgba(col, alpha))


def _glow_line(d, pts, col, width=1.8, glow=True, alpha=255):
    if len(pts) < 2:
        return
    P = [(x * S, y * S) for x, y in pts]
    if glow:
        Pg = P[::2]
        d.line(Pg, fill=rgba(col, 30), width=max(1, int(round((width + 5.4) * S))))
        d.line(Pg, fill=rgba(col, 58), width=max(1, int(round((width + 2.4) * S))))
    d.line(P, fill=rgba(col, alpha), width=max(1, int(round(width * S))), joint="curve")


def _dashed_line(d, pts, col, width=1.4, alpha=205, dash=3.4, gap=2.6):
    w = max(1, int(round(width * S)))
    period = dash + gap
    for (xa, ya), (xb, yb) in zip(pts, pts[1:]):
        if (((xa + xb) * 0.5) % period) < dash:
            d.line([(xa * S, ya * S), (xb * S, yb * S)], fill=rgba(col, alpha), width=w)


def draw_cpu_graph(d, i, hist, alert):
    x0, gy0, x1, gy1 = graph_rect(i, "cpu")
    cy = (gy0 + gy1) / 2.0
    half = (gy1 - gy0) / 2.0 - 7.5
    vals = list(hist)[-36:]
    n = len(vals)
    x_lo, x_hi = x0 + 9.0, x1 - 9.0
    acc_lo, acc_hi = (0, 233, 250), (152, 150, 255)
    for k, v in enumerate(vals):
        t = k / float(max(1, n - 1))
        x = x_lo + (x_hi - x_lo) * t
        vv = clamp(v / 100.0, 0.0, 1.0)
        h = max(1.5, half * (vv ** 0.9))
        col = mix(mix(acc_lo, acc_hi, 0.86 * (t ** 1.7)), ALERT, alert * 0.8)
        hw = 1.55
        d.rectangle([(x - hw - 2.4) * S, (cy - h - 2.2) * S, (x + hw + 2.4) * S, (cy + h + 2.2) * S],
                    fill=rgba(col, 24))
        d.rounded_rectangle([(x - hw) * S, (cy - h) * S, (x + hw) * S, (cy + h) * S],
                            radius=int(round(hw * S)), fill=rgba(col, 246))
        tipc = rgba(mix(col, WHITE, 0.7), 185)
        d.rectangle([(x - 0.9) * S - 1, (cy - h - 0.8) * S - 1, (x + 0.9) * S + 1, (cy - h + 0.8) * S + 1], fill=tipc)


def draw_gpu_graph(d, i, hist, alert, now):
    x0, gy0, x1, gy1 = graph_rect(i, "gpu")
    acc = mix(ACCENTS["gpu"], ALERT, alert)
    hot = mix(acc, WHITE, 0.55)
    mid = (gy0 + gy1) / 2.0
    ah = (gy1 - gy0) / 2.0 - 9.0
    xa, xb = x0 + 5.0, x1 - 5.0
    for (freq, speed, amp_s, alpha, lw, ph) in ((1.35, 2.1, 0.50, 100, 1.25, 0.0),
                                                (2.05, -2.7, 0.30, 78, 1.05, 1.5),
                                                (2.9, 3.2, 0.17, 58, 1.0, 2.7)):
        pts = []
        for k in range(61):
            t = k / 60.0
            env = 0.42 + 0.58 * math.sin(math.pi * t)
            y = mid + math.sin(now * speed + t * 6.283 * freq + ph) * ah * amp_s * env
            pts.append((xa + t * (xb - xa), y))
        d.line([(x * S, y * S) for x, y in pts], fill=rgba(acc, alpha),
               width=max(1, int(round(lw * S))))
    pu = _curve_points(list(hist), xa, xb, gy0 + 5.0, gy1 - 5.0, 100.0, sub=2)
    _area_fill(d, pu, gy1 - 4.0, acc, alpha=34)
    _glow_line(d, pu, acc, width=1.9, glow=True)
    ex, ey = pu[-1]
    _draw_tip_l(d, ex, ey, hot, acc, core=1.9)


def draw_ram_graph(d, i, hused, hcache, alert):
    x0, gy0, x1, gy1 = graph_rect(i, "ram")
    acc = mix(ACCENTS["ram"], ALERT, alert)
    teal = mix((56, 215, 235), ALERT, alert * 0.45)
    xa, xb = x0 + 5.0, x1 - 5.0
    ym = (gy0 + gy1) / 2.0
    _dashed_line(d, [(xa, ym), (xb, ym)], acc, width=1.1, alpha=46, dash=3.0, gap=3.4)
    pu = _curve_points(list(hused), xa, xb, gy0 + 5.0, gy1 - 5.0, 100.0, sub=2)
    _area_fill(d, pu, gy1 - 4.0, acc, alpha=40)
    _glow_line(d, pu, acc, width=1.9, glow=True)
    pc = _curve_points(list(hcache), xa, xb, gy0 + 5.0, gy1 - 5.0, 100.0, sub=2)
    _area_fill(d, pc, gy1 - 4.0, teal, alpha=22)
    _glow_line(d, pc, teal, width=1.7, glow=True)
    ex, ey = pu[-1]
    _draw_tip_l(d, ex, ey, mix(acc, WHITE, 0.55), acc, core=1.7)


def draw_disk_graph(d, i, hrd, hwr, alert):
    x0, gy0, x1, gy1 = graph_rect(i, "disk")
    amber = mix(ACCENTS["disk"], ALERT, alert)
    blue = (56, 189, 248)
    rd = list(hrd)
    wr = list(hwr)
    vmax = max(6.0, max(max(rd), max(wr)) * 1.12)
    xa, xb = x0 + 5.0, x1 - 5.0
    pr = _curve_points(rd, xa, xb, gy0 + 5.0, gy1 - 5.0, vmax, sub=2)
    _area_fill(d, pr, gy1 - 4.0, amber, alpha=30)
    pw = _curve_points(wr, xa, xb, gy0 + 5.0, gy1 - 5.0, vmax, sub=2)
    _area_fill(d, pw, gy1 - 4.0, blue, alpha=20)
    _glow_line(d, pr, amber, width=1.9, glow=True)
    _glow_line(d, pw, blue, width=1.75, glow=True)
    ex, ey = pr[-1]
    _draw_tip_l(d, ex, ey, mix(amber, WHITE, 0.55), amber, core=1.7)
    ex, ey = pw[-1]
    _draw_tip_l(d, ex, ey, mix(blue, WHITE, 0.6), blue, core=1.7)


# ------------------------------------------------------------------ tiled light renderer
class _ShiftDraw:
    """ImageDraw proxy translating widget coordinates into a tile's local space."""
    __slots__ = ("_d", "_ox", "_oy")

    def __init__(self, d, ox, oy):
        self._d = d
        self._ox = ox
        self._oy = oy

    def _p(self, pts):
        ox, oy = self._ox, self._oy
        if isinstance(pts[0], (tuple, list)):
            return [(p[0] - ox, p[1] - oy) for p in pts]
        return [v - (ox if (i & 1) == 0 else oy) for i, v in enumerate(pts)]

    def line(self, pts, **kw):
        return self._d.line(self._p(pts), **kw)

    def polygon(self, pts, **kw):
        return self._d.polygon(self._p(pts), **kw)

    def rectangle(self, box, **kw):
        return self._d.rectangle(self._p(box), **kw)

    def rounded_rectangle(self, box, **kw):
        return self._d.rounded_rectangle(self._p(box), **kw)

    def ellipse(self, box, **kw):
        return self._d.ellipse(self._p(box), **kw)

    def arc(self, box, start, end, **kw):
        return self._d.arc(self._p(box), start, end, **kw)

    def text(self, xy, text, **kw):
        return self._d.text((xy[0] - self._ox, xy[1] - self._oy), text, **kw)


class _Tile:
    """One independently updated slice of the widget (BASE crop + additive light).

    Only tiles whose quantized state key changed are redrawn, downsampled,
    composited and uploaded to Tk, so unchanged parts cost nothing per frame.
    """
    __slots__ = ("cvs", "x0", "y0", "x1", "y1", "w", "h", "base", "light", "photo",
                 "draw", "keyfn", "shown", "item", "last")

    def __init__(self, cvs, base, x0, y0, x1, y1, draw, keyfn, visible=True):
        self.cvs = cvs
        self.x0, self.y0, self.x1, self.y1 = int(x0), int(y0), int(x1), int(y1)
        self.w = self.x1 - self.x0
        self.h = self.y1 - self.y0
        self.base = base.crop((self.x0, self.y0, self.x1, self.y1))
        self.light = Image.new("RGB", (self.w * S, self.h * S), (0, 0, 0))
        self.photo = ImageTk.PhotoImage(self.base)
        self.draw = draw
        self.keyfn = keyfn
        self.shown = bool(visible)
        self.last = None
        self.item = cvs.create_image(self.x0, self.y0, image=self.photo, anchor="nw",
                                     state="normal" if visible else "hidden")

    def render(self, now):
        key = self.keyfn(now)
        if key is None:
            if self.shown:
                self.shown = False
                self.cvs.itemconfigure(self.item, state="hidden")
            return
        if not self.shown:
            self.shown = True
            self.last = None
            self.cvs.itemconfigure(self.item, state="normal")
        if self.last is not None and key == self.last:
            return
        self.last = key
        lt = self.light
        lt.paste((0, 0, 0), (0, 0, self.w * S, self.h * S))
        d = _ShiftDraw(ImageDraw.Draw(lt, "RGBA"), self.x0 * S, self.y0 * S)
        self.draw(d, now)
        self.photo.paste(ImageChops.add(self.base, lt.reduce(2)))


# ------------------------------------------------------------------ app
CONFIG_DIR = os.path.join(os.environ.get("APPDATA") or os.path.expanduser("~"), "TelemetryOS")
CONFIG_PATH = os.path.join(CONFIG_DIR, "config.json")


def load_config():
    try:
        with open(CONFIG_PATH, "r", encoding="utf-8") as f:
            d = json.load(f)
            return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def save_config(cfg):
    try:
        os.makedirs(CONFIG_DIR, exist_ok=True)
        with open(CONFIG_PATH, "w", encoding="utf-8") as f:
            json.dump(cfg, f)
    except Exception:
        pass


def fmt_speed(v):
    if v < 10.0:
        return "%.2f" % v
    if v < 100.0:
        return "%.1f" % v
    return "%.0f" % clamp(v, 0.0, 999.0)


def main():
    global BASE, PHOTO, TAG_W
    cfg = load_config()
    win = tk.Tk()
    win.title("System Monitor")
    win.overrideredirect(True)
    win.configure(bg=TRANSP)
    win.attributes("-transparentcolor", TRANSP)
    win.attributes("-topmost", False)
    canvas = tk.Canvas(win, width=W, height=H, bg=TRANSP, highlightthickness=0, bd=0)
    canvas.pack()

    fams = set(tkfont.families())
    if "Cascadia Mono" in fams:
        mono = "Cascadia Mono"
        mono_b = "Cascadia Mono SemiBold" if "Cascadia Mono SemiBold" in fams else mono
        bold_w = "normal" if mono_b != mono else "bold"
    elif "Consolas" in fams:
        mono, mono_b, bold_w = "Consolas", "Consolas", "bold"
    else:
        mono, mono_b, bold_w = "Courier New", "Courier New", "bold"
    F_MONO = tkfont.Font(family=mono, size=-9)
    F_MONO_B = tkfont.Font(family=mono_b, size=-9, weight=bold_w)
    F_STAT = tkfont.Font(family=mono, size=-10)
    F_STAT_B = tkfont.Font(family=mono_b, size=-10, weight=bold_w)
    F_SPEC = tkfont.Font(family=mono_b, size=-12, weight=bold_w)
    F_TAB = tkfont.Font(family=mono_b, size=-10, weight=bold_w)
    F_TAG = tkfont.Font(family=mono, size=-8)
    F_HUB = tkfont.Font(family=mono_b, size=-9, weight=bold_w)
    PIPE = "\u2502"

    # header layout measured with the real Tk fonts
    status_lbl = "SYSTEM STATE:"
    lbl_w = F_STAT.measure(status_lbl)
    status_main_x = 28 + lbl_w + 5
    main_w = max(F_STAT_B.measure("NOMINAL"), F_STAT_B.measure("ELEVATED"), F_STAT_B.measure("CRITICAL"))
    status_temp_x = status_main_x + main_w + 5
    temp_w = max(F_STAT_B.measure("[100°C]"), F_STAT_B.measure("[--°C]"))
    sep1_x = status_temp_x + temp_w + 8
    bolt_x = sep1_x + 11
    power_x = bolt_x + 10
    sep2_x = power_x + F_STAT_B.measure("999W") + 6
    osc_x0 = clamp(sep2_x + 8, 256.0, W - 20.0 - OSC_W)
    osc_x1 = osc_x0 + OSC_W
    tag_w = F_TAG.measure("PKG SENSORS")
    cores_n = psutil.cpu_count(logical=True) or 1
    layout = {"cores": cores_n, "tag_w": tag_w, "bolt_x": bolt_x, "power_x": power_x,
              "status_main_x": status_main_x, "status_temp_x": status_temp_x,
              "sep1_x": sep1_x, "sep2_x": sep2_x, "osc0": osc_x0, "osc1": osc_x1}
    TAG_W = tag_w

    BASE = build_static(layout)
    PHOTO = ImageTk.PhotoImage(BASE)
    base_item = canvas.create_image(0, 0, image=PHOTO, anchor="nw")

    # privacy pills (pre-composited over the base so their outline stays exact)
    pill_photos = {}
    for kind, px in (("cam", PILL_X0), ("mic", PILL_X1)):
        for active in (False, True):
            crop = BASE.crop((px, PILL_Y0, px + PILL_W, PILL_Y0 + PILL_H)).convert("RGBA")
            crop.alpha_composite(_pill_sprite(kind, active))
            pill_photos[(kind, active)] = ImageTk.PhotoImage(crop.convert("RGB"))
    pill_items = {
        "cam": canvas.create_image(PILL_X0, PILL_Y0, image=pill_photos[("cam", False)], anchor="nw"),
        "mic": canvas.create_image(PILL_X1, PILL_Y0, image=pill_photos[("mic", False)], anchor="nw"),
    }
    pill_state = {"cam": False, "mic": False}

    # header texts
    t_status_lbl = canvas.create_text(28, STATUS_Y, text=status_lbl, anchor="w", fill="#c6d3e6", font=F_STAT)
    t_status_main = canvas.create_text(status_main_x, STATUS_Y, text="NOMINAL", anchor="w", fill=C_STATUS_GREEN, font=F_STAT_B)
    t_status_temp = canvas.create_text(status_temp_x, STATUS_Y, text="[--°C]", anchor="w", fill=C_STATUS_GREEN, font=F_STAT_B)
    canvas.create_line(sep1_x, STATUS_Y - 8, sep1_x, STATUS_Y + 8, fill="#4a5d7c", width=1)
    canvas.create_line(sep2_x, STATUS_Y - 8, sep2_x, STATUS_Y + 8, fill="#4a5d7c", width=1)
    t_power = canvas.create_text(power_x, STATUS_Y, text="---W", anchor="w", fill="#eef4ff", font=F_STAT_B)

    # card texts
    tab_items, tag_items, spec_items, micro_items = {}, {}, {}, {}
    for i, key in enumerate(KEYS):
        y0 = card_y0(i)
        acc = ACCENTS[key]
        tab_items[key] = canvas.create_text(CARD_X0 + 9, y0 + 9, text=SECTION_TITLES[key], anchor="w",
                                            fill="#061320", font=F_TAB)
        tag_items[key] = canvas.create_text(CARD_X1 - 13, y0 + 9, text=SECTION_TAGS[key], anchor="e",
                                            fill=hexc(mix(acc, (150, 170, 200), 0.42)), font=F_TAG)
        spec_items[key] = canvas.create_text(GX0, y0 + (DISK_SPEC_Y if key == "disk" else SPEC_Y), text="",
                                             anchor="w", fill=hexc(mix(acc, WHITE, 0.72)), font=F_SPEC)
        micro_items[key] = canvas.create_text(GX0, y0 + MICRO_Y, text="", anchor="w", fill=C_MICRO, font=F_MONO)
    # disk R/W line
    t_diskrw = canvas.create_text(GX0, card_y0(3) + DISK_RW_Y, text="READ: -- MB/s", anchor="w",
                                  fill="#f2d3a0", font=F_MONO)
    # CPU ring hub text
    hy = card_y0(0) + RING_CY_OFF
    canvas.create_text(RING_CX, hy - 5.5, text="CORE", anchor="center", fill="#d6f8ff", font=F_HUB)
    canvas.create_text(RING_CX, hy + 6.5, text="LOAD", anchor="center", fill=hexc(ACCENT_TINT["cpu"]), font=F_HUB)
    # RAM ring hub text
    canvas.create_text(RING_CX, card_y0(2) + RING_CY_OFF, text="MEM", anchor="center",
                       fill=hexc(mix(ACCENTS["ram"], WHITE, 0.28)), font=F_TAG)

    # footer (positions computed dynamically by place_footer)
    t_up = canvas.create_text(14, FOOTER_Y, text="▲ 0.00 MB/s", anchor="w", fill=C_UP, font=F_MONO)
    t_down = canvas.create_text(0, FOOTER_Y, text="▼ 0.00 MB/s", anchor="w", fill=C_DOWN, font=F_MONO)
    t_dot1 = canvas.create_text(0, FOOTER_Y, text="•", anchor="w", fill="#65789a", font=F_MONO)
    t_core = canvas.create_text(0, FOOTER_Y, text="CORE TEMP: --°C", anchor="w", fill="#b9c6da", font=F_MONO)
    t_dot2 = canvas.create_text(0, FOOTER_Y, text="•", anchor="w", fill="#65789a", font=F_MONO)
    t_top = canvas.create_text(0, FOOTER_Y, text="TOP: --", anchor="w", fill="#d3deee", font=F_MONO)

    # hover close badge
    close_photos = {False: ImageTk.PhotoImage(make_close_sprite(False)),
                    True: ImageTk.PhotoImage(make_close_sprite(True))}
    close_item = canvas.create_image(CLOSE_X, CLOSE_Y, image=close_photos[False], anchor="nw", state="hidden")

    # ---- Win32: bottom layer, never activate, no taskbar button ----
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    GWL_EXSTYLE = -20
    WS_EX_NOACTIVATE = 0x08000000
    WS_EX_TOOLWINDOW = 0x00000080
    SWP_NOSIZE = 0x0001
    SWP_NOMOVE = 0x0002
    SWP_NOACTIVATE = 0x0010
    SWP_FRAMECHANGED = 0x0020
    HWND_BOTTOM = 1
    HWND_TOPMOST = -1

    class RECT(ctypes.Structure):
        _fields_ = [("left", wt.LONG), ("top", wt.LONG), ("right", wt.LONG), ("bottom", wt.LONG)]

    def work_area():
        rc = RECT()
        try:
            user32.SystemParametersInfoW(0x0030, 0, ctypes.byref(rc), 0)
            return rc.left, rc.top, rc.right, rc.bottom
        except Exception:
            return 0, 0, win.winfo_screenwidth(), win.winfo_screenheight()

    wa = work_area()
    xpos = wa[2] - W - 8
    ypos = wa[3] - H - 6
    try:
        vx, vy = user32.GetSystemMetrics(76), user32.GetSystemMetrics(77)
        vw, vh = user32.GetSystemMetrics(78), user32.GetSystemMetrics(79)
        if vw <= 0 or vh <= 0:
            vx, vy, vw, vh = wa[0], wa[1], wa[2] - wa[0], wa[3] - wa[1]
    except Exception:
        vx, vy, vw, vh = wa[0], wa[1], wa[2] - wa[0], wa[3] - wa[1]
    if isinstance(cfg.get("x"), (int, float)) and isinstance(cfg.get("y"), (int, float)):
        cx_, cy_ = int(cfg["x"]), int(cfg["y"])
        if vx - W + 90 <= cx_ <= vx + vw - 90 and vy - 60 <= cy_ <= vy + vh - H + 30:
            xpos, ypos = cx_, cy_
    win.geometry("%dx%d+%d+%d" % (W, H, xpos, ypos))
    win.update()

    get_long = user32.GetWindowLongPtrW
    set_long = user32.SetWindowLongPtrW
    get_long.restype = ctypes.c_longlong
    get_long.argtypes = [wt.HWND, ctypes.c_int]
    set_long.restype = ctypes.c_longlong
    set_long.argtypes = [wt.HWND, ctypes.c_int, ctypes.c_longlong]

    def style_overlay(hwnd_):
        try:
            ex = get_long(hwnd_, GWL_EXSTYLE)
            set_long(hwnd_, GWL_EXSTYLE, ex | WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW)
        except Exception:
            pass

    hwnd = user32.GetParent(win.winfo_id()) or win.winfo_id()
    style_overlay(hwnd)

    topmost = tk.BooleanVar(value=bool(cfg.get("topmost", False)))
    if topmost.get():
        win.attributes("-topmost", True)

    def send_to_back():
        if topmost.get():
            return
        try:
            user32.SetWindowPos(hwnd, HWND_BOTTOM, 0, 0, 0, 0,
                                SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE | SWP_FRAMECHANGED)
        except Exception:
            pass

    def persist():
        save_config({"x": win.winfo_x(), "y": win.winfo_y(), "topmost": bool(topmost.get())})

    # ---- custom glass context menu ----
    popup = tk.Toplevel(win)
    popup.withdraw()
    popup.overrideredirect(True)
    popup.configure(bg=TRANSP)
    popup.attributes("-transparentcolor", TRANSP)
    popup.attributes("-topmost", True)
    pcanvas = tk.Canvas(popup, width=POP_W, height=POP_H, bg=TRANSP, highlightthickness=0, bd=0)
    pcanvas.pack()
    pop_sprites = {}

    def pop_sprite(hover):
        key = (hover, bool(topmost.get()))
        if key not in pop_sprites:
            pop_sprites[key] = ImageTk.PhotoImage(make_popup_sprite(hover, bool(topmost.get())))
        return pop_sprites[key]

    pop_item = pcanvas.create_image(0, 0, anchor="nw", image=pop_sprite(-1))
    pop_state = {"hover": -1, "open": False}

    def pop_row(y):
        if 8 <= y < 43:
            return 0
        if 44 <= y < 78:
            return 1
        return -1

    def pop_set_hover(r):
        if r != pop_state["hover"]:
            pop_state["hover"] = r
            pcanvas.itemconfigure(pop_item, image=pop_sprite(r))

    def hide_menu(e=None):
        if not pop_state["open"]:
            return
        pop_state["open"] = False
        try:
            popup.grab_release()
        except Exception:
            pass
        popup.withdraw()

    def pop_motion(e):
        pop_set_hover(pop_row(e.y))

    def pop_leave(e):
        pop_set_hover(-1)

    def pop_press(e):
        if not (0 <= e.x < POP_W and 0 <= e.y < POP_H):
            hide_menu()
            return "break"
        r = pop_row(e.y)
        if r == 0:
            hide_menu()
            topmost.set(not topmost.get())
            win.attributes("-topmost", bool(topmost.get()))
            if not topmost.get():
                send_to_back()
            persist()
        elif r == 1:
            hide_menu()
            persist()
            win.destroy()
        return "break"

    pcanvas.bind("<Motion>", pop_motion)
    pcanvas.bind("<Leave>", pop_leave)
    pcanvas.bind("<ButtonPress-1>", pop_press)
    pcanvas.bind("<ButtonPress-3>", lambda e: hide_menu())
    popup.bind("<Escape>", hide_menu)
    popup.bind("<FocusOut>", hide_menu)

    def show_menu(e):
        if pop_state["open"]:
            hide_menu()
            return
        hide_tip()
        x_ = min(max(8, e.x_root - 24), win.winfo_screenwidth() - POP_W - 8)
        y_ = e.y_root - POP_H - 8
        if y_ < 8:
            y_ = e.y_root + 14
        popup.geometry("%dx%d+%d+%d" % (POP_W, POP_H, x_, y_))
        pop_state["hover"] = -1
        pcanvas.itemconfigure(pop_item, image=pop_sprite(-1))
        popup.deiconify()
        popup.lift()
        popup.update_idletasks()
        try:
            style_overlay(user32.GetParent(popup.winfo_id()) or popup.winfo_id())
        except Exception:
            pass
        pop_state["open"] = True
        try:
            popup.grab_set()
        except Exception:
            pass
        popup.focus_force()

    # ---- hover tooltip (top-3 processes per module) ----
    state = {"tops": {k: [] for k in KEYS}, "top_ram": ("", 0.0)}
    tip = tk.Toplevel(win)
    tip.withdraw()
    tip.overrideredirect(True)
    tip.configure(bg=TRANSP)
    tip.attributes("-transparentcolor", TRANSP)
    tip.attributes("-topmost", True)
    tcanvas = tk.Canvas(tip, width=TIP_W, height=TIP_H, bg=TRANSP, highlightthickness=0, bd=0)
    tcanvas.pack()
    tip_photos = {k: ImageTk.PhotoImage(build_tooltip_bg(k)) for k in KEYS}
    tip_bg_item = tcanvas.create_image(0, 0, anchor="nw", image=tip_photos["cpu"])
    tip_rank, tip_name, tip_val = [], [], []
    for r, ry in enumerate(TIP_ROWS_Y):
        tip_rank.append(tcanvas.create_text(13, ry, text="%02d" % (r + 1), anchor="w", fill="#5f7492", font=F_MONO))
        tip_name.append(tcanvas.create_text(33, ry, text="", anchor="w", fill="#dfe8f5", font=F_MONO))
        tip_val.append(tcanvas.create_text(TIP_W - 12, ry, text="", anchor="e", fill="#a9b9d0", font=F_MONO))
    tip_state = {"visible": False, "hwnd": None}
    hover = {"card": -1, "after": None}

    def update_tip_texts():
        idx = hover["card"]
        if idx < 0:
            return
        key = KEYS[idx]
        rows = state["tops"].get(key, [])
        val_col = hexc(mix(ACCENTS[key], WHITE, 0.48))
        rank_col = hexc(mix(ACCENTS[key], (70, 88, 118), 0.45))
        for r in range(3):
            tcanvas.itemconfigure(tip_rank[r], fill=rank_col)
            if r < len(rows):
                nm, val = rows[r]
                if len(nm) > 21:
                    nm = nm[:20] + "…"
                tcanvas.itemconfigure(tip_name[r], text=nm)
                tcanvas.itemconfigure(tip_val[r], text=val, fill=val_col)
            else:
                tcanvas.itemconfigure(tip_name[r], text="—")
                tcanvas.itemconfigure(tip_val[r], text="", fill=val_col)

    def hide_tip():
        hover["card"] = -1
        if hover["after"] is not None:
            try:
                win.after_cancel(hover["after"])
            except Exception:
                pass
            hover["after"] = None
        if tip_state["visible"]:
            tip_state["visible"] = False
            try:
                tip.withdraw()
            except Exception:
                pass

    def show_tip(idx):
        hover["after"] = None
        if hover["card"] != idx or pop_state["open"]:
            return
        key = KEYS[idx]
        tcanvas.itemconfigure(tip_bg_item, image=tip_photos[key])
        update_tip_texts()
        wx_, wy_ = win.winfo_x(), win.winfo_y()
        if wx_ - TIP_W - 10 >= 4:
            tx_ = wx_ - TIP_W - 10
        else:
            tx_ = min(win.winfo_screenwidth() - TIP_W - 4, wx_ + W + 10)
        ty_ = int(clamp(wy_ + card_y0(idx) - 4, 8, win.winfo_screenheight() - TIP_H - 8))
        tip.geometry("%dx%d+%d+%d" % (TIP_W, TIP_H, tx_, ty_))
        tip.deiconify()
        tip.lift()
        tip.update_idletasks()
        if tip_state["hwnd"] is None:
            h = user32.GetParent(tip.winfo_id()) or tip.winfo_id()
            tip_state["hwnd"] = h
            style_overlay(h)
        try:
            user32.SetWindowPos(tip_state["hwnd"], HWND_TOPMOST, 0, 0, 0, 0,
                                SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE | SWP_FRAMECHANGED)
        except Exception:
            pass
        tip_state["visible"] = True


    # ---- mouse interaction ----
    dragging = {"active": False}

    def over_close(x, y):
        return CLOSE_X <= x <= CLOSE_X + CLOSE_D and CLOSE_Y <= y <= CLOSE_Y + CLOSE_D

    def card_at_y(y):
        for i in range(len(KEYS)):
            y0 = card_y0(i)
            if y0 - 4 <= y <= y0 + CARD_H + 4:
                return i
        return -1

    def on_motion(e):
        if over_close(e.x, e.y):
            canvas.itemconfigure(close_item, state="normal", image=close_photos[True])
        else:
            canvas.itemconfigure(close_item, state="normal", image=close_photos[False])
        if dragging["active"] or pop_state["open"]:
            hide_tip()
            return
        idx = card_at_y(e.y)
        if idx != hover["card"]:
            if tip_state["visible"] or hover["after"] is not None:
                hide_tip()
            hover["card"] = idx
            if idx >= 0:
                hover["after"] = win.after(280, lambda i=idx: show_tip(i))

    def on_leave(e):
        canvas.itemconfigure(close_item, state="hidden")
        hide_tip()

    canvas.bind("<Motion>", on_motion)
    canvas.bind("<Leave>", on_leave)

    drag_state = {}

    def on_press(e):
        if over_close(e.x, e.y):
            persist()
            win.destroy()
            return
        if pop_state["open"]:
            return
        hide_tip()
        dragging["active"] = True
        drag_state["dx"] = e.x_root - win.winfo_x()
        drag_state["dy"] = e.y_root - win.winfo_y()

    def on_drag(e):
        if "dx" in drag_state:
            win.geometry("+%d+%d" % (e.x_root - drag_state["dx"], e.y_root - drag_state["dy"]))

    def on_release(e):
        if drag_state:
            drag_state.clear()
            dragging["active"] = False
            persist()
            if not topmost.get():
                send_to_back()

    canvas.bind("<ButtonPress-1>", on_press)
    canvas.bind("<B1-Motion>", on_drag)
    canvas.bind("<ButtonRelease-1>", on_release)
    canvas.bind("<Button-3>", show_menu)

    # ---- sensors & state ----
    sensors = Sensors()
    targets = {k: 0.0 for k in NUM_KEYS}
    disp = {k: 0.0 for k in NUM_KEYS}
    targets_cores = [0.0] * sensors.cores
    cores_disp = [0.0] * sensors.cores
    hist_cpu = deque([0.0] * HIST_N, maxlen=HIST_N)
    hist_gpu = deque([0.0] * HIST_N, maxlen=HIST_N)
    hist_used = deque([0.0] * HIST_N, maxlen=HIST_N)
    hist_cache = deque([0.0] * HIST_N, maxlen=HIST_N)
    hist_rd = deque([0.0] * HIST_N, maxlen=HIST_N)
    hist_wr = deque([0.0] * HIST_N, maxlen=HIST_N)
    alert = {k: 0.0 for k in KEYS}
    FRAME_MS = 33
    FRAME_DT = FRAME_MS / 1000.0
    RATE = {k: -math.log(1.0 - min(0.95, max(0.01, v))) / 0.14 for k, v in SMOOTH.items()}
    RATE_DEF = RATE.get("cpu", 1.247)
    RATE_CORES = -math.log(1.0 - 0.22) / 0.14
    RATE_ALERT = -math.log(1.0 - 0.12) / 0.14
    RATE_HIST = 0.16
    clk = {"last": None, "hist": None, "next": None}
    seen = {"status": None, "temp": None, "power": None, "spec": {}, "micro": {}, "rw": None,
            "foot": None, "footkey": None}
    privacy = {"t": -10.0, "cam": False, "mic": False}
    static = {"gpu_name": "", "vram_type": "", "vram_used_gb": 0.0, "vram_total_gb": 0.0,
              "mem_type": "", "mem_speed": 0, "disk_type": ""}

    def alert_target_for(k):
        if k == "cpu":
            return 1.0 if (targets["cpu"] > 80.0 or targets["temp_cpu"] > 80.0) else 0.0
        if k == "gpu":
            return 1.0 if (targets["gpu"] > 80.0 or targets["temp_gpu"] > 80.0) else 0.0
        if k == "ram":
            return 1.0 if targets["ram"] > 80.0 else 0.0
        return 1.0 if (targets["disk"] > 85.0 or targets["active"] > 80.0) else 0.0

    def build_specs():
        cn = sensors.cores
        cs = "CPU // %d CORE%s · %.2f GHz" % (cn, "" if cn == 1 else "S", disp["ghz_cpu"])
        gname = static["gpu_name"] or "GPU"
        vtype = static["vram_type"]
        vu = static["vram_used_gb"]
        vt = static["vram_total_gb"]
        if vt > 0.05:
            tail = " - %.1f/%.1f GB%s" % (vu, vt, (" " + vtype) if vtype else "")
        else:
            tail = " - %.1f GB%s" % (vu, (" " + vtype) if vtype else "")
        while len("GPU // " + gname + tail) > 33 and len(gname) > 3:
            gname = gname[:-1]
        gs = "GPU // " + gname + tail
        mt = static["mem_type"]
        ms = int(static["mem_speed"] or 0)
        ru, rt = disp["ram_used_gb"], disp["ram_total_gb"]
        rs = "MEM // %.1f/%.1fGB%s · %d MT/s" % (ru, rt, (" " + mt) if mt else "", ms) if ms else \
            "MEM // %.1f/%.1fGB%s" % (ru, rt, (" " + mt) if mt else "")
        if len(rs) > 33 and ms:
            rs = "MEM // %.1f/%.1fGB%s · %dMT/s" % (ru, rt, (" " + mt) if mt else "", ms)
        if len(rs) > 33:
            rs = "MEM // %.1f/%.1f%s · %dMT/s" % (ru, rt, (" " + mt) if mt else "", ms)
        if len(rs) > 33:
            rs = rs[:33]
        dt = static["disk_type"]
        ds = "DISK // %sC: %.0f/%.0f GB" % ((dt + " ") if dt else "", disp["disk_used_gb"], disp["disk_total_gb"])
        if len(ds) > 33:
            ds = ds[:33]
        return {"cpu": cs, "gpu": gs, "ram": rs, "disk": ds}

    def update_tip_if_visible():
        if tip_state["visible"]:
            update_tip_texts()

    def apply_snapshot(snap, initial=False):
        for k in NUM_KEYS:
            targets[k] = float(snap.get(k) or 0.0)
        tcores = list(snap.get("cores") or [])
        targets_cores[:] = (tcores + [0.0] * sensors.cores)[:sensors.cores]
        static["gpu_name"] = snap.get("gpu_name") or static["gpu_name"] or "GPU"
        static["vram_type"] = snap.get("vram_type") or static["vram_type"]
        static["vram_used_gb"] = float(snap.get("vram_used") or 0.0) / GB
        static["vram_total_gb"] = float(snap.get("vram_total") or 0.0)
        if snap.get("mem_type"):
            static["mem_type"] = snap["mem_type"]
        if snap.get("mem_speed"):
            static["mem_speed"] = int(snap["mem_speed"])
        if snap.get("disk_type"):
            static["disk_type"] = snap["disk_type"]
        if initial:
            for k in NUM_KEYS:
                disp[k] = targets[k]
            cores_disp[:] = list(targets_cores)
            for h, v in ((hist_cpu, disp["cpu"]), (hist_gpu, disp["gpu"]), (hist_used, disp["ram"]),
                         (hist_cache, disp["cached_pct"]), (hist_rd, disp["rd"]), (hist_wr, disp["wr"])):
                for _ in range(HIST_N):
                    h.append(v)
            for k in KEYS:
                alert[k] = alert_target_for(k)
        state["tops"] = snap.get("tops") or {k: [] for k in KEYS}
        state["top_ram"] = snap.get("top_ram") or ("", 0.0)
        update_tip_if_visible()

    snap = sensors.poll()
    apply_snapshot(snap, initial=True)
    sensors.latest = snap
    sensors.ver = 1
    sensors.start()
    start_privacy_probe()

    def place_footer(tc):
        up_txt = "▲ %s MB/s" % fmt_speed(disp["up"])
        down_txt = "▼ %s MB/s" % fmt_speed(disp["down"])
        nm_, gb_ = state["top_ram"]
        core_full = "CORE TEMP: %d°C" % int(round(tc))
        core_short = "CORE %d°C" % int(round(tc))
        wdot = F_MONO.measure("•")
        m_up, m_dn = F_MONO.measure(up_txt), F_MONO.measure(down_txt)
        avail = W - 28.0
        gmin = 5.0

        def top_for(ntxt):
            if not nm_:
                return "TOP: --"
            return "TOP: %s (%.1f GB)" % (short_name(nm_, ntxt), gb_)

        def total_of(c_txt, t_txt):
            return m_up + m_dn + wdot * 2 + F_MONO.measure(c_txt) + F_MONO.measure(t_txt) + gmin * 5

        core_txt = core_full
        top_txt = top_for(12)
        if total_of(core_txt, top_txt) > avail:
            core_txt = core_short
            if nm_ and total_of(core_txt, top_txt) > avail:
                for k in (11, 10, 9, 8, 7, 6, 5, 4):
                    top_txt = top_for(k)
                    if total_of(core_txt, top_txt) <= avail:
                        break
        cw_ = F_MONO.measure(core_txt)
        tw_ = F_MONO.measure(top_txt)
        content = m_up + m_dn + wdot * 2 + cw_ + tw_
        extra = max(0.0, avail - (content + gmin * 5))
        g = [gmin + extra / 5.0] * 5
        x = 14.0
        canvas.coords(t_up, x, FOOTER_Y)
        x += m_up + g[0]
        canvas.coords(t_down, x, FOOTER_Y)
        x += m_dn + g[1]
        canvas.coords(t_dot1, x, FOOTER_Y)
        x += wdot + g[2]
        canvas.coords(t_core, x, FOOTER_Y)
        x += cw_ + g[3]
        canvas.coords(t_dot2, x, FOOTER_Y)
        x += wdot + g[4]
        canvas.coords(t_top, x, FOOTER_Y)
        canvas.itemconfigure(t_up, text=up_txt)
        canvas.itemconfigure(t_down, text=down_txt)
        canvas.itemconfigure(t_core, text=core_txt)
        canvas.itemconfigure(t_top, text=top_txt)

    # ---- tiled renderer: every gauge / graph / pct / strip is its own small image ----
    _keep_below = set([base_item] + list(pill_items.values()))
    _pre_tiles = [it for it in canvas.find_all() if it not in _keep_below]
    tile_list = []
    tiles = {}

    def _tile(name, x0, y0, x1, y1, draw, keyfn, visible=True):
        t = _Tile(canvas, BASE, x0, y0, x1, y1, draw, keyfn, visible)
        tiles[name] = t
        tile_list.append(t)
        return t

    def _aqv(k):
        return int(alert[k] * 24.0 + 0.5) / 24.0

    _tile("osc", int(layout["osc0"]) - 5, STATUS_Y - 12, int(layout["osc1"]) + 6, STATUS_Y + 12,
          lambda d, now: draw_osc(d, disp["cpu"], now, layout["osc0"], layout["osc1"]),
          lambda now: int(now * 10.0))

    for i, k in enumerate(KEYS):
        y0 = card_y0(i)
        cy = y0 + RING_CY_OFF

        def _pct_draw(d, now, k=k, y0=y0):
            draw_big_pct(d, y0, int(round(clamp(disp[k], 0.0, 100.0))), k, _aqv(k))

        def _pct_key(now, k=k):
            return (int(round(clamp(disp[k], 0.0, 100.0))), int(alert[k] * 24.0 + 0.5))

        _tile("pct_" + k, 16, y0 + 25, 98, y0 + 63, _pct_draw, _pct_key)

        if k == "cpu":
            def _ring_draw(d, now, cy=cy):
                draw_ring_light(d, "cpu", RING_CX, cy, disp["cpu"] / 100.0, _aqv("cpu"), now)

            def _ring_key(now):
                return (int(round(clamp(disp["cpu"] / 100.0, 0.0, 1.0) * 180.0)),
                        int(alert["cpu"] * 24.0 + 0.5))
        elif k == "gpu":
            def _ring_draw(d, now, cy=cy):
                draw_ring_light(d, "gpu", RING_CX, cy, disp["gpu"] / 100.0, _aqv("gpu"), now)

            def _ring_key(now):
                return int(now * 15.0)
        elif k == "ram":
            def _ring_draw(d, now, cy=cy):
                draw_ring_light(d, "ram", RING_CX, cy, disp["ram"] / 100.0, _aqv("ram"), now,
                                cached_p=disp["cached_pct"] / 100.0)

            def _ring_key(now):
                return (int(round(clamp(disp["ram"] / 100.0, 0.0, 1.0) * 180.0)),
                        int(round(clamp(disp["cached_pct"] / 100.0, 0.0, 1.0) * 180.0)),
                        int(alert["ram"] * 24.0 + 0.5))
        else:
            def _ring_draw(d, now, cy=cy):
                aq = _aqv("disk")
                draw_ring_light(d, "disk", RING_CX, cy, disp["disk"] / 100.0, aq, now)
                draw_disk_pct(d, RING_CX, cy, disp["disk"], aq)

            def _ring_key(now):
                return (int(round(clamp(disp["disk"] / 100.0, 0.0, 1.0) * 180.0)),
                        int(alert["disk"] * 24.0 + 0.5))

        _tile("ring_" + k, 14, y0 + 64, 105, y0 + 148, _ring_draw, _ring_key)

    _core_rects = box_rects(card_y0(0), sensors.cores)
    _core_total = 1
    if _core_rects:
        _r0 = _core_rects[0]
        _core_total = len(box_cells(_r0[0], _r0[1], _r0[2], _r0[3], sensors.cores)[0])

    def _cores_key(now):
        out = []
        for v in cores_disp:
            vv = clamp(v / 100.0, 0.0, 1.0)
            lit = int(round(vv * _core_total))
            if vv > 0.02 and lit < 1:
                lit = 1
            out.append((lit, v >= 85.0))
        return tuple(out)

    _tile("cores", 105, card_y0(0) + 44, 343, card_y0(0) + 72,
          lambda d, now: draw_core_boxes_light(d, card_y0(0), cores_disp), _cores_key)

    def _hist_q(h, sc=0.5):
        return tuple(int(round(v * sc)) for v in h)

    def _g_cpu_key(now):
        return (_hist_q(hist_cpu), int(alert["cpu"] * 24.0 + 0.5))

    def _g_cpu_draw(d, now):
        draw_cpu_graph(d, 0, [v * 2.0 for v in _hist_q(hist_cpu)], _aqv("cpu"))

    def _g_gpu_draw(d, now):
        draw_gpu_graph(d, 1, hist_gpu, alert["gpu"], now)

    def _g_ram_key(now):
        return (_hist_q(hist_used), _hist_q(hist_cache), int(alert["ram"] * 24.0 + 0.5))

    def _g_ram_draw(d, now):
        aq = _aqv("ram")
        draw_ram_graph(d, 2, [v * 2.0 for v in _hist_q(hist_used)],
                       [v * 2.0 for v in _hist_q(hist_cache)], aq)

    def _g_disk_key(now):
        return (_hist_q(hist_rd, 2.0), _hist_q(hist_wr, 2.0), int(alert["disk"] * 24.0 + 0.5))

    def _g_disk_draw(d, now):
        draw_disk_graph(d, 3, [v * 0.5 for v in _hist_q(hist_rd, 2.0)],
                        [v * 0.5 for v in _hist_q(hist_wr, 2.0)], _aqv("disk"))

    _tile("graph_cpu", 106, card_y0(0) + 73, 342, card_y0(0) + 139, _g_cpu_draw, _g_cpu_key)
    _tile("graph_gpu", 106, card_y0(1) + 45, 342, card_y0(1) + 139, _g_gpu_draw, lambda now: int(now * 15.0))
    _tile("graph_ram", 106, card_y0(2) + 45, 342, card_y0(2) + 139, _g_ram_draw, _g_ram_key)
    _tile("graph_disk", 106, card_y0(3) + 53, 342, card_y0(3) + 139, _g_disk_draw, _g_disk_key)

    for i, k in enumerate(KEYS):
        y0 = card_y0(i)
        y1 = y0 + CARD_H

        def _alert_draw(d, now, i=i, k=k):
            draw_alert_border(d, i, _aqv(k), now)

        def _alert_key(now, k=k):
            if alert[k] < 0.02:
                return None
            return (int(alert[k] * 40.0 + 0.5), now)

        for sfx, (ax0, ay0, ax1, ay1) in (("t", (5, y0 - 3, 349, y0 + 24)),
                                          ("b", (5, y1 - 15, 349, y1 + 3)),
                                          ("l", (5, y0 + 24, 13, y1 - 15)),
                                          ("r", (343, y0 + 24, 351, y1 - 15))):
            _tile("alert_%s_%s" % (k, sfx), ax0, ay0, ax1, ay1, _alert_draw, _alert_key,
                  visible=False)

    # keep the Tk text items / close badge above the tile images
    for it in _pre_tiles:
        canvas.tag_raise(it)

    def render_frame(now):
        for t in tile_list:
            t.render(now)

    def tick():
        now = time.perf_counter()
        if now - _SENSOR_STATE["tick"] > 0.5:
            _SENSOR_STATE["tick"] = now
            maintain_sensor_link()
        if clk["last"] is None:
            dt = FRAME_DT
        else:
            dt = min(0.25, max(0.004, now - clk["last"]))
        clk["last"] = now
        if sensors.ver != seen.get("ver", 0) and sensors.latest is not None:
            seen["ver"] = sensors.ver
            apply_snapshot(sensors.latest)

        for k in NUM_KEYS:
            df = targets[k] - disp[k]
            if abs(df) > 0.004:
                disp[k] += df * (1.0 - math.exp(-dt * RATE.get(k, RATE_DEF)))
        kc = 1.0 - math.exp(-dt * RATE_CORES)
        for j in range(len(cores_disp)):
            dfc = targets_cores[j] - cores_disp[j]
            if abs(dfc) > 0.05:
                cores_disp[j] += dfc * kc
        ka = 1.0 - math.exp(-dt * RATE_ALERT)
        for k in KEYS:
            da = alert_target_for(k) - alert[k]
            if abs(da) > 0.002:
                alert[k] += da * ka
        series = ((hist_cpu, disp["cpu"]), (hist_gpu, disp["gpu"]), (hist_used, disp["ram"]),
                  (hist_cache, disp["cached_pct"]), (hist_rd, disp["rd"]), (hist_wr, disp["wr"]))
        if clk["hist"] is None or now - clk["hist"] >= RATE_HIST:
            if clk["hist"] is None:
                clk["hist"] = now
            else:
                clk["hist"] += RATE_HIST * int((now - clk["hist"]) / RATE_HIST)
            for h, v in series:
                h.append(v)
        else:
            for h, v in series:
                h[-1] = v

        # ---- privacy pills ----
        if now - privacy["t"] > 0.6:
            privacy["t"] = now
            cam_on = _consent_active("webcam")
            mic_on = _consent_active("microphone")
            if cam_on != privacy["cam"]:
                privacy["cam"] = cam_on
                canvas.itemconfigure(pill_items["cam"], image=pill_photos[("cam", cam_on)])
            if mic_on != privacy["mic"]:
                privacy["mic"] = mic_on
                canvas.itemconfigure(pill_items["mic"], image=pill_photos[("mic", mic_on)])

        # ---- header texts ----
        tc = disp["temp_cpu"]
        any_alert = False
        for k in KEYS:
            if alert[k] > 0.5:
                any_alert = True
                break
        if any_alert:
            if disp["cpu"] > 88.0 or tc > 85.0 or disp["temp_gpu"] > 85.0:
                st_txt, st_col = "CRITICAL", C_STATUS_BAD
            else:
                st_txt, st_col = "ELEVATED", C_STATUS_WARN
        else:
            st_txt, st_col = "NOMINAL", C_STATUS_GREEN
        if seen["status"] != (st_txt, st_col):
            seen["status"] = (st_txt, st_col)
            canvas.itemconfigure(t_status_main, text=st_txt, fill=st_col)
        tcol = C_STATUS_BAD if tc > 80.0 else (C_STATUS_WARN if disp["temp_gpu"] > 80.0 else C_STATUS_GREEN)
        temp_txt = "[%d°C]" % int(round(tc))
        if seen["temp"] != (temp_txt, tcol):
            seen["temp"] = (temp_txt, tcol)
            canvas.itemconfigure(t_status_temp, text=temp_txt, fill=tcol)
        pow_txt = "%dW" % int(round(disp["pwr_total"]))
        if seen["power"] != pow_txt:
            seen["power"] = pow_txt
            canvas.itemconfigure(t_power, text=pow_txt)

        # ---- spec rows ----
        specs = build_specs()
        for k in KEYS:
            if seen["spec"].get(k) != specs[k]:
                seen["spec"][k] = specs[k]
                canvas.itemconfigure(spec_items[k], text=specs[k])

        # ---- micro metric rows ----
        cpu_m = "TEMP:%.0f°C%sLOAD:%.0f%%%sPWR:%.1fW%sCLK:%.2fGHz" % (
            disp["temp_cpu"], PIPE, disp["cpu"], PIPE, disp["pwr_cpu"], PIPE, disp["ghz_cpu"])
        gpu_m = "TEMP:%.0f°C%sVRAM:%.0f%%%sFAN:%.0f%%%sPWR:%.1fW%s%.2fGHz" % (
            disp["temp_gpu"], PIPE, disp["vram_pct"], PIPE, disp["fan_gpu"], PIPE, disp["pwr_gpu"], PIPE, disp["ghz_gpu"])
        if len(gpu_m) > 47:
            gpu_m = "T%.0f°C%sVRAM:%.0f%%%sFAN:%.0f%%%sPWR:%.1fW%s%.2fGHz" % (
                disp["temp_gpu"], PIPE, disp["vram_pct"], PIPE, disp["fan_gpu"], PIPE, disp["pwr_gpu"], PIPE, disp["ghz_gpu"])
        bus = int(round(disp["bus_mhz"])) if disp["bus_mhz"] > 1.0 else 0
        ram_m = "CACHE:%.1fGB%sFREE:%.1fGB%sPWR:%.1fW%sBUS:%sMHz" % (
            disp["cached_gb"], PIPE, disp["ram_free_gb"], PIPE, disp["pwr_ram"], PIPE, (str(bus) if bus else "--"))
        iop = disp["iops"]
        iops_s = ("%.1fK" % iop) if iop < 100.0 else ("%.0fK" % min(iop, 999.0))
        disk_m = "IOPS:%s%sHEALTH:%.0f%%%sACTIVE:%.0f%%%sPWR:%.1fW" % (
            iops_s, PIPE, disp["health"], PIPE, disp["active"], PIPE, disp["pwr_disk"])
        for k, txt_ in (("cpu", cpu_m), ("gpu", gpu_m), ("ram", ram_m), ("disk", disk_m)):
            if seen["micro"].get(k) != txt_:
                seen["micro"][k] = txt_
                canvas.itemconfigure(micro_items[k], text=txt_)

        # ---- disk R/W line ----
        def fmt_mbs(v):
            return ("%.1f" % v) if v < 100.0 else ("%.0f" % clamp(v, 0.0, 9999.0))

        rw_txt = "READ: %s MB/s%sWRITE: %s MB/s" % (fmt_mbs(disp["rd"]), PIPE, fmt_mbs(disp["wr"]))
        if seen["rw"] != rw_txt:
            seen["rw"] = rw_txt
            canvas.itemconfigure(t_diskrw, text=rw_txt)

        # ---- footer ----
        nm_, gb_ = state["top_ram"]
        fkey = (fmt_speed(disp["up"]), fmt_speed(disp["down"]), int(round(tc)), nm_, round(gb_, 1))
        if seen["footkey"] != fkey:
            seen["footkey"] = fkey
            place_footer(tc)

        render_frame(now)
        if clk["next"] is None:
            clk["next"] = now + FRAME_DT
        else:
            clk["next"] += FRAME_DT
        rem = clk["next"] - time.perf_counter()
        if rem < -0.06:
            clk["next"] = time.perf_counter() + FRAME_DT
            rem = FRAME_DT
        win.after(int(max(1.0, rem * 1000.0)), tick)

    try:
        _winmm = ctypes.WinDLL("winmm")
        _winmm.timeBeginPeriod(1)
    except Exception:
        _winmm = None
    win.after(900, launch_sensor_helper)
    tick()
    send_to_back()
    win.after(60, send_to_back)
    try:
        win.mainloop()
    finally:
        if _winmm is not None:
            try:
                _winmm.timeEndPeriod(1)
            except Exception:
                pass


_MUTEX = None


def _reg_ts(k, name):
    try:
        v, _ = winreg.QueryValueEx(k, name)
    except OSError:
        return 0
    if isinstance(v, bytes):
        return int.from_bytes(v, "little") if v else 0
    try:
        return int(v)
    except Exception:
        return 0


class _ComGuid(ctypes.Structure):
    _fields_ = [("Data1", wt.DWORD), ("Data2", wt.WORD), ("Data3", wt.WORD),
                ("Data4", ctypes.c_ubyte * 8)]

    def __init__(self, text):
        # Parse the GUID manually (no uuid import: it is not bundled in the frozen exe).
        h = text.strip("{}\r\n ").replace("-", "")
        if len(h) != 32:
            raise ValueError("bad guid: %r" % (text,))
        super().__init__(int(h[0:8], 16), int(h[8:12], 16), int(h[12:16], 16),
                         (ctypes.c_ubyte * 8)(*bytes.fromhex(h[16:32])))


def _com_fn(obj, idx, restype, *argtypes):
    vtbl = ctypes.cast(obj, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
    return ctypes.CFUNCTYPE(restype, ctypes.c_void_p, *argtypes)(vtbl[idx])


def _com_release(obj):
    if obj:
        try:
            _com_fn(obj, 2, ctypes.c_ulong)(obj)
        except Exception:
            pass


def _audio_dev_mic_active(dev, iid_mgr, iid_ctl2):
    """True if any WASAPI capture session on this endpoint is actively streaming."""
    mgr = ctypes.c_void_p()
    if _com_fn(dev, 3, ctypes.c_long, ctypes.POINTER(_ComGuid), ctypes.c_ulong,
               ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p))(
            dev, ctypes.byref(iid_mgr), 23, None, ctypes.byref(mgr)) != 0:
        return False
    try:
        senum = ctypes.c_void_p()
        if _com_fn(mgr, 5, ctypes.c_long, ctypes.POINTER(ctypes.c_void_p))(mgr, ctypes.byref(senum)) != 0:
            return False
        try:
            scnt = ctypes.c_uint(0)
            _com_fn(senum, 3, ctypes.c_long, ctypes.POINTER(ctypes.c_uint))(senum, ctypes.byref(scnt))
            for j in range(scnt.value):
                ctl = ctypes.c_void_p()
                if _com_fn(senum, 4, ctypes.c_long, ctypes.c_uint, ctypes.POINTER(ctypes.c_void_p))(
                        senum, j, ctypes.byref(ctl)) != 0:
                    continue
                try:
                    ctl2 = ctypes.c_void_p()
                    if _com_fn(ctl, 0, ctypes.c_long, ctypes.POINTER(_ComGuid), ctypes.POINTER(ctypes.c_void_p))(
                            ctl, ctypes.byref(iid_ctl2), ctypes.byref(ctl2)) != 0:
                        continue
                    try:
                        st = ctypes.c_int(0)
                        pid = ctypes.c_uint(0)
                        _com_fn(ctl2, 3, ctypes.c_long, ctypes.POINTER(ctypes.c_int))(ctl2, ctypes.byref(st))
                        _com_fn(ctl2, 14, ctypes.c_long, ctypes.POINTER(ctypes.c_uint))(ctl2, ctypes.byref(pid))
                        if st.value == 1 and pid.value > 0:
                            return True
                    finally:
                        _com_release(ctl2)
                finally:
                    _com_release(ctl)
        finally:
            _com_release(senum)
    finally:
        _com_release(mgr)
    return False


def _mic_in_use():
    """Real-time microphone use: is any app holding an active audio capture stream?

    Uses Core Audio (WASAPI) session state, which Windows updates the moment an app
    starts/stops recording (browsers, Telegram, Discord, OBS, WinMM apps, UWP apps).
    """
    try:
        ole32 = ctypes.WinDLL("ole32")
    except Exception:
        return False
    ole32.CoInitializeEx.argtypes = [ctypes.c_void_p, ctypes.c_ulong]
    ole32.CoInitializeEx.restype = ctypes.c_long
    ole32.CoCreateInstance.argtypes = [ctypes.POINTER(_ComGuid), ctypes.c_void_p, ctypes.c_ulong,
                                       ctypes.POINTER(_ComGuid), ctypes.POINTER(ctypes.c_void_p)]
    ole32.CoCreateInstance.restype = ctypes.c_long
    hr = ole32.CoInitializeEx(None, 0x0)
    did_init = hr in (0, 1)
    active = False
    enum_ = coll = None
    try:
        clsid = _ComGuid("BCDE0395-E52F-467C-8E3D-C4579291692E")
        iid_enum = _ComGuid("A95664D2-9614-4F35-A746-DE8DB63617E6")
        iid_mgr = _ComGuid("77AA99A0-1BD6-484F-8BC7-2C654C9A9B6F")
        iid_ctl2 = _ComGuid("bfb7ff88-7239-4fc9-8fa2-07c950be9c6d")
        enum_ = ctypes.c_void_p()
        if ole32.CoCreateInstance(ctypes.byref(clsid), None, 23, ctypes.byref(iid_enum),
                                  ctypes.byref(enum_)) != 0:
            enum_ = None
            return False
        coll = ctypes.c_void_p()
        # EnumAudioEndpoints(eCapture=1, DEVICE_STATE_ACTIVE=1)
        if _com_fn(enum_, 3, ctypes.c_long, ctypes.c_int, ctypes.c_ulong,
                   ctypes.POINTER(ctypes.c_void_p))(enum_, 1, 1, ctypes.byref(coll)) != 0:
            coll = None
            return False
        cnt = ctypes.c_uint(0)
        if _com_fn(coll, 3, ctypes.c_long, ctypes.POINTER(ctypes.c_uint))(coll, ctypes.byref(cnt)) != 0:
            return False
        for i in range(cnt.value):
            dev = ctypes.c_void_p()
            if _com_fn(coll, 4, ctypes.c_long, ctypes.c_uint,
                       ctypes.POINTER(ctypes.c_void_p))(coll, i, ctypes.byref(dev)) != 0:
                continue
            try:
                if _audio_dev_mic_active(dev, iid_mgr, iid_ctl2):
                    active = True
                    break
            finally:
                _com_release(dev)
    except Exception:
        active = False
    finally:
        _com_release(coll)
        _com_release(enum_)
        if did_init:
            try:
                ole32.CoUninitialize()
            except Exception:
                pass
    return active


def _consent_registry_active(kind):
    """Fallback / packaged-app check via Windows CapabilityAccessManager registry."""
    base = r"Software\Microsoft\Windows\CurrentVersion\CapabilityAccessManager\ConsentStore" + "\\" + kind
    active = False

    def check(path):
        nonlocal active
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path) as k:
                if _reg_ts(k, "LastUsedTimeStart") > 0 and _reg_ts(k, "LastUsedTimeStop") == 0:
                    active = True
        except OSError:
            pass

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, base) as root:
            i = 0
            while True:
                try:
                    sub = winreg.EnumKey(root, i)
                    i += 1
                except OSError:
                    break
                check(base + "\\" + sub)
                if sub.lower() == "nonpackaged":
                    try:
                        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, base + "\\NonPackaged") as npk:
                            j = 0
                            while True:
                                try:
                                    child = winreg.EnumKey(npk, j)
                                    j += 1
                                except OSError:
                                    break
                                check(base + "\\NonPackaged\\" + child)
                    except OSError:
                        pass
    except OSError:
        pass
    return active


_PRIVACY = {"mic": False, "cam": False, "started": False}


def _privacy_loop():
    while True:
        try:
            mic = _mic_in_use()
        except Exception:
            mic = False
        try:
            cam = _consent_registry_active("webcam")
        except Exception:
            cam = False
        _PRIVACY["mic"] = bool(mic)
        _PRIVACY["cam"] = bool(cam)
        time.sleep(0.5)


def start_privacy_probe():
    if _PRIVACY["started"]:
        return
    _PRIVACY["started"] = True
    try:
        threading.Thread(target=_privacy_loop, daemon=True).start()
    except Exception:
        _PRIVACY["started"] = False


def _consent_active(kind):
    """True while another application is actively using the microphone or webcam."""
    reg = _consent_registry_active(kind)
    if kind == "microphone":
        return bool(reg or _PRIVACY["mic"])
    if kind == "webcam":
        return bool(reg or _PRIVACY["cam"])
    return bool(reg)


def short_name(nm, n=11):
    if len(nm) <= n:
        return nm
    return nm[:max(1, n - 1)] + "…"


def _single_instance():
    """Return a mutex handle, or None if another widget instance is already running."""
    try:
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.CreateMutexW.argtypes = [ctypes.c_void_p, wt.BOOL, wt.LPCWSTR]
        k32.CreateMutexW.restype = wt.HANDLE
        h = k32.CreateMutexW(None, False, "Local\\SystemMonitorWidget_SingleInstance")
        if ctypes.get_last_error() == 183:
            return None
        return h if h else True
    except Exception:
        return True


if __name__ == "__main__":
    _MUTEX = _single_instance()
    if _MUTEX is not None:
        main()


