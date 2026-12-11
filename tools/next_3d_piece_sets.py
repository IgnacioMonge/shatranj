"""Next MPChess and Totoy meshes rendered at native resolution.

Surface shading uses the shared 16-color palette. The renderer runs only
during asset generation; the Next blits independently compressed frames.
"""

import math
from functools import lru_cache

from PIL import Image, ImageChops, ImageFilter

from next_3d_art import LIGHT, PALETTE16, VIEW, box, normal, unit


WHITE = (6, 5, 9, 1)
BLACK = (0, 3, 4, 6)
QUADS = ((0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4),
         (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7))


def skin(rings):
    size = len(rings[0])
    return [[a[i], a[(i + 1) % size], b[(i + 1) % size], b[i]]
            for a, b in zip(rings, rings[1:]) for i in range(size)]


def loft(profile, sides=24, power=1, depth=1):
    def section(radius, z):
        return [(radius * math.copysign(abs(math.cos(a)) ** power, math.cos(a)),
                 radius * depth * math.copysign(abs(math.sin(a)) ** power, math.sin(a)), z)
                for a in (i * math.tau / sides for i in range(sides))]
    return skin([section(r, z) for r, z in profile])


def bead(center, radius, depth=1):
    x, y, z = center
    return [[(px + x, py + y, pz + z) for px, py, pz in face]
            for face in loft([(radius * math.cos(t), radius * math.sin(t))
                              for t in ((i / 8 - 0.5) * math.pi for i in range(9))],
                             16, depth=depth)]


def sweep(sections, sides=12, power=1):
    # Cross-sections lie perpendicular to the spine. XZ radius and depth vary independently.
    rings = []
    for i, (x, y, z, radius, depth) in enumerate(sections):
        a, b = sections[max(i - 1, 0)], sections[min(i + 1, len(sections) - 1)]
        tx, _, tz = unit((b[0] - a[0], 0, b[2] - a[2]))
        ring = []
        for j in range(sides):
            theta = j * math.tau / sides
            c, s = math.cos(theta), math.sin(theta)
            cross = radius * math.copysign(abs(c) ** power, c)
            ring.append((x + tz * cross, y + depth * math.copysign(abs(s) ** power, s),
                         z - tx * cross))
        rings.append(ring)
    return skin(rings)


def tooth(angle, span, lo, hi, z0, z1):
    def ring(z, bevel):
        return [(r * math.cos(a), r * math.sin(a), z)
                for r, a in ((lo + bevel, angle - span), (hi - bevel, angle - span),
                             (hi - bevel, angle + span), (lo + bevel, angle + span))]
    vertices = ring(z0, 0) + ring(z1, 0.023)
    return [[vertices[i] for i in face] for face in QUADS]


def miter(profile):
    # The front slit changes azimuth with height. The inner walls are actual surfaces.
    rings = []
    for radius, z, angle, indent, width in profile:
        angles = [angle - width, angle - width * 0.64, angle + width * 0.64, angle + width]
        angles += [angles[-1] + (math.tau - 2 * width) * i / 26 for i in range(1, 26)]
        rings.append([
            ((radius - (indent if i in (1, 2) else 0)) * math.cos(a),
             (radius - (indent if i in (1, 2) else 0)) * math.sin(a), z)
            for i, a in enumerate(angles)
        ])
    faces = skin(rings)
    size = len(rings[0])
    for n, (a, b) in enumerate(zip(profile, profile[1:])):
        if max(a[3], b[3]) >= .07:
            for i in range(3):
                index = n * size + i
                faces[index] = faces[index], .30 if i == 1 else .55
    return faces


def eyes(x, y, z, radius):
    return [(face, .06) for side in (-1, 1)
            for face in bead((x, y * side, z), radius, depth=.55)]


MP_FOOT = [(0, 0), (.29, 0), (.33, .045), (.33, .09), (.30, .145), (.24, .17)]
TOT_FOOT = [(0, 0), (.265, 0), (.30, .035), (.30, .09), (.275, .135), (.23, .16)]


