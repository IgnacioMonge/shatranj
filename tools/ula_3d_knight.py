"""A carved Staunton horse: anatomical neck, bevelled jaw and raised mane."""

import math

from next_3d_piece_sets import skin


def _curve(sections, steps=3):
    rings = []
    for i, (a, b) in enumerate(zip(sections, sections[1:])):
        prev, after = sections[max(0, i - 1)], sections[min(len(sections) - 1, i + 2)]
        for j in range(steps):
            t = j / steps
            values = [a[0] + (b[0] - a[0]) * t]
            for p, q, r, s in zip(prev[1:], a[1:], b[1:], after[1:]):
                values.append(.5 * ((2 * q) + (-p + r) * t
                                    + (2*p - 5*q + 4*r - s) * t*t
                                    + (-p + 3*q - 3*r + s) * t*t*t))
            rings.append(values)
    return rings + [sections[-1]]


def _neck():
    # Front and back contours vary independently: the throat stays open while
    # the shoulders, crest and poll follow the characteristic equine S curve.
    sections = [(.17, -.185, .215, .155), (.24, -.23, .24, .17),
                (.33, -.235, .235, .185), (.43, -.16, .21, .175),
                (.53, -.055, .19, .145), (.63, .005, .17, .125),
                (.73, .005, .15, .11), (.83, -.025, .12, .105),
                (.91, -.045, .075, .085), (.95, -.02, .04, .05)]
    rings = []
    for z, front, back, depth in _curve(sections):
        mid, radius = (front + back) / 2, (back - front) / 2
        ring = []
        for i in range(32):
            a = i * math.tau / 32
            x = mid + radius * math.cos(a)
            y = depth * math.sin(a) * (1 + .08 * math.sin(2 * a))
            ring.append((x, y, z))
        rings.append(ring)
    return skin(rings) + [list(reversed(rings[0])), rings[-1]]


def _bevel(profile, center_y, depth):
    cx = sum(x for x, _ in profile) / len(profile)
    cz = sum(z for _, z in profile) / len(profile)
    rings = []
    for side, inset in ((-1, .83), (-.5, 1), (.5, 1), (1, .83)):
        rings.append([(cx + (x - cx) * inset, center_y + side * depth,
                       cz + (z - cz) * inset) for x, z in profile])
    return skin(rings) + [list(reversed(rings[0])), rings[-1]]


HEAD = _curve([(-.365, .805, .735, .075), (-.345, .822, .710, .095),
               (-.295, .838, .705, .11), (-.235, .865, .720, .09),
               (-.17, .916, .733, .10), (-.11, .959, .704, .13),
               (-.035, .977, .696, .16), (.04, .957, .722, .15),
               (.10, .915, .760, .105), (.125, .860, .810, .045)], 2)


def _head():
    # Each landmark carries its own depth: square muzzle, narrow bridge,
    # wide jaw and thick poll, with the head turned slightly toward the viewer.
    rings = []
    for x, top, bottom, depth in HEAD:
        middle, radius = (top + bottom) / 2, (top - bottom) / 2
        ring = []
        power = .72 if x < -.29 else .91
        for i in range(24):
            angle = i * math.tau / 24
            c, s = math.cos(angle), math.sin(angle)
            ring.append((x, .025 - .15 * x + depth * math.copysign(abs(c) ** power, c),
                         middle + radius * math.copysign(abs(s) ** power, s)))
        rings.append(ring)
    return skin(rings) + [list(reversed(rings[0])), rings[-1]]


def _head_y(x, z, side):
    for a, b in zip(HEAD, HEAD[1:]):
        if a[0] <= x <= b[0]:
            t = (x - a[0]) / (b[0] - a[0])
            top, bottom, depth = (p + (q - p) * t for p, q in zip(a[1:], b[1:]))
            power = .72 if x < -.29 else .91
            height = max(-1, min(1, (2*z - top - bottom) / (top - bottom)))
            sine = abs(height) ** (1 / power)
            return .025 - .15*x + side * depth * (1 - sine*sine) ** (power / 2)
    raise ValueError("Horse detail lies beyond the head")


def _relief(x, z, rx, rz, rise, side=1):
    ring = []
    for i in range(12):
        a = -side * i * math.tau / 12
        vx, vz = x + rx * math.cos(a), z + rz * math.sin(a)
        ring.append((vx, _head_y(vx, vz, side) + side * .002, vz))
    center = (x, _head_y(x, z, side) + side * rise, z)
    return [[ring[i], ring[(i + 1) % len(ring)], center] for i in range(len(ring))]


def knight(foot):
    """Add the bust to the supplied round plinth without changing its faces."""
    faces = list(foot) + _neck() + _head()

    # The near ear is a carved leaf; the smaller far ear remains separately visible.
    faces += _bevel([(-.065, .945), (-.04, 1.115), (.035, .96)], .08, .035)
    faces += _bevel([(.015, .955), (.065, 1.095), (.105, .95)], -.07, .027)
    faces.append(([(-.044, .119, .978), (-.036, .111, 1.077),
                   (.008, .119, .984)], .18))

    for side in (-1, 1):
        # The cheek is part of the head hull; only the brow and recesses sit on it.
        faces += _relief(-.139, .913, .045, .014, .015, side)
        faces += [(face, .09) for face in
                  _relief(-.145, .895, .020, .013, .004, side)]
        faces += [(face, .10) for face in
                  _relief(-.325, .784, .014, .016, .004, side)]

    # Broad overlapping locks follow the crest, rather than forming a thin saw blade.
    for x, z in ((.235, .34), (.214, .45), (.19, .56),
                 (.167, .67), (.14, .78), (.101, .88), (.058, .945)):
        lock = [(x - .035, z - .045), (x - .025, z + .060),
                (x + .025, z + .040), (x + .045, z - .035)]
        faces += _bevel(lock, -.008, .075)
    return faces
