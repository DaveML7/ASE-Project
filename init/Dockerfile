# One-shot provisioning job: generates the secrets and the TLS certificates on
# first start. Nothing secret is stored in any image or in the repository.
# Compose mounts one named volume per service on /runtime/<service> (and the master copies on
# /runtime/.master). Each directory exists in the image, owned by the unprivileged user: Docker
# fills a new, empty named volume from the image directory it is mounted on, ownership included,
# so the job can write without root. The list is checked against provisioning/layout.py by
# tests/unit/project/test_course_requirements.py.
FROM python:3.15-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1

# Pick up every Debian security fix published after the base image was built (not one package at
# a time: a scan found libzstd1 after zlib1g). Upgrades only what is installed, adds nothing.
RUN apt-get update \
    && apt-get upgrade -y --no-install-recommends \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt /tmp/requirements.txt
# The installer is removed once the dependencies are in: the job never installs anything.
RUN pip install --no-cache-dir -r /tmp/requirements.txt \
    && pip uninstall -y pip

# The system packages the job never runs or loads, with high findings that have no fix yet, are
# removed once the user and the directories exist: the same list as UNUSED_SYSTEM_PACKAGES in
# tools/build_service_images.py (which says why each one is unused).
RUN useradd --uid 10001 --create-home appuser \
    && mkdir -p /runtime/.master /runtime/gateway /runtime/auth /runtime/players \
        /runtime/monsters /runtime/teams /runtime/encounters /runtime/history \
        /runtime/db-manager /runtime/db-auth /runtime/db-players /runtime/db-monsters \
        /runtime/db-teams /runtime/db-encounters /runtime/redis \
    && chown -R appuser /runtime \
    && dpkg --purge --force-remove-essential --force-remove-protected --force-depends \
        bsdutils libblkid1 liblastlog2-2 libmount1 libsmartcols1 libuuid1 login mount util-linux \
        perl-base libsqlite3-0 libsystemd0 libudev1 ncurses-bin ncurses-base libncursesw6 libtinfo6 \
        libacl1
COPY init.py /opt/init.py
COPY provisioning /opt/provisioning

USER appuser
ENTRYPOINT ["python", "/opt/init.py"]
