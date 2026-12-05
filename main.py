#!/usr/bin/env python3
"""Draw the Cutest Puppy -- make.fun bounty entry.

Pure Python stdlib (struct + zlib). Procedural pixel drawing onto an RGB
buffer, with a hand-written PNG encoder. Deterministic: no randomness.

Usage:
    python3 main.py            # writes /output/entry.png (default variant)
    python3 main.py 2 out.png  # variant 2 -> out.png
"""

import math
import os
import struct
import sys
import zlib

W = 768
H = 768

# Which variant is the final entry (1 = golden sitting, 2 = white with bow,
# 3 = brown sleeping). Set after comparing the three candidates.
DEFAULT_VARIANT = 1


# --------------------------------------------------------------------------
# Canvas: RGB buffer + shape primitives
# --------------------------------------------------------------------------

class Canvas:
    def __init__(self, w, h):
        self.w = w
        self.h = h
        self.buf = bytearray(w * h * 3)

    def px(self, x, y, color):
        x = int(x)
        y = int(y)
        if 0 <= x < self.w and 0 <= y < self.h:
            i = (y * self.w + x) * 3
            self.buf[i] = color[0]
            self.buf[i + 1] = color[1]
            self.buf[i + 2] = color[2]

    def blend(self, x, y, color, a):
        """Alpha-blend a color over the pixel (a in 0..1)."""
        x = int(x)
        y = int(y)
        if 0 <= x < self.w and 0 <= y < self.h:
            i = (y * self.w + x) * 3
            self.buf[i] = int(self.buf[i] * (1 - a) + color[0] * a)
            self.buf[i + 1] = int(self.buf[i + 1] * (1 - a) + color[1] * a)
            self.buf[i + 2] = int(self.buf[i + 2] * (1 - a) + color[2] * a)

    def hline(self, x0, x1, y, color):
        if y < 0 or y >= self.h:
            return
        x0 = max(0, int(x0))
        x1 = min(self.w - 1, int(x1))
        for x in range(x0, x1 + 1):
            i = (y * self.w + x) * 3
            self.buf[i] = color[0]
            self.buf[i + 1] = color[1]
            self.buf[i + 2] = color[2]

    def vgrad(self, y0, y1, c_top, c_bottom):
        """Vertical gradient between two rows."""
        for y in range(max(0, y0), min(self.h, y1)):
            t = (y - y0) / max(1, (y1 - y0))
            c = tuple(int(c_top[k] + (c_bottom[k] - c_top[k]) * t)
                      for k in range(3))
            self.hline(0, self.w - 1, y, c)

    def circle(self, cx, cy, r, color):
        self.ellipse(cx, cy, r, r, color)

    def ellipse(self, cx, cy, rx, ry, color):
        cx = int(cx)
        cy = int(cy)
        rx = int(rx)
        ry = int(ry)
        for dy in range(-ry, ry + 1):
            if ry == 0:
                continue
            t = 1.0 - (dy * dy) / float(ry * ry)
            if t < 0:
                continue
            dx = int(rx * math.sqrt(t))
            self.hline(cx - dx, cx + dx, cy + dy, color)

    def soft_ellipse(self, cx, cy, rx, ry, color, a):
        """Translucent ellipse (for blush / shading)."""
        rx = int(rx)
        ry = int(ry)
        for dy in range(-ry, ry + 1):
            if ry == 0:
                continue
            t = 1.0 - (dy * dy) / float(ry * ry)
            if t < 0:
                continue
            dx = int(rx * math.sqrt(t))
            for x in range(cx - dx, cx + dx + 1):
                self.blend(x, cy + dy, color, a)

    def poly(self, pts, color):
        """Filled polygon via scanline."""
        if len(pts) < 3:
            return
        ys = [p[1] for p in pts]
        y_min = max(0, int(min(ys)))
        y_max = min(self.h - 1, int(max(ys)))
        n = len(pts)
        for y in range(y_min, y_max + 1):
            xs = []
            for i in range(n):
                x0, y0 = pts[i]
                x1, y1 = pts[(i + 1) % n]
                if (y0 <= y < y1) or (y1 <= y < y0):
                    t = (y - y0) / float(y1 - y0)
                    xs.append(x0 + t * (x1 - x0))
            xs.sort()
            for i in range(0, len(xs) - 1, 2):
                self.hline(int(xs[i]), int(xs[i + 1]), y, color)

    def thick_line(self, x0, y0, x1, y1, width, color):
        """Thick line drawn as a chain of filled circles."""
        dist = math.hypot(x1 - x0, y1 - y0)
        steps = max(1, int(dist * 1.5))
        r = max(1, width // 2)
        for s in range(steps + 1):
            t = s / float(steps)
            self.circle(x0 + (x1 - x0) * t, y0 + (y1 - y0) * t, r, color)

    def arc(self, cx, cy, r, a0, a1, width, color):
        """Arc of a circle (angles in radians), drawn thick."""
        span = abs(a1 - a0)
        steps = max(4, int(span * r))
        for s in range(steps + 1):
            a = a0 + (a1 - a0) * s / float(steps)
            self.circle(cx + r * math.cos(a), cy + r * math.sin(a),
                        max(1, width // 2), color)

    def flower(self, cx, cy, petal, center, r=11):
        """Small 5-petal flower."""
        for k in range(5):
            a = -math.pi / 2 + k * 2 * math.pi / 5
            self.circle(cx + int(r * 0.62 * math.cos(a)),
                        cy + int(r * 0.62 * math.sin(a)),
                        int(r * 0.55), petal)
        self.circle(cx, cy, int(r * 0.42), center)

    def heart(self, cx, cy, s, color):
        """Small heart, s = overall size."""
        self.circle(cx - s // 3, cy - s // 5, s // 3, color)
        self.circle(cx + s // 3, cy - s // 5, s // 3, color)
        self.poly([(cx - s // 3 - s // 3, cy - s // 6),
                   (cx + s // 3 + s // 3, cy - s // 6),
                   (cx, cy + s)], color)

    def sparkle(self, cx, cy, r, color):
        """4-point star sparkle."""
        self.poly([(cx, cy - r), (cx + r // 3, cy - r // 3),
                   (cx + r, cy), (cx + r // 3, cy + r // 3),
                   (cx, cy + r), (cx - r // 3, cy + r // 3),
                   (cx - r, cy), (cx - r // 3, cy - r // 3)], color)


# --------------------------------------------------------------------------
# Shared puppy-face helpers
# --------------------------------------------------------------------------

DARK = (58, 38, 28)          # dark brown for eyes / nose / outlines
PINK = (255, 150, 170)       # blush / tongue / bow


def draw_eye(c, cx, cy, r, lashes=False):
    """Big round glossy eye with white highlights."""
    c.circle(cx, cy, r, DARK)
    # glossy highlight: big white dot upper-left + tiny dot lower-right
    c.circle(cx - r // 3, cy - r // 3, int(r * 0.38), (255, 255, 255))
    c.circle(cx + r // 3, cy + r // 4, int(r * 0.14), (255, 255, 255))
    if lashes:
        for k in range(3):
            a = -math.pi / 2 + (k - 1) * 0.42
            x0 = cx + int((r + 2) * math.cos(a))
            y0 = cy + int((r + 2) * math.sin(a))
            x1 = cx + int((r + 11) * math.cos(a))
            y1 = cy + int((r + 11) * math.sin(a))
            c.thick_line(x0, y0, x1, y1, 4, DARK)


def draw_nose(c, cx, cy, rx=26, ry=17):
    """Small shiny nose."""
    c.ellipse(cx, cy, rx, ry, DARK)
    c.ellipse(cx - rx // 3, cy - ry // 3, rx // 3, ry // 4,
              (255, 255, 255))


def draw_mouth(c, cx, cy, size=1.0):
    """Little 'w' mouth under the nose, with a tiny tongue peeking out."""
    # tongue first so the mouth lines sit on top of its edges
    c.ellipse(cx, cy + int(34 * size), int(15 * size), int(17 * size),
              (255, 140, 160))
    c.thick_line(cx, cy + int(6 * size), cx, cy + int(20 * size), 5, DARK)
    c.arc(cx - int(15 * size), cy + int(18 * size), int(15 * size),
          0.15 * math.pi, 0.95 * math.pi, 5, DARK)
    c.arc(cx + int(15 * size), cy + int(18 * size), int(15 * size),
          0.05 * math.pi, 0.85 * math.pi, 5, DARK)


def draw_blush(c, cx, cy, rx=30, ry=16):
    c.soft_ellipse(cx, cy, rx, ry, (255, 130, 150), 0.45)
    c.soft_ellipse(cx, cy, rx // 2, ry // 2, (255, 110, 135), 0.35)


def draw_cloud(c, cx, cy, s=1.0):
    white = (255, 255, 255)
    c.ellipse(cx, cy, int(52 * s), int(24 * s), white)
    c.ellipse(cx - int(34 * s), cy + int(6 * s), int(34 * s), int(18 * s),
              white)
    c.ellipse(cx + int(36 * s), cy + int(6 * s), int(36 * s), int(18 * s),
              white)
    c.circle(cx - int(8 * s), cy - int(12 * s), int(24 * s), white)


def draw_grass(c, y0, c_top, c_bottom):
    c.vgrad(y0, H, c_top, c_bottom)
    # little grass blades
    for x in range(20, W, 46):
        hgt = 12 + (x * 7) % 10
        c.poly([(x, y0 + 4), (x + 4, y0 - hgt), (x + 8, y0 + 4)],
               (110, 185, 105))


# --------------------------------------------------------------------------
# Variant 1: golden puppy sitting front-facing, sunny meadow
# --------------------------------------------------------------------------

def variant_golden(c):
    gold = (233, 178, 108)
    gold_dark = (198, 138, 68)
    cream = (255, 238, 205)
    # sky + sun + clouds
    c.vgrad(0, 600, (178, 222, 246), (255, 243, 214))
    c.circle(112, 102, 46, (255, 222, 105))
    c.circle(112, 102, 60, (255, 236, 150))
    c.circle(112, 102, 46, (255, 222, 105))
    draw_cloud(c, 560, 110, 0.9)
    draw_cloud(c, 180, 190, 0.7)
    draw_cloud(c, 660, 230, 0.6)
    # grass
    draw_grass(c, 596, (158, 214, 132), (122, 190, 108))
    # flowers on the grass
    for (fx, fy, pet, cen) in [(90, 660, (255, 255, 255), (255, 205, 60)),
                               (150, 700, (255, 180, 200), (255, 220, 90)),
                               (640, 668, (255, 255, 255), (255, 205, 60)),
                               (700, 712, (255, 200, 215), (255, 220, 90)),
                               (60, 716, (255, 255, 255), (255, 205, 60))]:
        c.flower(fx, fy, pet, cen, 12)
    # tail (behind body, short wag on the right, low so it reads as a tail)
    c.thick_line(500, 592, 552, 566, 32, gold)
    c.circle(560, 562, 22, gold)
    c.circle(560, 562, 10, cream)
    # body
    c.ellipse(384, 566, 132, 96, gold)
    c.ellipse(384, 552, 72, 58, cream)          # chest patch
    # back paws peeking at the sides
    c.ellipse(272, 636, 34, 20, gold_dark)
    c.ellipse(496, 636, 34, 20, gold_dark)
    # floppy ears (behind head)
    c.ellipse(238, 306, 56, 98, gold_dark)
    c.ellipse(530, 306, 56, 98, gold_dark)
    c.ellipse(248, 318, 32, 66, (214, 158, 88))  # inner ear
    c.ellipse(520, 318, 32, 66, (214, 158, 88))
    # head
    c.circle(384, 352, 166, gold)
    # forehead tuft: three soft round bumps (fluffy, not pointy)
    c.circle(360, 192, 22, gold)
    c.circle(384, 184, 26, gold)
    c.circle(408, 192, 22, gold)
    # muzzle
    c.ellipse(384, 424, 96, 62, cream)
    # eyes
    draw_eye(c, 318, 330, 30)
    draw_eye(c, 450, 330, 30)
    # brows
    c.arc(318, 288, 26, 1.15 * math.pi, 1.85 * math.pi, 5, gold_dark)
    c.arc(450, 288, 26, 1.15 * math.pi, 1.85 * math.pi, 5, gold_dark)
    # nose + mouth
    draw_nose(c, 384, 402)
    draw_mouth(c, 384, 402)
    # blush
    draw_blush(c, 268, 412)
    draw_blush(c, 500, 412)
    # front paws
    c.ellipse(330, 646, 36, 24, cream)
    c.ellipse(438, 646, 36, 24, cream)
    for px in (322, 338, 430, 446):
        c.thick_line(px, 636, px, 656, 3, (200, 160, 110))


# --------------------------------------------------------------------------
# Variant 2: white fluffy puppy with a pink bow, flower garden
# --------------------------------------------------------------------------

def variant_white(c):
    white = (252, 250, 246)
    shade = (228, 222, 212)
    tan = (238, 212, 182)
    bow = (255, 140, 175)
    # soft pink-lavender sky
    c.vgrad(0, 590, (255, 224, 236), (255, 246, 222))
    draw_cloud(c, 150, 120, 0.9)
    draw_cloud(c, 620, 150, 0.8)
    c.sparkle(560, 90, 12, (255, 255, 255))
    c.sparkle(210, 210, 9, (255, 255, 255))
    # grass + many flowers
    draw_grass(c, 590, (168, 220, 140), (130, 196, 116))
    for (fx, fy, pet, cen) in [(70, 640, (255, 255, 255), (255, 205, 60)),
                               (130, 690, (255, 170, 195), (255, 225, 95)),
                               (200, 640, (255, 210, 220), (255, 205, 60)),
                               (590, 650, (255, 255, 255), (255, 205, 60)),
                               (660, 700, (255, 170, 195), (255, 225, 95)),
                               (720, 640, (255, 210, 220), (255, 205, 60)),
                               (330, 700, (255, 255, 255), (255, 205, 60)),
                               (450, 712, (255, 170, 195), (255, 225, 95))]:
        c.flower(fx, fy, pet, cen, 12)
    # tail on the left, fluffy
    c.thick_line(280, 580, 216, 530, 30, white)
    c.circle(208, 524, 22, white)
    # body (fluffy: layered ellipses)
    c.ellipse(384, 570, 136, 96, white)
    c.ellipse(384, 600, 110, 66, shade)
    c.ellipse(384, 556, 66, 52, (255, 255, 255))
    # ears: long floppy, light tan
    c.ellipse(232, 312, 58, 104, tan)
    c.ellipse(536, 312, 58, 104, tan)
    c.ellipse(240, 330, 30, 68, (246, 226, 200))
    c.ellipse(528, 330, 30, 68, (246, 226, 200))
    # head
    c.circle(384, 352, 168, white)
    # fluffy tuft on top
    c.circle(360, 192, 26, white)
    c.circle(384, 184, 30, white)
    c.circle(408, 192, 26, white)
    # pink bow on the right ear
    c.poly([(520, 226), (566, 196), (566, 254)], bow)
    c.poly([(520, 226), (474, 196), (474, 254)], bow)
    c.circle(520, 226, 14, (240, 90, 140))
    # muzzle
    c.ellipse(384, 426, 98, 62, (255, 255, 255))
    # eyes with lashes
    draw_eye(c, 316, 330, 32, lashes=True)
    draw_eye(c, 452, 330, 32, lashes=True)
    # nose + mouth
    draw_nose(c, 384, 404)
    draw_mouth(c, 384, 404)
    # blush
    draw_blush(c, 264, 414)
    draw_blush(c, 504, 414)
    # pink collar with a gold bell
    c.thick_line(300, 512, 468, 512, 14, bow)
    c.circle(384, 522, 14, (255, 205, 60))
    c.circle(384, 522, 6, (200, 150, 40))
    # front paws
    c.ellipse(330, 648, 36, 24, white)
    c.ellipse(438, 648, 36, 24, white)
    for px in (322, 338, 430, 446):
        c.thick_line(px, 638, px, 658, 3, (190, 180, 170))


# --------------------------------------------------------------------------
# Variant 3: brown puppy sleeping curled up, cozy night
# --------------------------------------------------------------------------

def variant_sleeping(c):
    brown = (178, 126, 84)
    brown_dark = (146, 98, 60)
    cream = (240, 214, 178)
    # night sky
    c.vgrad(0, H, (52, 72, 128), (128, 150, 205))
    # stars
    for (sx, sy, sr) in [(90, 90, 7), (170, 150, 5), (300, 70, 6),
                         (480, 110, 5), (620, 70, 7), (700, 160, 5),
                         (120, 230, 4), (660, 260, 6), (400, 50, 4),
                         (250, 260, 5), (540, 200, 4)]:
        c.sparkle(sx, sy, sr, (255, 244, 190))
    # crescent moon
    c.circle(640, 120, 52, (255, 240, 170))
    c.circle(664, 104, 46, (74, 94, 148))
    # round cushion
    c.ellipse(384, 622, 252, 62, (232, 160, 110))
    c.ellipse(384, 612, 232, 52, (246, 190, 140))
    # curled body
    c.ellipse(400, 540, 196, 108, brown)
    c.ellipse(470, 560, 120, 74, brown_dark)    # hind leg / haunch
    # tail wrapping around the body
    c.thick_line(560, 600, 620, 560, 26, brown_dark)
    c.circle(624, 556, 18, cream)
    # head resting on paws, on the left
    c.ellipse(268, 470, 52, 96, brown_dark)     # floppy ear over head
    c.circle(330, 486, 116, brown)
    c.ellipse(330, 540, 74, 44, cream)          # muzzle resting down
    # closed eyes: peaceful curved lines
    c.arc(292, 470, 22, 0.15 * math.pi, 0.85 * math.pi, 6, DARK)
    c.arc(372, 470, 22, 0.15 * math.pi, 0.85 * math.pi, 6, DARK)
    # shiny nose
    draw_nose(c, 330, 528, rx=24, ry=15)
    # front paws tucked under the chin
    c.ellipse(300, 606, 40, 22, cream)
    c.ellipse(386, 606, 40, 22, cream)
    for px in (292, 308, 378, 394):
        c.thick_line(px, 596, px, 616, 3, (190, 160, 120))
    # floating hearts above (dreaming sweetly)
    c.heart(520, 330, 16, (255, 150, 175))
    c.heart(570, 290, 11, (255, 180, 200))
    c.heart(480, 280, 9, (255, 200, 215))


# --------------------------------------------------------------------------
# PNG encoder (stdlib only)
# --------------------------------------------------------------------------

def _chunk(typ, data):
    out = struct.pack(">I", len(data)) + typ + data
    out += struct.pack(">I", zlib.crc32(typ + data) & 0xFFFFFFFF)
    return out


def write_png(path, c):
    raw = bytearray()
    for y in range(c.h):
        raw.append(0)  # filter: None
        raw += c.buf[y * c.w * 3:(y + 1) * c.w * 3]
    comp = zlib.compress(bytes(raw), 9)
    ihdr = struct.pack(">IIBBBBB", c.w, c.h, 8, 2, 0, 0, 0)
    png = (b"\x89PNG\r\n\x1a\n"
           + _chunk(b"IHDR", ihdr)
           + _chunk(b"IDAT", comp)
           + _chunk(b"IEND", b""))
    parent = os.path.dirname(os.path.abspath(path))
    os.makedirs(parent, exist_ok=True)
    with open(path, "wb") as f:
        f.write(png)


# --------------------------------------------------------------------------

VARIANTS = {1: variant_golden, 2: variant_white, 3: variant_sleeping}


def main():
    variant = DEFAULT_VARIANT
    out = "/output/entry.png"
    if len(sys.argv) > 1:
        variant = int(sys.argv[1])
    if len(sys.argv) > 2:
        out = sys.argv[2]
    c = Canvas(W, H)
    VARIANTS[variant](c)
    write_png(out, c)
    print("wrote %s (%dx%d, variant %d)" % (out, W, H, variant))


if __name__ == "__main__":
    main()
