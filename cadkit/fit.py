"""Printer-aware sizes for parts that fit together, screws, nuts and inserts.

Every diameter returned here is the size to model: hole compensation and
clearance are already included, so don't add them again.

    from cadkit import fit
    fit.gap("sliding")          # 0.25: per-side gap between two printed parts
    fit.hole(8, "snug")         # hole for an 8 mm rod or printed peg
    m3 = fit.screw("M3")
    m3.clearance_d, m3.insert_d, m3.nut_af
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from . import printer


def gap(kind: str = "sliding") -> float:
    """Gap per side between two mating printed surfaces: press, snug, sliding or loose."""
    try:
        return printer.clearance[kind]
    except KeyError:
        raise ValueError(f"Unknown fit '{kind}'. Use one of: {', '.join(printer.clearance)}") from None


def slot(width: float, kind: str = "sliding") -> float:
    """Inside width around a measured object with clearance on both sides."""
    return width + 2 * gap(kind)


def wall(lines: int = 4) -> float:
    """Choose a whole number of extrusion lines, respecting the printer minimum."""
    if type(lines) is not int or lines < 1:
        raise ValueError("Choose a positive number of wall lines.")
    return round(max(lines, math.ceil(printer.min_wall / printer.line_width)) * printer.line_width, 4)


def hole(d: float, kind: str = "snug") -> float:
    """Diameter to model for a vertical hole that a d-mm rod, pin or printed peg goes into."""
    return d + 2 * gap(kind) + printer.hole_compensation


def layers(h: float) -> float:
    """Round a height to a whole number of layers (at least one)."""
    lh = printer.layer_height
    return max(1, round(h / lh)) * lh


@dataclass(frozen=True)
class Screw:
    """Modeled sizes for one metric screw size. All in mm."""

    size: str
    nominal_d: float
    clearance_d: float  # screw passes through freely
    tap_d: float  # screw threads itself into the plastic
    head_d: float  # counterbore diameter for a socket head cap screw
    head_h: float  # counterbore depth to sink the head flush
    countersink_d: float  # top diameter of a 90° countersink for a flat head screw
    nut_af: float  # hex nut trap across flats: RegularPolygon(nut_af / 2, 6, major_radius=False)
    nut_h: float  # nut trap depth
    insert_d: float  # hole for a brass heat-set insert (Ruthex-style)
    insert_depth: float  # minimum hole depth for that insert

    @property
    def nut_corner_d(self) -> float:
        """Nut trap across corners, for checking it fits in a wall."""
        return self.nut_af / math.cos(math.radians(30))


# nominal, ISO clearance, tap, head d, head h, countersink d, nut AF, nut h, insert d, insert depth
_SCREWS = {
    "M2": (2.0, 2.4, 1.7, 3.8, 2.0, 4.4, 4.0, 1.6, 3.2, 4.0),
    "M2.5": (2.5, 2.9, 2.2, 4.5, 2.5, 5.5, 5.0, 2.0, 3.6, 5.7),
    "M3": (3.0, 3.4, 2.6, 5.5, 3.0, 6.3, 5.5, 2.4, 4.0, 5.7),
    "M4": (4.0, 4.5, 3.5, 7.0, 4.0, 9.4, 7.0, 3.2, 5.6, 8.1),
    "M5": (5.0, 5.5, 4.3, 8.5, 5.0, 10.4, 8.0, 4.0, 6.4, 9.5),
}


def screw(size: str) -> Screw:
    """Modeled hole sizes for a metric screw: "M2", "M2.5", "M3", "M4" or "M5"."""
    key = size.upper()
    if key not in _SCREWS:
        raise ValueError(f"Unknown screw '{size}'. Use one of: {', '.join(_SCREWS)}")
    nom, clr, tap, head_d, head_h, csk, af, nut_h, ins_d, ins_depth = _SCREWS[key]
    comp = printer.hole_compensation
    r = lambda v: round(v, 2)  # noqa: E731
    return Screw(
        size=key,
        nominal_d=nom,
        clearance_d=r(clr + comp),
        tap_d=tap,  # meant to be tight: no compensation
        head_d=r(head_d + 0.6 + comp),
        head_h=r(head_h + 0.2),
        countersink_d=r(csk + 0.4),
        nut_af=r(af + 0.3),
        nut_h=r(nut_h + 0.3),
        insert_d=ins_d,  # insert makers size these for printed holes
        insert_depth=r(ins_depth + 0.5),
    )
