FROM python:3.12-slim

LABEL org.opencontainers.image.title="mail-analyzer" \
      org.opencontainers.image.description="Self-hosted mail analysis (headers, DKIM/SPF/DMARC, phishing indicators) and IMAP mail client" \
      org.opencontainers.image.licenses="MIT"

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    MA_CONFIG=/config/config.yaml

RUN apt-get update \
 && apt-get install -y --no-install-recommends 7zip \
 && rm -rf /var/lib/apt/lists/*

RUN useradd --system --uid 10001 --home-dir /app mailanalyzer \
 && mkdir -p /app /data /config /backup \
 && chown mailanalyzer /data /backup

WORKDIR /app
COPY pyproject.toml README.md LICENSE ./
COPY src ./src
# HEIC=1: with the reader for photos in HEIC (Shuttle shows them and hands them out as JPEG).
# Not in the image by default: its ready-made packages contain libraries under LGPL and GPL.
ARG HEIC=0
RUN if [ "$HEIC" = "1" ]; then pip install --root-user-action=ignore ".[heic]"; \
    else pip install --root-user-action=ignore .; fi

USER mailanalyzer
EXPOSE 8080

HEALTHCHECK --interval=30s --timeout=5s --start-period=60s --retries=3 \
  CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8080/healthz', timeout=4)"]

# Default: web UI and background services in one process (quick start).
# The split setup in docker-compose.yml runs one role per container.
CMD ["mail-analyzer", "serve"]
