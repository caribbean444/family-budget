import os
from datetime import date

from sqlalchemy import (
    JSON,
    BigInteger,
    CheckConstraint,
    ForeignKey,
    UniqueConstraint,
    create_engine,
    event,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column

URL = os.getenv("DATABASE_URL", "sqlite:///family.db")
engine = create_engine(URL, pool_pre_ping=True)
if engine.dialect.name == "sqlite":

    @event.listens_for(engine, "connect")
    def pragmas(conn, _):
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute("PRAGMA busy_timeout=10000")


def db():
    with Session(engine) as session:
        yield session


class Base(DeclarativeBase):
    pass


class Family(Base):
    __tablename__ = "families"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str]
    demo: Mapped[bool] = mapped_column(default=False)


class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    family: Mapped[int] = mapped_column(ForeignKey("families.id"), index=True)
    name: Mapped[str]
    login: Mapped[str] = mapped_column(unique=True)
    password: Mapped[str]
    role: Mapped[str]


class Ticket(Base):
    __tablename__ = "sessions"
    digest: Mapped[str] = mapped_column(primary_key=True)
    user: Mapped[int] = mapped_column(ForeignKey("users.id"))
    expires: Mapped[int] = mapped_column(BigInteger)


class Invite(Base):
    __tablename__ = "invites"
    digest: Mapped[str] = mapped_column(primary_key=True)
    family: Mapped[int] = mapped_column(ForeignKey("families.id"))
    role: Mapped[str]
    expires: Mapped[int] = mapped_column(BigInteger)


class Account(Base):
    __tablename__ = "accounts"
    id: Mapped[int] = mapped_column(primary_key=True)
    family: Mapped[int] = mapped_column(ForeignKey("families.id"), index=True)
    name: Mapped[str]
    initial: Mapped[int] = mapped_column(BigInteger)
    target: Mapped[int] = mapped_column(BigInteger, default=0)
    __table_args__ = (UniqueConstraint("family", "name"),)


class Entry(Base):
    __tablename__ = "entries"
    id: Mapped[int] = mapped_column(primary_key=True)
    family: Mapped[int] = mapped_column(ForeignKey("families.id"), index=True)
    author: Mapped[int] = mapped_column(ForeignKey("users.id"))
    account: Mapped[int] = mapped_column(ForeignKey("accounts.id"))
    destination: Mapped[int | None] = mapped_column(ForeignKey("accounts.id"))
    kind: Mapped[str]
    category: Mapped[str]
    amount: Mapped[int] = mapped_column(BigInteger)
    day: Mapped[date] = mapped_column(index=True)
    note: Mapped[str]
    planned: Mapped[bool]
    salary_id: Mapped[int | None]
    receipt: Mapped[dict | None] = mapped_column(JSON)
    source_key: Mapped[str | None] = mapped_column(unique=True, index=True)
    __table_args__ = (
        CheckConstraint("amount > 0"),
        CheckConstraint(
            "(kind='transfer' AND destination IS NOT NULL AND destination<>account) OR (kind IN ('income','expense') AND destination IS NULL)"
        ),
    )


class Budget(Base):
    __tablename__ = "budgets"
    family: Mapped[int] = mapped_column(ForeignKey("families.id"), primary_key=True)
    month: Mapped[str] = mapped_column(primary_key=True)
    category: Mapped[str] = mapped_column(primary_key=True)
    amount: Mapped[int] = mapped_column(BigInteger)


class Salary(Base):
    __tablename__ = "salaries"
    id: Mapped[int] = mapped_column(primary_key=True)
    family: Mapped[int] = mapped_column(ForeignKey("families.id"))
    author: Mapped[int] = mapped_column(ForeignKey("users.id"))
    account: Mapped[int] = mapped_column(ForeignKey("accounts.id"))
    person: Mapped[str]
    payday: Mapped[int]
    amount: Mapped[int] = mapped_column(BigInteger)
    next_month: Mapped[date]
    __table_args__ = (UniqueConstraint("family", "person", "payday", "account"),)
