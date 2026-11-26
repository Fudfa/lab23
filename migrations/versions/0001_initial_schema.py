"""Вся схема SPEC §6: users, import_log, todos.

Revision ID: 0001
Revises:
Create Date: 2026-11-26 09:23:09.804201

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0001"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("id", sa.Integer(), sa.Identity(always=False), nullable=False),
        sa.Column("username", sa.String(length=32), nullable=False),
        sa.Column("password_hash", sa.String(length=255), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_users")),
        sa.UniqueConstraint("username", name=op.f("uq_users_username")),
    )
    op.create_table(
        "import_log",
        sa.Column("id", sa.Integer(), sa.Identity(always=False), nullable=False),
        sa.Column("filename", sa.String(length=255), nullable=False),
        sa.Column("stored_name", sa.String(length=255), nullable=False),
        sa.Column("rows", sa.Integer(), nullable=False),
        sa.Column(
            "imported_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("user_id", sa.Integer(), nullable=True),
        sa.CheckConstraint("rows > 0", name=op.f("ck_import_log_rows_positive")),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_import_log_user_id_users"), ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_import_log")),
        sa.UniqueConstraint("stored_name", name=op.f("uq_import_log_stored_name")),
    )
    op.create_table(
        "todos",
        sa.Column("id", sa.Integer(), sa.Identity(always=False), nullable=False),
        sa.Column("title", sa.String(length=500), nullable=False),
        sa.Column("details", sa.String(length=5000), server_default="", nullable=False),
        sa.Column("completed", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column(
            "tag",
            sa.Enum(
                "учёба",
                "личное",
                "планы",
                name=op.f("ck_todos_tag"),
                native_enum=False,
                create_constraint=True,
                length=16,
            ),
            server_default="планы",
            nullable=False,
        ),
        sa.Column(
            "source",
            sa.Enum(
                "created",
                "generated",
                "exported",
                "issues",
                name=op.f("ck_todos_source"),
                native_enum=False,
                create_constraint=True,
                length=16,
            ),
            server_default="created",
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("closed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("image", sa.String(length=80), nullable=True),
        sa.Column("author_id", sa.Integer(), nullable=True),
        sa.CheckConstraint(
            "closed_at IS NULL OR closed_at >= created_at",
            name=op.f("ck_todos_closed_after_created"),
        ),
        sa.CheckConstraint(
            "completed = (closed_at IS NOT NULL)", name=op.f("ck_todos_closed_iff_completed")
        ),
        sa.CheckConstraint("length(btrim(title)) > 0", name=op.f("ck_todos_title_not_blank")),
        sa.ForeignKeyConstraint(
            ["author_id"], ["users.id"], name=op.f("fk_todos_author_id_users"), ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_todos")),
    )
    op.create_index(op.f("ix_todos_created_at"), "todos", ["created_at"], unique=False)
    op.create_index(op.f("ix_todos_image"), "todos", ["image"], unique=False)
    op.create_index(op.f("ix_todos_tag"), "todos", ["tag"], unique=False)


def downgrade() -> None:
    op.drop_index(op.f("ix_todos_tag"), table_name="todos")
    op.drop_index(op.f("ix_todos_image"), table_name="todos")
    op.drop_index(op.f("ix_todos_created_at"), table_name="todos")
    op.drop_table("todos")
    op.drop_table("import_log")
    op.drop_table("users")
