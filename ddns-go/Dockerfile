ARG UPSTREAM_IMAGE_TAG
ARG UPSTREAM_RELEASE_TAG

# Rebuild the upstream binary with Home Assistant Ingress support.
FROM --platform=$BUILDPLATFORM golang:1.26-alpine AS ingress-source

# Let Go select a newer toolchain when the upstream release requires one.
ENV GOTOOLCHAIN=auto

ARG UPSTREAM_RELEASE_TAG

RUN apk add --no-cache ca-certificates git
RUN git clone --depth 1 --branch "${UPSTREAM_RELEASE_TAG}" \
      https://github.com/jeessy2/ddns-go.git /src
WORKDIR /src
COPY ingress/apply.go /tmp/apply-ingress.go
COPY ingress/web/ha_ingress.go web/ha_ingress.go
RUN go run /tmp/apply-ingress.go

FROM ingress-source AS ingress-check
COPY ingress/apply_test.go /tmp/apply-ingress_test.go
COPY ingress/web/ha_ingress_test.go web/ha_ingress_test.go
RUN go test /tmp/apply-ingress.go /tmp/apply-ingress_test.go \
    && CGO_ENABLED=0 go test ./web -run '^TestHomeAssistantIngress' -v

FROM ingress-source AS builder
ARG UPSTREAM_RELEASE_TAG
ARG TARGETOS
ARG TARGETARCH
RUN CGO_ENABLED=0 GOOS="${TARGETOS:-linux}" GOARCH="${TARGETARCH:-amd64}" \
    go build -trimpath -ldflags "-s -w -X main.version=${UPSTREAM_RELEASE_TAG}" -o /ddns-go .

# Keep the upstream runtime image and replace only its binary.
FROM ghcr.io/jeessy2/ddns-go:${UPSTREAM_IMAGE_TAG}

RUN apk add --no-cache jq

COPY --from=builder /ddns-go /app/ddns-go
COPY run.sh /run.sh
RUN chmod a+x /run.sh

ENTRYPOINT ["/run.sh"]
