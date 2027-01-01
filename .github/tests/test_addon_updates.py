"""Offline regression tests for independent update planning and version commits."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = ROOT / ".github" / "scripts"


class UpdatePlanningTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        registry = ROOT / "addons.json"
        shutil.copyfile(registry, self.root / "addons.json")
        for addon in ("ddns-go", "music_assistant"):
            (self.root / addon).mkdir()
            for name in ("config.yaml", "Dockerfile"):
                shutil.copyfile(ROOT / addon / name, self.root / addon / name)

        bin_dir = self.root / "bin"
        bin_dir.mkdir()
        curl = bin_dir / "curl"
        curl.write_text(
            """#!/usr/bin/env bash
set -euo pipefail
url="${@: -1}"
case "$url" in
  https://api.github.com/repos/*/releases/latest)
    printf '{"tag_name":"%s"}\\n' "$MOCK_RELEASE_TAG"
    ;;
  https://ghcr.io/token\\?*)
    printf '{"token":"synthetic"}\\n'
    ;;
  https://ghcr.io/v2/*/manifests/*)
    if [ -n "${MOCK_REGISTRY_STATUS:-}" ]; then
      printf '%s' "$MOCK_REGISTRY_STATUS"
    elif [ "${url##*/}" = "$MOCK_IMAGE_TAG" ]; then
      printf 200
    else
      printf 404
    fi
    ;;
  *)
    echo "Unexpected curl call: $url" >&2
    exit 2
    ;;
esac
"""
        )
        docker = bin_dir / "docker"
        docker.write_text(
            """#!/usr/bin/env bash
