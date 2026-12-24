#!/usr/bin/env bash
set -euo pipefail

# Boot the exact entrypoint with fresh storage and no personal credentials.
id=$(docker run -d "$1" --log-level verbose)
trap 'docker rm -fv "$id" >/dev/null' EXIT
for attempt in {1..60}; do
  if docker exec "$id" python -c '
import json
from pathlib import Path
folder = Path("/tmp/musicbuddy-providers/qqmusic_musicbuddy")
log = Path("/data/musicassistant.log")
if not folder.exists() or not log.exists():
    raise SystemExit(1)
name = json.loads((folder / "manifest.json").read_text())["name"]
raise SystemExit(0 if ("Loaded manifest for provider " + name) in log.read_text(errors="replace") else 1)
'; then
    docker exec "$id" python -c 'import sys; sys.path.insert(0,"/tmp/musicbuddy-providers"); import qqmusic_musicbuddy.provider'
    # Render through the installed plugin so an absent or stale ZIP cannot pass silently.
    docker exec "$id" python -c '
import sys
from pathlib import Path
sys.path.insert(0, "/tmp/musicbuddy-providers")
from qqmusic_musicbuddy.view import render_frame
assert "musicbuddy:runtime" in render_frame(Path("/data"))
'
    echo "MA registered MusicBuddy and the plugin imports successfully."
    exit 0
  fi
  [[ "$(docker inspect --format '{{.State.Running}}' "$id")" == true ]] || break
  sleep 2
done
docker logs "$id" 2>&1 | grep -Ei 'musicbuddy|community_catalog|error|not loading' | tail -20
exit 1
