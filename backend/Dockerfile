# The programs that make and restore backups. Use the same PostgreSQL version as the compose files:
# pg_dump can't read a server that is newer than itself.
FROM postgres:19-trixie AS postgres-tools

RUN mkdir -p /tools/bin /tools/lib && \
    cd /usr/lib/postgresql/*/bin && \
    cp pg_dump pg_restore psql /tools/bin/ && \
    ldd pg_dump pg_restore psql | awk '$3 ~ /^\// { print $3 }' | sort -u | \
      grep -vE '/lib(c|m|resolv)\.so' | xargs -I{} cp -L {} /tools/lib/


FROM python:3.15-slim AS base

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app

ARG VERSION=unknown
# Set default IMAGE_TAG from the build arg; container runtime can override it.
ENV IMAGE_TAG=$VERSION

WORKDIR /app

# With their own libraries, which only these three programs use. The last line fails the build if
# they don't fit this image.
COPY --from=postgres-tools /tools /opt/postgresql
RUN for tool in pg_dump pg_restore psql; do \
      printf '#!/bin/sh\nLD_LIBRARY_PATH=/opt/postgresql/lib exec /opt/postgresql/bin/%s "$@"\n' "$tool" \
        > "/usr/local/bin/$tool" && chmod 755 "/usr/local/bin/$tool"; \
    done && \
    pg_dump --version && pg_restore --version && psql --version

COPY pyproject.toml /app/
RUN pip install --no-cache-dir .

COPY app /app/app
COPY alembic /app/alembic
COPY alembic.ini /app/alembic.ini
COPY scripts /app/scripts

# Write build-time VERSION into the image so the running app can expose it
RUN /bin/sh -c 'echo "${VERSION}" > /app/VERSION'

# Create non-root user and switch to it. The two folders must exist here: a new Docker volume
# takes over its owner, and without it the app could not save any file.
RUN mkdir -p /app/data/uploads /app/data/backups && \
    useradd -m -d /app -s /bin/bash appuser && \
    chown -R appuser:appuser /app
USER appuser

EXPOSE 8000

CMD ["sh", "-c", "alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port 8000"]


# For development and tests (docker-compose.dev.yml)
FROM base AS dev

USER root
RUN pip install --no-cache-dir .[dev]
COPY tests /app/tests
RUN chown -R appuser:appuser /app/tests
USER appuser


# The published image. It must be last, because it is what a plain "docker build" makes.
FROM base AS production
