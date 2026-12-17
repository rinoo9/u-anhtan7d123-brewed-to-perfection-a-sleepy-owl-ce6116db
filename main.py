#!/usr/bin/env python3
"""Sleepy owl barista pouring a hilariously crooked latte heart.

Pure standard library: a small scanline rasterizer drawn at 2x and
box-downsampled for antialiasing, plus a hand-rolled PNG encoder.
Writes entry.png into MAKEFUN_OUTPUT_DIR (default /output).
"""

import math
import os
import struct
import zlib

W = 1024
SS = 2
CW = W * SS
CH = W * SS

# palette: warm morning cafe
CREAM = (252, 238, 214)
WALL_TOP = (250, 226, 190)
WALL_BOT = (243, 205, 158)
WOOD = (146, 92, 58)
WOOD_D = (116, 68, 42)
INK = (74, 44, 30)
OWL = (150, 102, 66)
OWL_D = (122, 79, 50)
OWL_L = (196, 148, 102)
FACE = (250, 232, 200)
BELLY = (247, 226, 190)
APRON = (64, 128, 122)
APRON_D = (46, 99, 94)
APRON_L = (96, 160, 150)
MUG = (214, 84, 72)
MUG_D = (176, 60, 52)
COFFEE = (94, 52, 32)
FOAM = (252, 240, 216)
STEEL = (196, 204, 210)
STEEL_D = (150, 160, 168)
MILK = (255, 252, 244)
SUN = (255, 205, 96)
SKY = (255, 224, 168)
LEAF = (110, 158, 96)
BLUSH = (242, 150, 128)
WHITE = (255, 255, 255)

rows = [bytearray(CW * 3) for _ in range(CH)]


def _span(y, x0, x1, col):
    if y < 0 or y >= CH:
        return
    x0 = max(0, int(x0))
    x1 = min(CW - 1, int(x1))
    if x1 < x0:
        return
    r, g, b = col
    row = rows[y]
    row[x0 * 3:(x1 + 1) * 3] = bytes((r, g, b)) * (x1 - x0 + 1)


def rect(x0, y0, x1, y1, col):
    for y in range(int(y0 * SS), int(y1 * SS)):
        _span(y, x0 * SS, x1 * SS, col)


def ellipse(cx, cy, rx, ry, col):
    y0 = int((cy - ry) * SS)
    y1 = int((cy + ry) * SS)
    for y in range(y0, y1 + 1):
        t = ((y / SS) - cy) / ry
        if abs(t) >= 1.0:
            continue
        dx = rx * math.sqrt(1.0 - t * t)
        _span(y, (cx - dx) * SS, (cx + dx) * SS, col)


def polygon(pts, col):
    ys = [p[1] for p in pts]
    y0 = int(min(ys) * SS)
    y1 = int(max(ys) * SS)
    n = len(pts)
    for y in range(y0, y1 + 1):
        fy = y / SS
        xs = []
        for i in range(n):
            ax, ay = pts[i]
            bx, by = pts[(i + 1) % n]
            if (ay <= fy < by) or (by <= fy < ay):
                xs.append(ax + (fy - ay) * (bx - ax) / (by - ay))
        xs.sort()
        for i in range(0, len(xs) - 1, 2):
            _span(y, xs[i] * SS, xs[i + 1] * SS, col)


def disc(cx, cy, r, col):
    ellipse(cx, cy, r, r, col)


def thick_line(x0, y0, x1, y1, width, col):
    steps = max(2, int(math.hypot(x1 - x0, y1 - y0) * SS))
    for i in range(steps + 1):
        t = i / steps
        disc(x0 + (x1 - x0) * t, y0 + (y1 - y0) * t, width / 2.0, col)


def curve(pts, width, col):
    """Quadratic-ish smooth path through pts via Catmull-Rom sampling."""
    ext = [pts[0]] + list(pts) + [pts[-1]]
    samples = []
    for i in range(len(ext) - 3):
        p0, p1, p2, p3 = ext[i], ext[i + 1], ext[i + 2], ext[i + 3]
        for j in range(24):
            t = j / 24.0
            t2, t3 = t * t, t * t * t
            x = 0.5 * ((2 * p1[0]) + (-p0[0] + p2[0]) * t +
                       (2 * p0[0] - 5 * p1[0] + 4 * p2[0] - p3[0]) * t2 +
                       (-p0[0] + 3 * p1[0] - 3 * p2[0] + p3[0]) * t3)
            y = 0.5 * ((2 * p1[1]) + (-p0[1] + p2[1]) * t +
                       (2 * p0[1] - 5 * p1[1] + 4 * p2[1] - p3[1]) * t2 +
                       (-p0[1] + 3 * p1[1] - 3 * p2[1] + p3[1]) * t3)
            samples.append((x, y))
    samples.append(pts[-1])
    for i in range(len(samples) - 1):
        thick_line(samples[i][0], samples[i][1],
                   samples[i + 1][0], samples[i + 1][1], width, col)


