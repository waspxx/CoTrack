# Immagine di test: runtime di produzione + pytest. Il codice viene montato in sola lettura.
FROM cotrack-cotrack:latest
USER root
COPY requirements-dev.txt /tmp/requirements-dev.txt
RUN pip install --no-cache-dir -r /tmp/requirements-dev.txt
USER appuser
WORKDIR /src
CMD ["python", "-m", "pytest", "-p", "no:cacheprovider", "tests"]
