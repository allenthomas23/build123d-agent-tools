"""Phone cradle printed on its side, with a tilted back."""

from build123d import *
from cadkit import fit

PHONE = 11
WIDTH = 62
BACK = 72
ANGLE = 15


def make():
    gap = PHONE + 2 * fit.gap("loose")
    base = Pos(28, 3) * Box(56, 6, WIDTH)
    lip = Pos(2, 8) * Box(4, 14, WIDTH)
    back = (
        Pos(7 + gap, 4) * Rot(Z=-ANGLE) * Box(5, BACK, WIDTH, align=(Align.CENTER, Align.MIN, Align.CENTER))
    )
    return base + lip + back
