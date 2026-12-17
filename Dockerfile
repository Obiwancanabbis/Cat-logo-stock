FROM node:22-bookworm-slim AS assets
WORKDIR /build
COPY package*.json ./
RUN npm ci --omit=dev --ignore-scripts
COPY scripts/assets.cjs scripts/assets.cjs
RUN mkdir web && npm run assets
FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && useradd --uid 10001 --create-home bodega && mkdir /data && chown bodega /data
COPY server.py .
COPY web web
COPY --from=assets /build/web/vendor web/vendor
COPY --from=assets /build/web/ocr-assets.json web/ocr-assets.json
USER bodega
ENV DB_PATH=/data/bodega.sqlite3
EXPOSE 8000
CMD ["uvicorn","server:app","--host","0.0.0.0","--port","8000","--workers","1"]
