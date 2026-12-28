# Development images contain only the dependency layers. Compose supplies the code.
FROM node:22-bookworm-slim AS ui
WORKDIR /app/demo/vendor/safrs-jsonapi-client
COPY demo/vendor/safrs-jsonapi-client/package*.json ./
RUN npm ci --omit=dev --no-audit --no-fund
WORKDIR /app/demo/frontend
COPY demo/frontend/package*.json ./
RUN npm ci --no-audit --no-fund
USER node
CMD ["node", "node_modules/vite/bin/vite.js", "build", "--configLoader", "runner", "--watch", "--outDir", "/out", "--emptyOutDir"]

FROM python:3.12-slim AS web
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONPYCACHEPREFIX=/tmp/pycache PYTHONPATH=/app/checkout:/app/demo/backend DEMO_STATE=/state
COPY constraints.txt demo/requirements.txt /tmp/
RUN pip install --no-cache-dir -c /tmp/constraints.txt -r /tmp/requirements.txt && pip check
WORKDIR /app/demo/backend
USER 10001:10001
EXPOSE 8000
CMD ["python", "-m", "uvicorn", "app:app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log", "--reload", "--reload-dir", "/app/demo/backend", "--reload-dir", "/app/checkout/safrs"]
