from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.core.security import (
    create_access_token,
    get_password_hash,
    verify_password,
)
from app.repo import user_repo
from app.schemas.user import UserCreate


def register_user(db: Session, user_data: UserCreate):

    # Check if email already exists
    existing_user = user_repo.get_by_email(
        db,
        user_data.email
    )

    if existing_user:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Email already registered"
        )

    # Hash password
    hashed_password = get_password_hash(
        user_data.password
    )

    # Data to store in database
    user_data_dict = {
        "email": user_data.email,
        "hashed_password": hashed_password,
    }

    # Create user
    user = user_repo.create(
        db,
        user_data_dict
    )

    return user


def authenticate_user(
    db: Session,
    email: str,
    password: str
):

    # Find user
    user = user_repo.get_by_email(
        db,
        email
    )

    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password"
        )

    # Verify password
    if not verify_password(
        password,
        user.hashed_password
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password"
        )

    # Create JWT
    access_token = create_access_token(
        str(user.id)
    )

    return access_token