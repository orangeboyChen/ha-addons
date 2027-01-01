"""Test the installed renderer with an isolated offline fixture and, when reachable, real assets.

This script runs inside the actual smoke container. It never replaces production
assets, trust hashes, the provider's actual manifest, or the served frontend.
"""

import hashlib
import json
import os
import shutil
import sys
import tempfile
import time
from pathlib import Path
from zipfile import ZipFile


def verify_offline(startup, viewer):
    """Exercise actual offline preparation, valid and corrupt ZIPs, and the actual renderer."""
    original = startup.DATA, startup.MEDIA, startup.PROVIDERS, viewer.WEB_DIR
    with tempfile.TemporaryDirectory() as temporary:
        root = Path(temporary)
        data, media, providers = root / "data", root / "media", root / "providers"
        web = providers / startup.DOMAIN / "web"
        for directory in (data, media, web):
            directory.mkdir(parents=True)
        for name in ("frame.html", "bridge-frame.js"):
            shutil.copyfile(viewer.WEB_DIR / name, web / name)
        assets = {
            "runtime.smoke.bundle.js": b"window.__musicbuddySmoke = 'verified-fixture';",
            "smoke.css": b".musicbuddy-smoke { color: red; }",
        }
        hashes = {name: hashlib.sha256(body).hexdigest() for name, body in assets.items()}
        (web / "assets.json").write_text(json.dumps(hashes))
        bundle = media / startup.VIEW
        with ZipFile(bundle, "w") as archive:
            for name, body in assets.items():
                archive.writestr(name, body)
        try:
            # Scope the real provider/launcher functions to the synthetic
            # directory in this separate process; nothing served is changed.
            startup.DATA, startup.MEDIA, startup.PROVIDERS = data, media, providers
            viewer.WEB_DIR = web
            startup.prepare_view()
            assert startup.valid_view(data / startup.VIEW, hashes), "Offline import not verified"
            frame = viewer.render_frame(data)
            assert "musicbuddy:runtime" in frame
            assert "verified-fixture" in frame and ".musicbuddy-smoke" in frame

            with ZipFile(data / startup.VIEW, "w") as archive:
                for name, body in assets.items():
                    archive.writestr(name, body + b" tampered")
            assert not startup.valid_view(data / startup.VIEW, hashes), "Tampered assets accepted"
            try:
                viewer.render_frame(data)
            except ValueError:
                pass
            else:
                raise AssertionError("Renderer accepted a tampered archive")
        finally:
            startup.DATA, startup.MEDIA, startup.PROVIDERS, viewer.WEB_DIR = original
    print("MusicBuddy offline import, actual renderer and integrity rejection passed.")


def verify_live(startup, viewer, attempts=2):
    """True only for actual original assets and actual rendering; False only for transport failure."""
    manifest = startup.PROVIDERS / startup.DOMAIN / "web/assets.json"
    hashes = json.loads(manifest.read_bytes())
    view = startup.DATA / startup.VIEW
    if view.exists():
        assert startup.valid_view(view, hashes), "Invalid archive installed by launcher"
        assert "musicbuddy:runtime" in viewer.render_frame(startup.DATA)
        return True

    # The startup contract allows MA to start when the CDN is unavailable.
    # Retry with the exact original manifest, strict hash checks and real
    # renderer, using a temporary archive that is never installed or shipped.
    for attempt in range(attempts):
        with tempfile.TemporaryDirectory() as work:
            storage = Path(work)
            archive = storage / startup.VIEW
            try:
                startup.fetch_view(manifest, archive)
            except OSError as error:
                if not startup.is_view_network_unavailable(error):
                    raise
                print(f"MusicBuddy live CDN transport unavailable ({attempt + 1}/{attempts}): {error}", file=sys.stderr)
            else:
                assert startup.valid_view(archive, hashes), "Live view did not match original manifest"
                assert "musicbuddy:runtime" in viewer.render_frame(storage)
                return True
        if attempt + 1 < attempts:
            time.sleep(3)
    return False


def finish_live_check(verified, initial_network_unavailable, strict):
    if verified:
        print("MusicBuddy original CDN UI and actual renderer passed.")
        return

    # A fallback is legitimate only when the real startup encountered a
    # classified transport failure and MA came up with the registered provider.
    # An initial HTTP/certificate/hash/other failure cannot be waived by a later
    # timeout, and a manual online check requires the real assets.
    if not initial_network_unavailable:
        raise RuntimeError("Live UI was not verified and startup did not confirm a transport fallback")
    if strict:
        raise RuntimeError("Strict live MusicBuddy UI check: CDN transport unavailable")
    print("::warning title=MusicBuddy online check unverified::CDN transport unavailable; offline import/render/integrity and actual startup fallback passed.")


def main():
    sys.path.insert(0, "/opt/musicbuddy")
    sys.path.insert(0, "/tmp/musicbuddy-providers")
    import startup
    from qqmusic_musicbuddy import view

    verify_offline(startup, view)
    finish_live_check(
        verify_live(startup, view),
        os.getenv("MUSICBUDDY_INITIAL_NETWORK_UNAVAILABLE") == "true",
        os.getenv("MUSICBUDDY_REQUIRE_LIVE_VIEW") == "true",
    )


if __name__ == "__main__":
    main()
