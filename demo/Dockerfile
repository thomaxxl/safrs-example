FROM node:22-bookworm-slim AS ui
WORKDIR /demo
COPY demo/vendor/ vendor/
RUN cd vendor/safrs-jsonapi-client && npm ci --no-audit --no-fund && npm run build
COPY demo/frontend/ frontend/
RUN cd frontend && npm ci --no-audit --no-fund && npm run build

FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=/app/checkout:/app/demo/backend DEMO_STATE=/state
WORKDIR /app
COPY constraints.txt /tmp/constraints.txt
COPY --from=checkout / /app/checkout/
COPY demo/requirements.txt /tmp/demo-requirements.txt
RUN pip install --no-cache-dir -c /tmp/constraints.txt '/app/checkout[fastapi,test]' -r /tmp/demo-requirements.txt && pip check
COPY demo/backend/ /app/demo/backend/
COPY demo/fixtures/ /app/demo/fixtures/
COPY demo/tests/ /app/demo/tests/
COPY --from=ui /demo/frontend/dist/ /app/demo/frontend/dist/
RUN useradd --uid 10001 --create-home folio && mkdir /state && chown folio:folio /state && chmod 700 /state && cd /app/checkout && sha256sum --quiet -c package.sha256 && python -c "import safrs; assert safrs.__file__ == '/app/checkout/safrs/__init__.py'"
USER folio
WORKDIR /app/demo/backend
EXPOSE 8000
CMD ["python","-m","uvicorn","app:app","--host","0.0.0.0","--port","8000","--no-access-log"]
