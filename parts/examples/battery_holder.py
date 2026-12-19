"""Upright organizer for AA cells."""

from build123d import *
from cadkit import fit

DIAMETER = 14.5
COLUMNS = 5
ROWS = 4
HEIGHT = 22
PITCH = DIAMETER + 4


def make():
    with BuildPart() as body:
        Box(COLUMNS * PITCH, ROWS * PITCH, HEIGHT)
        fillet(body.edges().filter_by(Axis.Z), 4)
        with GridLocations(PITCH, PITCH, COLUMNS, ROWS):
            with Locations((0, 0, 2)):
                Cylinder(fit.hole(DIAMETER, "loose") / 2, HEIGHT, mode=Mode.SUBTRACT)
    return body.part
