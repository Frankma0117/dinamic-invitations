# Servicio lateral de video de Festix: Chromium (Playwright) dibuja la escena cuadro por cuadro y ffmpeg arma el MP4.
FROM mcr.microsoft.com/playwright/python:v1.49.1-jammy

RUN apt-get update \
 && apt-get install -y --no-install-recommends ffmpeg \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .

ENV PYTHONUNBUFFERED=1 DATA_DIR=/data WEB_ASSETS=/web/assets
EXPOSE 8001
CMD ["uvicorn", "app:app", "--host", "0.0.0.0", "--port", "8001", "--workers", "1"]
