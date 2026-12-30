#!/usr/bin/env bash
set -euo pipefail

image="${1:?ddns-go image is required}"
data="$(mktemp -d)"
network=""
container=""
cleanup() {
  if [[ -n "$container" ]]; then docker rm -f "$container" >/dev/null; fi
  if [[ -n "$network" ]]; then docker network rm "$network" >/dev/null; fi
  rm -rf -- "$data"
}
trap cleanup EXIT

printf '{"frequency":300,"pwd":""}\n' > "$data/options.json"
network="$(docker network create --internal --subnet 172.30.32.0/24 --gateway 172.30.32.1 "ddns-ingress-smoke-$$")"
container="$(docker run -d --network "$network" --ip 172.30.32.10 \
  --mount "type=bind,source=$data,target=/data" "$image")"

# Reuse the image's BusyBox and jq as clients on the isolated test network.
docker run --rm --network "$network" --ip 172.30.32.2 --entrypoint /bin/sh "$image" -euc '
  url=http://172.30.32.10:9876
  for attempt in $(seq 1 15); do
    if wget -T 3 -Y off -S -O /dev/null "$url/" 2>/tmp/ingress-response; then
      break
    fi
    sleep 1
  done
  status="$(awk "/HTTP\// {print \$2; exit}" /tmp/ingress-response)"
  test "$status" = 200
  wget -T 5 -Y off -qO- --post-data "{\"NotAllowWanAccess\":true}" "$url/save" |
    jq -e ".result == \"ok\"" >/dev/null
  echo "Supervisor can open the UI and save settings"
'

docker run --rm --network "$network" --ip 172.30.32.20 --entrypoint /bin/sh "$image" -euc '
  url=http://172.30.32.10:9876
  assert_login() {
    wget -T 3 -Y off -S -O /dev/null \
      --header "X-Ingress-Path: /test" --header "X-Forwarded-For: 172.30.32.2" \
      "$@" 2>/tmp/ingress-response || true
    status="$(awk "/HTTP\// {print \$2; exit}" /tmp/ingress-response)"
    test "$status" = 307
  }
  assert_login "$url/"
  assert_login --post-data "{}" "$url/save"
  echo "Other peers still require a ddns-go session"
'

test -s "$data/.ddns_go_config.yaml"
