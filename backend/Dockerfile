FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app ./app
COPY alembic.ini .
COPY alembic ./alembic

EXPOSE 8000

# migrarile (alembic/versions) se aplica la fiecare pornire; sunt idempotente.
# WEB_CONCURRENCY procese uvicorn (IP-78): fiecare are pool-ul lui de maxim 40 de conexiuni,
# deci 2 procese raman sub limita implicita PostgreSQL de 100 de conexiuni.
ENV WEB_CONCURRENCY=2
CMD ["sh", "-c", "alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port 8000 --workers ${WEB_CONCURRENCY}"]
