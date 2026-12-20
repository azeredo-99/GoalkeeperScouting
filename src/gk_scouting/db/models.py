"""
SQLAlchemy model for `gk_performances`.

Maps the output of
`build_scouting_table(events, gk_events, gk_passes, context_columns=CONTEXT_COLUMNS)`
(see `gk_scouting.metrics`) -- no column here is made up; each was checked
by running that function on the event data.

Player identity is the NAME (`player_name`), not a stable `player_id`.
StatsBomb's `player_id` exists at event level but is dropped by the
`groupby("player", ...)` calls inside `metrics.py` before the final
table. The same goalkeeper spelt differently by two sources is handled
by the alias list (see `player_identity.py`), not by this table.
"""

from sqlalchemy import Float, Integer, PrimaryKeyConstraint, String
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class GKPerformance(Base):
    """
    One row = one goalkeeper, in one competition, in one season.

    Unique key: (player_name, competition_id, season_id) -- the same as
    the `MultiIndex` `build_scouting_table` produces when called with
    `context_columns=CONTEXT_COLUMNS`.
    """

    __tablename__ = "gk_performances"
    __table_args__ = (
        PrimaryKeyConstraint(
            "player_name", "competition_id", "season_id",
            name="pk_gk_performances",
        ),
    )

    # --- identidade -----------------------------------------------------
    player_name: Mapped[str] = mapped_column(String, nullable=False)
    competition_id: Mapped[int] = mapped_column(Integer, nullable=False)
    season_id: Mapped[int] = mapped_column(Integer, nullable=False)

    # --- provenance --------------------------------------------------------
    # "statsbomb" (event by event, see metrics.py) or "fbref" (statistics
    # already aggregated by FBref/Sports Reference). The two sources compute
    # metrics with the same name DIFFERENTLY -- this column exists so they
    # are never mixed in a peer group without saying so. `ingest()`
    # (db/ingest.py) always sets "statsbomb" before writing; the FBref
    # import sets "fbref" in its own pipeline.
    source: Mapped[str] = mapped_column(String, nullable=False, server_default="statsbomb")

    # --- minutes (always present: a player is only in the table if he has
    #     minutes -- see goalkeeper_minutes_by_match in metrics.py) --------
    minutes: Mapped[float] = mapped_column(Float, nullable=False)

    # --- shot stopping ----------------------------------------------------
    shots_faced: Mapped[float | None] = mapped_column(Float, nullable=True)
    shots_saved: Mapped[float | None] = mapped_column(Float, nullable=True)
    goals_conceded: Mapped[float | None] = mapped_column(Float, nullable=True)
    save_pct: Mapped[float | None] = mapped_column(Float, nullable=True)
    shots_faced_p90: Mapped[float | None] = mapped_column(Float, nullable=True)
    # Goals prevented against calibrated StatsBomb xG (see
    # metrics.xg_faced_metrics). NULL for FBref rows: that export has no
    # usable xG/PSxG values.
    expected_goals_conceded: Mapped[float | None] = mapped_column(Float, nullable=True)
    goals_prevented: Mapped[float | None] = mapped_column(Float, nullable=True)
    goals_prevented_p90: Mapped[float | None] = mapped_column(Float, nullable=True)

    # --- area dominance (see metrics.area_dominance_metrics) -------------
    high_balls_faced: Mapped[float | None] = mapped_column(Float, nullable=True)
    high_balls_claimed: Mapped[float | None] = mapped_column(Float, nullable=True)
    high_balls_punched: Mapped[float | None] = mapped_column(Float, nullable=True)
    high_ball_stop_pct: Mapped[float | None] = mapped_column(Float, nullable=True)

    # --- sweeper keeper ------------------------------------------------------
    # Nullable by design: a goalkeeper who never left his line does not
    # appear in sweeper_keeper_metrics() -- not a persistence bug.
    sweeper_actions: Mapped[float | None] = mapped_column(Float, nullable=True)
    avg_distance_from_goal: Mapped[float | None] = mapped_column(Float, nullable=True)
    max_distance_from_goal: Mapped[float | None] = mapped_column(Float, nullable=True)
    sweeper_actions_p90: Mapped[float | None] = mapped_column(Float, nullable=True)
    # See metrics.sweeper_detail_metrics.
    sweeper_actions_outside_box: Mapped[float | None] = mapped_column(Float, nullable=True)
    sweeper_outside_box_p90: Mapped[float | None] = mapped_column(Float, nullable=True)
    sweeper_claim_pct: Mapped[float | None] = mapped_column(Float, nullable=True)

    # --- distribution --------------------------------------------------------
    total_passes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    pass_success_pct: Mapped[float | None] = mapped_column(Float, nullable=True)
    avg_pass_length: Mapped[float | None] = mapped_column(Float, nullable=True)
    long_ball_pct: Mapped[float | None] = mapped_column(Float, nullable=True)

    def __repr__(self) -> str:
        return (
            f"GKPerformance(player_name={self.player_name!r}, "
            f"competition_id={self.competition_id}, season_id={self.season_id}, "
            f"minutes={self.minutes})"
        )
