# The base image by its checksum, the packages from the lock files in requirements/ with theirs:
# two builds of one commit are the same, and nothing changes without a change in this repository.
# Dependabot proposes newer versions (.github/dependabot.yml); tools/lock.sh writes the lock files.
FROM python:3.12-slim@sha256:df5f432ededef71dda688441d1e57f631b2427541ac6cce5cf65da41745d3f76 AS base

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1


# Fetches every package and compares it with its checksum, and builds the ones that come as
# source (and the app itself) with the build tools of build.txt. Those tools stay out of the image.
FROM base AS build
WORKDIR /src
COPY requirements ./requirements
RUN pip install --root-user-action=ignore --require-hashes -r requirements/build.txt
RUN pip wheel --require-hashes --no-deps --no-build-isolation --wheel-dir /wheels/app -r requirements/app.txt \
 && pip wheel --require-hashes --no-deps --no-build-isolation --wheel-dir /wheels/heic -r requirements/heic.txt
COPY pyproject.toml README.md LICENSE ./
COPY src ./src
RUN pip wheel --no-deps --no-build-isolation --wheel-dir /wheels/app .


FROM base

LABEL org.opencontainers.image.title="mail-analyzer" \
      org.opencontainers.image.description="Self-hosted mail analysis (headers, DKIM/SPF/DMARC, phishing indicators) and IMAP mail client" \
      org.opencontainers.image.licenses="MIT"

ENV MA_CONFIG=/config/config.yaml

RUN apt-get update \
 && apt-get install -y --no-install-recommends 7zip \
 && rm -rf /var/lib/apt/lists/*

RUN useradd --system --uid 10001 --home-dir /app mailanalyzer \
 && mkdir -p /app /data /config /backup \
 && chown mailanalyzer /data /backup

WORKDIR /app
COPY LICENSE ./
# HEIC=1: with the reader for photos in HEIC (Shuttle shows them and hands them out as JPEG).
# Not in the image by default: its ready-made packages contain libraries under LGPL and GPL.
ARG HEIC=0
RUN --mount=type=bind,from=build,source=/wheels,target=/wheels \
    pip install --root-user-action=ignore --no-index --no-deps /wheels/app/*.whl \
 && if [ "$HEIC" = "1" ]; then \
      pip install --root-user-action=ignore --no-index --no-deps /wheels/heic/*.whl; fi

USER mailanalyzer
EXPOSE 8080

HEALTHCHECK --interval=30s --timeout=5s --start-period=60s --retries=3 \
  CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8080/healthz', timeout=4)"]

# Default: web UI and background services in one process (quick start).
# The split setup in docker-compose.yml runs one role per container.
CMD ["mail-analyzer", "serve"]
