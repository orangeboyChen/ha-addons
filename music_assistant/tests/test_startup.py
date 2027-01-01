import errno
import hashlib
import io
import json
import os
import socket
import ssl
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError, URLError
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
                patch.object(startup, "prepare_view") as prepare,
                patch.object(startup, "prepare_frontend") as frontend,
                patch.object(startup, "activate", return_value=True) as refresh,
                patch.dict(os.environ, {}, clear=True),
                patch("os.execv") as execute,
            ):
                startup.main()
                args = execute.call_args.args[1]
                self.assertIn("/data", args)
                if options.get("musicbuddy_ref") == SHA:
                    prepare.assert_called_once_with()
                    frontend.assert_called_once_with()
                    refresh.assert_called_once_with(self.data, startup.PROVIDERS, SHA)
                    self.assertIn("--dev-providers-dir", args)
                    self.assertEqual(os.environ["PYTHONDEVMODE"], "1")
                else:
                    prepare.assert_not_called()
                    frontend.assert_not_called()
                    refresh.assert_not_called()
                    self.assertNotIn("--dev-providers-dir", args)

    def test_frontend_assets_match_the_downloaded_plugin(self):
        source = self.providers / startup.DOMAIN / "web"
        source.mkdir(parents=True)
        frontend = self.data / "frontend"
        for name in ("connected.html", "bridge-host.js", "ZOD-LICENSE"):
            (source / name).write_text("pinned-" + name)
        (source / "frame.html").write_text("untrusted QQ view")
        with (
            patch.object(startup, "PROVIDERS", self.providers),
            patch.dict("sys.modules", {"music_assistant_frontend": types.SimpleNamespace(where=lambda: frontend)}),
        ):
            startup.prepare_frontend()
        assets = frontend / "assets" / "musicbuddy"
        self.assertEqual({p.name for p in assets.iterdir()}, {"connected.html", "bridge-host.js", "ZOD-LICENSE"})
        self.assertEqual((assets / "bridge-host.js").read_text(), "pinned-bridge-host.js")

    def setup_view(self):
        shared = self.data / "media"
        shared.mkdir()
        folder = self.providers / startup.DOMAIN / "web"
        folder.mkdir(parents=True)
        hashes = {"home.js": hashlib.sha256(b"test").hexdigest()}
        manifest = folder / "assets.json"
        manifest.write_text(json.dumps(hashes))
        self.enterContext(patch.object(startup, "PROVIDERS", self.providers))
        self.enterContext(patch.object(startup, "DATA", self.data))
        self.enterContext(patch.object(startup, "MEDIA", shared))
        return manifest

    def test_download_once_and_repair_invalid_cache(self):
        manifest = self.setup_view()

        def run(args, **kwargs):
            self.assertEqual(args[-3:-1], ["view", str(manifest)])
            startup.fetch_view(manifest, Path(args[-1]))

        with (
            patch("startup.fetch_asset", return_value=b"test") as get,
            patch("startup.subprocess.run", side_effect=run) as install,
        ):
            startup.prepare_view()
            startup.prepare_view()
            get.assert_called_once_with("home.js")
            self.assertEqual(install.call_count, 1)
            view = self.data / startup.VIEW
            view.write_bytes(b"truncated")
            startup.prepare_view()
            self.assertEqual(install.call_count, 2)
            with ZipFile(view) as archive:
                self.assertEqual(archive.read("home.js"), b"test")

    def test_offline_media_import_and_existing_cache(self):
        self.setup_view()
        view = self.data / startup.VIEW
        shared = startup.MEDIA / startup.VIEW
        view.write_bytes(b"corrupt")
        with ZipFile(shared, "w") as bundle:
            bundle.writestr("home.js", b"test")
        with patch("startup.subprocess.run") as download:
            startup.prepare_view()
            self.assertEqual(view.read_bytes(), shared.read_bytes())
            shared.write_bytes(b"broken")
            startup.prepare_view()
            download.assert_not_called()

    def test_mismatched_asset_does_not_overwrite_previous_version(self):
        manifest = self.setup_view()
        view = self.data / startup.VIEW
        view.write_bytes(b"previous version")
        with patch("startup.fetch_asset", return_value=b"new"), self.assertRaises(ValueError):
            startup.fetch_view(manifest, self.data / "staged.zip")
        with patch("startup.subprocess.run"), self.assertRaises(ValueError):
            startup.prepare_view()
        self.assertEqual(view.read_bytes(), b"previous version")

    def test_ui_timeout_keeps_server_and_provider_enabled(self):
        self.setup_view()
        with (
            patch("startup.activate", return_value=True),
            patch("startup.subprocess.run", side_effect=TimeoutError("offline")),
            patch.dict(os.environ, {}, clear=True),
            patch("os.execv") as execute,
            self.assertLogs("musicbuddy", level="ERROR"),
        ):
            startup.main()
        self.assertIn("--dev-providers-dir", execute.call_args.args[1])
        self.assertFalse((self.data / startup.VIEW).exists())

    def test_only_network_transport_errors_allow_cdn_fallback(self):
        for error in (
            TimeoutError("TLS handshake timed out"),
            URLError(TimeoutError("TLS handshake timed out")),
            URLError(socket.gaierror(socket.EAI_AGAIN, "temporary DNS failure")),
            ConnectionResetError(errno.ECONNRESET, "connection reset"),
            OSError(errno.ENETUNREACH, "network unavailable"),
        ):
            with self.subTest(error=error):
                self.assertTrue(startup.is_view_network_unavailable(error))
        for error in (
            HTTPError("https://example.test", 403, "forbidden", {}, None),
            URLError(ssl.SSLCertVerificationError(1, "invalid certificate")),
            URLError("unclassified error"),
            socket.gaierror(socket.EAI_NONAME, "host not found"),
            ValueError("Unexpected MusicBuddy asset"),
            OSError("unexpected file error"),
        ):
            with self.subTest(error=error):
                self.assertFalse(startup.is_view_network_unavailable(error))

    def test_timeout_cannot_mask_other_assets_http_or_integrity_error(self):
        manifest = self.setup_view()
        manifest.write_text(json.dumps({
            "timeout.js": hashlib.sha256(b"expected").hexdigest(),
            "other.js": hashlib.sha256(b"expected").hexdigest(),
        }))
        for other in (b"tampered", HTTPError("https://example.test", 403, "forbidden", {}, None)):
            def fetch(name):
                if name == "timeout.js":
                    raise URLError(TimeoutError("offline"))
                if isinstance(other, Exception):
                    raise other
                return other
            with patch("startup.fetch_asset", side_effect=fetch):
                with self.assertRaises(ValueError if isinstance(other, bytes) else HTTPError):
                    startup.fetch_view(manifest, self.data / "staged.zip")

    def test_invalid_asset_names_fail_before_fetch(self):
        manifest = self.setup_view()
        manifest.write_text(json.dumps({"../escape.js": "b" * 64}))
        with patch("startup.subprocess.run") as fetch, self.assertRaises(ValueError):
            startup.prepare_view()
        fetch.assert_not_called()
