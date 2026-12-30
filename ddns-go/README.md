# DDNS-GO Home Assistant Add-on

This add-on publishes `ghcr.io/orangeboychen/ha-addons-ddns-go`, a
multi-architecture image derived from the upstream
`ghcr.io/jeessy2/ddns-go` image.

## Home Assistant Ingress

Home Assistant authenticates requests before forwarding them. The add-on accepts
that authentication when Ingress mode is enabled and the TCP peer is Supervisor
(`172.30.32.2`). Forwarded headers are ignored for this decision. Other peers
still need a valid ddns-go session for protected routes, and ddns-go's WAN
restriction remains in effect.

On first start, `run.sh` creates an internal ddns-go account with the configured
`pwd` or a generated password. Ingress requests can save settings with the
internal credentials when the username or password is missing. Explicit
credentials continue through ddns-go's own validation.

## Runtime Options

`run.sh` reads `/data/options.json`, stores ddns-go configuration in
`/data/.ddns_go_config.yaml`, and starts the web interface on the internal
Ingress port. `frequency` controls the update interval. `pwd` sets the
internal ddns-go account password; if it is empty, a password is generated on
first start and retained in the data directory.

## Checking Upstream Compatibility

The Docker build adapts the Go syntax of the upstream authentication and
configuration handlers. It checks for the expected guards and stops if their
structure changes. During automatic updates, the `ingress-check` target tests
the selected release once before the architecture builds start.

The source release tag and the upstream Docker image tag are separate build
inputs. `UPSTREAM_RELEASE_TAG` selects the upstream source, while
`UPSTREAM_IMAGE_TAG` selects the upstream runtime image and the published
`ha-addons-ddns-go` tag. They are deliberately not derived from one another.
Both arguments are required when building the Dockerfile.
