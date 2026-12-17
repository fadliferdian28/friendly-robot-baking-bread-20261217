#!/usr/bin/env python3
"""A tiny robot baker proudly hoists its first, hilariously lopsided loaf.

Stdlib-only procedural illustration. Everything is drawn with span fills,
polygons and sampled strokes on a 2x supersampled canvas, then box-filtered
down to a 1024x1024 PNG written straight into $MAKEFUN_OUTPUT_DIR.
"""

import math
import os
import struct
import zlib

SS = 2                      # supersample factor for smooth edges
W = 1024 * SS
H = 1024 * SS

INK = (74, 44, 32)          # warm brown outline
CREAM = (255, 243, 219)
PAPER = (255, 250, 238)


class Canvas:
    def __init__(self, width, height):
        self.w = width
        self.h = height
        self.rows = [bytearray(width * 3) for _ in range(height)]

    def span(self, y, x0, x1, colour):
        if y < 0 or y >= self.h:
            return
        x0 = max(0, int(x0))
        x1 = min(self.w - 1, int(x1))
        if x1 < x0:
            return
        row = self.rows[y]
        r, g, b = colour
        for x in range(x0, x1 + 1):
            i = x * 3
            row[i] = r
            row[i + 1] = g
            row[i + 2] = b

    def blend_span(self, y, x0, x1, colour, alpha):
        if y < 0 or y >= self.h:
            return
        x0 = max(0, int(x0))
        x1 = min(self.w - 1, int(x1))
        if x1 < x0:
            return
        row = self.rows[y]
        r, g, b = colour
        keep = 1.0 - alpha
        for x in range(x0, x1 + 1):
            i = x * 3
            row[i] = int(row[i] * keep + r * alpha)
            row[i + 1] = int(row[i + 1] * keep + g * alpha)
            row[i + 2] = int(row[i + 2] * keep + b * alpha)

    def rect(self, x0, y0, x1, y1, colour):
        for y in range(int(y0 * SS), int(y1 * SS) + 1):
            self.span(y, x0 * SS, x1 * SS, colour)

    def ellipse(self, cx, cy, rx, ry, colour, alpha=1.0):
        top = int((cy - ry) * SS)
        bottom = int((cy + ry) * SS)
        for y in range(top, bottom + 1):
            t = ((y / SS) - cy) / ry
            if -1.0 <= t <= 1.0:
                half = rx * math.sqrt(1.0 - t * t)
                if alpha >= 1.0:
                    self.span(y, (cx - half) * SS, (cx + half) * SS, colour)
                else:
                    self.blend_span(y, (cx - half) * SS, (cx + half) * SS,
                                    colour, alpha)

    def rot_ellipse(self, cx, cy, rx, ry, degrees, colour, alpha=1.0):
        ang = math.radians(degrees)
        ca, sa = math.cos(ang), math.sin(ang)
        reach = math.hypot(rx, ry)
        x_lo = int((cx - reach) * SS)
        x_hi = int((cx + reach) * SS)
        y_lo = int((cy - reach) * SS)
        y_hi = int((cy + reach) * SS)
        for y in range(y_lo, y_hi + 1):
            dy = y / SS - cy
            run_start = None
            for x in range(x_lo, x_hi + 2):
                inside = False
                if x <= x_hi:
                    dx = x / SS - cx
                    u = (dx * ca + dy * sa) / rx
                    v = (-dx * sa + dy * ca) / ry
                    inside = u * u + v * v <= 1.0
                if inside and run_start is None:
                    run_start = x
                elif not inside and run_start is not None:
                    if alpha >= 1.0:
                        self.span(y, run_start, x - 1, colour)
                    else:
                        self.blend_span(y, run_start, x - 1, colour, alpha)
                    run_start = None

    def polygon(self, points, colour, alpha=1.0):
        ys = [p[1] for p in points]
        top = int(min(ys) * SS)
        bottom = int(max(ys) * SS)
        count = len(points)
        for y in range(top, bottom + 1):
            py = y / SS
            crossings = []
            for i in range(count):
                x1, y1 = points[i]
                x2, y2 = points[(i + 1) % count]
                if (y1 <= py < y2) or (y2 <= py < y1):
                    crossings.append(x1 + (py - y1) * (x2 - x1) / (y2 - y1))
            crossings.sort()
            for i in range(0, len(crossings) - 1, 2):
                if alpha >= 1.0:
                    self.span(y, crossings[i] * SS, crossings[i + 1] * SS,
                              colour)
                else:
                    self.blend_span(y, crossings[i] * SS,
                                    crossings[i + 1] * SS, colour, alpha)

    def rounded_rect(self, x0, y0, x1, y1, radius, colour):
        self.rect(x0 + radius, y0, x1 - radius, y1, colour)
        self.rect(x0, y0 + radius, x1, y1 - radius, colour)
        for cx, cy in ((x0 + radius, y0 + radius), (x1 - radius, y0 + radius),
                       (x0 + radius, y1 - radius), (x1 - radius, y1 - radius)):
            self.ellipse(cx, cy, radius, radius, colour)

    def disc(self, cx, cy, radius, colour, alpha=1.0):
        self.ellipse(cx, cy, radius, radius, colour, alpha)

    def capsule(self, x1, y1, x2, y2, radius, colour, alpha=1.0):
        steps = max(2, int(math.hypot(x2 - x1, y2 - y1) * SS / 3))
        for i in range(steps + 1):
            t = i / steps
            self.disc(x1 + (x2 - x1) * t, y1 + (y2 - y1) * t,
                      radius, colour, alpha)

    def bezier(self, p0, p1, p2, p3, radius, colour, alpha=1.0):
        steps = 90
        prev = None
        for i in range(steps + 1):
            t = i / steps
            mt = 1.0 - t
            x = (mt ** 3 * p0[0] + 3 * mt * mt * t * p1[0]
                 + 3 * mt * t * t * p2[0] + t ** 3 * p3[0])
            y = (mt ** 3 * p0[1] + 3 * mt * mt * t * p1[1]
                 + 3 * mt * t * t * p2[1] + t ** 3 * p3[1])
            if prev is not None:
                self.capsule(prev[0], prev[1], x, y, radius, colour, alpha)
            prev = (x, y)

    def arc(self, cx, cy, rx, ry, start_deg, end_deg, radius, colour):
        steps = max(8, int(abs(end_deg - start_deg) * 1.2))
        prev = None
        for i in range(steps + 1):
            ang = math.radians(start_deg + (end_deg - start_deg) * i / steps)
            x = cx + rx * math.cos(ang)
            y = cy + ry * math.sin(ang)
            if prev is not None:
                self.capsule(prev[0], prev[1], x, y, radius, colour)
            prev = (x, y)