def arc(cx, cy, rx, ry, a0, a1, width, col):
    steps = 90
    prev = None
    for i in range(steps + 1):
        a = math.radians(a0 + (a1 - a0) * i / steps)
        p = (cx + rx * math.cos(a), cy + ry * math.sin(a))
        if prev:
            thick_line(prev[0], prev[1], p[0], p[1], width, col)
        prev = p


def rrect(x0, y0, x1, y1, rad, col):
    rect(x0 + rad, y0, x1 - rad, y1, col)
    rect(x0, y0 + rad, x1, y1 - rad, col)
    for cx, cy in ((x0 + rad, y0 + rad), (x1 - rad, y0 + rad),
                   (x0 + rad, y1 - rad), (x1 - rad, y1 - rad)):
        disc(cx, cy, rad, col)


def heart(cx, cy, size, col, tilt=0.0, squash_l=1.0, squash_r=1.0,
          flat=0.42):
    """Parametric heart seen at an angle on the coffee surface.

    Uneven left/right squashes make it crooked on purpose; `flat`
    compresses it vertically so it lies in the mug's ellipse.
    """
    pts = []
    ca, sa = math.cos(tilt), math.sin(tilt)
    for i in range(140):
        t = 2 * math.pi * i / 140
        x = 16 * math.sin(t) ** 3
        y = (13 * math.cos(t) - 5 * math.cos(2 * t)
             - 2 * math.cos(3 * t) - math.cos(4 * t))
        x *= squash_l if x < 0 else squash_r
        px = x * size / 17.0
        py = -y * size / 17.0 * flat
        pts.append((cx + px * ca - py * sa, cy + px * sa + py * ca))
    polygon(pts, col)


def background():
    for y in range(W):
        t = y / W
        col = tuple(int(WALL_TOP[i] + (WALL_BOT[i] - WALL_TOP[i]) * t)
                    for i in range(3))
        rect(0, y, W, y + 1, col)
    # arched window, left, with morning sun
    rrect(66, 84, 330, 470, 120, INK)
    rrect(80, 98, 316, 456, 108, SKY)
    disc(150, 210, 52, SUN)
    disc(150, 210, 66, (255, 218, 140))
    disc(150, 210, 52, SUN)
    ellipse(258, 180, 62, 26, WHITE)
    ellipse(226, 196, 46, 20, WHITE)
    rect(190, 98, 206, 456, INK)
    rect(80, 272, 316, 288, INK)
    # shelf with jars, right
    rect(700, 196, 968, 214, WOOD_D)
    for jx, jc in ((736, MUG), (812, APRON), (888, SUN)):
        rrect(jx, 128, jx + 54, 196, 12, INK)
        rrect(jx + 6, 134, jx + 48, 192, 9, jc)
        rect(jx + 14, 112, jx + 40, 130, WOOD_D)
    # hanging lamp, clear of the shelf
    thick_line(620, 0, 620, 70, 7, INK)
    polygon([(562, 136), (678, 136), (644, 70), (596, 70)], INK)
    polygon([(570, 128), (670, 128), (640, 78), (600, 78)], APRON)
    disc(620, 144, 18, SUN)
    # little plant on the counter, far left
    polygon([(96, 716), (196, 716), (178, 792), (114, 792)], MUG_D)
    for ang in (-50, -25, 0, 25, 50):
        ex = 146 + 74 * math.sin(math.radians(ang))
        ey = 716 - 92 * math.cos(math.radians(ang))
        thick_line(146, 716, ex, ey, 13, LEAF)
        ellipse(ex, ey, 24, 15, LEAF)


def counter():
    rect(0, 788, W, W, WOOD)
    rect(0, 788, W, 824, WOOD_D)
    for i in range(6):
        rect(0, 856 + i * 30, W, 862 + i * 30, WOOD_D)
    ellipse(700, 836, 238, 28, WOOD_D)


