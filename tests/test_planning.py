from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from types import SimpleNamespace as NS

import build123d as bd
from cadkit import planning, printer, feed
from cadkit.mesh import Mesh


class TestPlanning(unittest.TestCase):
    def test_broad_face(self):
        bar = bd.Box(5, 12, 100)
        flat, pose = planning.orientation(bar, Mesh.of(bar), {}, "bar")
        self.assertAlmostEqual(flat.bounding_box().size.Z, 5)
        self.assertEqual(pose["contact_mm2"], 1200)
        tall, pose = planning.orientation(bar, Mesh.of(bar), {"down": "keep"}, "bar")
        self.assertTrue(pose["brim"])
        self.assertAlmostEqual(tall.bounding_box().size.Z, 100)
        stable, _ = planning.orientation(bar, Mesh.of(bar), {"load_axis": "x"}, "bar")
        self.assertAlmostEqual(stable.bounding_box().size.Z, 12)

    def test_diagonal(self):
        bar = bd.Box(200, 9, 5)
        with patch.object(printer, "build_volume", (180, 180, 180)):
            fit, pose = planning.orientation(bar, Mesh.of(bar), {}, "bar")
        self.assertLess(max(fit.bounding_box().size), 170)
        self.assertNotEqual(pose["yaw"], 0)

    def test_user_settings(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "test.py"
            p.write_text('PRINT={"use":"strong","layer":0.16,"infill":30,"material":"PETG"}')
            prefs = planning.preferences(p, NS(infill=22, material="PLA", brim="off", walls=5))
            self.assertEqual(planning.requested_material(prefs), "PLA")
            process = planning.process(prefs, {"p": NS(overhang_mm2=35)}, {"p": {"brim": True}})
            self.assertEqual(process["brim_type"], "no_brim")
            self.assertEqual(process["sparse_infill_density"], "22%")
            self.assertEqual(process["wall_loops"], "5")
            self.assertEqual(process["enable_support"], "1")
            self.assertEqual(process["layer_height"], "0.16")
            with self.assertRaises(ValueError):
                planning.preferences(p, NS(infill=105))

    def test_finish(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(printer, "material", "PLA"):
            p = Path(tmp) / "test.py"
            p.write_text('PRINT={"use":"strong","finish":"polished"}')

            def plan(**flags):
                return planning.process(planning.preferences(p, NS(**flags)), {}, {}, flat_top=True)

            standard = plan(finish="standard")
            self.assertNotIn("outer_wall_speed", standard)
            self.assertNotIn("ironing_type", standard)
            for finish, layer, speed in [("smooth", "0.12", "60"), ("polished", "0.08", "40")]:
                result = plan(finish=finish)
                self.assertEqual(result["layer_height"], layer)
                self.assertEqual(result["outer_wall_speed"], speed)
                self.assertEqual(result["seam_position"], "back")
                self.assertEqual(result["ironing_type"], "topmost")
                self.assertEqual(result["wall_loops"], "4")
                self.assertEqual(result["sparse_infill_density"], "30%")
                self.assertGreaterEqual(int(result["bottom_shell_layers"]) * float(layer), 0.6)
            self.assertEqual(plan(layer=0.16)["layer_height"], "0.16")
            self.assertEqual(plan(ironing="off")["ironing_type"], "no ironing")
            self.assertEqual(plan(use="fit")["ironing_type"], "no ironing")
            self.assertEqual(planning.process(planning.preferences(p), {}, {})["ironing_type"], "no ironing")
            with patch.object(printer, "material", "PETG"):
                self.assertEqual(plan()["ironing_type"], "no ironing")
            with self.assertRaises(ValueError):
                plan(finish="glossy")

    def test_flat_top(self):
        self.assertTrue(planning.broad_top(Mesh.of(bd.Box(40, 20, 4))))
        self.assertFalse(planning.broad_top(Mesh.of(bd.Sphere(20))))
        self.assertFalse(planning.broad_top(Mesh.of(bd.Cylinder(20, 5) - bd.Cylinder(19, 6))))

    def test_overhang_only(self):
        part = NS(warnings=["overhang"], overhang_warning="overhang")
        result = NS(warnings=[], parts={"p": part}, process={"enable_support": "1"}, files=[Path("p.stl")])
        plate = {"pieces": ["p.stl"], "supports": False}
        sliced = NS(warnings=[], details=[plate])
        self.assertFalse(planning.supported(result, sliced))
        plate["supports"] = True
        self.assertTrue(planning.supported(result, sliced))
        part.warnings.append("thin wall")
        self.assertFalse(planning.supported(result, sliced))


class TestFeed(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.object(printer, "connection", {}))
        self.enterContext(patch.object(printer, "slicer", dict(printer.slicer)))
        self.addCleanup(printer.select_material, printer.material)
        printer.select_material("PLA")

    def test_external(self):
        state = {"vt_tray": {"tray_type": "PETG", "tray_info_idx": "GFG99"}}
        with self.assertRaises(ValueError):
            feed.choose(state, {"use": "everyday", "material": "PLA"})
        selected = feed.choose(state, {"use": "everyday"})
        self.assertEqual(printer.material, "PETG")
        self.assertIn("PETG", printer.calibration_key)
        with self.assertRaises(ValueError):
            feed.check({}, selected)

    def test_ams(self):
        printer.connection.update(use_ams=True, ams_mapping=[1])
        state = {
            "ams": {
                "tray_exist_bits": "03",
                "ams": [
                    {"id": "0", "tray": [{"id": "0", "tray_type": "PETG"}, {"id": "1", "tray_type": "PLA"}]}
                ],
            }
        }
        selected = feed.choose(state, {"use": "everyday"})
        self.assertEqual(selected["material"], "PLA")
        state["ams"]["tray_exist_bits"] = "01"
        with self.assertRaises(ValueError):
            feed.check(state, selected)

    def test_missing(self):
        self.assertEqual(feed.choose({}, {"use": "everyday"})["material"], "")
        self.assertEqual(printer.material, "PLA")
