
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1

WORKDIR /app

COPY requirements.txt .

RUN pip install --no-cache-dir -r requirements.txt

RUN groupadd --system queueforge \
    && useradd --system --gid queueforge queueforge \
    && mkdir -p /var/lib/queueforge \
    && chown queueforge:queueforge /var/lib/queueforge

COPY queueforge ./queueforge
COPY data ./data

ENV QUEUEFORGE_DB=/var/lib/queueforge/queueforge.db

USER queueforge

EXPOSE 8000

CMD ["python", "-m", "uvicorn", "queueforge.api:app", "--host", "0.0.0.0", "--port", "8000"]
