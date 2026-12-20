from sqlalchemy.orm import Session

from database.db import SessionLocal


def get_db():
    db: Session = SessionLocal()

    try:
        yield db

    finally:
        db.close() #delete the uncommited query so no need of rollback in the commit fuc