"""add source column to gk_performances

Revision ID: 0002
Revises: 0001
Create Date: 2026-09-13

Adds `source` to `gk_performances` to tell apart rows computed from
StatsBomb events (event by event, via metrics.py) and rows imported from
another source's aggregated statistics (e.g. FBref). The two sources
define some metrics with the same name in different ways -- this column
exists so they are never mixed in a benchmark peer group without saying so.

Backfill: every existing row (all StatsBomb) gets "statsbomb" through
server_default, so the migration does not lose the provenance of data
already stored.
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0002"
down_revision: Union[str, None] = "0001"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "gk_performances",
        sa.Column(
            "source",
            sa.String(),
            nullable=False,
            server_default="statsbomb",
        ),
    )


def downgrade() -> None:
    op.drop_column("gk_performances", "source")
