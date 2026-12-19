"""A desk label with raised lettering."""

from build123d import *

PRINT = {"use": "detail"}

TEXT = "TOOLS"
HEIGHT = 12
DEPTH = 0.8


def make():
    label = Text(TEXT, font_size=HEIGHT, font_style=FontStyle.BOLD)
    plate = Box(label.bounding_box().size.X + 12, HEIGHT + 10, 3)
    return plate + Pos(0, 0, 1.5) * extrude(label, amount=DEPTH)
