"""Printability checks on one part, in the orientation it will be printed."""

from __future__ import annotations

import math
from dataclasses import dataclass, field

import build123d as bd
import numpy as np
import vtk

from . import printer
from .mesh import Mesh

PLATE_TOL = 0.05  # mm: faces this close to the bottom are on the build plate
MAX_RAYS = 20000
THIN_MIN_AREA = 2.0  # mm²: thin regions smaller than this are ignored


@dataclass
class PartCheck:
    name: str
    size: tuple[float, float, float]
    volume_cm3: float
    grams: float
    valid: bool
    solids: int
    fits: bool
    overhang_mm2: float
    thin_mm2: float
    thinnest_mm: float | None
    overhang_mask: np.ndarray = field(repr=False)
    thin_mask: np.ndarray = field(repr=False)
    warnings: list[str] = field(default_factory=list)
    overhang_warning: str | None = None

    def as_dict(self) -> dict:
        return {
            "size_mm": [round(s, 2) for s in self.size],
            "volume_cm3": round(self.volume_cm3, 2),
            "solid_grams": round(self.grams, 1),
            "valid": self.valid,
            "solids": self.solids,
            "fits_printer": self.fits,
            "overhang_mm2": round(self.overhang_mm2, 1),
            "thin_wall_mm2": round(self.thin_mm2, 1),
            "thinnest_wall_mm": None if self.thinnest_mm is None else round(self.thinnest_mm, 2),
            "warnings": self.warnings,
        }


def check_part(name: str, part, mesh: Mesh) -> PartCheck:
    """`part` must already sit on the plate (lowest point at z = 0)."""
    bb = part.bounding_box()
    size = (bb.size.X, bb.size.Y, bb.size.Z)
    volume_cm3 = part.volume / 1000
    warnings: list[str] = []

    valid = bool(part.is_valid)
    if not valid:
        warnings.append("geometry is invalid (bad boolean or fillet); the slicer may reject it")
    solids = len(part.solids())
    if solids == 0:
        warnings.append("no solid: this is a surface or sketch, not a printable part")
    elif solids > 1:
        warnings.append(f"{solids} separate solids; fuse them, or return them as separate parts")

    bx, by, bz = printer.build_volume
    room_x, room_y = bx - 2 * printer.margin, by - 2 * printer.margin
    fits = (size[0] <= room_x and size[1] <= room_y) or (size[1] <= room_x and size[0] <= room_y)
    fits = fits and size[2] <= bz
    if not fits:
        warnings.append(
            f"{size[0]:.1f} x {size[1]:.1f} x {size[2]:.1f} mm does not fit the "
            f"{room_x:g} x {room_y:g} x {bz:g} mm usable volume; split it or reorient it"
        )

    normals = mesh.face_normals
    areas = mesh.areas
    centroids = mesh.centroids
    on_plate = centroids[:, 2] < bb.min.Z + PLATE_TOL
    # A face overhangs when it faces down more steeply than max_overhang_deg from vertical.
    limit = -math.sin(math.radians(printer.max_overhang_deg))
    overhang = (normals[:, 2] < limit - 1e-6) & ~on_plate
    small_holes = _small_horizontal_holes(part, mesh)
    overhang &= ~np.isin(mesh.face_ids, small_holes)
    overhang_mm2 = float(areas[overhang].sum())
    if overhang_mm2 > 1.0:
        warnings.append(
            f"{overhang_mm2:.0f} mm² of overhang steeper than {printer.max_overhang_deg:g}° (red in views): "
            "flat spans under {:g} mm bridge, otherwise chamfer it, reorient the part "
            "or plan on supports".format(printer.max_bridge)
        )

    overhang_warning = warnings[-1] if overhang_mm2 > 1.0 else None
    thin, thinnest = _thin_walls(mesh, normals, centroids)
    thin_mm2 = float(areas[thin].sum())
    if thin_mm2 > 0:
        warnings.append(
            f"{thin_mm2:.0f} mm² of wall thinner than {printer.min_wall:g} mm (orange in views), "
            f"thinnest {thinnest:.2f} mm; it may not print"
        )

    grams = volume_cm3 * printer.density
    return PartCheck(
        name,
        size,
        volume_cm3,
        grams,
        valid,
        solids,
        fits,
        overhang_mm2,
        thin_mm2,
        thinnest,
        overhang,
        thin,
        warnings,
        overhang_warning,
    )


