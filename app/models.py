"""Вся схема БД (SPEC §6). Новое поле — только миграцией и по согласованию с руководителем."""

from datetime import datetime
from enum import StrEnum

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    Enum,
    ForeignKey,
    Identity,
    MetaData,
    String,
    false,
    func,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

TITLE_MAX = 500
DETAILS_MAX = 5000


class Base(DeclarativeBase):
    metadata = MetaData(
        naming_convention={
            "ix": "ix_%(column_0_label)s",
            "uq": "uq_%(table_name)s_%(column_0_name)s",
            "ck": "ck_%(table_name)s_%(constraint_name)s",
            "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
            "pk": "pk_%(table_name)s",
        }
    )
    type_annotation_map = {datetime: DateTime(timezone=True)}  # noqa: RUF012 — так SQLAlchemy объявляет карту типов


class Tag(StrEnum):
    STUDY = "учёба"
    PERSONAL = "личное"
    PLANS = "планы"


class Source(StrEnum):
    CREATED = "created"
    GENERATED = "generated"
    EXPORTED = "exported"  # импортирована из Excel, слово из ТЗ
    ISSUES = "issues"


def _enum_column(enum: type[StrEnum], name: str) -> Enum:
    """VARCHAR(16) с CHECK: в базу пишется значение («учёба»), а не имя, и новое значение не требует ALTER TYPE."""
    return Enum(
        enum,
        name=name,
        native_enum=False,
        create_constraint=True,
        length=16,
        values_callable=lambda members: [member.value for member in members],
    )


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Identity(), primary_key=True)
    username: Mapped[str] = mapped_column(String(32), unique=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class Todo(Base):
    __tablename__ = "todos"
    __table_args__ = (
        CheckConstraint("length(btrim(title)) > 0", name="title_not_blank"),
        CheckConstraint("completed = (closed_at IS NOT NULL)", name="closed_iff_completed"),
        CheckConstraint(
            "closed_at IS NULL OR closed_at >= created_at", name="closed_after_created"
        ),
    )

    id: Mapped[int] = mapped_column(Identity(), primary_key=True)
    title: Mapped[str] = mapped_column(String(TITLE_MAX))
    details: Mapped[str] = mapped_column(String(DETAILS_MAX), server_default="")
    completed: Mapped[bool] = mapped_column(server_default=false())
    tag: Mapped[Tag] = mapped_column(
        _enum_column(Tag, "tag"), server_default=Tag.PLANS.value, index=True
    )
    source: Mapped[Source] = mapped_column(
        _enum_column(Source, "source"), server_default=Source.CREATED.value
    )
    created_at: Mapped[datetime] = mapped_column(server_default=func.now(), index=True)
    closed_at: Mapped[datetime | None]
    image: Mapped[str | None] = mapped_column(String(80), index=True)
    author_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))

    author: Mapped[User | None] = relationship(lazy="raise")


class ImportLog(Base):
    __tablename__ = "import_log"
    __table_args__ = (CheckConstraint("rows > 0", name="rows_positive"),)

    id: Mapped[int] = mapped_column(Identity(), primary_key=True)
    filename: Mapped[str] = mapped_column(String(255))
    stored_name: Mapped[str] = mapped_column(String(255), unique=True)
    rows: Mapped[int]
    imported_at: Mapped[datetime] = mapped_column(server_default=func.now())
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))

    user: Mapped[User | None] = relationship(lazy="raise")
