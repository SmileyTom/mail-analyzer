FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    MA_CONFIG=/config/config.yaml

RUN apt-get update \
 && apt-get install -y --no-install-recommends 7zip \
 && rm -rf /var/lib/apt/lists/*

RUN useradd --system --uid 10001 --home-dir /app mailanalyzer \
 && mkdir -p /app /data /config \
 && chown mailanalyzer /data

WORKDIR /app
COPY pyproject.toml README.md LICENSE ./
COPY src ./src
RUN pip install --root-user-action=ignore .

USER mailanalyzer
EXPOSE 8080

# Default: web UI. The worker service overrides the command.
CMD ["uvicorn", "mailanalyzer.web.app:app", "--host", "0.0.0.0", "--port", "8080", "--proxy-headers", "--forwarded-allow-ips", "*"]
