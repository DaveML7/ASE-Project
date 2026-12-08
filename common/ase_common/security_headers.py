"""Response headers every service sends (a pure JSON API: nothing to frame, sniff or cache)."""

from flask import g

from .request_context import REQUEST_ID_HEADER

SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "Cache-Control": "no-store",
    "Strict-Transport-Security": "max-age=31536000; includeSubDomains",
    "X-Frame-Options": "DENY",
    "Content-Security-Policy": "default-src 'none'; frame-ancestors 'none'",
    "Referrer-Policy": "no-referrer",
    "Permissions-Policy": "geolocation=(), camera=(), microphone=()",
}


# RFC 6750 section 3: a 401 must say which scheme the client has to use.
CHALLENGE = 'Bearer realm="monster-tamers"'


def apply_security_headers(response):
    """After-request hook: security headers, request id, Bearer challenge on a 401.

    A 204 or 304 has no body, so its media type is removed too.
    """
    for header, value in SECURITY_HEADERS.items():
        response.headers.setdefault(header, value)
    if response.status_code in (204, 304):
        response.headers.pop("Content-Type", None)  # no body, so no media type
    if response.status_code == 401:
        response.headers.setdefault("WWW-Authenticate", CHALLENGE)
    response.headers[REQUEST_ID_HEADER] = getattr(g, "request_id", "-")
    return response
