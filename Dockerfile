FROM node:24-alpine AS interface-build

WORKDIR /interface
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
ENV VITE_API_BASE=/
RUN npm run build

FROM python:3.14-slim AS service

WORKDIR /app
COPY pyproject.toml ./
COPY src/ ./src/
COPY config/ ./config/
RUN pip install --no-cache-dir .
COPY --from=interface-build /interface/dist/ ./frontend/dist/

ENV DOCAGENT_PUBLIC_MODE=true \
    DOCAGENT_CONFIG_DIR=/app/config \
    DOCAGENT_FRONTEND_DIR=/app/frontend/dist \
    DOCAGENT_PORT=8000

EXPOSE 8000
CMD ["python", "-m", "docagent.serveur"]
