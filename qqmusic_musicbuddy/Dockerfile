ARG UPSTREAM_IMAGE_TAG=latest
FROM ghcr.io/music-assistant/server:${UPSTREAM_IMAGE_TAG}
ARG UPSTREAM_IMAGE_TAG
ARG UPSTREAM_RELEASE_TAG=local

LABEL org.opencontainers.image.ref.name="${UPSTREAM_RELEASE_TAG}" \
      org.opencontainers.image.title="Music Assistant with QQ MusicBuddy" \
      org.opencontainers.image.source="https://github.com/orangeboyChen/ha-addons" \
      org.opencontainers.image.documentation="https://github.com/orangeboyChen/ha-addons/tree/main/qqmusic_musicbuddy" \
      org.opencontainers.image.base.name="ghcr.io/music-assistant/server:${UPSTREAM_IMAGE_TAG}" \
      org.opencontainers.image.version="${UPSTREAM_IMAGE_TAG}" \
      io.hass.name="Music Assistant · MusicBuddy" \
      io.hass.version="${UPSTREAM_IMAGE_TAG}"

COPY startup.py /opt/musicbuddy/startup.py
ENTRYPOINT ["/usr/bin/tini", "-s", "--", "/app/venv/bin/python", "-I", "-B", "/opt/musicbuddy/startup.py"]
