# The shared store: Redis keeps the rate-limit counters and the service tokens already used, so that
# every gateway process and every service sees the same state. It listens only with TLS and a
# password that the `init` job generated (nothing is baked in); there is no persistence: losing it
# only resets the counters, which the services then rebuild.
FROM redis:8.12-alpine

# The compose file runs this image as the unprivileged `redis` user, so the privilege-dropping
# helper gosu (a Go binary with known stdlib CVEs) is never used: delete that unused binary.
RUN ["/bin/sh", "-c", "rm -f /usr/local/bin/gosu"]

# Pick up Alpine security fixes published after the base image was built.
RUN apk upgrade --no-cache

USER redis