def lerp_colour(a, b, t):
    return tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))


def draw_background(cv):
    # Warm kitchen wall, gently graded from cream to peach.
    top = (255, 240, 205)
    bottom = (255, 205, 158)
    for y in range(H):
        colour = lerp_colour(top, bottom, y / H)
        cv.span(y, 0, W - 1, colour)
    # Big arched window glow behind the hero, like morning light.
    cv.rounded_rect(118, 58, 906, 812, 300, (255, 248, 224))
    cv.rounded_rect(142, 82, 882, 800, 282, (255, 236, 190))
    cv.disc(770, 205, 86, (255, 214, 120))
    cv.disc(770, 205, 66, (255, 226, 145))
    # Faint wall tiles, kept quiet so the silhouette stays clean.
    tile = (250, 220, 186)
    for gx in range(64, 1024, 128):
        cv.capsule(gx, 30, gx, 800, 1.5, tile)
    for gy in range(96, 820, 128):
        cv.capsule(20, gy, 1004, gy, 1.5, tile)
    # Floor boards and a soft oval rug.
    cv.rect(0, 812, 1024, 1024, (214, 138, 92))
    cv.rect(0, 812, 1024, 830, (188, 112, 70))
    for gx in (-160, 90, 340, 590, 840):
        cv.capsule(gx, 1024, gx + 190, 830, 3, (196, 120, 76))
    cv.ellipse(512, 945, 392, 74, (233, 112, 92))
    cv.ellipse(512, 945, 356, 62, (242, 132, 104))
    cv.ellipse(512, 945, 300, 48, (248, 155, 118))
    # Grounding shadow under the little baker.
    cv.ellipse(512, 936, 238, 40, (166, 84, 58), alpha=0.45)
    cv.ellipse(512, 932, 178, 30, (150, 72, 50), alpha=0.40)


