"""Small box with a push-on lid.

The lid has a lip that fits inside the box opening with a snug gap, so it
stays on but comes off by hand. The lid prints upside down (top face on the
plate, lip up) so it needs no support.
"""

from build123d import *

from cadkit import fit

WIDTH = 70.0       # outside, X
DEPTH = 50.0       # outside, Y
HEIGHT = 35.0      # outside, base only
WALL = 2.0         # side walls
FLOOR = 1.6        # bottom and lid top thickness
CORNER = 5.0       # outside corner radius (seen from above)
LIP_H = 6.0        # how deep the lid lip goes into the box
LIP_FIT = "snug"   # fit of the lip inside the opening


def rounded_block(w, d, h, r):
    with BuildPart() as b:
        Box(w, d, h, align=(Align.CENTER, Align.CENTER, Align.MIN))
        fillet(b.edges().filter_by(Axis.Z), r)
    return b.part


def base():
    outside = rounded_block(WIDTH, DEPTH, HEIGHT, CORNER)
    inside = rounded_block(WIDTH - 2 * WALL, DEPTH - 2 * WALL, HEIGHT, CORNER - WALL)
    return outside - inside.moved(Location((0, 0, FLOOR)))


def lid():
    top = rounded_block(WIDTH, DEPTH, FLOOR, CORNER)
    g = fit.gap(LIP_FIT)
    lip_w, lip_d, lip_r = WIDTH - 2 * (WALL + g), DEPTH - 2 * (WALL + g), CORNER - WALL - g
    lip = rounded_block(lip_w, lip_d, LIP_H, lip_r) - rounded_block(
        lip_w - 2 * WALL, lip_d - 2 * WALL, LIP_H, lip_r - WALL
    )
    return top + lip.moved(Location((0, 0, FLOOR)))


def make():
    return {"base": base(), "lid": lid()}


def assemble(parts):
    """The lid flipped over and pushed onto the base."""
    closed = parts["lid"].rotate(Axis.X, 180).moved(Location((0, 0, HEIGHT + FLOOR)))
    return {"base": parts["base"], "lid": closed}
