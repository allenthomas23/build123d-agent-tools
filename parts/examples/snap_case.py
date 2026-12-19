"""Small case with two flexible catches. Try a short PETG test first."""

from build123d import *
from cadkit import fit

PRINT = {"use": "fit"}

WIDTH = 55
DEPTH = 32
HEIGHT = 22
WALL = 2


def make():
    gap = fit.gap("sliding")
    box = Box(WIDTH, DEPTH, HEIGHT) - Pos(0, 0, WALL) * Box(WIDTH - 2 * WALL, DEPTH - 2 * WALL, HEIGHT)
    lid = Box(WIDTH, DEPTH, WALL)
    for sign in (-1, 1):
        box -= Pos(sign * WIDTH / 2, 0, HEIGHT / 2 - 9) * Rot(X=45) * Box(6, 7.5, 7.5)
        x = WIDTH / 2 - WALL - gap
        arm = Pos(sign * (x - 0.8), 0, 6) * Box(1.6, 6, 11)
        tooth = Pos(sign * (x - 0.4), 0, 10) * Rot(Y=45) * Box(2, 6, 2)
        lid += arm + tooth
    return {"box": box, "lid": lid}


def assemble(parts):
    return {"box": parts["box"], "lid": Pos(0, 0, HEIGHT / 2 + WALL / 2) * Rot(X=180) * parts["lid"]}
