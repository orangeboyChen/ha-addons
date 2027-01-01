"""Refresh the community provider before handing control to the official MA server."""

import errno
import hashlib
import json
import logging
import os
import re
import shutil
import socket
import stat
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import urlopen
from zipfile import ZIP_DEFLATED, BadZipFile, ZipFile

REPOSITORY = "orangeboyChen/ma-qqmusic-musicbuddy"
DOMAIN = "qqmusic_musicbuddy"
VIEW = "musicbuddy-view.zip"
LIMIT = 16 * 1024 * 1024
ASSET_LIMIT = 4 * 1024 * 1024
DATA = Path("/data")
MEDIA = Path("/media")
PROVIDERS = Path("/tmp/musicbuddy-providers")
LOG = logging.getLogger("musicbuddy")


def download(ref: str, destination: Path) -> None:
    target = "refs/heads/main" if ref == "main" else ref
    url = f"https://codeload.github.com/{REPOSITORY}/zip/{target}"
    with urlopen(url, timeout=10) as response:
        source = response.read(LIMIT + 1)
    if len(source) > LIMIT:
        raise ValueError("Plugin download exceeds size limit")
    destination.write_bytes(source)


def unpack(archive: Path, providers: Path, ref: str) -> str:
    """Only materialize the provider subtree. Never execute the repository's tools."""
    folder = providers / DOMAIN
    folder.mkdir(parents=True)
    with ZipFile(archive) as bundle:
        revision = bundle.comment.decode("ascii")
        if not re.fullmatch("[0-9a-f]{40}", revision) or ref not in ("main", revision):
            raise ValueError("Unexpected plugin revision")
        size = 0
        for entry in bundle.infolist():
            parts = entry.filename.split("/")
            if len(parts) < 3 or parts[1] != DOMAIN or entry.is_dir():
                continue
            size += entry.file_size
            if (
                size > LIMIT
                or stat.S_ISLNK(entry.external_attr >> 16)
                or any(p in ("", ".", "..", "__pycache__") for p in parts[2:])
            ):
                raise ValueError("Invalid provider archive")
            file = folder.joinpath(*parts[2:])
            file.parent.mkdir(parents=True, exist_ok=True)
            with file.open("xb") as output:
                output.write(bundle.read(entry))
            if file.suffix == ".py":
                compile(file.read_bytes(), str(file), "exec")
    manifest = json.loads((folder / "manifest.json").read_bytes())
    if (
        not isinstance(manifest, dict)
        or manifest.get("domain") != DOMAIN
        or manifest.get("type") != "plugin"
    ):
        raise ValueError("Unexpected provider manifest")
    for name in ("__init__.py", "provider.py", "web/assets.json"):
        if not (folder / name).is_file():
            raise ValueError(f"Missing {name}")
    return revision


def activate(data: Path, providers: Path, ref: str) -> bool:
    """Keep the previous download available across container replacement."""
    if not re.fullmatch("main|[0-9a-f]{40}", ref):
        LOG.warning("Invalid MusicBuddy ref, starting MA without it")
        return False
    cache = data / f"musicbuddy-{ref}.zip"
    with tempfile.TemporaryDirectory(dir=data) as temp:
        incoming = Path(temp) / "incoming.zip"
        for source in (incoming, cache):
            try:
                if source == incoming:
                    subprocess.run(
                        [
                            sys.executable,
                            "-I",
                            "-B",
                            __file__,
                            "download",
                            ref,
                            str(source),
                        ],
                        timeout=25,
                        check=True,
                    )
                with tempfile.TemporaryDirectory(dir=providers.parent) as work:
                    staged = Path(work) / "providers"
                    revision = unpack(source, staged, ref)
                    if providers.exists():
                        shutil.rmtree(providers)
                    staged.rename(providers)
                if source == incoming:
                    incoming.replace(cache)
                LOG.info(
                    "MusicBuddy %s at %s",
                    "downloaded" if source == incoming else "cached",
                    revision,
                )
                return True
            except (
                OSError,
                subprocess.SubprocessError,
                BadZipFile,
                ValueError,
                SyntaxError,
                RuntimeError,
            ) as err:
                LOG.warning("Cannot load %s: %s", source.name, err)
    return False


ASSET_ROOT = "https://y.qq.com/n3/wk_v20/entry/"
REACT_ROOT = "https://y.qq.com/lib/commercial/h5/"
SKIN = "https://music-file6.y.qq.com/cosmetic/css/pc-css/skin_deep_default.css"


def fetch_asset(filename: str) -> bytes:
    """Fetch only the pinned UI assets from the provider's public CDN."""
    if filename == "skin_deep_default.css":
        url = SKIN
    elif filename.startswith(("react-", "react-dom-")) and filename.endswith(".min.js"):
        url = REACT_ROOT + filename
    else:
        url = ASSET_ROOT + filename
    with urlopen(url, timeout=10) as response:
        return response.read(ASSET_LIMIT + 1)


def verify_asset(name: str, content: bytes, expected: str) -> None:
    if len(content) > ASSET_LIMIT or hashlib.sha256(content).hexdigest() != expected:
        raise ValueError(f"Unexpected MusicBuddy asset: {name}")
    content.decode("utf-8")


def valid_view(path: Path, hashes: dict[str, str]) -> bool:
    if not path.is_file():
        return False
    try:
        with ZipFile(path) as archive:
            for name, digest in hashes.items():
                with archive.open(name) as file:
                    verify_asset(name, file.read(ASSET_LIMIT + 1), digest)
    except (BadZipFile, KeyError, OSError, RuntimeError, ValueError) as err:
        LOG.warning("Ignoring invalid %s: %s", path, err)
        return False
    return True


