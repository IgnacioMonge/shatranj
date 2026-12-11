"""Approved native 640x256 chess geometry (balanced window revision).

Kept local so build-time generation needs only Pillow, never external fonts
or the original design workspace. Draw at native resolution without smoothing.
"""

import math
from PIL import Image, ImageChops, ImageDraw, ImageFilter

LEVELS = tuple(round(v * 255 / 7) for v in range(8))
PALETTE16 = [
    (0, 0, 0),
    (255, 255, 219),
    (182, 182, 182),
    (36, 36, 36),
    (73, 73, 73),
    (182, 182, 146),
    (109, 109, 109),
    (73, 36, 0),
    (146, 73, 0),
    (219, 219, 182),
    (255, 219, 146),
    (255, 0, 0),
    (219, 146, 73),
    (0, 255, 0),
    (109, 109, 73),
    (0, 255, 255),
]


def unit(v):
    length = math.sqrt(sum(x * x for x in v))
    return tuple(x / length for x in v) if length else (0, 0, 0)


def normal(face):
    n = [0, 0, 0]
    for a, b in zip(face, face[1:] + face[:1]):
        n[0] += (a[1] - b[1]) * (a[2] + b[2])
        n[1] += (a[2] - b[2]) * (a[0] + b[0])
        n[2] += (a[0] - b[0]) * (a[1] + b[1])
    return unit(n)


def lathe(profile, segments=24):
    rings = [
        [
            (
                radius * math.cos(i * math.tau / segments),
                radius * math.sin(i * math.tau / segments),
                z,
            )
            for i in range(segments)
        ]
        for radius, z in profile
    ]
    return [
        [a[i], a[(i + 1) % segments], b[(i + 1) % segments], b[i]]
        for a, b in zip(rings, rings[1:])
        for i in range(segments)
    ]


def box(x0, y0, z0, x1, y1, z1):
    p = [
        (x0, y0, z0),
        (x1, y0, z0),
        (x1, y1, z0),
        (x0, y1, z0),
        (x0, y0, z1),
        (x1, y0, z1),
        (x1, y1, z1),
        (x0, y1, z1),
    ]
    return [
        [p[i] for i in indices]
        for indices in [
            (0, 3, 2, 1),
            (4, 5, 6, 7),
            (0, 1, 5, 4),
            (1, 2, 6, 5),
            (2, 3, 7, 6),
            (3, 0, 4, 7),
        ]
    ]


BASE = [
    (0, 0),
    (0.30, 0),
    (0.34, 0.04),
    (0.34, 0.09),
    (0.30, 0.13),
    (0.28, 0.16),
    (0.29, 0.20),
    (0.24, 0.25),
    (0.20, 0.28),
]


def piece_mesh(kind):
    if kind == "P":
        return lathe(
            BASE
            + [
                (0.14, 0.35),
                (0.10, 0.44),
                (0.16, 0.49),
                (0.18, 0.58),
                (0.14, 0.68),
                (0.07, 0.73),
                (0, 0.75),
            ]
        )
    if kind == "R":
        mesh = lathe(
            BASE
            + [
                (0.19, 0.35),
                (0.17, 0.68),
                (0.25, 0.72),
                (0.27, 0.78),
                (0.27, 0.86),
                (0, 0.86),
            ]
        )
        for i in range(6):
            theta = i * math.tau / 6
            x, y = 0.21 * math.cos(theta), 0.21 * math.sin(theta)
            mesh += box(x - 0.07, y - 0.07, 0.84, x + 0.07, y + 0.07, 0.98)
        return mesh
    if kind == "B":
        return lathe(
            BASE
            + [
                (0.16, 0.39),
                (0.10, 0.60),
                (0.17, 0.64),
                (0.18, 0.70),
                (0.12, 0.75),
                (0.20, 0.85),
                (0.17, 0.96),
                (0.08, 1.08),
                (0, 1.12),
            ]
        )
    if kind == "Q":
        mesh = lathe(
            BASE
            + [
                (0.15, 0.40),
                (0.10, 0.66),
                (0.20, 0.70),
                (0.21, 0.76),
                (0.15, 0.80),
                (0.23, 0.94),
                (0.24, 0.98),
                (0, 0.98),
            ]
        )
        for i in range(7):
            theta = i * math.tau / 7
            x, y = 0.21 * math.cos(theta), 0.21 * math.sin(theta)
            mesh += box(x - 0.035, y - 0.035, 0.96, x + 0.035, y + 0.035, 1.11)
        return mesh
    if kind == "K":
        mesh = lathe(
            BASE
            + [
                (0.17, 0.40),
                (0.12, 0.69),
                (0.21, 0.73),
                (0.22, 0.79),
                (0.14, 0.83),
                (0.15, 0.94),
                (0.10, 1.00),
                (0, 1.00),
            ]
        )
        mesh += box(-0.045, -0.045, 0.97, 0.045, 0.045, 1.29)
        mesh += box(-0.15, -0.045, 1.12, 0.15, 0.045, 1.20)
        return mesh
    assert kind == "N"
    mesh = lathe(BASE + [(0.17, 0.34), (0, 0.34)])
    outline = [
        (-0.22, 0.29),
        (0.23, 0.29),
        (0.27, 0.43),
        (0.21, 0.70),
        (0.20, 0.94),
        (0.10, 1.10),
        (0.01, 1.10),
        (-0.05, 1.22),
        (-0.13, 1.09),
        (-0.27, 1.02),
        (-0.36, 0.88),
        (-0.30, 0.80),
        (-0.16, 0.82),
        (-0.07, 0.86),
        (0.01, 0.72),
        (-0.10, 0.55),
    ]
    front = [(x, 0.11, z) for x, z in outline]
    if normal(front)[1] < 0:
        front.reverse()
    back = [(x, -0.11, z) for x, _, z in front]
    assert normal(front)[1] > 0.99
    mesh += [list(reversed(back)), front]
    mesh += [
        [back[i], back[(i + 1) % len(back)], front[(i + 1) % len(front)], front[i]]
        for i in range(len(back))
    ]
    return mesh


