"""Refresh the community provider before handing control to the official MA server."""

import json
import logging
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
from pathlib import Path
from urllib.request import urlopen
from zipfile import BadZipFile, ZipFile

REPOSITORY = "orangeboyChen/ma-qqmusic-musicbuddy"
DOMAIN = "qqmusic_musicbuddy"
VIEW = "musicbuddy-view.zip"
LIMIT = 16 * 1024 * 1024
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
                view = DATA / VIEW
                shared = MEDIA / VIEW
                if not view.exists() and shared.is_file():
                    with tempfile.TemporaryDirectory(dir=DATA) as tmp:
                        copy = Path(tmp) / VIEW
                        shutil.copyfile(shared, copy)
                        copy.replace(view)
                if not view.exists():
                    LOG.warning(
                        "For the web console, place %s under /media or /data", VIEW
                    )
            else:
                LOG.warning("No usable MusicBuddy source. Continuing with MA only.")
    except Exception:
        LOG.exception("MusicBuddy preparation failed. Continuing to MA.")
    os.execv(args[0], args)


if __name__ == "__main__":
    if len(sys.argv) == 4 and sys.argv[1] == "download":
        download(sys.argv[2], Path(sys.argv[3]))
    else:
        main()
