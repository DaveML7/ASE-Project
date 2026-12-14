# Postgres plus the schema/seed scripts of every service, baked in so the container never needs
# to read files from the host (bind mounts fail when the repo lives in a home directory the
# postgres user cannot traverse). One image, one container per data-owning service: the
# environment variable DB_OWNER selects which service's schema and grants a container loads.
FROM postgres:16.16-alpine3.24
COPY schema/ /usr/local/share/schema/
COPY access/ /usr/local/share/access/
COPY load-schema.sh /docker-entrypoint-initdb.d/00-load-schema.sh
COPY provision-app.sh /docker-entrypoint-initdb.d/10-provision-app.sh
COPY pg_hba.conf /etc/postgresql/monster-tamers-hba.conf
COPY start.sh /usr/local/bin/start-db
# chmod in a RUN step (not `COPY --chmod`, which needs BuildKit) so the classic builder works
# too; and Windows line endings are removed in case Git converted the scripts on checkout
# (a script ending in CRLF fails with "not found" inside the container).
RUN sed -i 's/\r$//' /docker-entrypoint-initdb.d/*.sh /usr/local/bin/start-db \
        /etc/postgresql/monster-tamers-hba.conf \
    && chmod 0755 /docker-entrypoint-initdb.d/*.sh /usr/local/bin/start-db

# The compose file always runs this image as the unprivileged `postgres` user, so
# the privilege-dropping helper gosu (a Go binary with known stdlib CVEs) is never
# used. Remove it instead of shipping an unused, vulnerable binary.
RUN rm -f /usr/local/bin/gosu

# Pick up Alpine security fixes published after the base image was built (the image scan
# fails the build on any fixable HIGH/CRITICAL, e.g. libxml2 CVE-2026-86144).
RUN apk upgrade --no-cache

# Never root: the compose file already says `user: postgres`; the image says it too, so a plain
# `docker run` of it is unprivileged as well (Trivy rule DS002).
USER postgres
ENTRYPOINT ["start-db"]
CMD ["postgres"]
