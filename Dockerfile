FROM python:3.12-slim
COPY --from=ghcr.io/astral-sh/uv:0.11.0 /uv /bin/uv
WORKDIR /service
COPY pyproject.toml uv.lock ./
RUN --mount=type=secret,id=roots if [ -f /run/secrets/roots ]; then export SSL_CERT_FILE=/run/secrets/roots; fi && uv sync --locked --no-dev --no-cache
COPY app app
COPY ui ui
ENV PATH="/service/.venv/bin:$PATH" PYTHONDONTWRITEBYTECODE=1
USER 10001:10001