def mpchess(kind):
    if kind == "P":
        return loft(MP_FOOT + [(.17, .24), (.115, .38), (.106, .45), (.19, .46),
                               (.187, .50), (.125, .52), (0, .54)]) + bead((0, 0, .643), .145)
    if kind == "R":
        mesh = loft(MP_FOOT + [(.22, .20), (.18, .58), (.23, .63), (.263, .69),
                               (.275, .80), (.20, .82), (.16, .74), (0, .74)])
        for i in range(6):
            mesh += tooth((i + .5) * math.tau / 6, .30, .163, .276, .785, .945)
        return mesh
    if kind == "N":
        mesh = loft(MP_FOOT + [(.24, .22), (.14, .26), (0, .26)])
        mesh += sweep([
            (.05, 0, .18, 0, 0), (.08, 0, .25, .205, .205), (.135, 0, .43, .17, .163),
            (.14, 0, .64, .138, .125), (.105, 0, .80, .146, .136), (.031, 0, .929, .136, .127),
            (-.102, 0, .925, .108, .12), (-.19, 0, .84, .087, .105),
            (-.306, 0, .747, .064, .079), (-.336, 0, .714, 0, 0),
        ])
        for y in (-.072, .057):
            mesh += sweep([(.012, y, .92, .074, .064), (-.024, y, 1.01, .055, .045),
                           (-.057, y, 1.101, 0, 0)])
        return mesh + eyes(-.112, .118, .935, .033)
    if kind == "B":
        mesh = loft(MP_FOOT + [(.245, .22), (.22, .242), (0, .242)])
        mesh += miter([
            (0, .215, 1.2, 0, .22), (.21, .24, 1.16, 0, .22),
            (.251, .35, 1.24, .033, .19), (.239, .48, 1.29, .088, .24),
            (.209, .60, 1.38, .126, .24), (.159, .73, 1.54, .118, .23),
            (.095, .85, 1.72, .071, .25), (.037, .914, 1.86, 0, .20),
            (0, .95, 1.89, 0, .20),
        ])
        return mesh + bead((0, 0, .974), .084)
    if kind == "Q":
        mesh = loft(MP_FOOT + [(.232, .205), (.201, .245), (.161, .275), (.178, .38),
                               (.228, .57), (.245, .69), (.18, .70), (.146, .48), (0, .47)])
        for i in range(5):
            a = (i + .5) * math.tau / 5
            x, y = math.cos(a), math.sin(a)
            top = .975 + .095 * math.sin(a) ** 2
            mesh += sweep([(.16 * x, .16 * y, .46, .10, .087),
                           (.204 * x, .204 * y, .69, .092, .077),
                           (.262 * x, .262 * y, top - .03, .035, .038),
                           (.266 * x, .266 * y, top, .022, .025)])
            mesh += bead((.265 * x, .265 * y, top), .07)
        return mesh
    assert kind == "K"
    mesh = loft(MP_FOOT + [(.24, .205), (.226, .255), (.18, .28), (.23, .32), (.21, .38),
                           (.14, .43), (.093, .49), (0, .49)])
    for sign in (-1, 1):
        mesh += sweep([(sign * x, y, z, r, d) for x, y, z, r, d in (
            (.050, .006, .33, .084, .131), (.164, .021, .407, .072, .118),
            (.269, .022, .524, .072, .116), (.315, .014, .652, .068, .116),
            (.315, -.009, .763, .070, .120), (.254, -.027, .842, .081, .116),
            (.145, -.02, .87, .079, .113), (.056, -.005, .826, .068, .118),
            (.004, .007, .756, .069, .115),
        )])
    mesh += loft([(0, .37), (.075, .38), (.063, .985), (.069, .995), (0, .995)], 16)
    return mesh + cross(1.02, 1.234, .139, .045)


def cross(z0, top, width, band):
    arm = top - band * 2.6
    return (box(-.038, -.054, z0 - .046, .038, .054, top)
            + box(-width, -.044, arm - band / 2, width, .045, arm + band / 2))


def totoy(kind):
    if kind == "P":
        return (loft(TOT_FOOT + [(.275, .175), (.248, .229), (.168, .336),
                                 (.114, .426), (.114, .454), (.243, .454), (.26, .475),
                                 (.241, .502), (.102, .505), (0, .51)], 16, .59)
                + bead((0, 0, .624), .153))
    if kind == "R":
        mesh = loft(TOT_FOOT + [(.259, .185), (.229, .31), (.155, .48), (.148, .575),
                                (.274, .575), (.286, .598), (.273, .635), (.23, .644),
                                (.241, .769), (.199, .791), (.169, .707), (0, .707)],
                    16, .56)
        for i in range(6):
            mesh += tooth(math.tau * (i + .25) / 6, .35, .18, .261, .768, .965)
        return mesh
    if kind == "N":
        mesh = loft(TOT_FOOT + [(.25, .177), (.25, .205), (.19, .229), (0, .23)], 16, .46)
        mesh += sweep([
            (.081, .0, .17, 0, 0), (.076, .0, .22, .188, .18), (.106, .0, .39, .168, .16),
            (.170, .0, .592, .143, .147), (.15, .0, .795, .129, .139),
            (.09, .0, .934, .143, .151), (-.083, .0, .927, .116, .128),
            (-.257, .0, .863, .09, .105), (-.303, .0, .784, .057, .089),
            (-.321, .0, .758, 0, 0),
        ], 12, .55)
        mesh += sweep([(.115, 0, .90, .08, .072), (.104, 0, 1.008, .075, .058),
                       (.073, 0, 1.129, 0, 0)], 8, .62)
        for z, edge in ((.46, .254), (.58, .289), (.70, .274)):
            mesh += box(.197, -.106, z, edge, .116, z + .037)
        return mesh + eyes(-.130, .125, .913, .030)
    if kind == "B":
        return (loft(TOT_FOOT + [(.182, .207), (.235, .21), (.269, .233),
                                  (.266, .269), (.191, .281), (0, .284)], 16, .61)
                + miter([
                    (0, .255, .82, 0, .2), (.178, .257, .85, 0, .25),
                    (.229, .355, .89, .021, .28), (.258, .477, .95, .156, .35),
                    (.236, .58, 1.10, .178, .39), (.190, .71, 1.32, .149, .38),
                    (.115, .86, 1.51, .071, .31), (.053, .97, 1.74, .017, .3),
                    (0, 1.043, 1.77, 0, .29),
                ]))
    if kind == "Q":
        mesh = loft([(0, 0), (.224, 0), (.257, .052), (.238, .125), (.228, .143),
                     (.279, .155), (.267, .191), (.24, .203), (.258, .264),
                     (.291, .275), (.29, .309), (.259, .316), (.27, .446),
                     (.307, .678), (.23, .71), (.19, .51), (0, .51)], 16, .54)
        for i in range(5):
            a = (i + 1.5) * math.tau / 5
            x, y = math.cos(a), math.sin(a)
            z = 1.115 if i == 0 else 1.06
            mesh += sweep([(.214 * x, .214 * y, .50, .122, .12),
                           (.266 * x, .254 * y, .69, .104, .108),
                           (.301 * x, .287 * y, .833, .066, .082),
                           (.341 * x, .324 * y, z, 0, 0)], 10, .62)
        return mesh
    assert kind == "K"
    return (loft([(0, 0), (.22, 0), (.239, .043), (.232, .127), (.258, .135),
                  (.266, .177), (.242, .192), (.259, .236), (.291, .248), (.29, .286),
                  (.266, .3), (.28, .368), (.311, .378), (.315, .415), (.296, .431),
                  (.335, .59), (.34, .68), (.303, .766), (.206, .818), (.10, .844),
                  (0, .856)], 20, .55, .86)
            + cross(.887, 1.186, .134, .048))


