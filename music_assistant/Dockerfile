ARG UPSTREAM_IMAGE_TAG=latest
FROM ghcr.io/music-assistant/server:${UPSTREAM_IMAGE_TAG} AS frontend-version
# Build the same frontend release installed by the selected official server image.
RUN /app/venv/bin/python -c 'from importlib.metadata import version; from pathlib import Path; import re; value = version("music-assistant-frontend"); assert re.fullmatch(r"[0-9]+[.][0-9]+[.][0-9]+(?:[.]post[0-9]+)?", value), value; Path("/tmp/frontend-version").write_text(value)'

FROM --platform=$BUILDPLATFORM node:24-bookworm-slim AS frontend-build
ARG MUSICBUDDY_BUILD_REF=8aed0c6ad564ef4cf7ed1b46170541d9bea3b418
RUN apt-get update && apt-get install -y --no-install-recommends git ca-certificates && rm -rf /var/lib/apt/lists/*
COPY --from=frontend-version /tmp/frontend-version /tmp/frontend-version
WORKDIR /src
RUN git clone --depth 1 --branch "$(cat /tmp/frontend-version)" https://github.com/music-assistant/frontend.git /src/frontend && \
    git init /src/buddy && git -C /src/buddy remote add origin https://github.com/orangeboyChen/ma-qqmusic-musicbuddy.git && \
    git -C /src/buddy fetch --depth 1 origin "$MUSICBUDDY_BUILD_REF" && git -C /src/buddy checkout --detach FETCH_HEAD
WORKDIR /src/frontend
RUN git apply /src/buddy/integrations/ma-frontend.patch && \
    git apply /src/buddy/integrations/ma-settings-action.patch && \
    mkdir -p public/assets/musicbuddy && \
    cp /src/buddy/qqmusic_musicbuddy/web/connected.html /src/buddy/qqmusic_musicbuddy/web/bridge-host.js /src/buddy/qqmusic_musicbuddy/web/ZOD-LICENSE public/assets/musicbuddy/ && \
    npm install --global "$(node --print 'require("./package.json").packageManager')" && \
    pnpm install --frozen-lockfile
RUN pnpm exec vitest run src/helpers/provider_pages.test.ts tests/components/navigation tests/composables/useConfigAction.test.ts tests/views/ConfigEntryField.test.ts && \
    NODE_OPTIONS=--max-old-space-size=4096 pnpm build

FROM ghcr.io/music-assistant/server:${UPSTREAM_IMAGE_TAG}
ARG UPSTREAM_IMAGE_TAG
ARG UPSTREAM_RELEASE_TAG=local

LABEL org.opencontainers.image.ref.name="${UPSTREAM_RELEASE_TAG}" \
      org.opencontainers.image.title="Music Assistant" \
      org.opencontainers.image.source="https://github.com/orangeboyChen/ha-addons" \
      org.opencontainers.image.documentation="https://github.com/orangeboyChen/ha-addons/tree/main/music_assistant" \
      org.opencontainers.image.base.name="ghcr.io/music-assistant/server:${UPSTREAM_IMAGE_TAG}" \
      org.opencontainers.image.version="${UPSTREAM_IMAGE_TAG}" \
      io.hass.name="Music Assistant" \
      io.hass.version="${UPSTREAM_IMAGE_TAG}"

COPY --from=frontend-build /src/frontend/music_assistant_frontend /opt/musicbuddy/frontend
RUN /app/venv/bin/python -c 'from pathlib import Path; import shutil; from music_assistant_frontend import where; shutil.copytree(Path("/opt/musicbuddy/frontend"), where(), dirs_exist_ok=True)' && rm -rf /opt/musicbuddy/frontend
COPY startup.py /opt/musicbuddy/startup.py
ENTRYPOINT ["/usr/bin/tini", "-s", "--", "/app/venv/bin/python", "-I", "-B", "/opt/musicbuddy/startup.py"]
