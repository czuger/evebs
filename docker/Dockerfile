# Single evebs image: docker-compose.yml runs two containers from it, the web (app-eve, gunicorn
# on a Unix socket) and the daemon (app-eve-daemon). Built on the Mac by "make image" for the
# server's processor (Intel, linux/amd64) and shipped as is by "make push": no code on the server.
# What is not code stays on the host and is mounted into /app: config/, logs/ and data/.
FROM python:3.13-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

# Dependencies first (the list in pyproject.toml), so a code change does not reinstall them.
COPY pyproject.toml ./
RUN python -c "import tomllib; print('\n'.join(tomllib.load(open('pyproject.toml', 'rb'))['project']['dependencies']))" \
        > /tmp/deps.txt \
    && pip install --no-cache-dir -r /tmp/deps.txt

# The code stays in /app (not pip-installed): evebs.core.config takes /app as the repo root, so
# config/, logs/ and data/ resolve to the host folders mounted there.
COPY alembic.ini ./
COPY migrations ./migrations
COPY scripts ./scripts
COPY evebs ./evebs

# The web by default (the daemon sets its own "command" in docker-compose.yml): 1 process and
# 1 thread on a Unix socket read by the nginx-proxy container, see docker/nginx-evebs.conf.
CMD ["gunicorn", "--bind", "unix:/socket/evebs.sock", "--workers", "1", "--threads", "1", "evebs.web.wsgi:app"]
