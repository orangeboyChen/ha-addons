#!/usr/bin/env bash
set -euo pipefail

checkout="${1:?A current branch checkout is required}"
addon_dir="$(jq -er '.path' <<< "$ADDON_UPDATE")"
old_version="$(jq -er '.old' <<< "$ADDON_UPDATE")"
image_tag="$(jq -er '.tag' <<< "$ADDON_UPDATE")"
current="$(ruby -r yaml -e 'puts YAML.load_file(ARGV[0]).fetch("version")' "$checkout/$addon_dir/config.yaml")"
if [ "$current" != "$old_version" ] && [ "$current" != "$image_tag" ]; then
  echo "$addon_dir: version changed from $old_version to $current while building; refusing stale publication" >&2
  exit 1
fi
