#!/usr/bin/env bash
set -euo pipefail

addon_dir="$(jq -er '.path' <<< "$ADDON_UPDATE")"
old_version="$(jq -er '.old' <<< "$ADDON_UPDATE")"
image_tag="$(jq -er '.tag' <<< "$ADDON_UPDATE")"
[ "$old_version" != "$image_tag" ] || exit 0

# Check the latest branch version, not the possibly stale version in the
# prepare/build jobs. Other add-ons may commit while this one is building.
config="$addon_dir/config.yaml"
current="$(ruby -r yaml -e 'puts YAML.load_file(ARGV[0]).fetch("version")' "$config")"
if [ "$current" = "$image_tag" ]; then
  echo "$addon_dir: published version is already committed"
  exit 0
fi
if [ "$current" != "$old_version" ]; then
  echo "$addon_dir: version changed from $old_version to $current while building; refusing to overwrite it" >&2
  exit 1
fi
ruby -r yaml -e '
  path, version = ARGV
  body = File.read(path)
  abort "Expected exactly one version field in #{path}" unless body.scan(/^version: .*$/).length == 1
  updated = body.sub(/^version: .*$/, %Q(version: "#{version}"))
  abort "Invalid version" unless YAML.safe_load(updated).fetch("version") == version
  File.write(path, updated)
' "$config" "$image_tag"

git config user.name 'github-actions[bot]'
git config user.email '41898282+github-actions[bot]@users.noreply.github.com'
git add -- "$config"
git commit -m "chore: update $addon_dir" -m "- $addon_dir: $old_version -> $image_tag"

# Independent add-on jobs may finish together. Rebase on a concurrently
# published version commit (different config.yaml); same-file conflicts fail
# safely rather than overwriting another update. Never force-push.
for attempt in 1 2 3; do
  if git push origin "HEAD:$GITHUB_REF_NAME"; then
    exit 0
  fi
  if [ "$attempt" = 3 ]; then
    echo "$addon_dir: unable to push the version commit" >&2
    exit 1
  fi
  git pull --rebase origin "$GITHUB_REF_NAME"
done
