"""3D meshes for the desktop piece sets the Next does not have.

GIOCO and KIWEN-SUWI follow their 2D sets: gioco with round, heavy forms,
and kiwen-suwi as faceted geometric solids (MERIDA uses the Staunton meshes
of tools/import_staunton_3d.py). They use the same helpers and units as the Next meshes in
next_3d_piece_sets.py (x right, y depth, z up, one square = 1).
"""

import math

from next_3d_piece_sets import bead, box, cross, eyes, loft, miter, sweep, tooth


def _knight_head(scale=1.0, lift=0.0, ears=True, sides=12):
    # Horse's neck and head facing -x, from the spine (x, y, z, radius, depth).
    spine = [
        (0.05, 0, 0.18, 0, 0),
        (0.08, 0, 0.25, 0.205, 0.205),
        (0.135, 0, 0.43, 0.17, 0.163),
        (0.14, 0, 0.64, 0.138, 0.125),
        (0.105, 0, 0.80, 0.146, 0.136),
        (0.031, 0, 0.929, 0.136, 0.127),
        (-0.102, 0, 0.925, 0.108, 0.12),
        (-0.19, 0, 0.84, 0.087, 0.105),
        (-0.306, 0, 0.747, 0.064, 0.079),
        (-0.336, 0, 0.714, 0, 0),
    ]
    mesh = sweep(
        [
            (x * scale, y, z * scale + lift, r * scale, d * scale)
            for x, y, z, r, d in spine
        ],
        sides,
    )
    if ears:
        for y in (-0.072, 0.057):
            mesh += sweep(
                [
                    (
                        0.012 * scale,
                        y,
                        0.92 * scale + lift,
                        0.074 * scale,
                        0.064 * scale,
                    ),
                    (
                        -0.024 * scale,
                        y,
                        1.01 * scale + lift,
                        0.055 * scale,
                        0.045 * scale,
                    ),
                    (-0.057 * scale, y, 1.101 * scale + lift, 0, 0),
                ]
            )
    return mesh + eyes(
        -0.112 * scale, 0.118 * scale, 0.935 * scale + lift, 0.033 * scale
    )


GIOCO_FOOT = [(0, 0), (0.33, 0), (0.355, 0.03), (0.345, 0.075), (0.29, 0.105)]


def gioco(kind):
    """Round, heavy forms with big heads, as the gioco drawings."""
    if kind == "P":
        return loft(
            GIOCO_FOOT
            + [
                (0.23, 0.13),
                (0.17, 0.22),
                (0.135, 0.32),
                (0.18, 0.36),
                (0.11, 0.40),
                (0, 0.41),
            ],
            20,
        ) + bead((0, 0, 0.535), 0.165)
    if kind == "R":
        mesh = loft(
            GIOCO_FOOT
            + [
                (0.28, 0.14),
                (0.23, 0.22),
                (0.215, 0.55),
                (0.275, 0.62),
                (0.29, 0.66),
                (0.29, 0.79),
                (0.21, 0.79),
                (0.21, 0.72),
                (0, 0.72),
            ],
            20,
        )
        for i in range(4):
            mesh += tooth((i + 0.5) * math.tau / 4, 0.48, 0.20, 0.29, 0.78, 0.92)
        return mesh
    if kind == "N":
        return loft(
            GIOCO_FOOT + [(0.26, 0.14), (0.17, 0.19), (0, 0.19)], 20
        ) + _knight_head(1.12, -0.03, sides=14)
    if kind == "B":
        mesh = loft(
            GIOCO_FOOT
            + [
                (0.23, 0.13),
                (0.16, 0.22),
                (0.125, 0.38),
                (0.195, 0.42),
                (0.125, 0.46),
                (0, 0.47),
            ],
            20,
        )
        mesh += miter(
            [
                (0, 0.44, 1.4, 0, 0.25),
                (0.17, 0.50, 1.4, 0, 0.25),
                (0.215, 0.62, 1.45, 0.05, 0.25),
                (0.19, 0.76, 1.55, 0.085, 0.25),
                (0.115, 0.87, 1.7, 0.04, 0.25),
                (0, 0.92, 1.8, 0, 0.2),
            ]
        )
        return mesh + bead((0, 0, 0.97), 0.065)
    if kind == "Q":
        mesh = loft(
            GIOCO_FOOT
            + [
                (0.25, 0.13),
                (0.17, 0.24),
                (0.135, 0.50),
                (0.205, 0.55),
                (0.135, 0.59),
                (0.17, 0.66),
                (0.26, 0.80),
                (0.21, 0.85),
                (0, 0.83),
            ],
            20,
        )
        for i in range(7):
            a = (i + 0.5) * math.tau / 7
            mesh += bead((0.225 * math.cos(a), 0.225 * math.sin(a), 0.865), 0.055)
        return mesh + bead((0, 0, 0.91), 0.09)
    assert kind == "K"
    mesh = loft(
        GIOCO_FOOT
        + [
            (0.25, 0.13),
            (0.17, 0.24),
            (0.135, 0.55),
            (0.215, 0.60),
            (0.135, 0.64),
            (0.18, 0.72),
            (0.26, 0.84),
            (0.21, 0.92),
            (0.10, 0.965),
            (0, 0.975),
        ],
        20,
    )
    return mesh + cross(0.95, 1.24, 0.125, 0.05)


