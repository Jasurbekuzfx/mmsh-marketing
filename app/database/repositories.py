"""Data access repositories for SQLite tables."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from app.database.connection import DatabaseManager
from app.database.models import ActivityLogEntry, FreightRate


@dataclass(slots=True)
class DashboardSummary:
    """Aggregated counts and metrics read from SQLite."""

    active_accounts: int
    total_accounts: int
    active_groups: int
    total_groups: int
    selected_groups: int
    freight_records: int
    avg_freight_price: Optional[float]
    active_campaigns: int
    messages_sent_total: int
    board_loads_total: int
    board_loads_new: int


class DashboardRepository:
    """Read-only queries powering the Dashboard module."""

    def __init__(self, db: DatabaseManager) -> None:
        self._db = db

    def get_summary(self) -> DashboardSummary:
        with self._db.connection() as conn:
            acc_row = conn.execute(
                """
                SELECT
                    COUNT(*) AS total,
                    SUM(CASE WHEN status = 'connected' THEN 1 ELSE 0 END) AS active
                FROM telegram_accounts
                """
            ).fetchone()

            grp_row = conn.execute(
                """
                SELECT
                    COUNT(*) AS total,
                    SUM(CASE WHEN is_active = 1 THEN 1 ELSE 0 END) AS active,
                    SUM(CASE WHEN is_selected = 1 AND can_send_messages = 1 AND permits_promotional = 1 THEN 1 ELSE 0 END) AS selected
                FROM telegram_groups
                """
            ).fetchone()

            board_row = conn.execute(
                """
                SELECT
                    COUNT(*) AS total,
                    SUM(CASE WHEN status = 'NEW' THEN 1 ELSE 0 END) AS new_cnt
                FROM board_synced_cargos
                """
            ).fetchone()

            rate_row = conn.execute(
                """
                SELECT
                    COUNT(*) AS total,
                    AVG(price) AS avg_price
                FROM freight_rates
                """
            ).fetchone()

            camp_row = conn.execute(
                """
                SELECT COUNT(*) AS active
                FROM campaigns
                WHERE status IN ('active', 'scheduled')
                """
            ).fetchone()

            sent_row = conn.execute(
                """
                SELECT COUNT(*) AS sent_total
                FROM sending_history
                WHERE status = 'sent'
                """
            ).fetchone()

        return DashboardSummary(
            active_accounts=int(acc_row["active"] or 0),
            total_accounts=int(acc_row["total"] or 0),
            active_groups=int(grp_row["active"] or 0),
            total_groups=int(grp_row["total"] or 0),
            selected_groups=int(grp_row["selected"] or 0),
            freight_records=int(rate_row["total"] or 0),
            avg_freight_price=(
                round(float(rate_row["avg_price"]), 2)
                if rate_row["avg_price"] is not None
                else None
            ),
            active_campaigns=int(camp_row["active"] or 0),
            messages_sent_total=int(sent_row["sent_total"] or 0),
            board_loads_total=int(board_row["total"] or 0),
            board_loads_new=int(board_row["new_cnt"] or 0),
        )

    def get_recent_freight_rates(self, limit: int = 8) -> list[FreightRate]:
        with self._db.connection() as conn:
            rows = conn.execute(
                """
                SELECT id, origin, destination, vehicle_type, cargo_type,
                       weight_tons, volume_m3, price, currency, rate_date,
                       source, notes, created_at
                FROM freight_rates
                ORDER BY rate_date DESC, id DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()

        return [
            FreightRate(
                id=row["id"],
                origin=row["origin"],
                destination=row["destination"],
                vehicle_type=row["vehicle_type"],
                cargo_type=row["cargo_type"],
                weight_tons=float(row["weight_tons"]),
                volume_m3=float(row["volume_m3"]),
                price=float(row["price"]),
                currency=row["currency"],
                rate_date=row["rate_date"],
                source=row["source"],
                notes=row["notes"],
                created_at=row["created_at"],
            )
            for row in rows
        ]

    def get_recent_activity(self, limit: int = 12) -> list[ActivityLogEntry]:
        with self._db.connection() as conn:
            rows = conn.execute(
                """
                SELECT id, module, level, message, created_at
                FROM activity_logs
                ORDER BY id DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()

        return [
            ActivityLogEntry(
                id=row["id"],
                module=row["module"],
                level=row["level"],
                message=row["message"],
                created_at=row["created_at"],
            )
            for row in rows
        ]

    def get_rate_trend_series(self, limit: int = 10) -> list[tuple[str, float]]:
        """Return average freight price grouped by rate_date (ascending)."""
        with self._db.connection() as conn:
            rows = conn.execute(
                """
                SELECT rate_date, AVG(price) AS avg_price
                FROM freight_rates
                GROUP BY rate_date
                ORDER BY rate_date DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()

        return [
            (str(row["rate_date"]), round(float(row["avg_price"]), 2))
            for row in reversed(rows)
        ]

    def get_table_counts(self) -> dict[str, int]:
        """Return row counts for core tables for system diagnostics."""
        tables = (
            "telegram_accounts",
            "telegram_groups",
            "freight_rates",
            "message_templates",
            "campaigns",
            "campaign_schedules",
            "sending_history",
            "activity_logs",
        )
        counts: dict[str, int] = {}
        with self._db.connection() as conn:
            for table in tables:
                row = conn.execute(f"SELECT COUNT(*) AS cnt FROM {table}").fetchone()
                counts[table] = int(row["cnt"] or 0)
        return counts


class SettingsRepository:
    """Persist and read key-value settings in SQLite."""

    def __init__(self, db: DatabaseManager) -> None:
        self._db = db

    def get(self, key: str, default: str = "") -> str:
        with self._db.connection() as conn:
            row = conn.execute(
                "SELECT value FROM app_settings WHERE key = ?",
                (key,),
            ).fetchone()
        return str(row["value"]) if row else default

    def set(self, key: str, value: str) -> None:
        with self._db.connection() as conn:
            conn.execute(
                """
                INSERT INTO app_settings (key, value, updated_at)
                VALUES (?, ?, datetime('now'))
                ON CONFLICT(key) DO UPDATE SET
                    value = excluded.value,
                    updated_at = datetime('now')
                """,
                (key, value),
            )
