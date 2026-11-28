# NIGHTSHIFT agent image (dashboard on :8765). The sandbox services use sandbox/app/Dockerfile.
FROM python:3.12-slim
COPY --from=ghcr.io/astral-sh/uv:0.5 /uv /usr/local/bin/uv
WORKDIR /app
ENV UV_LINK_MODE=copy UV_COMPILE_BYTECODE=1 PYTHONUNBUFFERED=1
COPY pyproject.toml uv.lock README.md ./
RUN uv sync --frozen --no-dev --no-install-project
COPY src ./src
COPY policies ./policies
COPY sandbox/app/releases.json sandbox/app/releases.json
COPY sandbox/app/diffs sandbox/app/diffs
RUN uv sync --frozen --no-dev
ENV PATH="/app/.venv/bin:$PATH"
EXPOSE 8765
ENTRYPOINT ["nightshift"]
CMD ["run"]