KIWEN_FOOT = [(0, 0), (0.30, 0), (0.30, 0.06), (0.24, 0.08)]


def kiwen_suwi(kind):
    """Faceted geometric solids, as the flat kiwen-suwi signs."""
    if kind == "P":
        return loft(KIWEN_FOOT + [(0.20, 0.10), (0.12, 0.34), (0, 0.34)], 8) + bead(
            (0, 0, 0.46), 0.135
        )
    if kind == "R":
        mesh = loft(
            [
                (0, 0),
                (0.28, 0),
                (0.28, 0.08),
                (0.215, 0.10),
                (0.215, 0.62),
                (0.28, 0.64),
                (0.28, 0.79),
                (0.18, 0.79),
                (0.18, 0.72),
                (0, 0.72),
            ],
            8,
        )
        for i in range(4):
            mesh += tooth((i + 0.5) * math.tau / 4, 0.40, 0.17, 0.28, 0.78, 0.93)
        return mesh
    if kind == "N":
        mesh = loft(KIWEN_FOOT + [(0.22, 0.10), (0.17, 0.14), (0, 0.14)], 8)
        mesh += box(-0.10, -0.10, 0.12, 0.17, 0.10, 0.70)
        mesh += box(-0.34, -0.095, 0.50, 0.08, 0.095, 0.80)
        mesh += box(-0.01, -0.07, 0.78, 0.11, 0.07, 0.95)
        return mesh + eyes(-0.17, 0.10, 0.70, 0.035)
    if kind == "B":
        mesh = loft(
            KIWEN_FOOT + [(0.21, 0.10), (0.14, 0.42), (0.21, 0.46), (0, 0.47)], 8
        )
        mesh += loft(
            [(0, 0.45), (0.19, 0.53), (0.20, 0.67), (0.12, 0.81), (0, 0.87)], 8
        )
        return mesh + bead((0, 0, 0.93), 0.06)
    if kind == "Q":
        mesh = loft(
            KIWEN_FOOT
            + [(0.22, 0.10), (0.16, 0.45), (0.27, 0.78), (0.19, 0.78), (0, 0.70)],
            8,
        )
        for i in range(6):
            a = (i + 0.5) * math.tau / 6
            x, y = math.cos(a), math.sin(a)
            mesh += sweep(
                [
                    (0.22 * x, 0.22 * y, 0.74, 0.06, 0.06),
                    (0.27 * x, 0.27 * y, 1.0, 0, 0),
                ],
                6,
            )
        return mesh
    assert kind == "K"
    mesh = loft(
        KIWEN_FOOT
        + [
            (0.23, 0.10),
            (0.15, 0.40),
            (0.27, 0.62),
            (0.26, 0.80),
            (0.13, 0.89),
            (0, 0.89),
        ],
        8,
    )
    return mesh + bead((0, 0, 1.01), 0.10)