def loaf_outline(scale=1.0, cx=512, cy=318):
    """Lopsided sourdough silhouette: a tall left dome, a drooping right end."""
    raw = [
        (196, 408), (188, 340), (214, 262), (282, 196), (382, 152),
        (486, 146), (574, 176), (640, 224), (756, 250), (836, 308),
        (852, 378), (812, 438), (712, 472), (566, 486), (410, 482),
        (282, 462), (222, 440),
    ]
    # Chaikin corner-cutting turns the control polygon into a baked curve.
    pts = raw
    for _ in range(3):
        smooth = []
        for i in range(len(pts)):
            x1, y1 = pts[i]
            x2, y2 = pts[(i + 1) % len(pts)]
            smooth.append((x1 * 0.75 + x2 * 0.25, y1 * 0.75 + y2 * 0.25))
            smooth.append((x1 * 0.25 + x2 * 0.75, y1 * 0.25 + y2 * 0.75))
        pts = smooth
    return [(cx + (x - cx) * scale, cy + (y - cy) * scale) for x, y in pts]


def draw_loaf(cv):
    # Ink silhouette first, then crust, so the loaf reads at a glance.
    cv.polygon(loaf_outline(1.035), INK)
    cv.polygon(loaf_outline(1.0), (196, 116, 52))
    cv.polygon(loaf_outline(0.965), (219, 141, 66))
    # Toasted belly shading along the underside.
    belly = [(238, 428), (330, 466), (520, 474), (706, 458), (800, 414),
             (764, 452), (640, 486), (420, 490), (290, 468), (238, 428)]
    cv.polygon(belly, (176, 96, 42), alpha=0.55)
    # Golden dome light on the tall side, paler droop on the low side.
    cv.rot_ellipse(408, 248, 196, 92, -12, (240, 176, 96), alpha=0.45)
    cv.rot_ellipse(392, 228, 138, 58, -14, (252, 203, 126), alpha=0.5)
    cv.rot_ellipse(724, 348, 104, 62, 18, (232, 158, 82), alpha=0.45)
    # The proud scoring slash, opened like a grin across the dome.
    cv.bezier((286, 300), (400, 238), (540, 226), (664, 282),
              17, (146, 76, 34))
    cv.bezier((296, 294), (404, 236), (536, 226), (652, 276),
              11, (255, 224, 168))
    cv.bezier((330, 286), (430, 240), (530, 236), (616, 270),
              6, (255, 242, 205))
    # A second, smaller score that slipped sideways as it baked.
    cv.bezier((560, 330), (640, 306), (716, 316), (776, 356),
              13, (146, 76, 34))
    cv.bezier((568, 326), (642, 306), (712, 316), (764, 350),
              8, (250, 216, 152))
    # Crust freckles and blistered bubbles.
    for x, y, r in ((300, 368, 13), (382, 402, 10), (486, 368, 15),
                    (590, 408, 11), (688, 420, 9), (252, 322, 9),
                    (640, 272, 8), (452, 300, 7)):
        cv.disc(x, y, r, (172, 92, 40), alpha=0.65)
        cv.disc(x - r // 3, y - r // 3, max(3, r // 3),
                (255, 214, 150), alpha=0.8)
    # Flour dusting that never quite brushed off.
    for x, y, rx, ry, ang in ((330, 210, 74, 30, -18), (520, 196, 58, 24, 8),
                              (742, 300, 52, 22, 24), (430, 430, 66, 24, -6),
                              (250, 392, 40, 20, 16)):
        cv.rot_ellipse(x, y, rx, ry, ang, PAPER, alpha=0.34)
    # Summit flag: the loaf is a mountain and the robot has conquered it.
    cv.capsule(430, 168, 430, 62, 5, INK)
    cv.polygon([(430, 62), (520, 84), (430, 112)], INK)
    cv.polygon([(436, 68), (506, 85), (436, 105)], (226, 74, 74))
    cv.disc(430, 58, 10, INK)
    cv.disc(430, 58, 6, (255, 196, 66))


