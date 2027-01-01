import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
from urllib.error import HTTPError, URLError
from zipfile import ZipFile

import startup
import verify_view


class VerifyViewTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name)
        data = root / "data"
        data.mkdir()
        providers = root / "providers"
        web = providers / startup.DOMAIN / "web"
        web.mkdir(parents=True)
        self.manifest = web / "assets.json"
        self.manifest.write_text(json.dumps({"home.js": hashlib.sha256(b"test").hexdigest()}))
        self.view = data / startup.VIEW
        self.enterContext(patch.object(startup, "DATA", data))
        self.enterContext(patch.object(startup, "PROVIDERS", providers))
        self.viewer = Mock()
        self.viewer.render_frame.return_value = "musicbuddy:runtime"

    def test_live_success_requires_real_hash_and_renderer(self):
        with patch("startup.fetch_asset", return_value=b"test"):
            self.assertTrue(verify_view.verify_live(startup, self.viewer, attempts=1))
        self.viewer.render_frame.assert_called_once()
        self.assertFalse(self.view.exists(), "The live probe must not install assets")

    def test_invalid_installed_view_is_not_waived(self):
        with ZipFile(self.view, "w") as bundle:
            bundle.writestr("home.js", b"tampered")
        with self.assertRaises(AssertionError):
            verify_view.verify_live(startup, self.viewer, attempts=1)
        self.viewer.render_frame.assert_not_called()

    def test_only_transport_failure_is_unverified(self):
        with patch("startup.fetch_asset", side_effect=URLError(TimeoutError("offline"))):
            self.assertFalse(verify_view.verify_live(startup, self.viewer, attempts=1))
        with patch("startup.fetch_asset", side_effect=HTTPError("https://example.test", 403, "forbidden", {}, None)):
            with self.assertRaises(HTTPError):
                verify_view.verify_live(startup, self.viewer, attempts=1)
        with patch("startup.fetch_asset", return_value=b"tampered"):
            with self.assertRaises(ValueError):
                verify_view.verify_live(startup, self.viewer, attempts=1)
        self.viewer.render_frame.assert_not_called()

    def test_fallback_requires_actual_startup_transport_and_non_strict_probe(self):
        for initial, strict in ((False, False), (True, True), (False, True)):
            with self.subTest(initial=initial, strict=strict):
                with self.assertRaises(RuntimeError):
                    verify_view.finish_live_check(False, initial, strict)
        with patch("builtins.print") as output:
            verify_view.finish_live_check(False, True, False)
            self.assertIn("online check unverified", output.call_args.args[0])
            verify_view.finish_live_check(True, False, True)
            self.assertIn("original CDN UI", output.call_args.args[0])


if __name__ == "__main__":
    unittest.main()
