FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PORT=8080

WORKDIR /app

COPY pyproject.toml ./pyproject.toml
COPY app ./app
COPY certs/supabase-prod-ca-2021.crt /etc/ssl/certs/supabase-prod-ca-2021.crt

RUN python -m pip install --no-cache-dir --upgrade pip \
    && python -m pip install --no-cache-dir . \
    && python -m compileall -q app \
    && python -c "from app.main import app; assert app.title == 'SalesX-Ai API'"

EXPOSE 8080

CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8080}"]
