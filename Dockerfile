FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends tzdata && rm -rf /var/lib/apt/lists/*
WORKDIR /app
# Einzige Zusatzbibliothek: Verschlüsselung für Push-Benachrichtigungen
RUN pip install --no-cache-dir cryptography==50.0.1
COPY server.py auth.py push.py notify.py .
COPY static static
ENV DB_PATH=/data/familie.db PORT=8080 TZ=Europe/Berlin
VOLUME /data
EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=3s CMD python -c "import urllib.request;urllib.request.urlopen('http://127.0.0.1:8080/healthz')" || exit 1
CMD ["python", "-u", "server.py"]
