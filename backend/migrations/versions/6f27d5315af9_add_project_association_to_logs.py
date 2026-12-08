
"""add project association to logs

Revision ID: 6f27d5315af9
Revises: 89fcf059d695
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "6f27d5315af9"
down_revision: Union[str, Sequence[str], None] = "89fcf059d695"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "logs",
        sa.Column("project_id", sa.Uuid(), nullable=False),
    )

    op.alter_column(
        "logs",
        "incident_id",
        existing_type=sa.UUID(),
        nullable=True,
    )

    op.create_index(
        "ix_logs_project_id",
        "logs",
        ["project_id"],
        unique=False,
    )

    op.drop_constraint(
        "logs_incident_id_fkey",
        "logs",
        type_="foreignkey",
    )

    op.create_foreign_key(
        "logs_project_id_fkey",
        "logs",
        "projects",
        ["project_id"],
        ["id"],
        ondelete="CASCADE",
    )

    op.create_foreign_key(
        "logs_incident_id_fkey",
        "logs",
        "incidents",
        ["incident_id"],
        ["id"],
        ondelete="SET NULL",
    )


def downgrade() -> None:
    op.drop_constraint(
        "logs_incident_id_fkey",
        "logs",
        type_="foreignkey",
    )

    op.drop_constraint(
        "logs_project_id_fkey",
        "logs",
        type_="foreignkey",
    )

    op.create_foreign_key(
        "logs_incident_id_fkey",
        "logs",
        "incidents",
        ["incident_id"],
        ["id"],
        ondelete="CASCADE",
    )

    op.drop_index("ix_logs_project_id", table_name="logs")

    op.alter_column(
        "logs",
        "incident_id",
        existing_type=sa.UUID(),
        nullable=False,
    )

    op.drop_column("logs", "project_id")
