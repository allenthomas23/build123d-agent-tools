"""Open spring clip for a desk cable. Test the flex in PETG."""

from build123d import *
from cadkit import fit

CABLE = 6
WALL = 1.8
WIDTH = 12
OPENING = 5


def make():
    r = fit.hole(CABLE, "sliding") / 2
    base = Pos(0, -r - WALL / 2 - 0.5) * Box(18, WALL, WIDTH)
    slot = extrude(
        Polygon((0, 0), (-2 * OPENING, 3 * r), (2 * OPENING, 3 * r), align=None), amount=WIDTH, both=True
    )
    return base + (Cylinder(r + WALL, WIDTH) - Cylinder(r, WIDTH + 2) - slot)