MESHES = {kind: piece_mesh(kind) for kind in "PRNBQK"}
LIGHT = unit((-0.65, 0.7, 1.0))
VIEW = unit((0, 0.78, 0.62))


class Screen:
    def __init__(self, width=640):
        assert width == 640
        self.xscale = 2
        self.image = Image.new("RGBA", (640, 256))
        self.draw = ImageDraw.Draw(self.image)
        self.palette_cache = {}
        self.anchor = None

    def color(self, rgb):
        rgb = tuple(min(LEVELS, key=lambda v: abs(v - channel)) for channel in rgb)
        if rgb not in self.palette_cache:
            self.palette_cache[rgb] = min(
                PALETTE16, key=lambda c: sum((a - b) ** 2 for a, b in zip(rgb, c))
            )
        return self.palette_cache[rgb]

    def point(self, x, y):
        return (round(x * self.xscale), round(y))

    def project(self, x, y, z=0):
        s = y / 8
        denominator = 1 - 0.15 * s
        depth = 0.85 * s / denominator
        px, py = (
            102 + (x - 4) * 13.5 / denominator,
            79 + 109 * depth - z * 15.6 / denominator,
        )
        if self.anchor is not None:
            ax, ay = self.anchor
            anchor_denominator = 1 - 0.15 * ay / 8
            ax = 102 + (ax - 4) * 13.5 / anchor_denominator
            ay = 79 + 109 * 0.85 * (ay / 8) / anchor_denominator
            px, py = ax + (px - ax) * 0.96, ay + (py - ay) * 0.96
        return px, py

    def polygon(self, world, color):
        self.draw.polygon(
            [self.point(*self.project(*p)) for p in world], fill=self.color(color)
        )

    def board(self):
        self.polygon(
            [(-0.13, -0.13, 0), (8.13, -0.13, 0), (8.13, 8.13, 0), (-0.13, 8.13, 0)],
            PALETTE16[12],
        )
        self.polygon(
            [
                (-0.13, 8.13, 0),
                (8.13, 8.13, 0),
                (8.13, 8.13, -0.10),
                (-0.13, 8.13, -0.10),
            ],
            (73, 36, 0),
        )
        for row in range(8):
            for col in range(8):
                color = (255, 219, 146) if (row + col) % 2 == 0 else (146, 73, 0)
                self.polygon(
                    [
                        (col, row, 0),
                        (col + 1, row, 0),
                        (col + 1, row + 1, 0),
                        (col, row + 1, 0),
                    ],
                    color,
                )

    def shadow(self, x, y, kind):
        self.anchor = (x, y)
        radius = 0.28 if kind == "P" else 0.34
        self.polygon(
            [
                (
                    x + 0.13 + radius * math.cos(i * math.tau / 24),
                    y - 0.11 + 0.24 * math.sin(i * math.tau / 24),
                    0.002,
                )
                for i in range(24)
            ],
            (73, 36, 0),
        )
        self.anchor = None

    def piece(self, x, y, kind, white):
        self.anchor = (x, y)
        faces = []
        all_points = []
        for local in MESHES[kind]:
            n = normal(local)
            if sum(a * b for a, b in zip(n, VIEW)) <= 0.001:
                continue
            face = [(px + x, py + y, pz) for px, py, pz in local]
            points = [self.point(*self.project(*p)) for p in face]
            diffuse = max(0, sum(a * b for a, b in zip(n, LIGHT)))
            if white:
                ramp = [
                    (109, 109, 109),
                    (182, 182, 146),
                    (219, 219, 182),
                    (255, 255, 219),
                ]
                level = sum(diffuse >= threshold for threshold in (0.17, 0.50, 0.90))
            else:
                ramp = [(0, 0, 0), (36, 36, 36), (73, 73, 73)]
                level = sum(diffuse >= threshold for threshold in (0.08, 0.53))
            color = ramp[level]
            depth = sum(0.78 * p[1] + 0.62 * p[2] for p in face) / len(face)
            faces.append((depth, points, color))
            all_points.extend(points)
        assert faces
        x0, y0 = min(p[0] for p in all_points) - 2, min(p[1] for p in all_points) - 2
        x1, y1 = max(p[0] for p in all_points) + 3, max(p[1] for p in all_points) + 3
        mask = Image.new("L", (x1 - x0, y1 - y0))
        md = ImageDraw.Draw(mask)
        for _, points, _ in faces:
            md.polygon([(a - x0, b - y0) for a, b in points], fill=255)
        outline = (0, 0, 0) if white else (182, 182, 182)
        halo = mask.filter(ImageFilter.MaxFilter(3))
        if self.xscale == 2 and white:
            halo = ImageChops.lighter(
                halo,
                ImageChops.lighter(
                    ImageChops.offset(halo, -1, 0), ImageChops.offset(halo, 1, 0)
                ),
            )
        radius_x = 2 if self.xscale == 2 and white else 1
        bounds = mask.getbbox()
        assert halo.getbbox() == (
            bounds[0] - radius_x,
            bounds[1] - 1,
            bounds[2] + radius_x,
            bounds[3] + 1,
        )
        self.image.paste(self.color(outline), (x0, y0), halo)
        for _, points, color in sorted(faces, key=lambda f: f[0]):
            self.draw.polygon(points, fill=color)
        self.piece_details(x, y, kind, white, mask, x0, y0)
        if kind == "B":
            line = [
                self.point(*self.project(x - 0.08, y + 0.14, 1.03)),
                self.point(*self.project(x + 0.09, y + 0.14, 0.84)),
            ]
            slit = (36, 36, 36) if white else (0, 0, 0)
            self.draw.line(line, fill=self.color(slit), width=1)
        if kind == "N":
            eye = self.point(*self.project(x - 0.14, y + 0.115, 1.015))
            self.draw.point(
                eye, fill=self.color((0, 0, 0) if white else (219, 219, 219))
            )

        self.anchor = None

    def piece_details(self, x, y, kind, white, body_mask, x0, y0):
        ink = (109, 109, 109) if white else (0, 0, 0)
        records = []

        def ring(radius, z):
            points = [
                (
                    radius * math.cos(i * math.pi / 20),
                    radius * math.sin(i * math.pi / 20),
                    z,
                )
                for i in range(21)
            ]
            records.append((points, ink, False))

        ring(0.29, 0.20)
        collars = {
            "R": (0.25, 0.74),
            "B": (0.18, 0.69),
            "Q": (0.20, 0.74),
            "K": (0.21, 0.78),
        }
        if kind in collars:
            ring(*collars[kind])
        if kind in ("R", "Q"):
            radius, z = (0.17, 0.865) if kind == "R" else (0.145, 0.985)
            inset = [
                (
                    radius * math.cos(i * math.tau / 32),
                    radius * math.sin(i * math.tau / 32),
                    z,
                )
                for i in range(32)
            ]
            records.append((inset, ink, True))
        if kind == "Q":
            ring(0.235, 0.98)
            for i in (1, 2, 3):
                theta = i * math.tau / 7
                px, py = 0.21 * math.cos(theta), 0.21 * math.sin(theta)
                tip = (255, 255, 219) if white else (182, 182, 182)
                records.append(
                    ([(px - 0.035, py, 1.11), (px + 0.035, py, 1.11)], tip, False)
                )
        if kind == "K":
            records.append(
                (
                    [(0.045, 0.047, 0.99), (0.045, 0.047, 1.12), (0.15, 0.047, 1.12)],
                    ink,
                    False,
                )
            )
        if kind == "N":
            mane = [
                (0.10, 0.112, 1.08),
                (0.20, 0.112, 0.94),
                (0.21, 0.112, 0.70),
                (0.27, 0.112, 0.43),
                (0.15, 0.112, 0.43),
                (0.12, 0.112, 0.75),
                (0.09, 0.112, 0.95),
            ]
            records.append((mane, ink, True))
            records.append(([(-0.34, 0.115, 0.88), (-0.24, 0.115, 0.86)], ink, False))
        for local, color, filled in records:
            detail = Image.new("L", body_mask.size)
            dd = ImageDraw.Draw(detail)
            points = [
                self.point(*self.project(px + x, py + y, pz)) for px, py, pz in local
            ]
            points = [(px - x0, py - y0) for px, py in points]
            if filled:
                dd.polygon(points, fill=255)
            else:
                dd.line(points, fill=255, width=1)
            detail = ImageChops.darker(detail, body_mask)
            assert detail.getbbox() is not None, (kind, "invisible native detail")
            assert ImageChops.subtract(detail, body_mask).getbbox() is None
            self.image.paste(self.color(color), (x0, y0), detail)
