"""Triangle meshes of build123d shapes, as numpy arrays, for checks and rendering."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import vtk
from vtk.util import numpy_support


@dataclass
class Mesh:
    verts: np.ndarray  # (n, 3) float
    tris: np.ndarray  # (m, 3) int
    face_ids: np.ndarray  # (m,) index into shape.faces() of the face each triangle came from

    features: dict | None = None

    @classmethod
    def of(cls, shape, tolerance: float | None = None) -> "Mesh":
        """Mesh a shape face by face, so each triangle knows its CAD face."""
        if tolerance is None:
            tolerance = max(0.005, shape.bounding_box().diagonal * 0.0005)
        verts, tris, ids, offset = [], [], [], 0
        features = {}
        for i, face in enumerate(shape.faces()):
            if face.geom_type.name == "CYLINDER":
                features[str(i)] = {"cylindrical_diameter_mm": round(face.radius * 2, 4)}
            fv, ft = face.tessellate(tolerance, angular_tolerance=0.2)
            if not ft:
                continue
            verts.append(np.array([(p.X, p.Y, p.Z) for p in fv], dtype=float))
            tris.append(np.array(ft, dtype=np.int64) + offset)
            ids.append(np.full(len(ft), i))
            offset += len(fv)
        if not tris:
            return cls(np.zeros((0, 3)), np.zeros((0, 3), dtype=np.int64), np.zeros(0, dtype=np.int64))
        return cls(np.vstack(verts), np.vstack(tris), np.concatenate(ids), features)

    @property
    def corners(self) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        return self.verts[self.tris[:, 0]], self.verts[self.tris[:, 1]], self.verts[self.tris[:, 2]]

    @property
    def face_normals(self) -> np.ndarray:
        a, b, c = self.corners
        n = np.cross(b - a, c - a)
        length = np.linalg.norm(n, axis=1, keepdims=True)
        return n / np.where(length == 0, 1, length)

    @property
    def areas(self) -> np.ndarray:
        a, b, c = self.corners
        return 0.5 * np.linalg.norm(np.cross(b - a, c - a), axis=1)

    @property
    def centroids(self) -> np.ndarray:
        a, b, c = self.corners
        return (a + b + c) / 3

    def to_vtk(self) -> vtk.vtkPolyData:
        points = vtk.vtkPoints()
        points.SetData(numpy_support.numpy_to_vtk(self.verts, deep=True))
        cells = np.hstack([np.full((len(self.tris), 1), 3), self.tris]).ravel()
        polys = vtk.vtkCellArray()
        polys.ImportLegacyFormat(numpy_support.numpy_to_vtkIdTypeArray(cells, deep=True))
        poly = vtk.vtkPolyData()
        poly.SetPoints(points)
        poly.SetPolys(polys)
        return poly

    def to_vtk_merged(self) -> vtk.vtkPolyData:
        """Like to_vtk, with the duplicate points along face boundaries merged (keeps cell data)."""
        clean = vtk.vtkCleanPolyData()
        clean.SetInputData(self.to_vtk())
        clean.PointMergingOn()
        clean.ConvertPolysToLinesOff()
        clean.ConvertLinesToPointsOff()
        clean.ConvertStripsToPolysOff()
        clean.Update()
        return clean.GetOutput()
