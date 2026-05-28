FROM python:3.12-slim

WORKDIR /app

COPY README.md LICENSE ./
COPY data ./data
COPY docs ./docs
COPY scripts ./scripts
COPY web ./web

EXPOSE 8765

CMD ["python3", "scripts/serve_catalog.py", "--host", "0.0.0.0", "--port", "8765", "--catalog", "storage/catalog/catalog.sqlite"]
