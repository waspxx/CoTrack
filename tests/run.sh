#!/bin/sh
# Esegue i test in un container usa e getta: senza rete, senza .env e senza il DB reale.
# Richiede l'immagine dell'app (docker compose build). Uso: tests/run.sh [argomenti pytest]
set -e
cd "$(dirname "$0")/.."
docker build -q -t cotrack-test -f tests/Dockerfile . >/dev/null
mkdir -p data  # in un clone pulito manca, e il mount in sola lettura non puo' crearla
[ -e .env ] && MASK_ENV="-v /dev/null:/src/.env:ro"
exec docker run --rm --network none -v "$PWD:/src:ro" --tmpfs /src/data --tmpfs /tmp $MASK_ENV \
    cotrack-test python -m pytest -p no:cacheprovider "${@:-tests}"
