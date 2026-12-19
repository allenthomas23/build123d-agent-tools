"""Two trays linked by a removable H-shaped key in the end walls."""

from build123d import *
from cadkit import fit

LENGTH = 110
WIDTH = 65
HEIGHT = 22
WALL = 4


def key(g=0):
    bar = Box(2 * WALL + 2 * g, 4 + 2 * g, HEIGHT - 4)
    for side in (-1, 1):
        bar += Pos(side * (WALL - 1.2), 0) * Box(2.4 + 2 * g, 12 + 2 * g, HEIGHT - 4)
    return bar


def make():
    tray = Box(LENGTH, WIDTH, HEIGHT) - Pos(0, 0, WALL) * Box(LENGTH - 2 * WALL, WIDTH - 2 * WALL, HEIGHT)
    tray -= Pos(LENGTH / 2, 0, 2) * key(fit.gap("sliding"))
    return {"left": tray, "right": tray.rotate(Axis.Z, 180), "key": key()}


def assemble(parts):
    return {
        "left": Pos(-LENGTH / 2, 0) * parts["left"],
        "right": Pos(LENGTH / 2, 0) * parts["right"],
        "key": Pos(0, 0, 2) * parts["key"],
    }
