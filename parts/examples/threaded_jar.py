"""Coarse threaded test jar. Check engagement on a short sample first."""

from build123d import *
from cadkit import fit

RADIUS = 18
PITCH = 6
HEIGHT = 32
WALL = 3


def ridge(g):
    path = Helix(PITCH, (3 if g else 2) * PITCH, RADIUS)
    profile = Plane.XZ * Polygon(
        (RADIUS - 0.5, -2.4 - g),
        (RADIUS + 1 + g, -0.4 - g),
        (RADIUS + 1 + g, 0.4 + g),
        (RADIUS - 0.5, 2.4 + g),
        align=None,
    )
    return sweep(profile, path=path, frame=SweepFrame.FRENET)


def make():
    g = fit.gap("sliding")
    jar = Cylinder(RADIUS, HEIGHT) - Pos(0, 0, WALL) * Cylinder(RADIUS - WALL, HEIGHT)
    jar += Pos(0, 0, HEIGHT / 2 - 15) * ridge(0)
    cap = Cylinder(RADIUS + WALL + 1, 20) - Pos(0, 0, -2) * Cylinder(RADIUS + g, 20)
    cap -= Pos(0, 0, -14) * ridge(g)
    cap -= Pos(0, 0, -9) * Cone(RADIUS + 1.45, RADIUS + g, 2)
    return {"jar": jar, "cap": Rot(X=180) * cap}


def assemble(parts):
    return {"jar": parts["jar"], "cap": Pos(0, 0, HEIGHT / 2 - 7) * Rot(X=180) * parts["cap"]}
