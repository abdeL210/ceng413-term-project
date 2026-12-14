FROM python:3.13.18-slim-trixie

ENV PYTHONDONTWRITEBYTECODE=1     PYTHONUNBUFFERED=1     PORT=8080

WORKDIR /app

# Install production Python dependencies first for better layer caching
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy application source
COPY app.py db.py logic.py ./
COPY templates ./templates
COPY static ./static

# Create and switch to a non-root user
RUN useradd --uid 10001 --create-home --shell /usr/sbin/nologin appuser &&     chown -R appuser:appuser /app

USER 10001:10001

EXPOSE 8080

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3   CMD python -c "import os, urllib.request; urllib.request.urlopen(f'http://127.0.0.1:{os.environ.get("PORT", "8080")}/healthz', timeout=3)" || exit 1

CMD ["sh", "-c", "exec gunicorn --bind 0.0.0.0:${PORT:-8080} --workers 2 --threads 4 --graceful-timeout 20 --preload app:app"]
