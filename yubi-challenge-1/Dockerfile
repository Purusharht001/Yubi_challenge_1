FROM python:3.12.7-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app/src

WORKDIR /app

COPY requirements.lock pyproject.toml ./
RUN pip install --no-cache-dir -r requirements.lock

COPY src ./src
COPY data ./data
COPY tests ./tests

RUN useradd --create-home --shell /bin/bash appuser && chown -R appuser:appuser /app
USER appuser

CMD ["sh", "-c", "python -m pytest -v tests/ && python -m bond_engine.runner --input data/sample_bonds.json --verify-invariants --bench --bench-count 10000"]
