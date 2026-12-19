import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from cadkit import cli, printer, setup, bambu_lan as lan, slicer


class TestOnboarding(unittest.TestCase):
    def test_private_setup(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "local.toml"
            self.enterContext(patch.object(printer, "LOCAL_PATH", path))
            self.enterContext(patch.object(printer, "engine", "bambu"))
            self.enterContext(patch.object(printer, "profile_id", "bambu-a1-mini"))
            self.enterContext(patch.object(slicer, "find_studio"))
            self.enterContext(patch.object(setup, "ask", side_effect=["127.0.0.1", "TESTSERIAL", "dummy"]))
            self.enterContext(patch.object(lan, "status", return_value={"gcode_state": "IDLE"}))
            save = self.enterContext(patch.object(setup, "credential"))
            cli.main(["setup-printer"])
            save.assert_called_once_with("TESTSERIAL", "dummy")
            self.assertNotIn("dummy", path.read_text())
            cli.main(["configure", "--ams", "2", "--material", "PETG"])
            self.assertIn("TESTSERIAL", path.read_text())
            self.assertIn("PETG", path.read_text())

    def test_wrong_material(self):
        self.enterContext(patch.object(printer, "slicer", {"machine": "m", "process": "p", "filament": "f"}))
        self.enterContext(patch.object(printer, "material", "PETG"))
        self.enterContext(patch.object(printer, "engine", "bambu"))
        self.enterContext(patch.object(slicer, "find_studio"))
        presets = self.enterContext(patch.object(slicer, "Presets"))
        presets.return_value.resolve.side_effect = [
            {"printer_model": printer.name, "nozzle_diameter": [printer.nozzle]},
            {},
            {"filament_type": ["PLA"]},
        ]
        with tempfile.TemporaryDirectory() as tmp, self.assertRaisesRegex(slicer.SlicerError, "PETG"):
            slicer.slice_files([], Path(tmp), "test")
