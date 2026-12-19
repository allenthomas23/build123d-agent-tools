"""Wall hook with two countersunk screw holes.

Printed on its side, so the layers run along the curve of the hook instead of
across it: a hook printed standing up snaps at the bend.
"""

from build123d import *

from cadkit import fit

PRINT = {"use": "strong", "down": "keep", "load_axis": "x"}

WIDTH = 20.0  # hook width (print height)
PLATE_H = 70.0  # back plate height, against the wall
THICK = 5.0  # thickness of the plate, arm and lip
REACH = 35.0  # how far the arm sticks out from the wall
LIP_H = 14.0  # height of the lip that stops things sliding off
ROUND = 2.0  # rounding on the profile corners
SCREW = "M3"  # wood screws with a countersunk head
SCREW_INSET = 10.0  # screw hole distance from the top and from the arm


def make():
    s = fit.screw(SCREW)
    with BuildPart() as p:
        # Side profile in XY: the wall is at x = 0, the arm runs along +X.
        with BuildSketch():
            with Locations((THICK / 2, PLATE_H / 2)):
                Rectangle(THICK, PLATE_H)
            with Locations((REACH / 2, THICK / 2)):
                Rectangle(REACH, THICK)
            with Locations((REACH - THICK / 2, LIP_H / 2)):
                Rectangle(THICK, LIP_H)
        extrude(amount=WIDTH)
        fillet(p.edges().filter_by(Axis.Z), ROUND)

        # Screw holes go through the plate from its front face (x = THICK) toward the wall.
        for y in (PLATE_H - SCREW_INSET, THICK + SCREW_INSET):
            with Locations(Plane(origin=(THICK, y, WIDTH / 2), z_dir=(1, 0, 0))):
                CounterSinkHole(
                    radius=s.clearance_d / 2, counter_sink_radius=s.countersink_d / 2, counter_sink_angle=90
                )
    return p.part
