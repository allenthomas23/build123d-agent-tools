import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from cadkit import live


class TestPreview(unittest.TestCase):
    def test_wait_for_model_before_opening_browser(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            (folder / "sample.py").touch()
            (folder / "files").mkdir()
            preview = folder / "files/preview.html"
            self.enterContext(patch.object(live, "directory", return_value=folder))
            server = self.enterContext(patch.object(live, "ThreadingHTTPServer"))
            server.return_value.__enter__.return_value.server_port = 8080
            browser = self.enterContext(patch.object(live.webbrowser, "open"))
            self.enterContext(patch.object(live.time, "monotonic", side_effect=[0, 1, 2, 123]))

            def finish_build(_):
                browser.assert_not_called()
                preview.write_text("model")

            with patch.object(live.time, "sleep", side_effect=finish_build):
                live.serve(SimpleNamespace(name="sample", no_open=False, browser=True))
            browser.assert_called_once()

    @patch("cadkit.graphics.needs_software", return_value=False)
    def test_desktop_default_needs_no_http_server(self, _graphics):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            (folder / "sample.py").touch()
            (folder / "files").mkdir()
            (folder / "files/preview.html").touch()
            self.enterContext(patch.object(live, "directory", return_value=folder))
            self.enterContext(patch.dict(live.os.environ, {"DISPLAY": ":1"}))
            server = self.enterContext(patch.object(live, "ThreadingHTTPServer"))
            browser = self.enterContext(patch.object(live.webbrowser, "open"))
            run = self.enterContext(
                patch.object(live.subprocess, "run", return_value=SimpleNamespace(returncode=0))
            )
            live.serve(SimpleNamespace(name="sample", no_open=False, browser=False))
            self.assertIn("cadkit.native", run.call_args.args[0])
            server.assert_not_called()
            browser.assert_not_called()

    def test_print_replays_only_current_preview_settings(self):
        import hashlib
        import json
        from cadkit.native import print_command

        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "part"
            files = folder / "files"
            files.mkdir(parents=True)
            source = folder / "part.py"
            source.write_text("WIDTH = 30")
            preview = files / "preview.html"
            preview.touch()
            stamp = preview.stat().st_mtime_ns
            replay = dict(
                stamp=stamp,
                source=hashlib.sha256(source.read_bytes()).hexdigest(),
                overrides={"WIDTH": "60"},
                settings={"finish": "smooth", "lan": True, "yes": "bad"},
            )
            report = dict(printer="bambu-a1-mini", material="PLA", preview=replay)
            (files / "report.json").write_text(json.dumps(report))
            cmd = print_command(folder, stamp)
            self.assertEqual(
                cmd[3:],
                [
                    "print",
                    str(source),
                    "--printer=bambu-a1-mini",
                    "--material=PLA",
                    "--set=WIDTH=60",
                    "--finish=smooth",
                ],
            )
            with self.assertRaises(ValueError):
                print_command(folder, stamp - 1)
            source.write_text("WIDTH = 80")
            with self.assertRaises(ValueError):
                print_command(folder, stamp)

    def test_prepare_ignores_double_clicks_and_old_revisions(self):
        from unittest.mock import Mock
        from cadkit.native import Viewer

        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            (folder / "files").mkdir()
            viewer = Mock(folder=folder, worker=None, revision=1)
            viewer.current_status.return_value = "Ready"
            with patch("cadkit.native.print_command"), patch("cadkit.native.subprocess.Popen") as launch:
                Viewer.prepare(viewer)
                launch.assert_not_called()
                viewer.revision = None
                viewer.current_status.return_value = "Building…"
                Viewer.prepare(viewer)
                launch.assert_not_called()
                viewer.current_status.return_value = "Ready"
                Viewer.prepare(viewer)
                Viewer.prepare(viewer)
                launch.assert_called_once()
