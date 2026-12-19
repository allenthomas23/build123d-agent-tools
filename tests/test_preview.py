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
                live.serve(SimpleNamespace(name="sample", no_open=False))
            browser.assert_called_once()