TEAL = (63, 168, 164)
TEAL_DARK = (38, 122, 124)
TEAL_LIGHT = (128, 216, 204)


def draw_arms_behind(cv):
    # Stubby arms straining upward, drawn before the body so shoulders tuck in.
    for side in (-1, 1):
        shoulder = (512 + side * 118, 742)
        elbow = (512 + side * 212, 636)
        hand = (512 + side * 178, 486)
        cv.capsule(shoulder[0], shoulder[1], elbow[0], elbow[1], 34, INK)
        cv.capsule(elbow[0], elbow[1], hand[0], hand[1], 30, INK)
        cv.capsule(shoulder[0], shoulder[1], elbow[0], elbow[1], 25, TEAL)
        cv.capsule(elbow[0], elbow[1], hand[0], hand[1], 21, TEAL)
        cv.capsule(shoulder[0] - side * 8, shoulder[1] - 6,
                   elbow[0] - side * 8, elbow[1] - 6, 8, TEAL_LIGHT)
        # Round oven-mitt hands gripping the loaf's underside.
        cv.disc(hand[0], hand[1], 42, INK)
        cv.disc(hand[0], hand[1], 34, (238, 96, 84))
        cv.disc(hand[0] - side * 30, hand[1] + 16, 20, INK)
        cv.disc(hand[0] - side * 30, hand[1] + 16, 14, (238, 96, 84))
        cv.arc(hand[0], hand[1] + 4, 24, 20, 205, 335, 4, (255, 190, 160))
        for dx in (-16, 0, 16):
            cv.capsule(hand[0] + dx, hand[1] - 30,
                       hand[0] + dx, hand[1] - 8, 4, (196, 62, 56))


