#!/usr/bin/env python3
"""Draw a 1024x1024 night-shift cat cashier scene, stdlib only.

The picture is painted shape by shape into a supersampled framebuffer,
downsampled for smooth edges, and written as a PNG with a hand-rolled
zlib/struct encoder (the grader image has no Pillow).
"""
import math
import os
import struct
import zlib

W = H = 1024
SS = 2  # supersampling factor


def hx(code):
    return tuple(int(code[i:i + 2], 16) for i in (1, 3, 5))


# palette
WALL_TOP = hx("#0d2b3d")
WALL_BOT = hx("#1c5563")
FLOOR = hx("#102b3a")
FLOOR_LINE = hx("#2a5a6b")
CREAM = hx("#f6e7c8")
PAPER = hx("#fffaf0")
INK = hx("#20313a")
TEAL = hx("#177e89")
TEAL_DARK = hx("#0f5a66")
COUNTER_TOP = hx("#2b4f5c")
BELT = hx("#17262f")
BELT_SLAT = hx("#31454f")
ORANGE = hx("#f59a3c")
ORANGE_DARK = hx("#d96f26")
ORANGE_PALE = hx("#ffc078")
PINK = hx("#ff8fab")
NEON = hx("#ff5d8f")
YELLOW = hx("#ffd166")
RED = hx("#e63946")
GLASS = hx("#bdeef7")
GLASS_DEEP = hx("#5fb8cf")
SKY_TOP = hx("#0a1e3c")
SKY_BOT = hx("#274b73")
MOON = hx("#ffe9a8")
GREY = hx("#3d4a54")
GREY_LT = hx("#71808c")
MINT = hx("#b8f1cc")


