# CineMate production image: FastAPI API + built React SPA in one small container (fits 512 MB RAM).
# Build:  docker build -t cinemate .
# Run:    docker run -p 8000:8000 --env-file .env cinemate      (see .env.example / DEPLOYMENT.md)

# ---- 1. frontend build -------------------------------------------------------------------------
FROM node:22-slim AS web
WORKDIR /web
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN node node_modules/typescript/bin/tsc -b && node node_modules/vite/bin/vite.js build

# ---- 2. low-memory query encoder from the public Apache-2.0 model (pinned revisions + checksums) --
FROM python:3.12-slim AS encoder
WORKDIR /build
RUN pip install --no-cache-dir onnx==1.23.2 numpy==2.5.5 requests==2.34.2
COPY backend/cinemate /build/cinemate
ENV CINEMATE_DATA_DIR=/build/data
RUN PYTHONPATH=/build python -m cinemate.ml.slim_encoder --out /build/query_encoder

# ---- 3. runtime ---------------------------------------------------------------------------------
FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 \
    MALLOC_ARENA_MAX=2 OMP_NUM_THREADS=1 \
    CINEMATE_ENV=production CINEMATE_DATA_DIR=/app/data PORT=8000
WORKDIR /app/backend
COPY backend/requirements-prod.txt ./
RUN pip install --no-cache-dir -r requirements-prod.txt
COPY backend/cinemate ./cinemate
COPY --from=web /web/dist /app/frontend/dist
COPY --from=encoder /build/query_encoder /app/data/models/query_encoder
RUN useradd --create-home --uid 10001 cinemate && chown -R cinemate /app/data
USER cinemate
EXPOSE 8000
HEALTHCHECK --interval=60s --timeout=5s --start-period=180s CMD python -c "import os,urllib.request; urllib.request.urlopen(f'http://127.0.0.1:{os.environ.get(\"PORT\",\"8000\")}/api/health', timeout=4)"
CMD ["python", "-m", "cinemate.deploy.bootstrap"]
