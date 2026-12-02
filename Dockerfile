# Stage 1: build the React app
FROM node:20-slim AS web
WORKDIR /web
COPY frontend/package*.json ./
RUN npm ci || npm install
COPY frontend/ ./
RUN npm run build

# Stage 2: Python backend serving the API, WebSocket and the built React app
FROM python:3.12-slim
WORKDIR /srv/backend
COPY backend/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY backend/ .
COPY --from=web /web/dist /srv/frontend/dist
ENV STATIC_DIR=/srv/frontend/dist PORT=8080 LOCAL_DB_PATH=/tmp/plant.db
CMD exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT}
