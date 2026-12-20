# Second - your personal chess second.
#   docker build -t second .                          # app + Stockfish
#   docker build -t second --build-arg WITH_TEACHER=1 .  # also Node 22 + pi for the AI teacher
#   docker run -p 8765:8765 -v ./data:/data second

FROM python:3.13-slim AS build
COPY --from=ghcr.io/astral-sh/uv:0.13.12 /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PROJECT_ENVIRONMENT=/opt/venv UV_PYTHON_DOWNLOADS=never
WORKDIR /src
COPY pyproject.toml uv.lock README.md LICENSE ./
RUN uv sync --frozen --no-dev --no-install-project
# Stockfish goes to /usr/local/bin (outside the /data volume), found via $PATH. Only the CLI is needed for this,
# so the 80 MB download stays cached until coach/cli.py changes.
COPY coach/__init__.py coach/paths.py coach/cli.py ./coach/
RUN mkdir -p /out && /opt/venv/bin/python -m coach.cli setup stockfish --dest /out
COPY coach ./coach
RUN uv sync --frozen --no-dev --no-editable

FROM python:3.13-slim
ARG WITH_TEACHER=0
RUN if [ "$WITH_TEACHER" = "1" ]; then \
        apt-get update && apt-get install -y --no-install-recommends ca-certificates curl gnupg \
        && curl -fsSL https://deb.nodesource.com/setup_22.x | bash - \
        && apt-get install -y --no-install-recommends nodejs \
        && npm install -g @earendil-works/pi-coding-agent \
        && npm cache clean --force \
        && apt-get purge -y gnupg && apt-get autoremove -y && rm -rf /var/lib/apt/lists/*; \
    fi
RUN useradd --create-home --uid 1000 app && mkdir -p /data && chown app:app /data
# The entrypoint uses setpriv (util-linux) to drop from root to app. Install it if the base image ever ships without it.
RUN if ! command -v setpriv >/dev/null 2>&1; then \
        apt-get update && apt-get install -y --no-install-recommends util-linux && rm -rf /var/lib/apt/lists/*; \
    fi
COPY --from=build /out/stockfish /usr/local/bin/stockfish
COPY --from=build /opt/venv /opt/venv
COPY deploy/docker-entrypoint.sh /usr/local/bin/docker-entrypoint.sh
RUN chmod +x /usr/local/bin/docker-entrypoint.sh
ENV PATH=/opt/venv/bin:$PATH \
    SECOND_DATA_DIR=/data \
    SECOND_PORT=8765 \
    PYTHONUNBUFFERED=1
WORKDIR /home/app
VOLUME /data
EXPOSE 8765
ENTRYPOINT ["/usr/local/bin/docker-entrypoint.sh"]
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8765/api/setup/status', timeout=4)"]
CMD ["second", "serve", "--host", "0.0.0.0"]
