"""Clearance test: calibrates the fit values for this printer.

Print it once on a new printer or filament. Push the peg into each hole:
  P (press)    should need firm pressure and hold on its own
  N (snug)     should push in by hand and not fall out
  S (sliding)  should turn and slide freely without wobbling
  L (loose)    should drop in
If they're all too tight, use cad calibrate --compensation.
For one fit, use cad calibrate with the fit name.
"""

from build123d import *

from cadkit import fit

PEG_D = 10.0  # nominal peg diameter
PLATE_T = 4.0  # plate thickness
SPACING = 16.0  # hole center spacing
LABEL_DEPTH = 0.6  # engraving depth
FITS = ["press", "snug", "sliding", "loose"]
LABELS = ["P", "N", "S", "L"]


def hole_x(i):
    return (i - (len(FITS) - 1) / 2) * SPACING


def plate():
    with BuildPart() as p:
        Box(SPACING * len(FITS) + 4, 26, PLATE_T, align=(Align.CENTER, Align.CENTER, Align.MIN))
        fillet(p.edges().filter_by(Axis.Z), 3)
        # Each hole has its own fit, so cut them one at a time.
        for i, kind in enumerate(FITS):
            with Locations((hole_x(i), 3, 0)):
                Cylinder(
                    fit.hole(PEG_D, kind) / 2,
                    PLATE_T,
                    mode=Mode.SUBTRACT,
                    align=(Align.CENTER, Align.CENTER, Align.MIN),
                )
        with BuildSketch(Plane.XY.offset(PLATE_T)):
            for i, label in enumerate(LABELS):
                with Locations((hole_x(i), -7.5)):
                    Text(label, font_size=8)
        extrude(amount=-LABEL_DEPTH, mode=Mode.SUBTRACT)
    return p.part


def peg():
    with BuildPart() as p:
        Cylinder(PEG_D / 2 + 3, 2, align=(Align.CENTER, Align.CENTER, Align.MIN))  # grip flange
        with Locations((0, 0, 2)):
            Cylinder(PEG_D / 2, PLATE_T + 2, align=(Align.CENTER, Align.CENTER, Align.MIN))
        chamfer(p.edges().group_by(Axis.Z)[-1], 0.5)  # lead-in at the tip
    return p.part


def make():
    return {"plate": plate(), "peg": peg()}


def assemble(parts):
    """The peg, flipped, sitting in the sliding hole."""
    x = hole_x(FITS.index("sliding"))
    peg_in_hole = parts["peg"].rotate(Axis.X, 180).moved(Location((x, 3, PLATE_T + 2)))
    return {"plate": parts["plate"], "peg": peg_in_hole}
