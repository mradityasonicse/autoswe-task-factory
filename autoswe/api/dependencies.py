import uuid
from typing import Optional

from fastapi import Header, Request

from ..config import config
from ..core.errors import InvalidRequestError, UnauthorizedError
from ..core.service import Actor
from ..core.state import ALLOWED_ROLES


def get_request_id(request: Request) -> str:
    return getattr(request.state, "request_id", str(uuid.uuid4()))


def get_actor(
    request: Request,
    authorization: Optional[str] = Header(default=None),
    x_autoswe_role: Optional[str] = Header(default=None),
    x_autoswe_org: Optional[str] = Header(default=None),
) -> Actor:
    req_id = get_request_id(request)
    if authorization:
        parts = authorization.strip().split(" ", 1)
        if len(parts) != 2 or parts[0].lower() != "bearer":
            raise UnauthorizedError("Invalid Authorization header format. Expected Bearer token.")
        token = parts[1].strip()
        token_info = config.api_tokens.get(token)
        if not token_info:
            raise UnauthorizedError("Invalid or expired API token.")
        return Actor(
            user_id=token_info["user_id"],
            org_id=token_info["org_id"],
            role=token_info["role"],
            request_id=req_id,
        )

    if config.auth_required:
        raise UnauthorizedError("Authentication required. Provide Authorization: Bearer <token>.")

    role = (x_autoswe_role or "admin").strip().lower()
    if role not in ALLOWED_ROLES:
        raise InvalidRequestError(f"Invalid role '{role}'. Allowed: {sorted(ALLOWED_ROLES)}")

    return Actor(
        user_id=f"usr_local_{role}",
        org_id=(x_autoswe_org or config.default_org_id).strip(),
        role=role,
        request_id=req_id,
    )