@lru_cache(maxsize=None)
def faces_for(name, kind):
    faces = {"mpchess": mpchess, "totoy": totoy}[name](kind)
    lit_faces = []
    for mesh_face in faces:
        face, light_scale = mesh_face if isinstance(mesh_face, tuple) else (mesh_face, 1)
        n = normal(face)
        if sum(a * b for a, b in zip(n, VIEW)) > 0.001:
            diffuse = max(0, sum(a * b for a, b in zip(n, LIGHT)))
            lit_faces.append((face, diffuse * light_scale))
    return lit_faces


def triangle(points, depths, value, width, height, pixels, zbuffer):
    (ax, ay), (bx, by), (cx, cy) = points
    det = (by - cy) * (ax - cx) + (cx - bx) * (ay - cy)
    if abs(det) < 1e-6:
        return
    left, right = max(0, math.floor(min(ax, bx, cx))), min(width - 1, math.ceil(max(ax, bx, cx)))
    top, bottom = max(0, math.floor(min(ay, by, cy))), min(height - 1, math.ceil(max(ay, by, cy)))
    for y in range(top, bottom + 1):
        for x in range(left, right + 1):
            u = ((by - cy) * (x + .5 - cx) + (cx - bx) * (y + .5 - cy)) / det
            v = ((cy - ay) * (x + .5 - cx) + (ax - cx) * (y + .5 - cy)) / det
            t = 1 - u - v
            if min(u, v, t) >= -1e-6:
                z = u * depths[0] + v * depths[1] + t * depths[2]
                if z > zbuffer[y * width + x]:
                    zbuffer[y * width + x] = z
                    pixels[x, y] = value


def draw_piece(screen, x, y, kind, white, piece_set):
    screen.anchor = (x, y)
    faces = []
    ramp = WHITE if white else BLACK
    steps = (.23, .55, .83) if white else (.15, .48, .84)
    for face, light in faces_for(piece_set, kind):
        projected = [screen.project(x + vx, y + vy, vz) for vx, vy, vz in face]
        points = [(screen.xscale * px, py) for px, py in projected]
        depth = [vy * VIEW[1] + vz * VIEW[2] for _, vy, vz in face]
        color = (*PALETTE16[ramp[sum(light >= t for t in steps)]], 255)
        faces.append((points, depth, color))
    points = [p for face, _, _ in faces for p in face]
    x0 = math.floor(min(x for x, _ in points)) - 3
    x1 = math.ceil(max(x for x, _ in points)) + 3
    y0 = math.floor(min(y for _, y in points)) - 3
    y1 = math.ceil(max(y for _, y in points)) + 3
    width, height = x1 - x0, y1 - y0
    body = Image.new("RGBA", (width, height))
    pixels = body.load()
    zbuffer = [-math.inf] * (width * height)
    for points, depth, color in faces:
        points = [(u - x0, v - y0) for u, v in points]
        for i in (1, 2):
            triangle([points[j] for j in (0, i, i + 1)], [depth[j] for j in (0, i, i + 1)],
                     color, width, height, pixels, zbuffer)
    mask = body.getchannel("A")
    halo = mask.filter(ImageFilter.MaxFilter(3))
    if white:
        halo = ImageChops.lighter(halo, ImageChops.lighter(ImageChops.offset(halo, -1, 0),
                                                          ImageChops.offset(halo, 1, 0)))
    screen.image.paste(PALETTE16[0 if white else 2], (x0, y0), halo)
    screen.image.alpha_composite(body, (x0, y0))
    screen.anchor = None
