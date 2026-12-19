FROM python:3.14-slim AS api

WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PYTHONPATH=/app PORT=8000

RUN apt-get update && apt-get install -y --no-install-recommends \
    curl ca-certificates libasound2 libgomp1 ffmpeg \
    && rm -rf /var/lib/apt/lists/*
COPY apps/api/requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir -r requirements.txt

# Copy source explicitly, never the developer's API directory or environment.
COPY apps/api/hinaa_api /app/hinaa_api
COPY apps/api/alembic.ini /app/alembic.ini
COPY apps/api/alembic /app/alembic
COPY scripts/start-api-container.py /app/start-api-container.py
COPY apps/api/scripts/prepare_memory_embeddings.py /app/scripts/prepare_memory_embeddings.py
ENV HINAA_MEMORY_EMBEDDING_DIRECTORY=/opt/hinaa/e5 PLAYWRIGHT_BROWSERS_PATH=/opt/hinaa/playwright
# Fail the image build on invalid runtime syntax or corrupted/missing model assets.
RUN python -m compileall -q /app/hinaa_api \
    && python /app/scripts/prepare_memory_embeddings.py --directory /opt/hinaa/e5 --download \
    && python -m playwright install --with-deps chromium

RUN useradd --create-home --uid 10001 hina \
    && mkdir -p /app/data /app/.hina /app/hinaa_api/data /home/hina/.hinaa /home/hina/.hina \
    && chown -R hina:hina /app/data /app/.hina /app/hinaa_api/data /home/hina
USER hina
ENV HOME=/home/hina ENVIRONMENT=production HINAA_AUTH_MODE=clerk \
    HINAA_PROVIDER_MODE=real GEMINI_MODEL=gemini-3.5-flash HINAA_PERSISTENCE_ENABLED=true \
    HINAA_ALLOW_REMOTE_LOCAL_TOOLS=false HINAA_ALLOW_TUNNEL_DEV_AUTH=false
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=45s --retries=3 \
    CMD curl --fail --silent http://127.0.0.1:${PORT}/health/live || exit 1
CMD ["python", "/app/start-api-container.py"]
