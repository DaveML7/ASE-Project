"""Shared gunicorn settings for every microservice."""

import json
import os
import ssl

import gunicorn
import gunicorn.util
from ase_common.logging_setup import logging_config

# Do not advertise the server software/version in the `Server` header.
gunicorn.SERVER = "monster-tamers"

# Where and how to listen: TLS with the certificate the init job gave this container, on the
# port named by the environment (set in the image, overridable by compose).
bind = f"0.0.0.0:{os.getenv('PORT', '5000')}"
certfile = "/run/app-config/tls.crt"
keyfile = "/run/app-config/tls.key"
# Mutual TLS between services: with REQUIRE_CLIENT_CERT=1 a caller must present a certificate issued
# by the project CA (every service has one), or the handshake fails before any request is read. The
# gateway is the exception: browsers and API clients reach it without a certificate.
ca_certs = "/run/app-config/ca.crt"
cert_reqs = ssl.CERT_REQUIRED if os.getenv("REQUIRE_CLIENT_CERT") == "1" else ssl.CERT_NONE

# Services mostly wait on the network (other services, the database), so each worker serves
# several requests at once with threads.
workers = int(os.getenv("WORKERS", "2"))
threads = int(os.getenv("THREADS", "4"))

# Logs go to the container's stdout (collected and rotated by Docker). The services write one
# line per request themselves (ase_common/logging_setup.py: time, level, service, request id,
# method, path, status, duration); gunicorn's own messages use the same format and its
# access log stays off, so nothing is printed twice.
accesslog = None
logconfig_dict = logging_config()

# Hung or very slow requests are cut instead of holding a worker forever.
timeout = int(os.getenv("GUNICORN_TIMEOUT", "30"))
graceful_timeout = 20
keepalive = 75  # longer than any client pool idles, so a reused connection is never half-closed

# The control socket is an extra management surface that nothing here needs.
control_socket_disable = True

# Recycle each worker after a number of requests (with jitter so they do not restart
# together): a slow leak can never grow without bound. The gateway sets MAX_REQUESTS=0
# because it keeps the rate-limit counters in memory and must not lose them.
max_requests = int(os.getenv("MAX_REQUESTS", "2000"))
max_requests_jitter = max_requests // 10

# Heartbeat files on a RAM disk: no disk I/O on the request path.
worker_tmp_dir = "/dev/shm"  # nosec B108 - private tmpfs inside the container


def ssl_context(conf, default_ssl_context_factory):
    """Accept TLS 1.3 only: every client in this system (services, browsers, curl) supports it."""
    context = default_ssl_context_factory()
    context.minimum_version = ssl.TLSVersion.TLSv1_3
    return context


def _json_error(sock, status_int, reason, mesg):
    """Requests refused by gunicorn itself (URI or headers too large, broken HTTP, bad TLS)
    never reach Flask, so they would be an HTML page: answer in the API's JSON shape instead.
    The parser's own message is not echoed back (it can quote the client's input)."""
    body = json.dumps(
        {"error": reason, "message": "the request was refused before it reached the service"}
    ).encode()
    head = (
        f"HTTP/1.1 {status_int} {reason}\r\nContent-Type: application/json\r\n"
        f"Content-Length: {len(body)}\r\nCache-Control: no-store\r\n"
        "X-Content-Type-Options: nosniff\r\nConnection: close\r\n\r\n"
    )
    try:
        sock.sendall(head.encode("latin-1") + body)
    except OSError:
        pass  # the client already went away


gunicorn.util.write_error = _json_error
