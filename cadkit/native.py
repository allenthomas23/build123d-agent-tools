"""Native VTK viewer. Only reads the last published mesh and progress file."""

import base64
import json
import sys
import time
from pathlib import Path

import numpy as np
import vtk

from .mesh import Mesh
from . import printer
from .render import Item, _frame, _grid_actor, _part_actor, _text


def read_scene(path):
    # Use the same embedded binary triangles as the portable viewer. No HTML
    # execution, network service or imports from the user's design.
    page = path.read_text(encoding="utf8")
    model = json.JSONDecoder().raw_decode(page.split("const data=", 1)[1])[0]

    def decode(items):
        result = []
        for encoded, color in items:
            pts = np.frombuffer(base64.b64decode(encoded), dtype="<f4").reshape(-1, 3).astype(float)
            if not len(pts) or not np.isfinite(pts).all():
                raise ValueError("Empty geometry")
            mesh = Mesh(pts, np.arange(len(pts)).reshape(-1, 3), np.empty(0))
            result.append(Item(mesh, tuple(color)))
        return result

    return decode(model["layout"]), decode(model["assembled"]), model["sizes"]


class Viewer:
    def __init__(self, folder, offscreen=False):
        self.folder = Path(folder)
        self.preview = self.folder / "files" / "preview.html"
        self.status = self.folder / ".status"
        self.window = vtk.vtkRenderWindow()
        self.window.SetWindowName(self.folder.name.replace("_", " ").title() + "  ·  CAD preview")
        self.window.SetSize(1024, 720)
        self.window.SetMultiSamples(4)
        self.window.SetOffScreenRendering(offscreen)
        self.renderer = vtk.vtkRenderer()
        self.renderer.SetBackground(0.95, 0.96, 0.98)
        self.window.AddRenderer(self.renderer)
        self.lights = vtk.vtkLightKit()
        self.lights.AddLightsToRenderer(self.renderer)
        self.camera = self.renderer.GetActiveCamera()
        self.interactor = vtk.vtkRenderWindowInteractor()
        self.interactor.SetRenderWindow(self.window)
        self.interactor.SetInteractorStyle(vtk.vtkInteractorStyleTrackballCamera())
        self.interactor.AddObserver("KeyPressEvent", self.key)
        self.interactor.AddObserver("TimerEvent", self.tick)
        self.title = _text("", 0.035, 0.916, 21, True)
        self.dimensions = _text("", 0.035, 0.87, 15)
        self.dimensions.GetTextProperty().SetVerticalJustificationToTop()
        self.message = _text("", 0.035, 0.088, 17, True)
        self.hint = _text("", 0.035, 0.039, 14)
        for actor in (self.title, self.dimensions, self.message, self.hint):
            self.renderer.AddViewProp(actor)
        self.ring = vtk.vtkRegularPolygonSource()
        self.ring.SetNumberOfSides(24)
        self.ring.SetRadius(4)
        self.dot = vtk.vtkActor2D()
        mapper = vtk.vtkPolyDataMapper2D()
        mapper.SetInputConnection(self.ring.GetOutputPort())
        self.dot.SetMapper(mapper)
        self.dot.GetPositionCoordinate().SetCoordinateSystemToNormalizedViewport()
        self.dot.SetPosition(0.043, 0.1)
        self.dot.GetProperty().SetColor(0.07, 0.35, 0.61)
        self.dot.VisibilityOff()
        self.renderer.AddViewProp(self.dot)
        self.actors = []
        self.assembled = None
        self.stamp = None
        self.last_message = None
        self.reload()

    def reload(self):
        stamp = self.preview.stat().st_mtime_ns
        layout, assembly, sizes = read_scene(self.preview)
        assembled = bool(assembly) and self.assembled is not False
        self.show(assembly if assembled else layout, assembled, bool(assembly), sizes)
        self.layout, self.assembly, self.sizes = layout, assembly, sizes
        self.stamp = stamp

    def show(self, items, assembled, can_toggle, sizes):
        verts = np.vstack([i.mesh.verts for i in items])
        lo, hi = verts.min(axis=0), verts.max(axis=0)
        center = (lo + hi) / 2
        actors = [_part_actor(i) for i in items]
        extent = np.maximum((hi - lo)[:2], np.array(printer.build_volume[:2])) / 2
        grid = _grid_actor(np.r_[center[:2] - extent + 5, lo[2]], np.r_[center[:2] + extent - 5, hi[2]])
        actors.append(grid)
        for a in actors:
            a.SetPosition(*(-center))
        for a in self.actors:
            self.renderer.RemoveActor(a)
        for a in actors:
            self.renderer.AddActor(a)
        self.actors = actors
        self.assembled = assembled
        old_span = np.linalg.norm(np.ptp(self.verts, axis=0)) if self.stamp else None
        self.verts = verts - center
        self.title.SetInput(
            self.folder.name.replace("_", " ").title()
            + ("   /   Assembled" if assembled else "   /   Print layout")
        )
        self.dimensions.SetInput("\n".join(sizes))
        self.hint.SetInput(
            "Drag to rotate    Shift + drag to pan    Scroll to zoom    Home to reset    10 mm grid"
            + ("    Space to switch views" if can_toggle else "")
        )
        if self.stamp is None:
            self.reset()
        elif not 0.72 < np.linalg.norm(hi - lo) / old_span < 1.25:
            self.reset_scale()
        else:
            self.renderer.ResetCameraClippingRange()

    def reset(self):
        w, h = self.window.GetSize()
        _frame(self.camera, self.verts, (1, -1, 0.77), (0, 0, 1), w / max(1, h), fill=0.66)
        self.renderer.ResetCameraClippingRange()

    def key(self, caller, event):
        key = caller.GetKeySym()
        if key == "space" and self.assembly:
            self.show(self.layout if self.assembled else self.assembly, not self.assembled, True, self.sizes)
            self.reset_scale()
        elif key == "Home":
            self.reset()
        else:
            return
        self.window.Render()

    def reset_scale(self):
        # Fit the other arrangement without losing the chosen viewing direction.
        cam = self.camera
        w, h = self.window.GetSize()
        _frame(
            cam,
            self.verts,
            -np.array(cam.GetDirectionOfProjection()),
            cam.GetViewUp(),
            w / max(1, h),
            fill=0.66,
        )
        self.renderer.ResetCameraClippingRange()

    def tick(self, *args):
        changed = False
        try:
            if self.preview.stat().st_mtime_ns != self.stamp:
                self.reload()
                changed = True
            state = self.status.read_text(encoding="utf8").strip() if self.status.exists() else "Ready"
            if state.endswith("…") and time.time() - self.status.stat().st_mtime > 1200:
                state = "Update interrupted. Showing the last good model."
        except (OSError, ValueError, KeyError, IndexError):
            state = "Waiting for a complete update. Showing the last good model."
        if state.endswith("…"):
            self.ring.SetRadius(5 + 2 * np.sin(time.monotonic() * 6))
            self.dot.VisibilityOn()
            self.message.SetPosition(0.061, 0.088)
            changed = True
        else:
            self.dot.VisibilityOff()
            self.message.SetPosition(0.035, 0.088)
        if state != self.last_message:
            self.message.SetInput(state)
            warn = any(word in state.lower() for word in ("warning", "failed", "interrupted"))
            self.message.GetTextProperty().SetColor(*((0.72, 0.26, 0.08) if warn else (0.07, 0.35, 0.61)))
            self.last_message = state
            changed = True
        if changed:
            self.window.Render()

    def run(self):
        self.interactor.Initialize()
        self.window.SetWindowName(self.folder.name.replace("_", " ").title() + "  ·  CAD preview")
        self.tick()
        self.interactor.CreateRepeatingTimer(160)
        self.interactor.Start()


if __name__ == "__main__":
    Viewer(sys.argv[1]).run()
