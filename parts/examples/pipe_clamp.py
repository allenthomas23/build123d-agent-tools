"""Screw-down saddle for a light conduit, printed end-on."""

from build123d import *
from cadkit import fit

PIPE = 20
WIDTH = 14
WALL = 3
SCREW = "M3"


def make():
    r = fit.hole(PIPE, "loose") / 2
    arch = Cylinder(r + WALL, WIDTH) & Pos(0, r) * Box(4 * r, 2 * r, WIDTH)
    ears = Pos(0, WALL / 2) * Box(2 * r + 26, WALL, WIDTH)
    body = arch + ears - Cylinder(r, WIDTH + 2)
    for x in (-r - 8, r + 8):
        body -= Pos(x, 0) * Rot(X=90) * Cylinder(fit.screw(SCREW).clearance_d / 2, 12)
    return body
