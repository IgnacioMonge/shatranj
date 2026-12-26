"""Staunton master shapes. Z is up and the centre of each foot is the origin."""

import math

from next_3d_piece_sets import bead, loft, skin
from ula_3d_knight import knight


def foot(radius):
    # The large convex moulding flows into the cove above the thin sole.
    return [(r * radius, z) for r, z in (
        (0, 0), (.84, 0), (.94, .013), (.99, .028), (1, .05),
        (.995, .064), (.97, .073), (.89, .078), (.88, .09),
        (.935, .102), (.944, .12), (.925, .139), (.86, .163),
        (.77, .179), (.70, .195))]


def body(radius, profile):
    return loft(foot(radius) + profile, sides=48)


def split_mitre():
    # Above the bottom of the saw cut each ring has two arcs and two flat
    # walls. The gap opens through the right silhouette as the mitre tapers.
    profile = [(.183, .850), (.190, .875), (.194, .91), (.190, .95),
               (.178, .985), (.151, 1.020), (.120, 1.052), (.081, 1.081),
               (.046, 1.107), (.030, 1.127)]
    mesh, lips = [], []
    for left in (True, False):
        rings = []
        for r, z in profile:
            edge = -.061 + (z - .85) * 1.06 + (-.026 if left else .026)
            angle = math.acos(max(-1, min(1, edge / r)))
            start, end = (angle, math.tau - angle) if left else (-angle, angle)
            ring = []
            for i in range(33):
                a = start + (end - start) * i / 32
                ring.append((r * math.cos(a), r * math.sin(a), z))
            rings.append(ring)
        faces = skin(rings)
        for i, face in enumerate(faces):
            mesh.append((face, .32) if i % 33 == 32 else face)
        lips.append((rings[0][0], rings[0][-1]))
    mesh.append(([lips[0][0], lips[0][1], lips[1][0], lips[1][1]], .32))
    return mesh


def cross():
    # Bevel the continuous cross outline. Triangles from the intersection of
    # the arms keep the concave front and back unambiguous in mesh importers.
    def outline(inset, y):
        t, arm = .046 - inset, .148 - inset
        bottom, low, high, top = 1.054 + inset, 1.161 + inset, 1.244 - inset, 1.329 - inset
        pts = [(-t, bottom), (t, bottom), (t, low), (arm, low), (arm, high),
               (t, high), (t, top), (-t, top), (-t, high), (-arm, high),
               (-arm, low), (-t, low)]
        return [(x, y, z) for x, z in pts]
    rings = [outline(.011, -.057), outline(0, -.044), outline(0, .044), outline(.011, .057)]
    mesh = [face[::-1] for face in skin(rings)]
    for ring in (list(reversed(rings[0])), rings[-1]):
        centre = (0, ring[0][1], 1.20)
        mesh.extend([[centre, b, a] for a, b in zip(ring, ring[1:] + ring[:1])])
    return mesh


def queen_crown():
    # A thin walled coronet. Each leaf lifts AND flares from the same rim.
    rings = []
    for radius, z, lift, flare in ((.152, .733, 0, 0), (.181, .801, .006, .003),
                                   (.194, .902, .024, .013), (.212, .960, .090, .046),
                                   (.191, .963, .085, .044), (.148, .888, .016, .006),
                                   (.119, .763, 0, 0)):
        ring = []
        for i in range(72):
            a = math.tau * i / 72
            leaf = ((1 + math.cos(6 * a)) * .5) ** 2
            r = radius + flare * leaf
            ring.append((r * math.cos(a), r * math.sin(a), z + lift * leaf))
        rings.append(ring)
    mesh = skin(rings)
    return mesh + loft([(0, .761), (.129, .771), (.135, .881), (.118, .947),
                        (.067, 1.002), (.032, 1.052), (0, 1.073)], 32) + bead((0, 0, 1.090), .046)


def merlon(angle):
    rings = []
    for z, inner, outer, span in ((.744, .18, .269, .34), (.897, .18, .269, .34),
                                  (.906, .189, .260, .31)):
        arc = [angle + span * (i / 4 - 1) for i in range(9)]
        ring = [(outer * math.cos(a), outer * math.sin(a), z) for a in arc]
        ring += [(inner * math.cos(a), inner * math.sin(a), z) for a in reversed(arc)]
        rings.append(ring)
    top = rings[-1]
    # Split the annular cap along its arcs, keeping the well open.
    return skin(rings) + [[top[i], top[i+1], top[-i-2], top[-i-1]] for i in range(8)]


def staunton(kind):
    if kind == "P":
        return (body(.263, [(.153, .233), (.117, .285), (.090, .36), (.086, .404),
                            (.099, .429), (.148, .444), (.153, .462), (.138, .48),
                            (.079, .495), (.061, .519), (0, .529)])
                + bead((0, 0, .644), .151))
    if kind == "N":
        return knight(body(.321, [(.225, .201), (0, .201)]))
    if kind == "B":
        return (body(.291, [(.172, .244), (.135, .318), (.106, .444), (.102, .563),
                            (.109, .625), (.142, .657), (.182, .671), (.187, .69),
                            (.169, .708), (.113, .731), (.097, .754), (.119, .780),
                            (.153, .808), (.183, .850)])
                + split_mitre() + bead((0, 0, 1.160), .052))
    if kind == "R":
        tower = body(.316, [(.207, .234), (.19, .305), (.181, .471), (.186, .579),
                            (.196, .614), (.242, .638), (.258, .661), (.26, .698),
                            (.268, .708), (.269, .752), (.181, .752)])
        tower += [(face, .38) for face in loft([(.181, .752), (.18, .694), (0, .694)], 48)]
        for i in range(5):
            tower += merlon((i + .20) * math.tau / 5)
        return tower
    if kind == "Q":
        return (body(.316, [(.183, .235), (.155, .304), (.124, .432), (.114, .57),
                            (.121, .641), (.15, .670), (.195, .687), (.202, .702),
                            (.188, .724), (.15, .731), (.157, .745), (0, .754)])
                + queen_crown())
    if kind == "K":
        return (body(.335, [(.199, .248), (.164, .314), (.137, .448), (.128, .598),
                            (.133, .697), (.153, .731), (.202, .750), (.235, .766),
                            (.237, .786), (.219, .8), (.163, .815), (.159, .846),
                            (.186, .88), (.223, .923), (.229, .951), (.222, .976),
                            (.191, 1.000), (.141, 1.014), (.10, 1.03), (.075, 1.051),
                            (.076, 1.064), (.089, 1.077), (.082, 1.092), (0, 1.095)])
                + cross())
    raise ValueError(kind)