class Canvas:
    def __init__(self):
        self.w = W * SS
        self.h = H * SS
        self.buf = bytearray(self.w * self.h * 3)

    def _row(self, y, x0, x1, rgb):
        if y < 0 or y >= self.h:
            return
        x0 = max(0, x0)
        x1 = min(self.w - 1, x1)
        if x1 < x0:
            return
        start = (y * self.w + x0) * 3
        self.buf[start:start + (x1 - x0 + 1) * 3] = bytes(rgb) * (x1 - x0 + 1)

    def rect(self, x0, y0, x1, y1, rgb):
        for y in range(int(y0 * SS), int(y1 * SS) + 1):
            self._row(y, int(x0 * SS), int(x1 * SS), rgb)

    def vgrad(self, x0, y0, x1, y1, top, bot):
        span = max(1, y1 - y0)
        for y in range(int(y0), int(y1) + 1):
            t = (y - y0) / span
            rgb = tuple(round(top[i] + (bot[i] - top[i]) * t) for i in range(3))
            for yy in range(y * SS, (y + 1) * SS):
                self._row(yy, int(x0 * SS), int(x1 * SS), rgb)

    def ellipse(self, cx, cy, rx, ry, rgb):
        for y in range(int((cy - ry) * SS), int((cy + ry) * SS) + 1):
            dy = (y / SS - cy) / ry
            if abs(dy) > 1:
                continue
            dx = rx * math.sqrt(1 - dy * dy)
            self._row(y, int((cx - dx) * SS), int((cx + dx) * SS), rgb)

    def ring(self, cx, cy, rx, ry, thick, rgb):
        # ellipse outline: outer shape minus inner shape, row by row
        for y in range(int((cy - ry) * SS), int((cy + ry) * SS) + 1):
            dy = (y / SS - cy) / ry
            if abs(dy) > 1:
                continue
            dx = rx * math.sqrt(1 - dy * dy)
            irx, iry = rx - thick, ry - thick
            idy = (y / SS - cy) / iry if iry > 0 else 2
            if abs(idy) <= 1:
                idx = irx * math.sqrt(1 - idy * idy)
                self._row(y, int((cx - dx) * SS), int((cx - idx) * SS), rgb)
                self._row(y, int((cx + idx) * SS), int((cx + dx) * SS), rgb)
            else:
                self._row(y, int((cx - dx) * SS), int((cx + dx) * SS), rgb)

    def rrect(self, x0, y0, x1, y1, r, rgb):
        self.rect(x0 + r, y0, x1 - r, y1, rgb)
        self.rect(x0, y0 + r, x1, y1 - r, rgb)
        for cx, cy in ((x0 + r, y0 + r), (x1 - r, y0 + r),
                       (x0 + r, y1 - r), (x1 - r, y1 - r)):
            self.ellipse(cx, cy, r, r, rgb)

    def poly(self, pts, rgb):
        ys = [p[1] for p in pts]
        for y in range(int(min(ys) * SS), int(max(ys) * SS) + 1):
            fy = y / SS
            xs = []
            for i in range(len(pts)):
                x_a, y_a = pts[i]
                x_b, y_b = pts[(i + 1) % len(pts)]
                if (y_a <= fy < y_b) or (y_b <= fy < y_a):
                    xs.append(x_a + (fy - y_a) * (x_b - x_a) / (y_b - y_a))
            xs.sort()
            for i in range(0, len(xs) - 1, 2):
                self._row(y, int(xs[i] * SS), int(xs[i + 1] * SS), rgb)

    def line(self, x0, y0, x1, y1, thick, rgb):
        # capsule: paint a disc at each step along the segment
        steps = max(2, int(math.hypot(x1 - x0, y1 - y0) * 2))
        r = thick / 2
        for i in range(steps + 1):
            t = i / steps
            self.ellipse(x0 + (x1 - x0) * t, y0 + (y1 - y0) * t, r, r, rgb)

    def curve(self, pts, thick, rgb):
        for i in range(len(pts) - 1):
            self.line(pts[i][0], pts[i][1], pts[i + 1][0], pts[i + 1][1],
                      thick, rgb)

    def blend_ellipse(self, cx, cy, rx, ry, rgb, alpha):
        for y in range(int((cy - ry) * SS), int((cy + ry) * SS) + 1):
            if y < 0 or y >= self.h:
                continue
            dy = (y / SS - cy) / ry
            if abs(dy) > 1:
                continue
            dx = rx * math.sqrt(1 - dy * dy)
            x0 = max(0, int((cx - dx) * SS))
            x1 = min(self.w - 1, int((cx + dx) * SS))
            base = y * self.w * 3
            for x in range(x0, x1 + 1):
                j = base + x * 3
                for c in range(3):
                    self.buf[j + c] = int(self.buf[j + c] * (1 - alpha)
                                          + rgb[c] * alpha)

    def downsample(self):
        out = bytearray(W * H * 3)
        sw = self.w
        for y in range(H):
            for x in range(W):
                acc0 = acc1 = acc2 = 0
                for dy in range(SS):
                    base = ((y * SS + dy) * sw + x * SS) * 3
                    for dx in range(SS):
                        j = base + dx * 3
                        acc0 += self.buf[j]
                        acc1 += self.buf[j + 1]
                        acc2 += self.buf[j + 2]
                k = (y * W + x) * 3
                n = SS * SS
                out[k] = acc0 // n
                out[k + 1] = acc1 // n
                out[k + 2] = acc2 // n
        return bytes(out)


FONT = {
    "A": ("01110", "10001", "10001", "11111", "10001", "10001", "10001"),
    "B": ("11110", "10001", "10001", "11110", "10001", "10001", "11110"),
    "C": ("01110", "10001", "10000", "10000", "10000", "10001", "01110"),
    "D": ("11100", "10010", "10001", "10001", "10001", "10010", "11100"),
    "E": ("11111", "10000", "10000", "11110", "10000", "10000", "11111"),
    "F": ("11111", "10000", "10000", "11110", "10000", "10000", "10000"),
    "G": ("01110", "10001", "10000", "10111", "10001", "10001", "01111"),
    "H": ("10001", "10001", "10001", "11111", "10001", "10001", "10001"),
    "I": ("01110", "00100", "00100", "00100", "00100", "00100", "01110"),
    "K": ("10001", "10010", "10100", "11000", "10100", "10010", "10001"),
    "L": ("10000", "10000", "10000", "10000", "10000", "10000", "11111"),
    "M": ("10001", "11011", "10101", "10101", "10001", "10001", "10001"),
    "N": ("10001", "11001", "10101", "10011", "10001", "10001", "10001"),
    "O": ("01110", "10001", "10001", "10001", "10001", "10001", "01110"),
    "P": ("11110", "10001", "10001", "11110", "10000", "10000", "10000"),
    "R": ("11110", "10001", "10001", "11110", "10100", "10010", "10001"),
    "S": ("01111", "10000", "10000", "01110", "00001", "00001", "11110"),
    "T": ("11111", "00100", "00100", "00100", "00100", "00100", "00100"),
    "U": ("10001", "10001", "10001", "10001", "10001", "10001", "01110"),
    "X": ("10001", "01010", "00100", "00100", "00100", "01010", "10001"),
    "0": ("01110", "10001", "10011", "10101", "11001", "10001", "01110"),
    "2": ("01110", "10001", "00001", "00110", "01000", "10000", "11111"),
    "3": ("11111", "00010", "00100", "00010", "00001", "10001", "01110"),
    "4": ("00010", "00110", "01010", "10010", "11111", "00010", "00010"),
    "5": ("11111", "10000", "11110", "00001", "00001", "10001", "01110"),
    "6": ("00110", "01000", "10000", "11110", "10001", "10001", "01110"),
    "7": ("11111", "00001", "00010", "00100", "01000", "01000", "01000"),
    "8": ("01110", "10001", "10001", "01110", "10001", "10001", "01110"),
    "9": ("01110", "10001", "10001", "01111", "00001", "00010", "01100"),
    ":": ("00000", "00100", "00100", "00000", "00100", "00100", "00000"),
    ".": ("00000", "00000", "00000", "00000", "00000", "00110", "00110"),
    "$": ("00100", "01111", "10100", "01110", "00101", "11110", "00100"),
    "!": ("00100", "00100", "00100", "00100", "00100", "00000", "00100"),
    "-": ("00000", "00000", "00000", "01110", "00000", "00000", "00000"),
    " ": ("00000",) * 7,
}


