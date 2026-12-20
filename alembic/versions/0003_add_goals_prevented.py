"""add goals prevented columns to gk_performances

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-20

Adds expected_goals_conceded, goals_prevented and goals_prevented_p90
(see metrics.xg_faced_metrics). All nullable: FBref rows and any row
ingested without Shot events keep NULL, never 0.
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0003"
down_revision: Union[str, None] = "0002"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

COLUMNS = ("expected_goals_conceded", "goals_prevented", "goals_prevented_p90")


def upgrade() -> None:
    for column in COLUMNS:
        op.add_column("gk_performances", sa.Column(column, sa.Float(), nullable=True))


def downgrade() -> None:
    for column in reversed(COLUMNS):
        op.drop_column("gk_performances", column)
