FROM python:3.12-slim

WORKDIR /srv
RUN useradd --create-home --uid 10001 sentipeggio

COPY requirements.txt .
# ccxt brings orjson but works without it. Every orjson release so far has unfixed memory
# errors (PYSEC-2026-4403 to 4406), so it is left out; see app/__init__.py.
RUN pip install --no-cache-dir -r requirements.txt && pip uninstall -y orjson

COPY alembic.ini .
COPY alembic ./alembic
COPY app ./app

USER sentipeggio
EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
