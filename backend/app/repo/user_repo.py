from sqlalchemy.orm import Session

from app.models.user import User


def get_by_email(db: Session, email: str):
    return db.query(User).filter(User.email == email).first()


def create(db: Session, user_data: dict):
    user = User(**user_data)

    db.add(user)
    db.commit()
    db.refresh(user)

    return user

def get_by_id(db: Session, user_id):
    return db.query(User).filter(User.id == user_id).first()