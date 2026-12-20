"""Establish the initial migration baseline.

Revision ID: 0001_baseline
Revises:
"""
from typing import Sequence, Union

revision: str = "0001_baseline"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Business tables wait for approval of the domain/data architecture.
    pass


def downgrade() -> None:
    pass
