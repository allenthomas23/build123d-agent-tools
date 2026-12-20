"""Dimension annotations and mesh picks in the native preview."""

import json
import numpy as np
import vtk

from .render import _text


def arrow(start, end, length):
    dim = vtk.vtkLeaderActor2D()
    for coord, point in zip((dim.GetPositionCoordinate(), dim.GetPosition2Coordinate()), (start, end)):
        coord.SetReferenceCoordinate(None)
        coord.SetCoordinateSystemToWorld()
        coord.SetValue(*point)
    dim.SetArrowPlacementToBoth()
    dim.SetArrowStyleToFilled()
    dim.SetMinimumArrowSize(5)
    dim.SetMaximumArrowSize(8)
    dim.SetAutoLabel(False)
    dim.SetLabel(f"{length:.2f}".rstrip("0").rstrip(".") + " mm")
    dim.SetUseFontSizeFromProperty(True)
    style = vtk.vtkTextProperty()
    style.SetFontSize(15)
    style.SetColor(0.05, 0.22, 0.43)
    style.SetBackgroundColor(0.95, 0.96, 0.98)
    style.SetBackgroundOpacity(0.93)
    dim.SetLabelTextProperty(style)
    dim.GetProperty().SetColor(0.1, 0.32, 0.54)
    dim.PickableOff()
    return dim


def dimensions(lo, hi):
    pad = max(hi - lo) * 0.085
    for axis in range(3):
        point = lo.copy() - [pad, pad, 0]
        if axis == 1:
            point[0] = hi[0] + pad
        point[axis] = lo[axis]
        other = point.copy()
        other[axis] = hi[axis]
        yield arrow(point, other, hi[axis] - lo[axis])


