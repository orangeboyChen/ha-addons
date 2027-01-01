#!/usr/bin/env bash
set -euo pipefail

addon_dir="${1:?An add-on path is required}"
force_build="${FORCE_BUILD:-false}"
registry_file=addons.json

entry="$(jq -ce --arg path "$addon_dir" '
  [.addons[] | select(.path == $path)]
  | if length == 1 then .[0] else error("Unknown or duplicate add-on: " + $path) end
' "$registry_file")"
release_repository="$(jq -er '.release_repository | select(type == "string" and test("^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$"))' <<< "$entry")"
config="$addon_dir/config.yaml"
test -f "$config"

# The final Dockerfile stage is the upstream runtime image for derived apps.
# A direct-image app uses the image declared in config.yaml.
upstream_image="$(ruby -r yaml -e '
  config_path = ARGV.fetch(0)
  config = YAML.load_file(config_path)
  dockerfile = File.join(File.dirname(config_path), "Dockerfile")
  line = File.readlines(dockerfile).reverse.find { |candidate|
    candidate.match?(/\AFROM\s+(?:--\S+\s+)*(\S+)/i)
  } if File.file?(dockerfile)
  line ||= "FROM #{config.fetch("image")}"
  image = line.match(/\AFROM\s+(?:--\S+\s+)*(\S+)/i)[1]
  puts image.sub(/:\$\{[^}]+\}\z/, "")
' "$config")"
target_image="$(ruby -r yaml -e 'puts YAML.load_file(ARGV[0]).fetch("image")' "$config")"
architectures="$(ruby -r yaml -r json -e 'puts JSON.generate(YAML.load_file(ARGV[0]).fetch("arch"))' "$config")"
current="$(ruby -r yaml -e 'puts YAML.load_file(ARGV[0]).fetch("version")' "$config")"

derived=false
if [ -f "$addon_dir/Dockerfile" ]; then
  derived=true
  image_owner="$(printf '%s' "${GITHUB_REPOSITORY_OWNER}" | tr '[:upper:]' '[:lower:]')"
  expected_target_image="ghcr.io/$image_owner/ha-addons-${addon_dir##*/}"
  if [ "$target_image" != "$expected_target_image" ]; then
    echo "$addon_dir: image must be $expected_target_image, got $target_image" >&2
    exit 1
  fi
fi

case "$upstream_image" in
  ghcr.io/*)
    registry=ghcr
    image_name="${upstream_image#ghcr.io/}"
    ;;
  *)
    registry=dockerhub
    image_name="$upstream_image"
    ;;
esac

release_tag="$(curl --fail --silent --show-error --max-time 20 \
  -H 'Accept: application/vnd.github+json' \
  -H "Authorization: Bearer ${GH_TOKEN}" \
  "https://api.github.com/repos/$release_repository/releases/latest" \
  | jq -er '.tag_name | select(type == "string" and length > 0)')"
candidates=("$release_tag")
case "$release_tag" in
  v*) candidates+=("${release_tag#v}") ;;
  *) candidates+=("v$release_tag") ;;
esac
image_tag=""
for candidate in "${candidates[@]}"; do
  # Only OCI image tag syntax is valid; do not interpolate arbitrary release
  # names into registry requests.
  [[ "$candidate" =~ ^[A-Za-z0-9_][A-Za-z0-9_.-]{0,127}$ ]] || continue
  case "$registry" in
    dockerhub)
      status="$(curl --silent --show-error --max-time 20 -o /dev/null -w '%{http_code}' \
        "https://registry.hub.docker.com/v2/repositories/$image_name/tags/$candidate")"
      ;;
    ghcr)
      token="$(curl --fail --silent --show-error --max-time 20 \
        "https://ghcr.io/token?service=ghcr.io&scope=repository:$image_name:pull" | jq -er '.token | select(type == "string" and length > 0)')"
      status="$(curl --silent --show-error --max-time 20 -o /dev/null -w '%{http_code}' \
        -H "Authorization: Bearer $token" \
        -H 'Accept: application/vnd.oci.image.index.v1+json, application/vnd.oci.image.manifest.v1+json, application/vnd.docker.distribution.manifest.list.v2+json, application/vnd.docker.distribution.manifest.v2+json' \
        "https://ghcr.io/v2/$image_name/manifests/$candidate")"
      ;;
  esac
  case "$status" in
    200)
      image_tag="$candidate"
      break
      ;;
    404) ;;
    *)
      echo "$addon_dir: registry returned HTTP $status for $candidate" >&2
      exit 1
      ;;
  esac
done

no_update() {
  {
    echo 'has_update=false'
    echo 'update={}'
    echo 'builds={"include":[]}'
  } >> "$GITHUB_OUTPUT"
}
if [ -z "$image_tag" ]; then
  echo "$addon_dir: release $release_tag has no matching upstream image yet"
  no_update
  exit 0
fi

if [ "$image_tag" = "$current" ] && [ "$force_build" != true ] && \
  docker buildx imagetools inspect "$target_image:$image_tag" >/dev/null 2>&1; then
  echo "$addon_dir: $current is already current"
  no_update
  exit 0
fi
if [ "$image_tag" = "$current" ] && [ "$derived" != true ]; then
  if [ "$force_build" = true ]; then
    echo "$addon_dir: no Dockerfile, cannot force-build the direct upstream image"
    no_update
    exit 0
  fi
  echo "$addon_dir: target image $target_image:$image_tag is missing and no Dockerfile is available" >&2
  exit 1
fi

update="$(jq -cn --arg path "$addon_dir" --arg old "$current" --arg tag "$image_tag" \
  --arg release "$release_tag" --argjson derived "$derived" --argjson arch "$architectures" \
  '{path:$path,old:$old,tag:$tag,release:$release,derived:$derived,arch:$arch}')"
builds="$(jq -c '
  . as $addon
  | if .derived then [ .arch[]
      | if . == "amd64" then $addon + {architecture:"amd64",runner:"ubuntu-24.04"}
        elif . == "aarch64" then $addon + {architecture:"arm64",runner:"ubuntu-24.04-arm"}
        else error("No native GitHub runner is configured for Home Assistant architecture: " + .)
        end ]
    else [$addon + {architecture:null,runner:"ubuntu-24.04"}] end
  | if length == 0 then error("No configured architecture") else {include:.} end
' <<< "$update")"
{
  echo 'has_update=true'
  echo "update=$update"
  echo "builds=$builds"
} >> "$GITHUB_OUTPUT"
if [ "$image_tag" != "$current" ]; then
  echo "$addon_dir: update $current -> $image_tag (release $release_tag)"
elif [ "$force_build" = true ]; then
  echo "$addon_dir: rebuilding $image_tag (release $release_tag)"
else
  echo "$addon_dir: target image $target_image:$image_tag is missing"
fi
