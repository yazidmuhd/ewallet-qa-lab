from sqlalchemy import create_engine, text
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from app.config import DATABASE_URL

connect_args = {"check_same_thread": False} if DATABASE_URL.startswith("sqlite") else {}
engine = create_engine(DATABASE_URL, connect_args=connect_args, pool_pre_ping=True)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def init_db() -> None:
    from app import models  # noqa: F401  (registers the tables)

    if engine.dialect.name == "postgresql":
        # Several server workers start at once; an advisory lock stops them racing to create tables.
        with engine.begin() as conn:
            conn.execute(text("SELECT pg_advisory_xact_lock(424242)"))
            Base.metadata.create_all(conn)
    else:
        Base.metadata.create_all(engine)
