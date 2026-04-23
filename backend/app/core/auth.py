import hashlib
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from app.core.config import settings

_bearer = HTTPBearer(auto_error=False)


def _hash(password: str) -> str:
    return hashlib.sha256(password.encode()).hexdigest()


def get_admin_token() -> str:
    """Returns the expected Bearer token for the configured admin password."""
    return _hash(settings.admin_password)


def require_admin(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer),
) -> None:
    """FastAPI dependency — raises 401 if the Bearer token is missing or wrong."""
    if credentials is None or credentials.credentials != get_admin_token():
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or missing admin token.",
            headers={"WWW-Authenticate": "Bearer"},
        )
