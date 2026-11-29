# Stage 1: build the React app
FROM node:20-alpine AS web
WORKDIR /web
COPY frontend/package*.json ./
# @huggingface/transformers (the bundled Tamil voice) depends on onnxruntime-node, whose
# install script tries to download an optional CUDA build on Linux and fails with a 404.
# The browser build never uses it, so skip that download.
ENV ONNXRUNTIME_NODE_INSTALL_CUDA=skip
RUN npm install --no-audit --no-fund --onnxruntime-node-install-cuda=skip
COPY frontend/ ./
RUN npm run build

# Stage 2: FastAPI serves the API and the built React app on one port
FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    # SQLite file lives on the volume mounted at /app/data (see docker-compose.yml)
    DATABASE_URL=sqlite:////app/data/voxpense.db
WORKDIR /app
COPY backend/requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY backend/app ./app
COPY --from=web /web/dist ./static
RUN mkdir -p /app/data
EXPOSE 3000
# Render and similar hosts inject PORT; locally it is 3000.
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-3000} --proxy-headers --forwarded-allow-ips='*'"]
