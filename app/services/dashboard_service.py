"""Dashboard business logic service."""

from __future__ import annotations

from app.database.connection import DatabaseManager
from app.database.models import ActivityLogEntry, FreightRate
from app.database.repositories import DashboardRepository, DashboardSummary


class DashboardService:
    """Coordinates dashboard metrics, trends, and activity feeds."""

    def __init__(self, db: DatabaseManager) -> None:
        self._repo = DashboardRepository(db)

    def load_summary(self) -> DashboardSummary:
        return self._repo.get_summary()

    def load_recent_rates(self, limit: int = 8) -> list[FreightRate]:
        return self._repo.get_recent_freight_rates(limit=limit)

    def load_recent_activity(self, limit: int = 12) -> list[ActivityLogEntry]:
        return self._repo.get_recent_activity(limit=limit)

    def load_rate_trend(self, limit: int = 10) -> list[tuple[str, float]]:
        return self._repo.get_rate_trend_series(limit=limit)

    def load_diagnostics(self) -> dict[str, int]:
        return self._repo.get_table_counts()
