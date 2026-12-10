from datetime import datetime, timedelta, timezone
from functools import wraps

import jwt
from flask import abort, current_app, g, request


def issue_token(tenant_id: str, secret: str, algorithm: str = "HS256", ttl_minutes: int = 60) -> str:
    now = datetime.now(timezone.utc)
    claims = {"tenant_id": tenant_id, "iat": now, "exp": now + timedelta(minutes=ttl_minutes)}
    return jwt.encode(claims, secret, algorithm=algorithm)


def tenant_from_header(header: str | None, secret: str, algorithm: str = "HS256") -> str | None:
    if not header or not header.lower().startswith("bearer "):
        return None
    try:
        token = header.split(" ", 1)[1]
        claims = jwt.decode(token, secret, algorithms=[algorithm], options={"require": ["exp", "tenant_id"]})
    except jwt.PyJWTError:
        return None
    return str(claims["tenant_id"])


def require_tenant(view):
    """The tenant comes from the signed token, never from the URL."""

    @wraps(view)
    def wrapper(*args, **kwargs):
        settings = current_app.extensions["settings"]
        tenant_id = tenant_from_header(request.headers.get("Authorization"), settings.jwt_secret, settings.jwt_algorithm)
        if tenant_id is None:
            abort(401, description="missing or invalid bearer token")
        g.tenant_id = tenant_id
        return view(*args, **kwargs)

    return wrapper