def draw_robot(cv):
    draw_arms_behind(cv)
    # Tiny legs: one planted, one up on tiptoe under the loaf's weight.
    cv.capsule(468, 856, 452, 918, 24, INK)
    cv.capsule(468, 856, 452, 918, 16, TEAL_DARK)
    cv.capsule(560, 856, 592, 904, 24, INK)
    cv.capsule(560, 856, 592, 904, 16, TEAL_DARK)
    # Big friendly shoes.
    cv.rot_ellipse(438, 930, 58, 26, -4, INK)
    cv.rot_ellipse(438, 926, 50, 20, -4, (226, 74, 74))
    cv.rot_ellipse(420, 918, 26, 9, -8, (255, 150, 130))
    cv.rot_ellipse(608, 920, 54, 24, 14, INK)
    cv.rot_ellipse(608, 916, 46, 18, 14, (226, 74, 74))
    cv.rot_ellipse(592, 908, 22, 8, 10, (255, 150, 130))
    # Rounded teal body, leaning back a touch with effort.
    cv.rot_ellipse(512, 778, 152, 132, -3, INK)
    cv.rot_ellipse(512, 778, 142, 122, -3, TEAL)
    cv.rot_ellipse(462, 724, 74, 52, -24, TEAL_LIGHT, alpha=0.75)
    # Cream apron with a floury handprint and a heart pocket.
    apron = [(432, 716), (592, 716), (618, 842), (584, 884),
             (440, 884), (406, 842)]
    cv.polygon([(x + (6 if x > 512 else -6), y + 5) for x, y in apron], INK)
    cv.polygon(apron, CREAM)
    cv.capsule(432, 716, 592, 716, 7, (238, 96, 84))
    cv.disc(512, 812, 30, (255, 214, 120))
    cv.polygon([(512, 846), (486, 818), (512, 802), (538, 818)],
               (226, 74, 74))
    cv.disc(498, 810, 13, (226, 74, 74))
    cv.disc(526, 810, 13, (226, 74, 74))
    for x, y, r in ((462, 762, 15), (446, 738, 8), (466, 734, 8),
                    (486, 742, 7), (560, 856, 12), (576, 838, 7)):
        cv.disc(x, y, r, PAPER, alpha=0.85)
    # Glowing chest light above the apron bib.
    cv.disc(512, 692, 25, INK)
    cv.disc(512, 692, 18, (255, 196, 66))
    cv.disc(505, 685, 6, (255, 240, 180))
    # Head: a wide mint dome with ear caps like jam-jar lids.
    cv.disc(356, 612, 38, INK)
    cv.disc(356, 612, 30, (238, 96, 84))
    cv.disc(356, 612, 15, (255, 170, 140))
    cv.disc(668, 612, 38, INK)
    cv.disc(668, 612, 30, (238, 96, 84))
    cv.disc(668, 612, 15, (255, 170, 140))
    cv.rounded_rect(372, 478, 652, 706, 104, INK)
    cv.rounded_rect(382, 488, 642, 696, 96, (168, 228, 214))
    cv.rot_ellipse(452, 540, 92, 46, -18, (214, 248, 236), alpha=0.9)
    # Cream face plate.
    cv.rounded_rect(408, 522, 616, 682, 78, INK)
    cv.rounded_rect(417, 531, 607, 673, 70, (255, 246, 226))
    # Eyes looking up at the loaf, sparkling with pride.
    for cx in (470, 554):
        cv.ellipse(cx, 592, 35, 43, INK)
        cv.ellipse(cx, 592, 29, 37, (255, 255, 255))
        cv.ellipse(cx - 4, 576, 17, 22, (52, 38, 34))
        cv.disc(cx - 10, 566, 7, (255, 255, 255))
        cv.disc(cx + 5, 586, 4, (255, 255, 255))
        cv.arc(cx, 584, 36, 42, 196, 344, 6, INK)
    # Raised, delighted brows, floating clear of the eyes.
    cv.arc(470, 540, 30, 18, 218, 322, 5, INK)
    cv.arc(554, 540, 30, 18, 218, 322, 5, INK)
    # Rosy cheeks and a small proud nose light.
    cv.ellipse(438, 634, 27, 16, (255, 150, 138), alpha=0.85)
    cv.ellipse(586, 634, 27, 16, (255, 150, 138), alpha=0.85)
    cv.disc(512, 622, 9, (238, 150, 84))
    # Open grin: the face of a baker who cannot believe it worked.
    cv.polygon([(464, 638), (560, 638), (546, 678), (512, 690),
                (478, 678)], INK)
    cv.polygon([(473, 642), (551, 642), (541, 672), (512, 682),
                (483, 672)], (128, 52, 44))
    cv.ellipse(512, 672, 25, 11, (244, 120, 120))
    cv.rect(481, 642, 543, 653, (255, 255, 255))
    # Flour smears across the face plate and dome.
    for x, y, rx, ry, ang in ((436, 540, 26, 12, -20), (590, 660, 26, 11, 14),
                              (548, 504, 40, 15, -4), (404, 640, 22, 11, 24)):
        cv.rot_ellipse(x, y, rx, ry, ang, PAPER, alpha=0.75)
    # Chef hat flopped over one side, defeated by the loaf's grandeur.
    cv.rot_ellipse(408, 492, 86, 58, -24, INK)
    cv.rot_ellipse(408, 492, 77, 50, -24, (255, 252, 244))
    cv.rot_ellipse(356, 516, 48, 40, -30, INK)
    cv.rot_ellipse(356, 516, 40, 33, -30, (255, 252, 244))
    cv.rot_ellipse(458, 462, 52, 42, -12, INK)
    cv.rot_ellipse(458, 462, 44, 35, -12, (255, 252, 244))
    cv.polygon([(348, 540), (470, 486), (492, 528), (372, 584)], INK)
    cv.polygon([(358, 538), (466, 490), (484, 524), (378, 574)],
               (242, 236, 222))
    cv.capsule(382, 552, 462, 512, 4, (214, 202, 182))
    cv.capsule(398, 566, 476, 528, 4, (214, 202, 182))