def owl():
    cx = 400
    # feet on the counter
    ellipse(cx - 92, 800, 56, 20, INK)
    ellipse(cx + 96, 800, 56, 20, INK)
    ellipse(cx - 92, 796, 50, 16, SUN)
    ellipse(cx + 96, 796, 50, 16, SUN)
    # tail feathers peeking left
    polygon([(238, 700), (168, 788), (252, 786)], OWL_D)
    # body with ink outline
    ellipse(cx, 548, 218, 268, INK)
    ellipse(cx, 548, 206, 256, OWL)
    # ruffled feather scallops on the body sides
    for i in range(5):
        yy = 470 + i * 62
        arc(cx - 178, yy, 34, 30, 100, 260, 9, OWL_D)
        arc(cx + 178, yy, 34, 30, -80, 80, 9, OWL_D)
    # belly
    ellipse(cx, 640, 142, 168, BELLY)
    for i in range(3):
        for j in range(3):
            arc(cx - 70 + j * 70, 580 + i * 66, 26, 20, 15, 165, 7, OWL_L)
    # ear tufts, one flopped over (sleepy)
    polygon([(cx - 168, 330), (cx - 196, 196), (cx - 78, 272)], INK)
    polygon([(cx - 160, 322), (cx - 184, 216), (cx - 88, 274)], OWL)
    polygon([(cx + 168, 330), (cx + 236, 238), (cx + 82, 268)], INK)
    polygon([(cx + 160, 322), (cx + 220, 254), (cx + 90, 272)], OWL)
    # head
    ellipse(cx, 372, 196, 172, INK)
    ellipse(cx, 372, 184, 160, OWL)
    # ruffled crown feathers
    for dx, dy in ((-90, -138), (-34, -156), (26, -154), (84, -132)):
        thick_line(cx + dx, 372 + dy + 30, cx + dx * 1.10, 372 + dy - 8, 19, OWL_D)
    # heart-shaped face
    ellipse(cx - 76, 386, 88, 96, FACE)
    ellipse(cx + 76, 386, 88, 96, FACE)
    polygon([(cx - 128, 420), (cx + 128, 420), (cx, 540)], FACE)
    ellipse(cx, 452, 96, 76, FACE)
    # brows: droopy
    arc(cx - 78, 336, 52, 30, 195, 330, 11, OWL_D)
    arc(cx + 78, 336, 52, 30, 210, 345, 11, OWL_D)
    # left eye: half-shut, heavy lid, looking down toward the mug
    ellipse(cx - 78, 396, 40, 42, WHITE)
    disc(cx - 64, 412, 21, INK)
    disc(cx - 56, 404, 7, WHITE)
    lid = [(cx - 78 + 42 * math.cos(math.radians(a)),
            396 + 44 * math.sin(math.radians(a)))
           for a in range(180, 361, 10)]
    lid += [(cx - 36, 400), (cx - 78, 418), (cx - 120, 400)]
    polygon(lid, OWL_L)
    arc(cx - 78, 396, 42, 44, 180, 360, 8, INK)
    curve([(cx - 120, 398), (cx - 78, 418), (cx - 36, 398)], 9, INK)
    # right eye: fully closed sleepy curve with lashes
    curve([(cx + 36, 392), (cx + 78, 420), (cx + 120, 392)], 11, INK)
    for dx in (-30, 0, 30):
        thick_line(cx + 78 + dx, 414 - abs(dx) // 3,
                   cx + 78 + dx * 1.25, 434 - abs(dx) // 3, 7, INK)
    # tiny beak, slightly open in concentration
    polygon([(cx - 24, 446), (cx + 24, 446), (cx, 482)], INK)
    polygon([(cx - 18, 449), (cx + 18, 449), (cx, 476)], SUN)
    # blush
    ellipse(cx - 140, 458, 34, 19, BLUSH)
    ellipse(cx + 140, 458, 34, 19, BLUSH)
    # apron over the belly
    polygon([(cx - 128, 560), (cx + 128, 560), (cx + 152, 796),
             (cx - 152, 796)], INK)
    polygon([(cx - 118, 568), (cx + 118, 568), (cx + 141, 788),
             (cx - 141, 788)], APRON)
    thick_line(cx - 112, 572, cx - 74, 516, 17, APRON_D)
    thick_line(cx + 112, 572, cx + 74, 516, 17, APRON_D)
    rect(cx - 141, 640, cx + 141, 660, APRON_D)
    # pocket with a crescent-moon pin and a spoon
    rrect(cx - 62, 688, cx + 62, 778, 16, APRON_D)
    rrect(cx - 52, 698, cx + 52, 768, 12, APRON_L)
    disc(cx + 84, 606, 21, SUN)
    disc(cx + 94, 598, 18, APRON)
    thick_line(cx + 34, 700, cx + 58, 648, 9, STEEL_D)
    ellipse(cx + 62, 640, 13, 18, STEEL)
    # left wing resting on the counter
    ellipse(cx - 196, 640, 52, 118, INK)
    ellipse(cx - 196, 640, 42, 108, OWL_D)
    arc(cx - 196, 690, 30, 44, 20, 160, 8, OWL)


def pitcher_and_arm():
    # right wing reaching out, holding the pitcher over the mug
    curve([(566, 600), (646, 560), (706, 512)], 74, INK)
    curve([(566, 600), (646, 560), (706, 512)], 60, OWL_D)
    # steel milk pitcher, tilted toward the mug
    polygon([(688, 420), (806, 452), (778, 586), (668, 552)], INK)
    polygon([(696, 432), (794, 460), (770, 574), (678, 544)], STEEL)
    polygon([(696, 432), (794, 460), (786, 500), (690, 472)], STEEL_D)
    ellipse(745, 446, 56, 20, MILK)
    # spout lip pointing down-right
    polygon([(794, 460), (842, 486), (788, 502)], INK)
    polygon([(792, 468), (828, 488), (788, 496)], STEEL)
    # handle
    arc(676, 492, 40, 52, 90, 280, 15, INK)
    arc(676, 492, 40, 52, 90, 280, 8, STEEL_D)
    # wing tip gripping the handle
    ellipse(688, 520, 40, 30, OWL_D)
    arc(688, 520, 34, 24, 0, 180, 7, OWL)
    # the milk stream: a wobbly ribbon into the mug
    curve([(830, 492), (842, 560), (822, 624), (836, 688)], 17, INK)
    curve([(830, 492), (842, 560), (822, 624), (836, 688)], 11, MILK)
    disc(806, 640, 9, MILK)
    disc(862, 600, 7, MILK)


def mug():
    mx, my = 736, 700
    # handle
    arc(mx + 168, my + 52, 62, 72, -80, 90, 34, INK)
    arc(mx + 168, my + 52, 62, 72, -80, 90, 22, MUG)
    # body
    polygon([(mx - 168, my), (mx + 168, my), (mx + 138, my + 132),
             (mx - 138, my + 132)], INK)
    polygon([(mx - 158, my + 6), (mx + 158, my + 6), (mx + 130, my + 122),
             (mx - 130, my + 122)], MUG)
    polygon([(mx - 158, my + 6), (mx - 96, my + 6), (mx - 82, my + 122),
             (mx - 130, my + 122)], MUG_D)
    # coffee surface
    ellipse(mx, my + 4, 170, 52, INK)
    ellipse(mx, my + 4, 160, 45, COFFEE)
    ellipse(mx - 40, my - 8, 96, 26, (122, 74, 46))
    # THE crooked heart: one proud lobe, one tiny, tilted, tail escaping
    heart(mx - 2, my + 2, 86, FOAM, tilt=0.20, squash_l=1.32, squash_r=0.50,
          flat=0.62)
    curve([(mx + 30, my + 26), (mx + 84, my + 34), (mx + 126, my + 20)],
          11, FOAM)
    disc(mx - 122, my + 14, 11, FOAM)
    disc(mx + 134, my + 4, 8, FOAM)
    disc(mx - 88, my - 20, 7, FOAM)
    # one gentle steam curl, clear of the milk stream
    curve([(mx - 108, my - 58), (mx - 128, my - 104), (mx - 96, my - 146),
           (mx - 114, my - 192)], 10, (255, 246, 226))


def draw():
    background()
    counter()
    owl()
    mug()
    pitcher_and_arm()


def downsample():
    out = bytearray(W * W * 3)
    for y in range(W):
        top = rows[2 * y]
        bot = rows[2 * y + 1]
        base = y * W * 3
        for x in range(W):
            i = x * 6
            o = base + x * 3
            out[o] = (top[i] + top[i + 3] + bot[i] + bot[i + 3]) // 4
            out[o + 1] = (top[i + 1] + top[i + 4] + bot[i + 1] + bot[i + 4]) // 4
            out[o + 2] = (top[i + 2] + top[i + 5] + bot[i + 2] + bot[i + 5]) // 4
    return bytes(out)


def png_bytes(rgb):
    raw = bytearray()
    stride = W * 3
    for y in range(W):
        raw.append(0)
        raw.extend(rgb[y * stride:(y + 1) * stride])

    def chunk(tag, data):
        body = tag + data
        return (struct.pack(">I", len(data)) + body +
                struct.pack(">I", zlib.crc32(body) & 0xFFFFFFFF))

    ihdr = struct.pack(">IIBBBBB", W, W, 8, 2, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) +
            chunk(b"IDAT", zlib.compress(bytes(raw), 9)) +
            chunk(b"IEND", b""))


def main():
    draw()
    data = png_bytes(downsample())
    out_dir = os.environ.get("MAKEFUN_OUTPUT_DIR", "/output")
    os.makedirs(out_dir, exist_ok=True)
    path = os.path.join(out_dir, "entry.png")
    with open(path, "wb") as fh:
        fh.write(data)
    os.chmod(path, 0o644)
    print(path, len(data))


if __name__ == "__main__":
    main()
