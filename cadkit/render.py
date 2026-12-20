"""Off-screen PNG renders: six views of one or more meshes on a 10 mm plate grid."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np
import vtk
from vtk.util import numpy_support

from .mesh import Mesh

PALETTE = [(0.42, 0.62, 0.86), (0.55, 0.78, 0.55), (0.86, 0.72, 0.45), (0.70, 0.58, 0.85), (0.50, 0.75, 0.78)]
OVERHANG = (0.90, 0.20, 0.20)
THIN = (1.00, 0.55, 0.05)

# name, camera direction (from the part toward the camera), view-up
VIEWS = [
    ("Iso", (1, -1, 0.8), (0, 0, 1)),
    ("Front (-Y)", (0, -1, 0), (0, 0, 1)),
    ("Right (+X)", (1, 0, 0), (0, 0, 1)),
    ("Top", (0, 0, 1), (0, 1, 0)),
    ("Underside", (1, -1, -0.9), (0, 0, 1)),
    ("Back iso", (-1, 1, 0.8), (0, 0, 1)),
]


@dataclass
class Item:
    mesh: Mesh
    color: tuple[float, float, float]
    highlight: dict[tuple[float, float, float], np.ndarray] | None = None  # color -> triangle mask


def render(items: list[Item], path: Path, title: str, legend: str = "", size: int = 1500, grid: bool = True) -> Path:
    """Write a 3 x 2 grid of views to `path`."""
    from .graphics import needs_software

    if needs_software():
        from .software import render as software_render

        return software_render(items, path, title, legend, size, grid)

    actors = [_part_actor(it) for it in items] + [_edge_actor(it.mesh) for it in items]
    all_verts = np.vstack([it.mesh.verts for it in items])
    lo, hi = all_verts.min(axis=0), all_verts.max(axis=0)
    grid_actor = _grid_actor(lo, hi) if grid else None

    cols, rows, banner = 3, 2, 0.06
    window = vtk.vtkRenderWindow()
    window.SetOffScreenRendering(1)
    window.SetMultiSamples(8)
    window.SetSize(size, int(size * rows / cols / (1 - banner)))

    top = vtk.vtkRenderer()
    top.SetViewport(0, 1 - banner, 1, 1)
    top.SetBackground(0.93, 0.93, 0.95)
    top.AddViewProp(_text(title, 0.01, 0.55, 20, bold=True))
    if legend:
        top.AddViewProp(_text(legend, 0.01, 0.12, 15))
    window.AddRenderer(top)

    for idx, (name, direction, up) in enumerate(VIEWS):
        col, row = idx % cols, idx // cols
        ren = vtk.vtkRenderer()
        x0, y1 = col / cols, (1 - banner) * (1 - row / rows)
        ren.SetViewport(x0, y1 - (1 - banner) / rows, x0 + 1 / cols, y1)
        ren.SetBackground(1, 1, 1)
        for a in actors:
            ren.AddActor(a)
        if grid_actor is not None and direction[2] >= 0:  # the plate would hide an underside view
            ren.AddActor(grid_actor)
        ren.AddViewProp(_text(name, 0.03, 0.92, 15))
        lights = vtk.vtkLightKit()
        lights.SetKeyLightIntensity(0.85)
        lights.AddLightsToRenderer(ren)

        _frame(ren.GetActiveCamera(), all_verts, direction, up, aspect=(size / cols) / (window.GetSize()[1] * (1 - banner) / rows))
        ren.ResetCameraClippingRange()
        window.AddRenderer(ren)

    window.Render()
    grab = vtk.vtkWindowToImageFilter()
    grab.SetInput(window)
    grab.Update()
    path.parent.mkdir(parents=True, exist_ok=True)
    writer = vtk.vtkPNGWriter()
    writer.SetFileName(str(path))
    writer.SetInputConnection(grab.GetOutputPort())
    writer.Write()
    window.Finalize()
    return path


def _frame(cam, verts: np.ndarray, direction, up, aspect: float, fill: float = 0.86) -> None:
    """Point a parallel camera along `direction` so the part fills `fill` of the view."""
    d = np.array(direction, float)
    d /= np.linalg.norm(d)
    u = np.array(up, float)
    u -= d * (u @ d)
    u /= np.linalg.norm(u)
    r = np.cross(u, d)
    xs, ys = verts @ r, verts @ u
    cx, cy = (xs.min() + xs.max()) / 2, (ys.min() + ys.max()) / 2
    center = cx * r + cy * u + d * (verts @ d).mean()
    half_h = max((ys.max() - ys.min()) / 2, (xs.max() - xs.min()) / 2 / aspect, 1e-3)
    span = float(np.ptp(verts @ d)) + 1
    cam.ParallelProjectionOn()
    cam.SetFocalPoint(*center)
    cam.SetPosition(*(center + d * span * 4))
    cam.SetViewUp(*u)
    cam.SetParallelScale(half_h / fill)


def _part_actor(item: Item) -> vtk.vtkActor:
    poly = item.mesh.to_vtk()
    colors = np.tile((np.array(item.color) * 255).astype(np.uint8), (len(item.mesh.tris), 1))
    for color, mask in (item.highlight or {}).items():
        colors[mask] = (np.array(color) * 255).astype(np.uint8)
    arr = numpy_support.numpy_to_vtk(colors, deep=True, array_type=vtk.VTK_UNSIGNED_CHAR)
    arr.SetName("colors")
    poly.GetCellData().SetScalars(arr)

    clean = vtk.vtkCleanPolyData()  # merge the points shared along face boundaries for smooth shading
    clean.SetInputData(poly)
    clean.ConvertPolysToLinesOff()
    normals = vtk.vtkPolyDataNormals()
    normals.SetInputConnection(clean.GetOutputPort())
    normals.SetFeatureAngle(35)
    normals.SplittingOn()
    mapper = vtk.vtkPolyDataMapper()
    mapper.SetInputConnection(normals.GetOutputPort())
    mapper.SetScalarModeToUseCellData()
    mapper.SetColorModeToDirectScalars()
    mapper.SetResolveCoincidentTopologyToPolygonOffset()
    actor = vtk.vtkActor()
    actor.SetMapper(mapper)
    actor.GetProperty().SetSpecular(0.15)
    return actor


def _edge_actor(mesh: Mesh) -> vtk.vtkActor:
    edges = vtk.vtkFeatureEdges()
    edges.SetInputData(mesh.to_vtk_merged())
    edges.SetFeatureAngle(35)
    edges.BoundaryEdgesOn()
    edges.FeatureEdgesOn()
    edges.ManifoldEdgesOff()
    edges.NonManifoldEdgesOff()
    edges.ColoringOff()
    mapper = vtk.vtkPolyDataMapper()
    mapper.SetInputConnection(edges.GetOutputPort())
    actor = vtk.vtkActor()
    actor.SetMapper(mapper)
    actor.GetProperty().SetColor(0.12, 0.12, 0.15)
    actor.GetProperty().SetLineWidth(1.5)
    actor.GetProperty().LightingOff()
    return actor


def _grid_actor(lo, hi, step: float = 10.0) -> vtk.vtkActor:
    """A 10 mm grid on the plate (z = lowest point), for scale."""
    x0, x1 = np.floor((lo[0] - 5) / step) * step, np.ceil((hi[0] + 5) / step) * step
    y0, y1 = np.floor((lo[1] - 5) / step) * step, np.ceil((hi[1] + 5) / step) * step
    z = lo[2] - 0.02
    points, lines = vtk.vtkPoints(), vtk.vtkCellArray()

    def seg(a, b):
        i = points.InsertNextPoint(*a)
        j = points.InsertNextPoint(*b)
        lines.InsertNextCell(2)
        lines.InsertCellPoint(i)
        lines.InsertCellPoint(j)

    for x in np.arange(x0, x1 + 1e-6, step):
        seg((x, y0, z), (x, y1, z))
    for y in np.arange(y0, y1 + 1e-6, step):
        seg((x0, y, z), (x1, y, z))
    poly = vtk.vtkPolyData()
    poly.SetPoints(points)
    poly.SetLines(lines)
    mapper = vtk.vtkPolyDataMapper()
    mapper.SetInputData(poly)
    actor = vtk.vtkActor()
    actor.SetMapper(mapper)
    actor.GetProperty().SetColor(0.78, 0.78, 0.82)
    actor.GetProperty().LightingOff()
    return actor


def _text(s: str, x: float, y: float, size: int, bold: bool = False) -> vtk.vtkTextActor:
    t = vtk.vtkTextActor()
    t.SetInput(s)
    t.GetPositionCoordinate().SetCoordinateSystemToNormalizedViewport()
    t.SetPosition(x, y)
    p = t.GetTextProperty()
    p.SetFontSize(size)
    p.SetColor(0.15, 0.15, 0.2)
    p.SetBold(bold)
    return t
