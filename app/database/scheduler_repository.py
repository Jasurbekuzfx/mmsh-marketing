"""SQLite repository for campaign_schedules."""

from __future__ import annotations

import sqlite3
from typing import Optional

from app.database.connection import DatabaseManager
from app.database.models import CampaignSchedule


def _row_to_schedule(row: sqlite3.Row) -> CampaignSchedule:
    return CampaignSchedule(
        id=int(row["id"]),
        campaign_id=int(row["campaign_id"]),
        schedule_type=str(row["schedule_type"]),
        cron_or_time=str(row["cron_or_time"]),
        start_date=str(row["start_date"] or ""),
        end_date=str(row["end_date"] or ""),
        daily_start_time=str(row["daily_start_time"] or "09:00"),
        daily_end_time=str(row["daily_end_time"] or "18:00"),
        weekdays=str(row["weekdays"] or "0,1,2,3,4"),
        interval_minutes=int(row["interval_minutes"]),
        timezone=str(row["timezone"] or "Asia/Tashkent"),
        status=str(row["status"] or "ACTIVE"),
        is_enabled=bool(row["is_enabled"]),
        next_run_at=str(row["next_run_at"]) if row["next_run_at"] else None,
        last_run_at=str(row["last_run_at"]) if row["last_run_at"] else None,
        is_running=bool(row["is_running"]),
    )


_SCHED_COLS = """
    id, campaign_id, schedule_type, cron_or_time,
    start_date, end_date, daily_start_time, daily_end_time,
    weekdays, interval_minutes, timezone, status,
    is_enabled, next_run_at, last_run_at, is_running
"""


class SchedulerRepository:
    """Data access layer for campaign_schedules."""

    def __init__(self, db: DatabaseManager) -> None:
        self._db = db

    def create(self, sched: CampaignSchedule) -> CampaignSchedule:
        with self._db.connection() as conn:
            cursor = conn.execute(
                """
                INSERT INTO campaign_schedules (
                    campaign_id, schedule_type, cron_or_time,
                    start_date, end_date, daily_start_time, daily_end_time,
                    weekdays, interval_minutes, timezone, status,
                    is_enabled, next_run_at, last_run_at, is_running
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    sched.campaign_id,
                    sched.schedule_type,
                    sched.cron_or_time,
                    sched.start_date,
                    sched.end_date,
                    sched.daily_start_time,
                    sched.daily_end_time,
                    sched.weekdays,
                    sched.interval_minutes,
                    sched.timezone,
                    sched.status,
                    1 if sched.is_enabled else 0,
                    sched.next_run_at,
                    sched.last_run_at,
                    1 if sched.is_running else 0,
                ),
            )
            row = conn.execute(
                f"SELECT {_SCHED_COLS} FROM campaign_schedules WHERE id = ?",
                (int(cursor.lastrowid),),
            ).fetchone()
        return _row_to_schedule(row)

    def update(self, sched: CampaignSchedule) -> CampaignSchedule:
        if sched.id is None:
            raise ValueError("Schedule id is required for update.")
        with self._db.connection() as conn:
            conn.execute(
                """
                UPDATE campaign_schedules
                SET campaign_id = ?, schedule_type = ?, cron_or_time = ?,
                    start_date = ?, end_date = ?, daily_start_time = ?, daily_end_time = ?,
                    weekdays = ?, interval_minutes = ?, timezone = ?, status = ?,
                    is_enabled = ?, next_run_at = ?
                WHERE id = ?
                """,
                (
                    sched.campaign_id,
                    sched.schedule_type,
                    sched.cron_or_time,
                    sched.start_date,
                    sched.end_date,
                    sched.daily_start_time,
                    sched.daily_end_time,
                    sched.weekdays,
                    sched.interval_minutes,
                    sched.timezone,
                    sched.status,
                    1 if sched.is_enabled else 0,
                    sched.next_run_at,
                    sched.id,
                ),
            )
            row = conn.execute(
                f"SELECT {_SCHED_COLS} FROM campaign_schedules WHERE id = ?",
                (sched.id,),
            ).fetchone()
        if row is None:
            raise ValueError(f"Schedule id={sched.id} not found.")
        return _row_to_schedule(row)

    def delete(self, schedule_id: int) -> bool:
        with self._db.connection() as conn:
            cursor = conn.execute("DELETE FROM campaign_schedules WHERE id = ?", (schedule_id,))
            return cursor.rowcount > 0

    def get_by_id(self, schedule_id: int) -> Optional[CampaignSchedule]:
        with self._db.connection() as conn:
            row = conn.execute(
                f"SELECT {_SCHED_COLS} FROM campaign_schedules WHERE id = ?",
                (schedule_id,),
            ).fetchone()
        return _row_to_schedule(row) if row is not None else None

    def list_all(self) -> list[CampaignSchedule]:
        with self._db.connection() as conn:
            rows = conn.execute(
                f"SELECT {_SCHED_COLS} FROM campaign_schedules ORDER BY id DESC"
            ).fetchall()
        return [_row_to_schedule(r) for r in rows]

    def set_enabled(self, schedule_id: int, enabled: bool) -> None:
        with self._db.connection() as conn:
            conn.execute(
                "UPDATE campaign_schedules SET is_enabled = ? WHERE id = ?",
                (1 if enabled else 0, schedule_id),
            )

    def set_status(self, schedule_id: int, status: str) -> None:
        with self._db.connection() as conn:
            conn.execute(
                "UPDATE campaign_schedules SET status = ? WHERE id = ?",
                (status, schedule_id),
            )

    def set_running(self, schedule_id: int, running: bool) -> None:
        with self._db.connection() as conn:
            conn.execute(
                "UPDATE campaign_schedules SET is_running = ? WHERE id = ?",
                (1 if running else 0, schedule_id),
            )

    def update_run_times(
        self,
        schedule_id: int,
        last_run_at: Optional[str],
        next_run_at: Optional[str],
        status: Optional[str] = None,
    ) -> None:
        with self._db.connection() as conn:
            if status is not None:
                conn.execute(
                    """
                    UPDATE campaign_schedules
                    SET last_run_at = ?, next_run_at = ?, status = ?
                    WHERE id = ?
                    """,
                    (last_run_at, next_run_at, status, schedule_id),
                )
            else:
                conn.execute(
                    """
                    UPDATE campaign_schedules
                    SET last_run_at = ?, next_run_at = ?
                    WHERE id = ?
                    """,
                    (last_run_at, next_run_at, schedule_id),
                )

    def recover_stale_running(self) -> int:
        with self._db.connection() as conn:
            cursor = conn.execute(
                "UPDATE campaign_schedules SET is_running = 0 WHERE is_running = 1"
            )
            return int(cursor.rowcount or 0)
