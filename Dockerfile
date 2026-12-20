FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
# Schrift für Karte und Kennzeichen in den Pixelbildern
RUN apt-get update && apt-get install -y --no-install-recommends fonts-inter && rm -rf /var/lib/apt/lists/*
ENV FONT_DIR=/usr/share/fonts
WORKDIR /srv
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app ./app
# Eigener Benutzer; /data gehört ihm, damit auch ein neues Volume beschreibbar ist
RUN useradd --uid 10001 --no-create-home --shell /usr/sbin/nologin radar && install -d -o radar -g radar /data
ARG APP_VERSION=dev
ENV APP_VERSION=$APP_VERSION
EXPOSE 8080
USER radar
# Welchem Proxy vertraut wird, steht in FORWARDED_ALLOW_IPS (docker-compose.yml bzw. fly.toml)
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8080", "--proxy-headers"]
