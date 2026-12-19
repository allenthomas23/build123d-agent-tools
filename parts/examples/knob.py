"""D-shaft drawer knob with a blind socket."""

from build123d import *
from cadkit import fit

PRINT = {"use": "fit"}

SHAFT = 6
FLAT_TO_EDGE = 5
DEPTH = 12
OUTSIDE = 28


def make():
    r = fit.hole(SHAFT, "snug") / 2
    flat = FLAT_TO_EDGE - SHAFT / 2 + fit.gap("snug")
    socket = Cylinder(r, DEPTH + 1) & Pos(flat - r, 0) * Box(2 * r, 3 * r, DEPTH + 2)
    return Cylinder(OUTSIDE / 2, DEPTH + 4) - Pos(0, 0, 2.5) * socket
