"""Box with a removable filament hinge pin. Insert a straight piece after printing."""

from build123d import *
from cadkit import fit

PRINT = {"use": "fit"}

WIDTH = 60
DEPTH = 38
HEIGHT = 19
PIN = 1.75
WALL = 2


def make():
    g = fit.gap("sliding")
    box = Box(WIDTH, DEPTH, HEIGHT) - Pos(0, 0, WALL) * Box(WIDTH - 2 * WALL, DEPTH - 2 * WALL, HEIGHT)
    lid = Box(WIDTH, DEPTH, WALL)
    length = WIDTH / 3 - g
    bore = Rot(Y=90) * Cylinder(fit.hole(PIN, "sliding") / 2, length + 2)
    for side in (-1, 1):
        # Diagonal underside rises from the back wall to the pin.
        profile = Plane.YZ * Polygon((-1, -11), (7, -3), (7, 3), (1, 3), (1, 0.5), (-1, 0.5), align=None)
        ear = extrude(profile, amount=length / 2, both=True) - Pos(0, 4) * bore
        box += Pos(side * WIDTH / 3, DEPTH / 2, HEIGHT / 2 - 0.5) * ear
    middle = Pos(0, -4, 2) * Box(length, 7, 6) + Pos(0, -0.5, 0) * Box(length, 3, 2) - Pos(0, -4, 1.5) * bore
    lid += Pos(0, -DEPTH / 2) * middle
    return {"box": box, "lid": lid}


def assemble(parts):
    return {"box": parts["box"], "lid": Pos(0, 0, HEIGHT / 2 + WALL / 2) * Rot(X=180) * parts["lid"]}
