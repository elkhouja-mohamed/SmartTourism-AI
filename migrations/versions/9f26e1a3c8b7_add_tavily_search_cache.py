"""add persistent Tavily search cache

Revision ID: 9f26e1a3c8b7
Revises: bd5b9fb9dbcf
Create Date: 2026-12-25 16:55:00.000000
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "9f26e1a3c8b7"
down_revision: Union[str, None] = "bd5b9fb9dbcf"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "tavily_search_cache",
        sa.Column("cache_key", sa.String(length=64), nullable=False),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.Column("cached_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("cache_key"),
    )
    op.create_index(
        op.f("ix_tavily_search_cache_cached_at"),
        "tavily_search_cache",
        ["cached_at"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(
        op.f("ix_tavily_search_cache_cached_at"),
        table_name="tavily_search_cache",
    )
    op.drop_table("tavily_search_cache")
