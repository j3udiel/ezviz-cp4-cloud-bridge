FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY scripts ./scripts
COPY README.md ./README.md

RUN mkdir -p /app/output

EXPOSE 8080

CMD ["python", "scripts/bridge_server.py"]