set -euo pipefail
[[ "$1 $2 $3" = "buildx imagetools inspect" ]]
[[ "${MOCK_TARGET_EXISTS:-true}" = true ]]
"""
        )
        for executable in (curl, docker):
            executable.chmod(0o755)

        self.env = {
            **os.environ,
            "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}",
            "GH_TOKEN": "synthetic",
            "GITHUB_REPOSITORY_OWNER": "orangeboyChen",
            "GITHUB_OUTPUT": str(self.root / "output"),
            "MOCK_TARGET_EXISTS": "true",
            "MOCK_RELEASE_TAG": "v7.0.10",
            "MOCK_IMAGE_TAG": "v7.0.10",
            "FORCE_BUILD": "false",
        }

    def run_script(self, name, *args, check=True, **env):
        return subprocess.run(
            ["bash", str(SCRIPTS / name), *args],
            cwd=self.root,
            env={**self.env, **env},
            check=check,
            capture_output=True,
            text=True,
        )

    def plan(self, addon, **env):
        output = self.root / "output"
        output.unlink(missing_ok=True)
        self.run_script("prepare-addon.sh", addon, **env)
        return dict(line.split("=", 1) for line in output.read_text().splitlines())

    def test_single_parent_workflow_selects_both_registered_apps(self):
        default = json.loads(self.run_script("select-addons.sh").stdout)
        self.assertEqual(default, {"addon": ["ddns-go", "music_assistant"]})
        for addon in default["addon"]:
            self.assertEqual(
                json.loads(self.run_script("select-addons.sh", addon).stdout),
                {"addon": [addon]},
            )
        self.assertNotEqual(
            self.run_script("select-addons.sh", "missing", check=False).returncode,
            0,
        )

    def test_duplicate_registry_entry_is_rejected(self):
        path = self.root / "addons.json"
        registry = json.loads(path.read_text())
        registry["addons"].append(registry["addons"][0])
        path.write_text(json.dumps(registry))
        self.assertNotEqual(
            self.run_script("select-addons.sh", check=False).returncode, 0
        )

    def test_ddns_go_current_does_not_rebuild(self):
        self.assertEqual(self.plan("ddns-go")["has_update"], "false")

    def test_music_assistant_current_does_not_rebuild(self):
        plan = self.plan(
            "music_assistant", MOCK_RELEASE_TAG="2.11.3", MOCK_IMAGE_TAG="2.11.3"
        )
        self.assertEqual(plan["has_update"], "false")
        self.assertEqual(json.loads(plan["builds"]), {"include": []})

    def test_music_assistant_missing_image_or_force_rebuild(self):
        for overrides in (
            {"MOCK_TARGET_EXISTS": "false"},
            {"FORCE_BUILD": "true"},
        ):
            with self.subTest(overrides=overrides):
                plan = self.plan(
                    "music_assistant",
                    MOCK_RELEASE_TAG="2.11.3",
                    MOCK_IMAGE_TAG="2.11.3",
                    **overrides,
                )
                self.assertEqual(plan["has_update"], "true")
                update = json.loads(plan["update"])
                self.assertEqual(update["old"], update["tag"])
                self.assertEqual(update["path"], "music_assistant")
                builds = json.loads(plan["builds"])["include"]
                self.assertEqual(
                    {(build["architecture"], build["runner"]) for build in builds},
                    {
                        ("amd64", "ubuntu-24.04"),
                        ("arm64", "ubuntu-24.04-arm"),
                    },
                )

    def test_each_addon_selects_own_upstream_version_and_architectures(self):
        ddns = self.plan(
            "ddns-go", MOCK_RELEASE_TAG="v7.0.11", MOCK_IMAGE_TAG="v7.0.11"
        )
        ma = self.plan(
            "music_assistant", MOCK_RELEASE_TAG="v2.11.4", MOCK_IMAGE_TAG="2.11.4"
        )
        self.assertEqual(ddns["has_update"], ma["has_update"], "true")
        self.assertEqual(json.loads(ddns["update"])["tag"], "v7.0.11")
        self.assertEqual(json.loads(ma["update"])["tag"], "2.11.4")
        self.assertEqual(json.loads(ma["update"])["release"], "v2.11.4")
        for plan, path in ((ddns, "ddns-go"), (ma, "music_assistant")):
            builds = json.loads(plan["builds"])["include"]
            self.assertEqual(len(builds), 2)
            self.assertTrue(all(item["path"] == path for item in builds))

    def test_publication_checks_current_branch_version(self):
        update = json.loads(
            self.plan("music_assistant", MOCK_RELEASE_TAG="2.11.4", MOCK_IMAGE_TAG="2.11.4")["update"]
        )
        env = {"ADDON_UPDATE": json.dumps(update)}
        # A current branch at the planned old or new version is safe.
        self.run_script("check-addon-version.sh", ".", **env)
        config = self.root / "music_assistant" / "config.yaml"
        current = config.read_text()
        config.write_text(current.replace('version: "2.11.3"', 'version: "2.11.4"'))
        self.run_script("check-addon-version.sh", ".", **env)
        config.write_text(current.replace('version: "2.11.3"', 'version: "2.11.5"'))
        result = self.run_script("check-addon-version.sh", ".", check=False, **env)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("refusing stale publication", result.stderr)

    def test_missing_upstream_tag_waits_but_registry_error_fails(self):
        waiting = self.plan("music_assistant", MOCK_REGISTRY_STATUS="404")
        self.assertEqual(waiting["has_update"], "false")
        failed = self.run_script(
            "prepare-addon.sh", "music_assistant", MOCK_REGISTRY_STATUS="503", check=False
        )
        self.assertNotEqual(failed.returncode, 0)
        self.assertIn("HTTP 503", failed.stderr)
        # A different add-on's planning remains valid.
        self.assertEqual(self.plan("ddns-go")["has_update"], "false")


class VersionCommitTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.remote = self.root / "remote.git"
        self.git(self.root, "init", "--bare", "--initial-branch=main", str(self.remote))
        seed = self.root / "seed"
        self.git(self.root, "clone", str(self.remote), str(seed))
        self.git(seed, "config", "user.name", "Synthetic test")
        self.git(seed, "config", "user.email", "test@example.test")
        for name, version in (("ddns-go", "v7.0.10"), ("music_assistant", "2.11.3")):
            (seed / name).mkdir()
            (seed / name / "config.yaml").write_text(f'name: Example\nversion: "{version}"\n')
        self.git(seed, "add", ".")
        self.git(seed, "commit", "-m", "test: seed")
        self.git(seed, "push", "origin", "main")
        # Two jobs started from the same commit. The second push must rebase
        # the first one's independent version update, not overwrite it.
        self.first = self.root / "first"
        self.second = self.root / "second"
        self.git(self.root, "clone", str(self.remote), str(self.first))
        self.git(self.root, "clone", str(self.remote), str(self.second))

    def git(self, cwd, *args):
        return subprocess.run(
            ["git", *args], cwd=cwd, check=True, capture_output=True, text=True
        ).stdout.strip()

    def commit(self, cwd, addon, old, tag, check=True):
        return subprocess.run(
            ["bash", str(SCRIPTS / "commit-addon.sh")],
            cwd=cwd,
            env={
                **os.environ,
                "ADDON_UPDATE": json.dumps({"path": addon, "old": old, "tag": tag}),
                "GITHUB_REF_NAME": "main",
            },
            text=True,
            capture_output=True,
            check=check,
        )

    def test_concurrent_version_commits_preserve_both_updates(self):
        self.commit(self.first, "ddns-go", "v7.0.10", "v7.0.11")
        self.commit(self.second, "music_assistant", "2.11.3", "2.11.4")
        self.git(self.first, "pull", "--ff-only", "origin", "main")
        self.assertIn('version: "v7.0.11"', (self.first / "ddns-go/config.yaml").read_text())
        self.assertIn('version: "2.11.4"', (self.first / "music_assistant/config.yaml").read_text())
        self.assertEqual(self.git(self.first, "rev-list", "--count", "HEAD"), "3")

    def test_preserves_changed_version_and_avoids_noop_commit(self):
        before = self.git(self.first, "rev-parse", "HEAD")
        self.commit(self.first, "ddns-go", "v7.0.10", "v7.0.10")
        changed = self.commit(
            self.first, "ddns-go", "v7.0.9", "v7.0.11", check=False
        )
        self.assertNotEqual(changed.returncode, 0)
        self.assertIn("refusing to overwrite", changed.stderr)
        self.assertEqual(before, self.git(self.first, "rev-parse", "HEAD"))


if __name__ == "__main__":
    unittest.main()
