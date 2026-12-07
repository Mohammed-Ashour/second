FROM python:3.12-slim
ARG STOCKFISH_VERSION=sf_19
RUN apt-get update && apt-get install -y --no-install-recommends curl ca-certificates && rm -rf /var/lib/apt/lists/*
COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv
WORKDIR /app
COPY pyproject.toml uv.lock README.md ./
RUN uv sync --frozen --no-dev --no-install-project
COPY scripts ./scripts
RUN STOCKFISH_VERSION=$STOCKFISH_VERSION ./scripts/setup_stockfish.sh
COPY weights ./weights
COPY coach ./coach
RUN uv sync --frozen --no-dev
ENV COACH_DB=/data/coach.db
VOLUME /data
EXPOSE 8765
CMD ["uv", "run", "--no-sync", "coach", "--host", "0.0.0.0", "--port", "8765"]