def _small_horizontal_holes(part, mesh: Mesh) -> list[int]:
    """Faces of sideways holes small enough to print without support (their tops self-bridge)."""
    limit = printer.max_unsupported_hole_d
    found = []
    for i, face in enumerate(part.faces()):
        if face.geom_type not in (bd.GeomType.CYLINDER, bd.GeomType.CONE):
            continue
        axis = face.axis_of_rotation
        if axis is None or abs(axis.direction.Z) > 0.1:
            continue  # vertical holes don't overhang
        if face.bounding_box().size.Z > limit + 1e-6:
            continue
        # A hole's surface faces its axis; a boss or a rounded edge faces away from it.
        tri = mesh.face_ids == i
        if not tri.any():
            continue
        origin = np.array(tuple(axis.position))
        direction = np.array(tuple(axis.direction))
        rel = mesh.centroids[tri] - origin
        radial = rel - np.outer(rel @ direction, direction)
        if float(np.mean(np.sum(mesh.face_normals[tri] * radial, axis=1))) < 0:
            found.append(i)
    return found


def _thin_walls(mesh: Mesh, normals: np.ndarray, centroids: np.ndarray) -> tuple[np.ndarray, float | None]:
    """Cast a ray inward from each triangle; the wall is thin where the ray leaves the part too soon.

    Returns the thin-triangle mask and the thinnest wall that covers at least
    THIN_MIN_AREA mm², so slivers at sharp inside corners don't count.
    """
    thickness = np.full(len(mesh.tris), np.inf)
    if len(mesh.tris) == 0:
        return np.zeros(0, dtype=bool), None
    tree = vtk.vtkOBBTree()
    tree.SetDataSet(mesh.to_vtk())
    tree.BuildLocator()

    reach = max(printer.min_wall * 2, printer.recommended_wall)
    order = np.arange(len(mesh.tris))
    if len(order) > MAX_RAYS:
        order = np.random.default_rng(0).choice(order, MAX_RAYS, replace=False)

    hits = vtk.vtkPoints()
    ids = vtk.vtkIdList()
    for i in order:
        start = centroids[i] - normals[i] * 1e-4
        end = centroids[i] - normals[i] * reach
        if tree.IntersectWithLine(start, end, hits, ids) == 0:
            continue
        for k in range(hits.GetNumberOfPoints()):
            d = float(np.linalg.norm(np.array(hits.GetPoint(k)) - centroids[i]))
            if ids.GetId(k) != i and d > 1e-3:
                thickness[i] = d
                break

    areas = mesh.areas
    by_thickness = np.argsort(thickness)
    covered = np.cumsum(areas[by_thickness])
    first = int(np.searchsorted(covered, THIN_MIN_AREA))
    thinnest = None
    if first < len(by_thickness) and np.isfinite(thickness[by_thickness[first]]):
        thinnest = float(thickness[by_thickness[first]])
    thin = thickness < printer.min_wall - 1e-3
    if areas[thin].sum() < THIN_MIN_AREA:
        thin[:] = False
    return thin, thinnest


def interference(parts: dict) -> list[tuple[str, str, float]]:
    """Pairs of assembled parts that overlap, with the overlapping volume in mm³."""
    names = list(parts)
    clashes = []
    for i, a in enumerate(names):
        for b in names[i + 1 :]:
            try:
                intersection = parts[a] & parts[b]
                overlap = 0.0 if intersection is None else intersection.volume
            except Exception as exc:
                raise ValueError(f"Could not check the fit of {a} and {b}.") from exc
            if overlap > 1e-3:
                clashes.append((a, b, overlap))
    return clashes
