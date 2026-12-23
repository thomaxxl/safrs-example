FROM python:3.12-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=/app/safrs:/app
COPY requirements-local.txt constraints.txt ./
RUN pip install --no-cache-dir -c constraints.txt -r requirements-local.txt
COPY --from=checkout / ./safrs/
RUN pip install --no-cache-dir -c constraints.txt ./safrs && pip check
COPY . .
RUN cd /app/safrs && sha256sum --quiet -c package.sha256 && python -c "import safrs; assert safrs.__file__ == '/app/safrs/safrs/__init__.py'"
ENTRYPOINT ["python","-m","pytest","--continue-on-collection-errors","--cov=/app/safrs/safrs","--cov-branch","--cov-report=term-missing"]
