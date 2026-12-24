import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

import startup

SHA = "a" * 40


def archive(extra=None):
    data = io.BytesIO()
    with ZipFile(data, "w") as z:
        z.comment = SHA.encode()
        files = {
            "manifest.json": json.dumps({"domain": startup.DOMAIN, "type": "plugin"}),
            "__init__.py": "",
            "provider.py": "loaded = True",
            "web/assets.json": "{}",
        }
        for name, content in (files | (extra or {})).items():
            z.writestr(f"repo/{startup.DOMAIN}/{name}", content)
        z.writestr("repo/tools/untrusted.py", "")
    return data.getvalue()


class StartupTest(unittest.TestCase):
    def setUp(self):
        workspace = tempfile.TemporaryDirectory()
        self.addCleanup(workspace.cleanup)
        self.data = Path(workspace.name)
        self.providers = self.data / "providers"
        self.cache = self.data / "musicbuddy-main.zip"

    def activate(self, payload, ref="main"):
        def fetch(args, **kwargs):
            if payload is None:
                raise TimeoutError()
            Path(args[-1]).write_bytes(payload)

        with patch("startup.subprocess.run", side_effect=fetch):
            return startup.activate(self.data, self.providers, ref)

    def test_refresh_and_offline_recovery(self):
        original = archive()
        self.assertTrue(self.activate(original))
        self.assertFalse((self.providers / "tools").exists())
        for invalid in [
            None,
            b"bad",
            archive({"provider.py": "!!"}),
            archive({"../bad": ""}),
        ]:
            with self.assertLogs("musicbuddy", level="WARNING"):
                self.assertTrue(self.activate(invalid))
            self.assertEqual(self.cache.read_bytes(), original)
        updated = archive({"provider.py": "loaded = 2"})
        self.assertTrue(self.activate(updated))
        self.assertEqual(self.cache.read_bytes(), updated)
        self.assertEqual(
            (self.providers / startup.DOMAIN / "provider.py").read_text(), "loaded = 2"
        )

    def test_failed_first_boot_and_pinned_revision(self):
        with self.assertLogs("musicbuddy", level="WARNING"):
            self.assertFalse(self.activate(None))
            self.assertFalse(self.activate(archive(), "b" * 40))
            self.assertFalse(self.activate(archive(), "../unsafe"))
        self.assertFalse(self.providers.exists())
        self.assertTrue(self.activate(archive(), SHA))
        self.assertFalse(self.cache.exists())
        self.assertTrue(self.activate(None, SHA))

    def test_ha_options_and_entrypoint(self):
        for options in (
            {"safe_mode": True},
            {"musicbuddy_ref": "off"},
            {"musicbuddy_ref": SHA},
        ):
            (self.data / "options.json").write_text(json.dumps(options))
            with (
                patch.object(startup, "DATA", self.data),
                patch.object(startup, "activate", return_value=True) as refresh,
                patch.dict(os.environ, {}, clear=True),
                patch("os.execv") as execute,
            ):
                startup.main()
                args = execute.call_args.args[1]
                self.assertIn("/data", args)
                if options.get("musicbuddy_ref") == SHA:
                    refresh.assert_called_once_with(self.data, startup.PROVIDERS, SHA)
                    self.assertIn("--dev-providers-dir", args)
                    self.assertEqual(os.environ["PYTHONDEVMODE"], "1")
                else:
                    refresh.assert_not_called()
                    self.assertNotIn("--dev-providers-dir", args)

    def test_media_import_preserves_existing_data(self):
        shared = self.data / "media"
        shared.mkdir()
        options = self.data / "options.json"
        options.write_text(json.dumps({"musicbuddy_ref": "main"}))
        with (
            patch.object(startup, "DATA", self.data),
            patch.object(startup, "MEDIA", shared),
            patch.object(startup, "activate", return_value=True),
            patch.dict(os.environ, {}, clear=True),
            patch("os.execv") as execute,
        ):
            for version in (b"first", b"second"):
                (shared / startup.VIEW).write_bytes(version)
                startup.main()
                self.assertEqual((self.data / startup.VIEW).read_bytes(), b"first")
            self.assertEqual(execute.call_count, 2)
