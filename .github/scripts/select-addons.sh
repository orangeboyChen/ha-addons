#!/usr/bin/env bash
set -euo pipefail

# The registry is the only source of add-on paths. A manual run may select one
# exact path, but a typo must not silently turn the run into a no-op.
jq -ce --arg selected "${1:-}" '
  .addons
  | if type != "array" or length == 0 then error("No registered add-ons") else . end
  | if any(.[]; (.path | type != "string") or
      (.path | test("^[A-Za-z0-9_-]+$") | not))
    then error("Invalid add-on path") else . end
  | map(.path)
  | if length != (unique | length) then error("Duplicate add-on path") else . end
  | map(select($selected == "" or . == $selected))
  | if length == 0 then error("Unknown add-on: " + $selected) else {addon: .} end
' addons.json
