FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    RECKON_DATA_DIR=/var/lib/reckon

WORKDIR /app
COPY pyproject.toml README.md ./
COPY src ./src
RUN pip install --no-cache-dir .
RUN useradd --create-home --uid 10001 reckon && mkdir -p /var/lib/reckon && chown -R reckon:reckon /var/lib/reckon
USER reckon

EXPOSE 8000
CMD ["uvicorn", "reckon.api:app", "--host", "0.0.0.0", "--port", "8000"]
