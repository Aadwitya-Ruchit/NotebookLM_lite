from datetime import datetime, timedelta, timezone

import jwt
from jwt import PyJWTError
from passlib.context import CryptContext

from app.core.config import settings


# Password hashing
pwd_context = CryptContext(
    schemes=["bcrypt"],
    deprecated="auto"
)


# JWT settings
ALGORITHM = "HS256"


def verify_password(plain: str, hashed: str) -> bool:
    return pwd_context.verify(plain, hashed)


def get_password_hash(password: str) -> str:
    return pwd_context.hash(password)


def _get_secret_key() -> str:
    """Return the configured JWT signing key, failing closed if missing."""
    secret = (settings.SECRET_KEY or "").strip()
    if not secret:
        raise RuntimeError("SECRET_KEY must be configured and non-empty.")
    return secret


def create_access_token(
    subject: str,
    expires_delta: timedelta = timedelta(minutes=30)
) -> str:

    expire = datetime.now(timezone.utc) + expires_delta

    payload = {
        "sub": subject,
        "exp": expire
    }

    return jwt.encode(
        payload,
        _get_secret_key(),
        algorithm=ALGORITHM
    )

def decode_access_token(token: str) -> str:
    secret = _get_secret_key()
    try:
        payload = jwt.decode(
            token,
            secret,
            algorithms=[ALGORITHM]
        )

        subject = payload.get("sub")

        if not subject:
            raise ValueError("Invalid token")

        return subject

    except PyJWTError:
        raise ValueError("Invalid or expired token")