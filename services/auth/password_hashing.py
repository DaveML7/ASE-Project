"""Password hashing with a bounded memory cost.

scrypt is slow and memory-hard on purpose (about 32 MiB per hash with Werkzeug's parameters).
A worker serves several requests at once, so without a limit a burst of logins or registrations
could hash in parallel and exceed the container's memory: the load test showed exactly that
(workers killed for lack of memory). Hashes therefore take turns, a few at a time per worker,
while the other requests of the service (token checks, the revocation list) keep flowing.
"""

import os
import threading

from werkzeug.security import check_password_hash, generate_password_hash

CONCURRENT_HASHES = max(1, int(os.getenv("CONCURRENT_HASHES", "1")))
_slots = threading.BoundedSemaphore(CONCURRENT_HASHES)


def hash_password(password: str) -> str:
    """A salted scrypt hash of `password`, computed in one of the limited hashing slots."""
    with _slots:
        return generate_password_hash(password)


def verify_password(stored_hash: str, password: str) -> bool:
    """True if `password` matches `stored_hash` (constant-time comparison inside Werkzeug)."""
    with _slots:
        return check_password_hash(stored_hash, password)
