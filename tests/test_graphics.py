import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import build123d as bd
import numpy as np
from PIL import Image

from cadkit import graphics, live, native, render
from cadkit.mesh import Mesh


class TestGraphics(unittest.TestCase):
    def test_mac_display_detection(self):
        with patch.object(graphics.sys, "platform", "darwin"), patch("ctypes.CDLL") as load:
            with patch.dict(os.environ, CODEX_SANDBOX="seatbelt"):
                self.assertTrue(graphics.needs_software())
                load.assert_not_called()
            with patch.dict(os.environ, CODEX_SANDBOX=""):
                load.return_value.CGMainDisplayID.return_value = 0
                self.assertTrue(graphics.needs_software())
                load.return_value.CGMainDisplayID.return_value = 1
                self.assertFalse(graphics.needs_software())

    def test_restricted_preview(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            (folder / "part.py").touch()
            (folder / "files").mkdir()
            (folder / "files/preview.html").touch()
            self.enterContext(patch.object(live, "directory", return_value=folder))
            self.enterContext(patch.object(graphics, "needs_software", return_value=True))
            run = self.enterContext(patch.object(live.subprocess, "run"))
            with self.assertRaisesRegex(RuntimeError, "desktop"):
                native.Viewer(folder)
            self.assertEqual(live.serve(SimpleNamespace(name="part", no_open=False, browser=False)), 1)
            run.assert_not_called()

    def test_six_views_without_a_window(self):
        mesh = Mesh.of(bd.Box(10, 12, 14))
        item = render.Item(mesh, render.PALETTE[0], {render.OVERHANG: np.ones(len(mesh.tris), bool)})
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.object(graphics, "needs_software", return_value=True),
        ):
            with patch.object(render.vtk, "vtkRenderWindow", side_effect=AssertionError):
                path = render.render([item], Path(tmp) / "check.png", "Box", size=450)
            with Image.open(path) as image:
                pixels = np.asarray(image)[64:]
                for row in np.split(pixels, 2):
                    for tile in np.split(row, 3, axis=1):
                        self.assertTrue(((tile[:, :, 0] > 100) & (tile[:, :, 1] < 80)).any())
