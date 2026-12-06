# Generic image for every Monster Tamers microservice.
# Build arg SERVICE selects which folder under services/ is baked in.
# No secret and no TLS key is baked in: the `init` job provisions them at first
# start and each container mounts only its own directory at /run/app-config.

FROM python:3.12-slim

ARG SERVICE

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app

WORKDIR /app

# Pick up every Debian security fix published after the base image was built (not one package at
# a time: a scan found libzstd1 after zlib1g). Upgrades only what is installed, adds nothing.
RUN apt-get update \
    && apt-get upgrade -y --no-install-recommends \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt

COPY common /tmp/common
RUN pip install --no-cache-dir /tmp/common && rm -rf /tmp/common

COPY services/${SERVICE}/ /app/
COPY docker/gunicorn.conf.py /etc/gunicorn.conf.py

RUN useradd --uid 10001 --create-home appuser
USER appuser

# SERVICE_NAME/PORT are set per container in docker-compose.yml. Services mostly wait on the
# network (other services, the database), so each worker serves 4 requests at once with threads.
CMD ["sh", "-c", "gunicorn -c /etc/gunicorn.conf.py --bind 0.0.0.0:${PORT} --certfile=/run/app-config/tls.crt --keyfile=/run/app-config/tls.key --workers ${WORKERS:-2} --threads ${THREADS:-4} --access-logfile - --error-logfile - app:app"]
