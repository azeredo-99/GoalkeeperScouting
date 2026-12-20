"""add area dominance and sweeper detail columns

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-20

See metrics.area_dominance_metrics and metrics.sweeper_detail_metrics.
All nullable: FBref rows keep NULL, never 0.
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0004"
down_revision: Union[str, None] = "0003"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

COLUMNS = (
    "high_balls_faced",
    "high_balls_claimed",
    "high_balls_punched",
    "high_ball_stop_pct",
    "sweeper_actions_outside_box",
    "sweeper_outside_box_p90",
    "sweeper_claim_pct",
)


def upgrade() -> None:
    for column in COLUMNS:
        op.add_column("gk_performances", sa.Column(column, sa.Float(), nullable=True))


def downgrade() -> None:
    for column in reversed(COLUMNS):
        op.drop_column("gk_performances", column)