def text(cv, s, cx, cy, scale, rgb):
    """Draw centred 5x7 bitmap text."""
    width = len(s) * 6 * scale - scale
    x = cx - width / 2
    y = cy - 7 * scale / 2
    for ch in s:
        glyph = FONT.get(ch, FONT[" "])
        for row_i, row in enumerate(glyph):
            for col_i, bit in enumerate(row):
                if bit == "1":
                    cv.rect(x + col_i * scale, y + row_i * scale,
                            x + (col_i + 1) * scale - 0.4,
                            y + (row_i + 1) * scale - 0.4, rgb)
        x += 6 * scale


def star(cv, cx, cy, r, rgb):
    cv.line(cx - r, cy, cx + r, cy, 3, rgb)
    cv.line(cx, cy - r, cx, cy + r, 3, rgb)
    cv.ellipse(cx, cy, 3, 3, rgb)


def paint():
    cv = Canvas()

    # ---- room: night-teal wall, tiled floor ----
    cv.vgrad(0, 0, 1023, 875, WALL_TOP, WALL_BOT)
    cv.rect(0, 875, 1023, 1023, FLOOR)
    for i in range(9):  # floor tile seams fanning out
        cv.line(512 + (i - 4) * 60, 875, 512 + (i - 4) * 170, 1023, 4,
                FLOOR_LINE)
    for y in (915, 965):
        cv.line(0, y, 1023, y, 4, FLOOR_LINE)

    # ---- arched window behind the cat: moon, stars, rooftops ----
    def arch(cx, top, half_w, bottom, rgb_top, rgb_bot=None):
        """Paint an arch (semicircle over a rectangle), row by row."""
        for y in range(top, bottom + 1):
            if y < top + half_w:
                dy = (y - (top + half_w)) / half_w
                hw = half_w * math.sqrt(max(0.0, 1 - dy * dy))
            else:
                hw = half_w
            if rgb_bot is None:
                rgb = rgb_top
            else:
                t = (y - top) / max(1, bottom - top)
                rgb = tuple(round(rgb_top[i] + (rgb_bot[i] - rgb_top[i]) * t)
                            for i in range(3))
            cv.rect(cx - hw, y, cx + hw, y + 0.6, rgb)

    arch(512, 52, 196, 492, PAPER)
    arch(512, 70, 178, 474, SKY_TOP, SKY_BOT)
    for sx, sy, sr in ((395, 190, 7), (440, 120, 5), (545, 105, 5),
                       (645, 300, 5), (385, 320, 5), (480, 215, 4)):
        star(cv, sx, sy, sr, hx("#cfe8ff"))
    cv.ellipse(622, 158, 40, 40, MOON)               # crescent moon
    cv.ellipse(643, 143, 34, 34, hx("#132f4e"))
    # rooftop silhouettes along the sill
    cv.poly([(334, 474), (334, 426), (420, 426), (420, 404), (500, 404),
             (500, 438), (590, 438), (590, 414), (690, 414), (690, 474)],
            hx("#0a1e3c"))
    for wx, wy in ((385, 444), (462, 422), (545, 452), (630, 434)):
        cv.rect(wx, wy, wx + 12, wy + 14, YELLOW)    # lit windows
    cv.line(512, 70, 512, 474, 10, PAPER)             # window mullions
    cv.line(334, 330, 690, 330, 10, PAPER)
    # neon OPEN sign hanging in the window, clear of the moon
    cv.line(412, 92, 412, 122, 4, GREY_LT)
    cv.line(532, 92, 532, 122, 4, GREY_LT)
    cv.rrect(368, 122, 576, 188, 18, hx("#12283f"))
    cv.rrect(376, 130, 568, 180, 14, hx("#1a3653"))
    text(cv, "OPEN 24H", 475, 158, 5, hx("#7a2440"))  # neon glow shadow
    text(cv, "OPEN 24H", 472, 155, 5, NEON)

    # ---- hanging lamps ----
    for lx in (150, 874):
        cv.line(lx, 0, lx, 66, 6, INK)
        cv.poly([(lx - 52, 108), (lx + 52, 108), (lx + 24, 62),
                 (lx - 24, 62)], TEAL_DARK)
        cv.ellipse(lx, 112, 30, 12, YELLOW)
        cv.blend_ellipse(lx, 190, 130, 95, YELLOW, 0.05)

    # ---- drinks fridge, left ----
    cv.rrect(34, 150, 246, 712, 16, GREY)
    cv.rrect(48, 166, 232, 640, 10, GLASS_DEEP)
    cv.vgrad(48, 166, 232, 640, GLASS, hx("#8fd8ea"))
    can_cols = [RED, YELLOW, TEAL, NEON, hx("#7bc950"), hx("#ff9f1c")]
    for shelf in range(4):
        sy = 250 + shelf * 104
        cv.rect(52, sy + 44, 228, sy + 52, hx("#e8fbff"))
        for i in range(5):
            cx = 72 + i * 36
            col = can_cols[(i + shelf * 2) % len(can_cols)]
            cv.rrect(cx - 13, sy - 38, cx + 13, sy + 44, 6, col)
            cv.rect(cx - 13, sy - 8, cx + 13, sy + 10, PAPER)
            cv.ellipse(cx, sy - 38, 13, 5, GREY_LT)
    cv.line(140, 166, 140, 640, 8, GREY)             # door split
    cv.rect(48, 652, 232, 700, GREY)

    # ---- snack shelves, right ----
    cv.rect(796, 168, 990, 700, hx("#173c4a"))
    for shelf in range(4):
        sy = 286 + shelf * 116
        cv.rect(796, sy, 990, sy + 12, hx("#0f2c38"))
        for i in range(4):
            px = 812 + i * 46
            col = can_cols[(i * 2 + shelf) % len(can_cols)]
            cv.rrect(px, sy - 78, px + 36, sy, 5, col)      # snack packet
            cv.rect(px, sy - 78, px + 36, sy - 64, PAPER)   # crimped top
            cv.ellipse(px + 18, sy - 34, 11, 13, PAPER)     # packet badge
    cv.rect(796, 168, 990, 196, TEAL_DARK)
    text(cv, "SNACKS", 893, 183, 3, CREAM)

    # warm pool of light around the till
    cv.blend_ellipse(500, 520, 430, 330, YELLOW, 0.08)

    # ---- the cat (behind the counter) ----
    # torso in a teal uniform vest over a cream shirt
    cv.ellipse(470, 680, 205, 185, TEAL)
    cv.poly([(405, 520), (535, 520), (470, 700)], CREAM)   # shirt V
    cv.line(405, 520, 470, 700, 8, TEAL_DARK)
    cv.line(535, 520, 470, 700, 8, TEAL_DARK)
    for by in (585, 635):
        cv.ellipse(470, by, 8, 8, YELLOW)            # buttons
    # ears
    cv.poly([(322, 372), (300, 205), (448, 300)], ORANGE)
    cv.poly([(618, 372), (640, 205), (492, 300)], ORANGE)
    cv.poly([(338, 340), (328, 245), (415, 305)], PINK)
    cv.poly([(602, 340), (612, 245), (525, 305)], PINK)

    # head
    cv.ellipse(470, 432, 188, 162, ORANGE)
    cv.ellipse(470, 505, 118, 82, hx("#ffe3bd"))     # muzzle patch
    # forehead and cheek stripes
    for sx in (420, 470, 520):
        cv.line(sx, 282, sx + (sx - 470) // 6, 330, 15, ORANGE_DARK)
    for sx, sy, ex in ((300, 450, 355), (305, 495, 358),
                       (640, 450, 585), (635, 495, 582)):
        cv.line(sx, sy, ex, sy + 8, 13, ORANGE_DARK)
    # sleepy half-lidded eyes, deadpan
    for ex in (395, 545):
        cv.ellipse(ex, 438, 34, 30, PAPER)
        cv.ellipse(ex, 448, 15, 17, INK)
        cv.ellipse(ex - 5, 440, 5, 6, PAPER)
        cv.poly([(ex - 38, 404), (ex + 38, 404), (ex + 38, 436),
                 (ex - 38, 436)], ORANGE)            # heavy eyelid
        cv.line(ex - 38, 436, ex + 38, 436, 9, INK)  # lid line
        cv.line(ex - 34, 388, ex + 34, 384, 10, ORANGE_DARK)  # brow
    # nose, flat mouth, whiskers, blush
    cv.poly([(452, 492), (488, 492), (470, 512)], hx("#e56b8c"))
    cv.line(470, 512, 470, 528, 6, INK)
    cv.line(438, 534, 502, 534, 7, INK)              # unimpressed mouth
    for wy, tilt in ((492, -14), (512, 0), (532, 14)):
        cv.line(368, wy, 262, wy + tilt, 5, PAPER)
        cv.line(572, wy, 678, wy + tilt, 5, PAPER)
    cv.blend_ellipse(348, 520, 34, 18, PINK, 0.45)
    cv.blend_ellipse(592, 520, 34, 18, PINK, 0.45)

    # uniform cap, worn like it has done this for years
    cv.ellipse(470, 300, 150, 78, TEAL)
    cv.rect(320, 300, 620, 330, TEAL)
    cv.ellipse(470, 332, 168, 30, TEAL_DARK)         # brim
    cv.ellipse(470, 282, 30, 30, YELLOW)             # cap badge
    text(cv, "24", 470, 283, 4, TEAL_DARK)

    # left arm reaching to the scanner, right paw resting on the counter
    cv.curve([(600, 620), (665, 655), (700, 672)], 62, ORANGE)
    cv.curve([(345, 625), (322, 675), (330, 700)], 62, ORANGE)
    cv.ellipse(332, 706, 42, 26, ORANGE)             # resting paw
    for tx in (312, 332, 352):
        cv.line(tx, 694, tx, 712, 5, ORANGE_DARK)    # toe lines
    # name tag pinned over the vest, drawn last so nothing covers it
    cv.rrect(508, 592, 618, 628, 8, PAPER)
    cv.rrect(508, 592, 618, 604, 6, RED)
    text(cv, "NOODLE", 563, 618, 3, INK)

    # speech bubble: the whole personality in one word
    cv.poly([(700, 420), (772, 372), (760, 448)], PAPER)
    cv.ellipse(792, 352, 118, 66, PAPER)
    text(cv, "NEXT.", 792, 354, 7, INK)

    # ---- counter ----
    cv.poly([(64, 706), (960, 706), (994, 768), (30, 768)], COUNTER_TOP)
    cv.poly([(120, 716), (660, 716), (676, 756), (104, 756)], BELT)
    for i in range(9):                               # conveyor slats
        x = 150 + i * 60
        cv.line(x, 718, x - 8, 754, 6, BELT_SLAT)
    cv.rect(30, 768, 994, 946, CREAM)                # counter front
    cv.rect(30, 768, 994, 800, TEAL)                 # teal stripe
    for px in (120, 380, 640):
        cv.rrect(px, 826, px + 220, 918, 12, hx("#ecd9ae"))  # panels
    cv.rect(30, 946, 994, 972, TEAL_DARK)            # kick plate
    text(cv, "NO REFUNDS", 512, 784, 4, CREAM)
    # paw-print logo on the middle panel
    cv.ellipse(490, 888, 30, 24, TEAL)
    for px, py in ((448, 856), (478, 842), (510, 842), (538, 856)):
        cv.ellipse(px, py, 13, 17, TEAL)

    # resting paw redrawn over the counter top it sits on
    cv.ellipse(332, 704, 42, 25, ORANGE)
    for tx in (312, 332, 352):
        cv.line(tx, 692, tx, 710, 5, ORANGE_DARK)

    # ---- goods on the belt: one tuna can, milk, noodles, coffee ----
    # milk carton
    cv.poly([(140, 640), (196, 640), (196, 712), (140, 712)], PAPER)
    cv.poly([(140, 640), (168, 612), (196, 640)], hx("#8fd8ea"))
    cv.rect(140, 668, 196, 692, hx("#4aa3c7"))
    cv.ellipse(168, 680, 12, 9, PAPER)
    # noodle cup
    cv.poly([(216, 652), (280, 652), (270, 714), (226, 714)], RED)
    cv.ellipse(248, 652, 32, 9, PAPER)
    cv.rect(222, 676, 274, 692, YELLOW)
    # coffee cup with steam, the real shift manager
    cv.poly([(385, 656), (435, 656), (427, 716), (393, 716)], PAPER)
    cv.rect(389, 678, 431, 696, hx("#b07a4f"))
    for sx in (401, 421):
        cv.curve([(sx, 644), (sx - 6, 632), (sx + 2, 620), (sx - 4, 606)],
                 5, hx("#cfe8ff"))
    # the single tuna can being scanned
    cv.rrect(560, 656, 632, 716, 8, hx("#4aa3c7"))
    cv.ellipse(596, 656, 36, 10, GREY_LT)
    cv.ellipse(596, 688, 20, 13, PAPER)              # fish label
    cv.poly([(612, 688), (626, 678), (626, 698)], PAPER)
    cv.ellipse(588, 685, 3, 3, INK)

    # ---- scanner with the cat's paw on it, laser on the can ----
    cv.rrect(656, 664, 748, 722, 10, GREY)
    cv.rrect(668, 652, 736, 686, 8, hx("#5a1f28"))
    cv.rrect(676, 658, 728, 680, 6, RED)             # scanner glass
    for lx in (596, 610, 582):
        cv.line(690, 668, lx, 682, 4, RED)           # laser lines
    cv.ellipse(702, 656, 46, 28, ORANGE)             # paw on scanner
    for tx in (682, 702, 722):
        cv.line(tx, 644, tx, 660, 5, ORANGE_DARK)

    # ---- till with a 3 a.m. screen and an absurd receipt ----
    cv.rrect(758, 618, 936, 722, 12, GREY)
    for r in range(3):
        for c in range(5):
            cv.rrect(776 + c * 30, 652 + r * 22, 798 + c * 30,
                     668 + r * 22, 4, GREY_LT if (r + c) % 3 else YELLOW)
    cv.poly([(758, 618), (892, 618), (880, 500), (770, 500)], INK)
    cv.poly([(770, 606), (880, 606), (872, 512), (780, 512)], MINT)
    text(cv, "3:00", 825, 546, 4, INK)
    text(cv, "$3.00", 825, 586, 3, TEAL_DARK)
    # receipt: one can, six feet of paper, pooling on the floor
    cv.poly([(900, 512), (938, 512), (945, 650), (938, 800), (954, 930),
             (928, 992), (876, 992), (898, 918), (886, 800), (882, 650)],
            PAPER)
    for i in range(16):
        ry = 540 + i * 28
        rx = 898 + (8 if i % 3 == 0 else 0)
        cv.line(rx, ry, rx + 26, ry, 5, GREY_LT)
    cv.ellipse(902, 992, 56, 18, PAPER)              # paper puddle

    return cv


def write_png(path, pixels):
    def chunk(kind, data):
        body = kind + data
        return (struct.pack(">I", len(data)) + body
                + struct.pack(">I", zlib.crc32(body) & 0xFFFFFFFF))

    raw = bytearray()
    stride = W * 3
    for y in range(H):
        raw.append(0)
        raw.extend(pixels[y * stride:(y + 1) * stride])
    png = (b"\x89PNG\r\n\x1a\n"
           + chunk(b"IHDR", struct.pack(">IIBBBBB", W, H, 8, 2, 0, 0, 0))
           + chunk(b"IDAT", zlib.compress(bytes(raw), 9))
           + chunk(b"IEND", b""))
    with open(path, "wb") as fh:
        fh.write(png)


def main():
    out_dir = os.environ.get("MAKEFUN_OUTPUT_DIR", ".")
    os.makedirs(out_dir, exist_ok=True)
    pixels = paint().downsample()
    write_png(os.path.join(out_dir, "entry.png"), pixels)


if __name__ == "__main__":
    main()
