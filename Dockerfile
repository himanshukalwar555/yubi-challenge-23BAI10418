FROM python:3.12.7-slim-bookworm

COPY --from=ghcr.io/astral-sh/uv:0.5.5 /uv /usr/local/bin/uv

ENV UV_LINK_MODE=copy \
    UV_COMPILE_BYTECODE=1 \
    UV_PYTHON_DOWNLOADS=never \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONHASHSEED=0 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app/src \
    PATH="/app/.venv/bin:$PATH"

WORKDIR /app

# Dependencies first (layer cache); lockfile is the source of truth
COPY pyproject.toml uv.lock .python-version ./
# runtime only: the demo needs numpy + pydantic, not the dev tools (cold-build time vs 180 s budget)
RUN uv sync --frozen --no-dev

COPY src ./src
COPY tests ./tests
COPY scripts ./scripts
COPY data ./data
COPY README.md SUBMISSION.md ./

# End-to-end demo on seeded sample data -> /app/out
CMD ["python", "-m", "yubi_pricing.demo"]
