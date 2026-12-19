FROM python:3.13.18-slim-trixie

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PORT=8080

WORKDIR /app

# Patch OS packages (including CVE-2026-150246 / DSA-6714-1 in login.defs and passwd >= 1:4.17.5-0+deb13u1)
RUN DEBIAN_FRONTEND=noninteractive apt-get update && \
    apt-get upgrade -y --no-install-recommends && \
    apt-get install -y --no-install-recommends --only-upgrade login.defs passwd && \
    rm -rf /var/lib/apt/lists/*

# Install production dependencies, then strip pip/setuptools/ensurepip from the runtime image
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && \
    rm -rf /usr/local/lib/python3.13/ensurepip \
           /usr/local/lib/python3.13/site-packages/pip* \
           /usr/local/lib/python3.13/site-packages/setuptools* \
           /usr/local/lib/python3.13/site-packages/pkg_resources* \
           /usr/local/lib/python3.13/site-packages/wheel* \
           /usr/local/bin/pip* \
           /root/.cache

# Copy application source
COPY app.py db.py logic.py ./
COPY templates ./templates
COPY static ./static

# Create and switch to a non-root user
RUN useradd --uid 10001 --create-home --shell /usr/sbin/nologin appuser && \
    chown -R appuser:appuser /app

USER 10001:10001

EXPOSE 8080

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
  CMD python -c "import os, urllib.request; urllib.request.urlopen(f'http://127.0.0.1:{os.environ.get(\"PORT\", \"8080\")}/healthz', timeout=3)" || exit 1

CMD ["sh", "-c", "exec gunicorn --bind 0.0.0.0:${PORT:-8080} --workers 2 --threads 4 --graceful-timeout 20 --preload app:app"]