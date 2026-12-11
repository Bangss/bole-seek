from collections.abc import Iterator

from fastapi import Depends, HTTPException
from typing import Annotated
from sqlalchemy import create_engine, event
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import DeclarativeBase, Session

from .config import DATABASE_URL


class Base(DeclarativeBase):
    pass


engine = create_engine(DATABASE_URL, pool_pre_ping=True)

if engine.dialect.name == "sqlite":
    @event.listens_for(engine, "connect")
    def enable_foreign_keys(connection, _record):
        connection.execute("PRAGMA foreign_keys = ON")


def session() -> Iterator[Session]:
    with Session(engine, expire_on_commit=False) as db:
        yield db


DB = Annotated[Session, Depends(session)]


def commit(db: Session) -> None:
    try:
        db.commit()
    except IntegrityError as error:
        db.rollback()
        raise HTTPException(409, "记录版本或关联已变化，请刷新后重试。") from error


def require(db: Session, model, key: str):
    row = db.get(model, key)
    if row is None:
        raise HTTPException(404, "记录不存在或已删除。")
    return row
