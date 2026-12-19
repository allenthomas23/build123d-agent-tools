import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import patch

import build123d as bd
from cadkit import extras, library, printer, parts_io, review, gallery, cli
from cadkit import bambu_lan as lan
from cadkit.build import build
from cadkit.checks import check_part
from cadkit.mesh import Mesh


class Projects(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.enterContext(patch.object(printer, "ROOT", self.root))
        self.enterContext(patch.object(printer, "LOCAL_PATH", self.root / "local.toml"))
        self.enterContext(patch.object(printer, "LOCAL", {}))
        self.folder = library.directory("piece")
        self.folder.mkdir(parents=True)
        self.path = self.folder / "piece.py"
        self.path.write_text("from build123d import Box\nW=15\ndef make(): return Box(W,10,4)\n")
        self.output = self.folder / "files"

    def test_coupons(self):
        for args in [(6, 5), (8, None, True), (10,)]:
            p = parts_io.coupon(*args)
            self.assertTrue(p.is_valid)
            self.assertFalse(check_part("coupon", p, Mesh.of(p)).warnings)
        with self.assertRaises(ValueError):
            parts_io.coupon(6, 9)

    def test_imports_and_sample(self):
        box = bd.Box(12, 10, 8)
        for ext, export in [("stl", bd.export_stl), ("step", bd.export_step)]:
            path = self.root / ("my file." + ext)
            export(box, str(path))
            model = parts_io.import_part(NS(file=path, name="import_" + ext))
            result = build(model, images=False)
            self.assertTrue(result.ok)
            self.assertAlmostEqual(next(iter(result.parts.values())).volume_cm3, 0.96, places=4)
        build(self.path, images=False)
        sample = parts_io.sample(NS(name="piece", piece=None, bounds=[0, 0, 0, 4, 4, 3]))
        self.assertTrue(build(sample, images=False).ok)

    def test_undo_unsaved_work(self):
        build(self.path, images=False)
        old = self.path.read_bytes()
        self.path.write_text("unfinished")
        (self.output / "pending.json").write_text("{}")
        extras.restore(self.folder, None)
        self.assertEqual(old, self.path.read_bytes())
        self.assertEqual((self.folder / "revisions/00002.py").read_text(), "unfinished")
        self.assertFalse((self.output / "pending.json").exists())

    def test_collision(self):
        parts = {"a": bd.Box(5, 5, 5), "b": bd.Pos(0, 0, 7) * bd.Box(5, 5, 5)}
        self.assertIsNone(review.removal(parts, "b", "z"))
        self.assertIn("hits", review.removal(parts, "a", "z"))

    def test_cost_and_gallery(self):
        self.assertEqual(extras.cost(100), "")
        printer.LOCAL["cost"] = dict(price=25, grams=500, currency="EUR")
        self.assertEqual(extras.cost(100), "EUR 5.00")
        build(self.path, images=False)
        library.record("piece", "started")
        gallery.gallery(True)
        page = (self.folder.parent / "index.html").read_text()
        self.assertIn("Piece", page)
        self.assertIn("started", page)

    def test_selection_stale(self):
        build(self.path, images=False)
        (self.output / "preview.html").touch()
        (self.folder / "selection.json").write_text(json.dumps({"preview_stamp": 1}))
        self.assertEqual(cli.main(["selection", "piece"]), 1)

    def test_sliced_file(self):
        self.output.mkdir()
        path = self.output / "piece.gcode.3mf"
        path.write_bytes(b"fixture")
        with (
            patch.object(printer, "engine", "bambu"),
            patch("cadkit.slicer.find_studio", return_value=NS(command=["test-studio"])),
            patch.object(extras.subprocess, "Popen") as proc,
            patch.object(extras.sys, "platform", "linux"),
        ):
            extras.open_slice(self.folder)
            self.assertEqual(proc.call_args.args[0], ["test-studio", str(path)])

    def test_monitor(self):
        self.enterContext(patch.object(lan.Connection, "from_config"))
        self.enterContext(patch("cadkit.slicer.find_studio"))
        self.enterContext(patch.object(extras.time, "sleep"))
        start = self.enterContext(patch.object(lan, "start"))
        status = self.enterContext(patch.object(lan, "status"))
        library.record("piece", "started", title="mine")
        args = NS(name="piece", minutes=1, interval=5)
        for state, expected in [("FINISH", 0), ("FAILED", 3), ("PAUSE", 3)]:
            status.side_effect = [{"gcode_state": s, "subtask_name": "mine"} for s in ("RUNNING", state)]
            self.assertEqual(extras.monitor(args), expected)
        status.side_effect = [{"gcode_state": "RUNNING", "subtask_name": "different"}]
        with self.assertRaises(ValueError):
            extras.monitor(args)
        start.assert_not_called()
