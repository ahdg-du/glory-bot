# BLACK FOX BD — container image
# Works on Render (Docker runtime), Fly.io, Railway, Koyeb, any VPS with Docker.
FROM python:3.11-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PORT=20000 \
    DATA_DIR=/data

WORKDIR /app

# build deps for pycryptodome / protobuf wheels
RUN apt-get update \
 && apt-get install -y --no-install-recommends gcc libc6-dev curl ca-certificates \
 && rm -rf /var/lib/apt/lists/*

COPY requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir --upgrade pip \
 && pip install --no-cache-dir -r /app/requirements.txt \
 && apt-get purge -y gcc libc6-dev && apt-get autoremove -y

COPY . /app

# mutable state lives here (accounts.json, users.json, teams/, ...)
RUN mkdir -p /data
VOLUME ["/data"]

EXPOSE 20000

HEALTHCHECK --interval=30s --timeout=5s --start-period=25s --retries=3 \
  CMD curl -fsS "http://127.0.0.1:${PORT}/api/ping" || exit 1

CMD ["python3", "app.py"]