def draw_sparkle(cv, cx, cy, size, colour):
    pts = [(cx, cy - size), (cx + size * 0.24, cy - size * 0.24),
           (cx + size, cy), (cx + size * 0.24, cy + size * 0.24),
           (cx, cy + size), (cx - size * 0.24, cy + size * 0.24),
           (cx - size, cy), (cx - size * 0.24, cy - size * 0.24)]
    cv.polygon(pts, colour)


def draw_heart(cv, cx, cy, size, colour):
    cv.disc(cx - size * 0.42, cy - size * 0.25, size * 0.48, colour)
    cv.disc(cx + size * 0.42, cy - size * 0.25, size * 0.48, colour)
    cv.polygon([(cx - size * 0.82, cy - size * 0.05),
                (cx + size * 0.82, cy - size * 0.05),
                (cx, cy + size)], colour)


def draw_details(cv):
    # Effort wobble lines beside the straining arms.
    for x, y in ((238, 560), (786, 560)):
        cv.arc(x, y, 34, 52, 120, 240, 6, (196, 120, 76))
        cv.arc(x, y, 56, 78, 128, 232, 6, (214, 150, 100))
    # Flour puffs drifting off the loaf and the robot's shoulders.
    for x, y, r in ((196, 470, 26), (228, 442, 18), (828, 466, 24),
                    (796, 436, 16), (316, 690, 18), (714, 684, 20),
                    (150, 300, 15), (884, 286, 17)):
        cv.disc(x, y, r, PAPER, alpha=0.75)
        cv.disc(x + r // 2, y + r // 3, r * 2 // 3, PAPER, alpha=0.6)
    # Warm sparkles and two small hearts: pride, made visible.
    for x, y, s in ((150, 168, 30), (884, 150, 34), (920, 420, 26),
                    (104, 430, 24), (706, 112, 22), (268, 104, 20)):
        draw_sparkle(cv, x, y, s, (255, 188, 72))
        draw_sparkle(cv, x, y, s * 0.55, (255, 224, 140))
    draw_heart(cv, 168, 640, 30, (238, 96, 104))
    draw_heart(cv, 862, 632, 26, (238, 96, 104))
    draw_heart(cv, 896, 700, 18, (244, 132, 132))
    # Scattered flour footprints leading to the triumph.
    for x, y, ang in ((300, 962, -18), (356, 982, 12), (664, 976, -10),
                      (722, 956, 16)):
        cv.rot_ellipse(x, y, 24, 13, ang, PAPER, alpha=0.8)
        cv.rot_ellipse(x + 22, y - 12, 12, 8, ang, PAPER, alpha=0.7)


LETTERS = {
    "F": [[(0, 0), (0, 1)], [(0, 0), (0.72, 0)], [(0, 0.48), (0.58, 0.48)]],
    "I": [[(0.5, 0), (0.5, 1)], [(0.12, 0), (0.88, 0)],
          [(0.12, 1), (0.88, 1)]],
    "R": [[(0, 0), (0, 1)], [(0, 0), (0.55, 0)], [(0.55, 0), (0.72, 0.24)],
          [(0.72, 0.24), (0.55, 0.5)], [(0.55, 0.5), (0, 0.5)],
          [(0.42, 0.5), (0.78, 1)]],
    "S": [[(0.74, 0.14), (0.5, 0), (0.2, 0.06), (0.08, 0.3), (0.3, 0.48),
           (0.62, 0.56), (0.8, 0.76), (0.62, 0.98), (0.28, 1), (0.04, 0.86)]],
    "T": [[(0, 0), (1, 0)], [(0.5, 0), (0.5, 1)]],
    "L": [[(0.08, 0), (0.08, 1)], [(0.08, 1), (0.78, 1)]],
    "O": [[(0.5, 0), (0.86, 0.16), (0.94, 0.5), (0.86, 0.84), (0.5, 1),
           (0.14, 0.84), (0.06, 0.5), (0.14, 0.16), (0.5, 0)]],
    "A": [[(0, 1), (0.5, 0), (1, 1)], [(0.24, 0.62), (0.76, 0.62)]],
    "!": [[(0.5, 0), (0.5, 0.68)]],
}


def draw_sign(cv):
    # A little wooden plaque the robot propped up for the occasion.
    cv.rounded_rect(352, 934, 672, 1006, 20, INK)
    cv.rounded_rect(360, 941, 664, 999, 15, (255, 246, 226))
    cv.disc(382, 956, 6, (196, 140, 92))
    cv.disc(642, 956, 6, (196, 140, 92))
    text = "FIRST LOAF!"
    cell_w, cell_h, gap = 21, 34, 5
    total = len(text) * cell_w + (len(text) - 1) * gap
    x = 512 - total / 2
    y = 953
    for ch in text:
        if ch != " ":
            for stroke in LETTERS[ch]:
                pts = [(x + px * cell_w, y + py * cell_h) for px, py in stroke]
                for a, b in zip(pts, pts[1:]):
                    cv.capsule(a[0], a[1], b[0], b[1], 3.4, (150, 76, 44))
            if ch == "!":
                cv.disc(x + cell_w / 2, y + cell_h - 2, 4, (150, 76, 44))
        x += cell_w + gap


def render():
    cv = Canvas(W, H)
    draw_background(cv)
    draw_loaf(cv)
    draw_robot(cv)
    draw_details(cv)
    draw_sign(cv)
    return cv


def downsample(cv):
    """Box-filter the supersampled canvas down to 1024x1024 RGB rows."""
    out = []
    for y in range(1024):
        row_a = cv.rows[y * SS]
        row_b = cv.rows[y * SS + 1]
        line = bytearray(1024 * 3)
        for x in range(1024):
            i = x * SS * 3
            j = x * 3
            for c in range(3):
                line[j + c] = (row_a[i + c] + row_a[i + 3 + c]
                               + row_b[i + c] + row_b[i + 3 + c]) // 4
        out.append(bytes(line))
    return out


def png_bytes(rows):
    def chunk(kind, data):
        return (struct.pack(">I", len(data)) + kind + data
                + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF))

    raw = b"".join(b"\x00" + row for row in rows)
    header = struct.pack(">IIBBBBB", 1024, 1024, 8, 2, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n"
            + chunk(b"IHDR", header)
            + chunk(b"IDAT", zlib.compress(raw, 9))
            + chunk(b"IEND", b""))


def main():
    out_dir = os.environ.get("MAKEFUN_OUTPUT_DIR") or "/output"
    os.makedirs(out_dir, exist_ok=True)
    data = png_bytes(downsample(render()))
    with open(os.path.join(out_dir, "entry.png"), "wb") as fh:
        fh.write(data)


if __name__ == "__main__":
    main()



