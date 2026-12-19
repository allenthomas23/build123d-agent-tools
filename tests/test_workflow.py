"""Run with uv run python -m unittest discover -s tests."""

import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch, MagicMock

from cadkit import jobs, printer, cli, checks
from cadkit import bambu_lan as lan
from cadkit.build import build, load_module, BuildError
from cadkit.slicer import inspect_plates, SlicerError


class TestCAD(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.examples = printer.ROOT / "parts/examples"
        self.enterContext(patch.object(printer, "ROOT", self.root))

    def test_all_examples(self):
        for path in self.examples.glob("*.py"):
            with self.subTest(example=path.stem):
                result = build(path, images=False)
                self.assertTrue(result.ok)
                self.assertTrue(all(f.stat().st_size > 0 for f in result.files))

    def test_failure(self):
        with self.assertRaises(ValueError):
            checks.interference({"a": object(), "b": object()})
        self.assertEqual(cli.main(["build", "missing.py"]), 2)
        path = self.root / "sample.py"
        path.write_text("def make(): return {}")
        with self.assertRaises(BuildError):
            build(path, images=False)

    def test_derived(self):
        path = self.root / "sample.py"
        path.write_text("W=2\nD=W*3\ndef make(): return D")
        self.assertEqual(load_module(path, {"W": "5"}).make(), 15)

    def test_design(self):
        cli.main(["new", "first"])
        path = self.root / "designs/first/first.py"
        self.assertTrue(build(path, images=False).ok)
        path.write_text(path.read_text().replace("WIDTH = 40", "WIDTH = 500"))
        self.assertFalse(build(path, images=False).ok)
        self.assertEqual(len(list((path.parent / "revisions").glob("*.py"))), 2)
        self.assertTrue((path.parent / "files/first.stl").exists())

    def test_calibration(self):
        with patch.object(printer, "calibration_path", self.root / "local/calibration.toml"):
            self.assertEqual(cli.main(["calibrate", "--snug", "0.22"]), 0)
            self.assertIn("0.22", printer.calibration_path.read_text())

    def test_invalid_slice(self):
        path = self.root / "bad.3mf"
        path.write_bytes(b"bad")
        with self.assertRaises(SlicerError):
            inspect_plates(path, "plate", [])


class TestPrint(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        for k, v in dict(
            ROOT=root,
            LOCAL_PATH=root / "local.toml",
            calibration_path=root / "cal.toml",
            engine="bambu",
            profile_id="bambu-a1-mini",
            connection={},
        ).items():
            self.enterContext(patch.object(printer, k, v))
        self.args = SimpleNamespace(part=root / "model.py", plate=None, yes=None, overrides=[])
        self.args.part.write_text("W=3")
        self.folder = root / "out/model"
        self.folder.mkdir(parents=True)
        self.file = self.folder / "model.gcode.3mf"
        self.file.write_bytes(b"approved")
        self.enterContext(patch.object(jobs, "find_studio"))
        self.enterContext(patch.object(lan.Connection, "from_config"))
        self.status = self.enterContext(patch.object(lan, "status", return_value={"gcode_state": "IDLE"}))
        self.upload = self.enterContext(patch.object(lan, "upload", return_value="/job"))
        self.start = self.enterContext(patch.object(lan, "start", return_value={"gcode_state": "PREPARE"}))
        self.result = SimpleNamespace(
            plates=1,
            warnings=[],
            presets={"bed_type": "test"},
            details=[dict(index=1, objects="model", minutes=5, grams=3, supports=False)],
        )
        self.slice = MagicMock(return_value=(self.result, 0))

    def prepare(self):
        self.assertEqual(jobs.print_job(self.args, self.slice), 4)
        self.upload.assert_not_called()
        self.args.yes = jobs.ticket(json.loads((self.folder / "pending.json").read_text()))

    def test_once(self):
        self.prepare()
        self.assertEqual(jobs.print_job(self.args, self.slice), 0)
        self.assertEqual(self.upload.call_args.args[1], b"approved")
        self.slice.assert_called_once()
        with self.assertRaises(ValueError):
            jobs.print_job(self.args, self.slice)
        self.start.assert_called_once()

    def test_reject_changes(self):
        self.prepare()
        for f in [self.args.part, self.file]:
            original = f.read_bytes()
            f.write_bytes(b"changed")
            with self.assertRaises(ValueError):
                jobs.print_job(self.args, self.slice)
            f.write_bytes(original)
        with patch("cadkit.jobs.time.time", return_value=1e12), self.assertRaises(ValueError):
            jobs.print_job(self.args, self.slice)
        with patch.object(printer, "material", "different"), self.assertRaises(ValueError):
            jobs.print_job(self.args, self.slice)
        self.upload.assert_not_called()

    def test_changed_plan_and_spool(self):
        self.args.settings = {"use": "strong", "walls": 4}
        self.prepare()
        self.args.settings["walls"] = 3
        with self.assertRaises(ValueError):
            jobs.print_job(self.args, self.slice)
        self.args.settings["walls"] = 4
        self.status.return_value = {"gcode_state": "IDLE", "vt_tray": {"tray_type": "PLA"}}
        with self.assertRaises(ValueError):
            jobs.print_job(self.args, self.slice)
        self.upload.assert_not_called()

    def test_warning(self):
        self.slice.return_value = (self.result, 3)
        with self.assertRaises(ValueError):
            jobs.print_job(self.args, self.slice)
        self.upload.assert_not_called()

    def test_multiple(self):
        self.result.plates = 2
        self.result.details.append(dict(self.result.details[0], index=2))
        with self.assertRaises(ValueError):
            jobs.print_job(self.args, self.slice)
        self.args.plate = 2
        self.prepare()
        jobs.print_job(self.args, self.slice)
        self.assertEqual(self.start.call_args.kwargs["plate"], 2)

    def test_state(self):
        self.prepare()
        for state in [
            {},
            {"gcode_state": "RUNNING"},
            {"gcode_state": "UNKNOWN"},
            {"gcode_state": "IDLE", "print_error": 10},
            {"gcode_state": "IDLE", "hms": [1]},
        ]:
            self.status.return_value = state
            with self.assertRaises(lan.PrinterError):
                jobs.print_job(self.args, self.slice)
        self.upload.assert_not_called()


class TestConnection(unittest.TestCase):
    def test_no_state_before_start(self):
        with patch.object(lan, "Mqtt") as cls:
            m = cls.return_value.__enter__.return_value
            m.state = {}
            m.wait_for.return_value = False
            with self.assertRaises(lan.PrinterError):
                lan.start(None, "file", "job")
            m.request.assert_not_called()

    def test_identity(self):
        conn = lan.Connection("invalid", "SERIAL", "private", None)
        with self.assertRaises(lan.PrinterError):
            conn.tls()
        for cert in [{}, {"subject": []}, {"subject": [[("commonName", "WRONG")]]}]:
            sock = MagicMock()
            sock.getpeercert.return_value = cert
            with self.assertRaises(lan.PrinterError):
                conn.check_identity(sock)
        self.assertNotIn("private", repr(conn))