def is_view_network_unavailable(error: BaseException) -> bool:
    """Classify only transport failures, never HTTP, TLS verification or integrity errors."""
    if isinstance(error, HTTPError):
        return False
    reason = error.reason if isinstance(error, URLError) else error
    if isinstance(reason, socket.gaierror):
        return reason.errno == socket.EAI_AGAIN
    return isinstance(reason, (TimeoutError, ConnectionError)) or (
        isinstance(reason, OSError)
        and reason.errno in (errno.ETIMEDOUT, errno.ENETUNREACH, errno.EHOSTUNREACH)
    )


def fetch_view(manifest: Path, destination: Path) -> None:
    """Keep network requests outside MA and never distribute the web UI in an image."""
    hashes = json.loads(manifest.read_bytes())
    unavailable = None
    with ThreadPoolExecutor(max_workers=4) as workers:
        contents = {name: workers.submit(fetch_asset, name) for name in hashes}
        with ZipFile(destination, "w", compression=ZIP_DEFLATED) as bundle:
            for name, future in contents.items():
                try:
                    data = future.result()
                except OSError as error:
                    if not is_view_network_unavailable(error):
                        raise
                    unavailable = unavailable or error
                    continue
                # A reachable asset's integrity error must not be hidden by
                # an earlier network timeout from another asset.
                verify_asset(name, data, hashes[name])
                bundle.writestr(name, data)
            if unavailable is not None:
                raise unavailable


def prepare_view() -> None:
    """Check the cache, then an offline import, then fetch a fresh verified bundle."""
    manifest = PROVIDERS / DOMAIN / "web/assets.json"
    hashes = json.loads(manifest.read_bytes())
    if not isinstance(hashes, dict) or not 0 < len(hashes) <= 64:
        raise ValueError("Invalid MusicBuddy UI manifest")
    for name, digest in hashes.items():
        if not re.fullmatch(r"[A-Za-z0-9_.~-]+[.](?:js|css)", name) or not re.fullmatch(
            "[a-f0-9]{64}", digest
        ):
            raise ValueError("Invalid MusicBuddy UI asset entry")
    view = DATA / VIEW
    if valid_view(view, hashes):
        LOG.info("Using verified UI cache (%d assets)", len(hashes))
        return
    with tempfile.TemporaryDirectory(dir=DATA) as scratch:
        staged = Path(scratch) / VIEW
        shared = MEDIA / VIEW
        if shared.is_file() and shared.stat().st_size <= LIMIT:
            shutil.copyfile(shared, staged)
        if not valid_view(staged, hashes):
            LOG.info("Fetching %d QQ MusicBuddy UI assets", len(hashes))
            subprocess.run(
                [sys.executable, "-I", "-B", __file__, "view", str(manifest), str(staged)],
                # Allow the 17 current assets to finish five batches at the
                # 10-second socket timeout; still bound startup on an outage.
                timeout=60,
                check=True,
            )
            if not valid_view(staged, hashes):
                raise ValueError("Downloaded UI did not pass validation")
        staged.replace(view)
    LOG.info("Installed %d verified UI assets at %s", len(hashes), view)


def prepare_frontend() -> None:
    """Keep the trusted bridge in sync with the pinned provider downloaded at startup."""
    from music_assistant_frontend import where

    source = PROVIDERS / DOMAIN / "web"
    destination = where() / "assets" / "musicbuddy"
    destination.mkdir(parents=True, exist_ok=True)
    for name in ("connected.html", "bridge-host.js", "ZOD-LICENSE"):
        shutil.copyfile(source / name, destination / name)
    LOG.info("Installed MusicBuddy in-app bridge assets")


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="[MusicBuddy] %(message)s")
    args = [
        "/usr/local/bin/entrypoint.sh",
        "--data-dir",
        "/data",
        "--cache-dir",
        "/data/.cache",
        *sys.argv[1:],
    ]
    try:
        options_path = DATA / "options.json"
        options = json.loads(options_path.read_bytes()) if options_path.exists() else {}
        ref = os.getenv("MUSICBUDDY_REF") or options.get("musicbuddy_ref") or "main"
        if (
            not options.get("safe_mode")
            and "--safe-mode" not in args
            and ref != "off"
            and not os.environ.get("MASS_SAFE_MODE")
        ):
            if activate(DATA, PROVIDERS, ref):
                # The same external-provider interface used by the official HA dev app.
                os.environ["PYTHONDEVMODE"] = "1"
                args.extend(["--dev-providers-dir", str(PROVIDERS)])
                try:
                    prepare_frontend()
                    prepare_view()
                except Exception:
                    LOG.exception("MusicBuddy UI unavailable. MA will start and retry on restart.")
            else:
                LOG.warning("No usable MusicBuddy source. Continuing with MA only.")
    except Exception:
        LOG.exception("MusicBuddy preparation failed. Continuing to MA.")
    os.execv(args[0], args)


if __name__ == "__main__":
    if len(sys.argv) == 4 and sys.argv[1] == "download":
        download(sys.argv[2], Path(sys.argv[3]))
    elif len(sys.argv) == 4 and sys.argv[1] == "view":
        try:
            fetch_view(Path(sys.argv[2]), Path(sys.argv[3]))
        except OSError as error:
            if not is_view_network_unavailable(error):
                raise
            # Keep the launcher's existing retry/fallback behavior and tell
            # diagnostics why the verified archive could not be installed.
            print(f"MusicBuddy UI CDN transport unavailable: {error}", file=sys.stderr)
            raise SystemExit(75) from error
    else:
        main()
