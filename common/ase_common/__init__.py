"""Shared library of the Monster Tamers microservices."""

from .api_responses import created, error
from .app_factory import create_app
from .concurrent_calls import run_concurrently
from .config import CA_CERT, JWT_MAX_SESSION_SECONDS, JWT_TTL_SECONDS, SERVICE_URLS
from .db_errors import retry_on_conflict
from .db_manager_client import DB, DbError
from .http_cache import cacheable, cacheable_json
from .key_store import KeyError_, clear_cache, jwt_public_key, service_private_key
from .logging_setup import log_event
from .monster_serializer import (
    MONSTER_MAX_LEVEL,
    MONSTER_XP_PER_LEVEL,
    collection_entry,
    monster_public,
)
from .rate_limiter import RateLimiter
from .request_context import REQUEST_ID_HEADER
from .request_parsing import json_object, parse_limit
from .resilience import CircuitBreaker, CircuitOpen, guarded_request
from .revocation import RevocationList, RevocationUnavailable, shared_revocations, use_revocations
from .secret_files import SecretError, read_secret
from .service_client import call_service, peer_session
from .service_identity import require_service, service_token
from .url_converters import is_row_id
from .user_tokens import bearer_token, decode_token, issue_token, require_jwt
from .view_decorators import loopback_only, owned_resource, with_json_body

__all__ = [
    "log_event",
    "CA_CERT",
    "DB",
    "JWT_MAX_SESSION_SECONDS",
    "JWT_TTL_SECONDS",
    "REQUEST_ID_HEADER",
    "SERVICE_URLS",
    "CircuitBreaker",
    "CircuitOpen",
    "DbError",
    "KeyError_",
    "RateLimiter",
    "RevocationList",
    "RevocationUnavailable",
    "SecretError",
    "bearer_token",
    "cacheable",
    "cacheable_json",
    "created",
    "call_service",
    "clear_cache",
    "MONSTER_MAX_LEVEL",
    "MONSTER_XP_PER_LEVEL",
    "collection_entry",
    "create_app",
    "decode_token",
    "error",
    "guarded_request",
    "issue_token",
    "json_object",
    "loopback_only",
    "jwt_public_key",
    "monster_public",
    "owned_resource",
    "is_row_id",
    "parse_limit",
    "peer_session",
    "read_secret",
    "require_jwt",
    "retry_on_conflict",
    "require_service",
    "run_concurrently",
    "service_private_key",
    "service_token",
    "shared_revocations",
    "use_revocations",
    "with_json_body",
]
