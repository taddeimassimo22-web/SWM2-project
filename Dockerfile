FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    DATA_DIR=/data \
    UPLOAD_DIR=/tmp/audfprint-uploads \
    AUDFPRINT_COMMAND="python /opt/audfprint/audfprint.py" \
    COMMAND_TIMEOUT=300

RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg git \
    && rm -rf /var/lib/apt/lists/*
RUN git clone --depth 1 https://github.com/dpwe/audfprint.git /opt/audfprint \
    && pip install --no-cache-dir -r /opt/audfprint/requirements.txt

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app.py ./
COPY common ./common
COPY templates ./templates
COPY static ./static
RUN mkdir -p /data /tmp/audfprint-uploads

EXPOSE 5000
CMD ["gunicorn", "--bind", "0.0.0.0:5000", "app:app"]
