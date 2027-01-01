#!/usr/bin/env bash
set -euo pipefail

# Boot the exact entrypoint with fresh storage and no personal credentials.
id=$(docker run -d -e MUSICBUDDY_REF="${MUSICBUDDY_SMOKE_REF:-main}" "$1" --log-level verbose)
cleanup() {
  local status=$?
  if [ "$status" -ne 0 ]; then
    # A fresh smoke container has no personal credentials. Preserve the
    # actual launcher/download failure before the container is removed.
    docker logs "$id" >&2 || true
  fi
  docker rm -fv "$id" >/dev/null || true
  return "$status"
}
trap cleanup EXIT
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
    # Require actual provider registration and startup fallback. Only the
    # launcher can classify its own download as an unavailable transport.
    startup_log="$(docker logs "$id" 2>&1)"
    initial_network_unavailable=false
    if grep -Fq 'MusicBuddy UI CDN transport unavailable:' <<< "$startup_log" &&
      grep -Fq 'MusicBuddy UI unavailable. MA will start and retry on restart.' <<< "$startup_log"; then
      initial_network_unavailable=true
    fi
    script_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
    docker exec -i \
      -e MUSICBUDDY_INITIAL_NETWORK_UNAVAILABLE="$initial_network_unavailable" \
      -e MUSICBUDDY_REQUIRE_LIVE_VIEW="${MUSICBUDDY_REQUIRE_LIVE_VIEW:-false}" \
      "$id" /app/venv/bin/python -I -B - < "$script_dir/verify_view.py"
    docker exec "$id" python -c '
from music_assistant_frontend import where
from urllib.request import urlopen
root = where()
assert (root / "assets/musicbuddy/connected.html").is_file()
assert (root / "assets/musicbuddy/bridge-host.js").is_file()
with urlopen("http://127.0.0.1:8095/assets/musicbuddy/connected.html", timeout=10) as response:
    assert response.status == 200
    assert b"id=\"original\"" in response.read()
    assert "sandbox" not in response.headers.get("Content-Security-Policy", "")
assert any("/qqmusic-musicbuddy" in file.read_text(errors="replace") for file in (root / "assets").glob("*.js")), "Missing in-app MusicBuddy route"
'
    echo "MA registered MusicBuddy and includes the in-app frontend route."
    exit 0
  fi
  [[ "$(docker inspect --format '{{.State.Running}}' "$id")" == true ]] || break
  sleep 2
done
docker logs "$id" 2>&1 | grep -Ei 'musicbuddy|community_catalog|error|not loading' | tail -20
exit 1