class Inspector:
    def __init__(self, viewer):
        self.v = viewer
        self.arrows = []
        self.marks = []
        self.points = []
        self.visible = False
        self.measuring = False
        self.info = _text("", 0.035, 0.135, 15, True)
        self.info.GetTextProperty().SetColor(0.7, 0.23, 0.04)
        viewer.renderer.AddViewProp(self.info)
        viewer.interactor.AddObserver("LeftButtonPressEvent", self.press, 1)
        self.style = viewer.interactor.GetInteractorStyle()
        self.style.AddObserver("LeftButtonReleaseEvent", self.release)
        self.start = None

    def press(self, obj, event):
        self.start = obj.GetEventPosition()

    def release(self, style, event):
        style.OnLeftButtonUp()
        obj = self.v.interactor
        if self.start and np.linalg.norm(np.subtract(obj.GetEventPosition(), self.start)) < 4:
            if self.v.button_hit(self.v.button, *self.start):
                self.v.prepare()
            elif self.v.button_hit(self.v.reset_button, *self.start):
                self.v.reset()
                self.v.window.Render()
            else:
                self.pick(*obj.GetEventPosition())
        self.start = None

    def clear(self):
        for actor in self.marks:
            self.v.renderer.RemoveViewProp(actor)
        self.points = []
        self.marks = []
        self.info.SetInput("Measure mode · Click two points · M to return to faces" if self.measuring else "")
        (self.v.folder / "selection.json").unlink(missing_ok=True)

    def toggle_measure(self):
        self.measuring = not self.measuring
        self.clear()

    def refresh(self, lo, hi, center, items):
        self.measuring = False
        self.clear()
        self.center = center
        self.items = items
        for a in self.arrows:
            self.v.renderer.RemoveViewProp(a)
        self.arrows = list(dimensions(lo - center, hi - center))
        for a in self.arrows:
            self.v.renderer.AddViewProp(a)
            a.SetVisibility(self.visible)

    def toggle(self):
        self.visible = not self.visible
        for a in self.arrows:
            a.SetVisibility(self.visible)

    def mark(self, actor):
        actor.PickableOff()
        self.marks.append(actor)
        self.v.renderer.AddViewProp(actor)

    def pick(self, x, y):
        v = self.v
        picker = vtk.vtkCellPicker()
        picker.SetTolerance(0.0005)
        picker.PickFromListOn()
        for a in v.actors[:-1]:
            picker.AddPickList(a)
        if not picker.Pick(x, y, 0, v.renderer):
            self.clear()
            v.window.Render()
            return
        i = v.actors.index(picker.GetActor())
        mesh = self.items[i].mesh
        idx = picker.GetCellId()
        point = np.array(picker.GetPickPosition())
        pos = point + self.center
        face = int(mesh.face_ids[idx]) if 0 <= idx < len(mesh.face_ids) else None
        label = v.names[i] if i < len(v.names) else f"piece {i + 1}"
        record = {
            "piece": label,
            "face": face,
            "position_mm": pos.round(4).tolist(),
            "normal": np.round(picker.GetPickNormal(), 4).tolist(),
        }
        record.update((mesh.features or {}).get(str(face), {}))
        if self.measuring and face is not None:
            # A triangle edge shared with the same CAD face is a tessellation line.
            # Only snap to the boundary of a face.
            tri = mesh.verts[mesh.tris[mesh.face_ids == face]]
            vertex, rev = np.unique(tri.reshape(-1, 3), axis=0, return_inverse=True)
            t = rev.reshape(-1, 3)
            edges = np.sort(np.vstack([t[:, [0, 1]], t[:, [1, 2]], t[:, [2, 0]]]), axis=1)
            unique, counts = np.unique(edges, axis=0, return_counts=True)
            pairs = vertex[unique[counts == 1]]
            if len(pairs):
                a, b = pairs[:, 0], pairs[:, 1]
                d = b - a
                frac = np.clip(((pos - a) * d).sum(axis=1) / np.maximum((d * d).sum(axis=1), 1e-15), 0, 1)
                hits = a + frac[:, None] * d
                errors = np.linalg.norm(hits - pos, axis=1)
                best = int(errors.argmin())
                if errors[best] < 9 * v.camera.GetParallelScale() / max(1, v.window.GetSize()[1]):
                    record["boundary_segment_mm"] = pairs[best].round(4).tolist()
                    pos = hits[best]
                    point = pos - self.center
                    record["position_mm"] = pos.round(4).tolist()
        if not self.measuring or len(self.points) >= 2:
            self.clear()
        self.points.append(record)
        if self.measuring:
            radius = v.camera.GetParallelScale() * 0.015
            sphere = vtk.vtkSphereSource()
            sphere.SetCenter(*point)
            sphere.SetRadius(radius)
            mapper = vtk.vtkPolyDataMapper()
            mapper.SetInputConnection(sphere.GetOutputPort())
            marker = vtk.vtkActor()
            marker.SetMapper(mapper)
            marker.GetProperty().SetColor(1, 0.33, 0.03)
            self.mark(marker)
        if face is not None:
            ids = mesh.tris[mesh.face_ids == face]
            from .mesh import Mesh

            overlay = vtk.vtkActor()
            paint = vtk.vtkPolyDataMapper()
            paint.SetInputData(Mesh(mesh.verts, ids, np.empty(0)).to_vtk())
            paint.SetResolveCoincidentTopologyToPolygonOffset()
            paint.SetRelativeCoincidentTopologyPolygonOffsetParameters(-3, -3)
            overlay.SetMapper(paint)
            overlay.SetPosition(*(-self.center))
            overlay.GetProperty().SetColor(1, 0.5, 0.06)
            overlay.GetProperty().SetOpacity(0.55)
            self.mark(overlay)
        payload = {
            "preview_stamp": v.stamp,
            "revision": v.revision,
            "view": "assembly" if v.assembled else "layout",
            "points": self.points,
        }
        msg = f"{label.replace('_', ' ').capitalize()}   ·   Face selected"
        if self.measuring:
            msg = "Measure mode · Click the second point · M to return to faces"
        if len(self.points) == 2:
            a = np.array(self.points[0]["position_mm"]) - self.center
            length = float(np.linalg.norm(a - point))
            payload["distance_mm"] = round(length, 3)
            if length > 0.0001:
                self.mark(arrow(a, point, length))
            msg = f"Point distance   {length:.2f} mm    M to return to faces"
        self.info.SetInput(msg)
        path = v.folder / "selection.json"
        temp = path.with_suffix(".tmp")
        temp.write_text(json.dumps(payload, indent=2))
        temp.replace(path)
        v.window.Render()
