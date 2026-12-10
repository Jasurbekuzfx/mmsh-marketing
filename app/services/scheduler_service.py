"""Campaign Scheduler service with Asia/Tashkent timezone, restart recovery, and safety locks."""

from __future__ import annotations

import logging
import threading
from datetime import date, datetime, time, timedelta
from typing import Optional
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from app.core.exceptions import AppError
from app.database.campaign_repository import CampaignRepository
from app.database.connection import DatabaseManager
from app.database.models import CampaignSchedule
from app.database.scheduler_repository import SchedulerRepository
from app.database.telegram_repository import TelegramGroupRepository
from app.services.campaign_service import CampaignService, CampaignValidationError

logger = logging.getLogger("freight_intelligence.scheduler")

DEFAULT_TIMEZONE = "Asia/Tashkent"
SUPPORTED_INTERVALS: tuple[int, ...] = (10, 15, 30, 60)


class ScheduleValidationError(AppError):
    """Raised when schedule parameters are invalid."""


def parse_timezone(tz_name: str) -> ZoneInfo:
    clean = (tz_name or DEFAULT_TIMEZONE).strip()
    try:
        return ZoneInfo(clean)
    except ZoneInfoNotFoundError as exc:
        raise ScheduleValidationError(f"Unsupported timezone: '{clean}'") from exc


def parse_weekdays(weekdays_csv: str) -> set[int]:
    result: set[int] = set()
    for part in weekdays_csv.split(","):
        p = part.strip()
        if p.isdigit():
            val = int(p)
            if 0 <= val <= 6:
                result.add(val)
    return result


def _parse_hhmm(val: str) -> time:
    try:
        parts = val.strip().split(":")
        return time(hour=int(parts[0]), minute=int(parts[1]))
    except Exception as exc:
        raise ScheduleValidationError(f"Invalid HH:MM time '{val}'") from exc


def compute_next_execution(
    sched: CampaignSchedule,
    now_dt: Optional[datetime] = None,
) -> Optional[datetime]:
    """Compute the next timezone-aware execution timestamp respecting dates, weekdays, and window."""
    if not sched.is_enabled or sched.status in ("PAUSED", "DISABLED", "COMPLETED"):
        return None

    tz = parse_timezone(sched.timezone)
    now = (now_dt.astimezone(tz) if now_dt else datetime.now(tz)).replace(second=0, microsecond=0)

    weekdays = parse_weekdays(sched.weekdays)
    if not weekdays:
        return None

    start_t = _parse_hhmm(sched.daily_start_time)
    end_t = _parse_hhmm(sched.daily_end_time)
    if end_t < start_t:
        raise ScheduleValidationError("Daily end time must be after daily start time.")

    interval = max(1, int(sched.interval_minutes))

    start_d = date.fromisoformat(sched.start_date) if sched.start_date else now.date()
    end_d = date.fromisoformat(sched.end_date) if sched.end_date else (now.date() + timedelta(days=365))

    if end_d < start_d:
        raise ScheduleValidationError("End date must be on or after start date.")

    # Do not trigger at or before last_run_at
    min_allowed = now
    if sched.last_run_at:
        try:
            last_dt = datetime.fromisoformat(sched.last_run_at).astimezone(tz)
            next_from_last = (last_dt + timedelta(minutes=interval)).replace(second=0, microsecond=0)
            if next_from_last > min_allowed:
                min_allowed = next_from_last
        except ValueError:
            pass

    cursor_date = max(start_d, min_allowed.date())
    max_date = min(end_d, cursor_date + timedelta(days=366))

    while cursor_date <= max_date:
        if cursor_date.weekday() in weekdays:
            slot = datetime.combine(cursor_date, start_t, tzinfo=tz)
            window_end = datetime.combine(cursor_date, end_t, tzinfo=tz)
            while slot <= window_end:
                if slot >= min_allowed:
                    return slot
                slot += timedelta(minutes=interval)
        cursor_date += timedelta(days=1)

    return None


class SchedulerService:
    """Manages campaign schedules and executes due runs safely without duplicates."""

    def __init__(
        self,
        db: DatabaseManager,
        campaign_service: CampaignService,
    ) -> None:
        self._repo = SchedulerRepository(db)
        self._campaigns = CampaignRepository(db)
        self._logs = TelegramGroupRepository(db)
        self._campaign_service = campaign_service
        self._exec_lock = threading.Lock()
        self._active_campaigns: set[int] = set()

    def recover_on_startup(self) -> int:
        """Reset stale running flags and recompute missing next_run_at for active schedules."""
        recovered = self._repo.recover_stale_running()
        for sched in self._repo.list_all():
            if sched.is_enabled and sched.status == "ACTIVE":
                nxt = compute_next_execution(sched)
                nxt_str = nxt.isoformat() if nxt else None
                new_status = "ACTIVE" if nxt is not None else "COMPLETED"
                self._repo.update_run_times(sched.id, sched.last_run_at, nxt_str, status=new_status)
        if recovered:
            self._logs.log_activity("Scheduler", "INFO", f"Recovered {recovered} interrupted schedule(s).")
        return recovered

    def create_schedule(
        self,
        *,
        campaign_id: int,
        start_date: str,
        end_date: str,
        daily_start_time: str,
        daily_end_time: str,
        weekdays: str,
        interval_minutes: int,
        timezone_name: str = DEFAULT_TIMEZONE,
        is_enabled: bool = True,
    ) -> CampaignSchedule:
        self._validate_inputs(
            campaign_id=campaign_id,
            start_date=start_date,
            end_date=end_date,
            daily_start_time=daily_start_time,
            daily_end_time=daily_end_time,
            weekdays=weekdays,
            interval_minutes=interval_minutes,
            timezone_name=timezone_name,
        )
        draft = CampaignSchedule(
            id=None,
            campaign_id=campaign_id,
            schedule_type="interval",
            cron_or_time=f"{daily_start_time}-{daily_end_time}/{interval_minutes}m",
            start_date=start_date,
            end_date=end_date,
            daily_start_time=daily_start_time,
            daily_end_time=daily_end_time,
            weekdays=weekdays,
            interval_minutes=int(interval_minutes),
            timezone=timezone_name,
            status="ACTIVE" if is_enabled else "DISABLED",
            is_enabled=is_enabled,
        )
        nxt = compute_next_execution(draft)
        draft.next_run_at = nxt.isoformat() if nxt else None
        created = self._repo.create(draft)
        self._logs.log_activity("Scheduler", "INFO", f"Created schedule #{created.id} for campaign #{campaign_id}.")
        return created

    def update_schedule(
        self,
        schedule_id: int,
        *,
        campaign_id: int,
        start_date: str,
        end_date: str,
        daily_start_time: str,
        daily_end_time: str,
        weekdays: str,
        interval_minutes: int,
        timezone_name: str = DEFAULT_TIMEZONE,
        is_enabled: bool = True,
    ) -> CampaignSchedule:
        existing = self._repo.get_by_id(schedule_id)
        if existing is None:
            raise ScheduleValidationError("Schedule not found.")
        self._validate_inputs(
            campaign_id=campaign_id,
            start_date=start_date,
            end_date=end_date,
            daily_start_time=daily_start_time,
            daily_end_time=daily_end_time,
            weekdays=weekdays,
            interval_minutes=interval_minutes,
            timezone_name=timezone_name,
        )
        updated = CampaignSchedule(
            id=schedule_id,
            campaign_id=campaign_id,
            schedule_type="interval",
            cron_or_time=f"{daily_start_time}-{daily_end_time}/{interval_minutes}m",
            start_date=start_date,
            end_date=end_date,
            daily_start_time=daily_start_time,
            daily_end_time=daily_end_time,
            weekdays=weekdays,
            interval_minutes=int(interval_minutes),
            timezone=timezone_name,
            status="ACTIVE" if is_enabled else "DISABLED",
            is_enabled=is_enabled,
            last_run_at=existing.last_run_at,
        )
        nxt = compute_next_execution(updated)
        updated.next_run_at = nxt.isoformat() if nxt else None
        return self._repo.update(updated)

    def delete_schedule(self, schedule_id: int) -> bool:
        return self._repo.delete(schedule_id)

    def list_schedules(self) -> list[CampaignSchedule]:
        return self._repo.list_all()

    def pause_schedule(self, schedule_id: int) -> None:
        self._repo.set_status(schedule_id, "PAUSED")

    def resume_schedule(self, schedule_id: int) -> None:
        sched = self._repo.get_by_id(schedule_id)
        if sched is None:
            return
        sched.status = "ACTIVE"
        sched.is_enabled = True
        nxt = compute_next_execution(sched)
        self._repo.set_enabled(schedule_id, True)
        self._repo.update_run_times(
            schedule_id,
            sched.last_run_at,
            nxt.isoformat() if nxt else None,
            status="ACTIVE" if nxt else "COMPLETED",
        )

    def set_enabled(self, schedule_id: int, enabled: bool) -> None:
        sched = self._repo.get_by_id(schedule_id)
        if sched is None:
            return
        self._repo.set_enabled(schedule_id, enabled)
        if enabled:
            sched.is_enabled = True
            sched.status = "ACTIVE"
            nxt = compute_next_execution(sched)
            self._repo.update_run_times(
                schedule_id,
                sched.last_run_at,
                nxt.isoformat() if nxt else None,
                status="ACTIVE" if nxt else "COMPLETED",
            )
        else:
            self._repo.update_run_times(schedule_id, sched.last_run_at, None, status="DISABLED")

    def is_due(self, sched: CampaignSchedule, now_dt: Optional[datetime] = None) -> bool:
        if not sched.is_enabled or sched.status != "ACTIVE" or sched.is_running or not sched.next_run_at:
            return False
        tz = parse_timezone(sched.timezone)
        now = now_dt.astimezone(tz) if now_dt else datetime.now(tz)
        try:
            due_dt = datetime.fromisoformat(sched.next_run_at).astimezone(tz)
        except ValueError:
            return False
        return due_dt <= now

    def run_due_schedules(
        self,
        *,
        now_dt: Optional[datetime] = None,
        stop_event: Optional[threading.Event] = None,
        api_id: Optional[int] = None,
        api_hash: Optional[str] = None,
    ) -> list[int]:
        """Check all schedules and execute any due schedules safely."""
        executed_ids: list[int] = []
        if stop_event is not None and stop_event.is_set():
            return executed_ids

        for sched in self._repo.list_all():
            if not self.is_due(sched, now_dt=now_dt):
                continue

            camp = self._campaigns.get_by_id(sched.campaign_id)
            if camp is None:
                self._repo.set_status(sched.id, "DISABLED")
                continue

            # Respect campaign pause, stop, or manual review states
            if camp.status in ("PAUSED", "STOPPED") or camp.requires_manual_review:
                self._repo.set_status(sched.id, "PAUSED")
                continue

            with self._exec_lock:
                if sched.campaign_id in self._active_campaigns:
                    continue
                self._active_campaigns.add(sched.campaign_id)
                self._repo.set_running(sched.id, True)

            tz = parse_timezone(sched.timezone)
            run_ts = (now_dt.astimezone(tz) if now_dt else datetime.now(tz)).replace(microsecond=0)

            try:
                res = self._campaign_service.execute_campaign(
                    sched.campaign_id,
                    api_id=api_id,
                    api_hash=api_hash,
                    stop_event=stop_event,
                )
                executed_ids.append(sched.id)
                sched.last_run_at = run_ts.isoformat()

                if res.final_status in ("PAUSED", "STOPPED"):
                    self._repo.update_run_times(sched.id, sched.last_run_at, None, status="PAUSED")
                else:
                    nxt = compute_next_execution(sched, now_dt=run_ts + timedelta(minutes=1))
                    self._repo.update_run_times(
                        sched.id,
                        sched.last_run_at,
                        nxt.isoformat() if nxt else None,
                        status="ACTIVE" if nxt else "COMPLETED",
                    )
            except CampaignValidationError as exc:
                logger.warning("Scheduled campaign #%s skipped: %s", sched.campaign_id, exc)
                self._repo.set_status(sched.id, "PAUSED")
            finally:
                with self._exec_lock:
                    self._active_campaigns.discard(sched.campaign_id)
                    self._repo.set_running(sched.id, False)

        return executed_ids

    def _validate_inputs(
        self,
        *,
        campaign_id: int,
        start_date: str,
        end_date: str,
        daily_start_time: str,
        daily_end_time: str,
        weekdays: str,
        interval_minutes: int,
        timezone_name: str,
    ) -> None:
        if self._campaigns.get_by_id(campaign_id) is None:
            raise ScheduleValidationError("Selected campaign does not exist.")
        parse_timezone(timezone_name)
        s_t = _parse_hhmm(daily_start_time)
        e_t = _parse_hhmm(daily_end_time)
        if e_t < s_t:
            raise ScheduleValidationError("Daily end time must be after daily start time.")
        if start_date:
            s_d = date.fromisoformat(start_date)
        else:
            s_d = date.today()
        if end_date:
            e_d = date.fromisoformat(end_date)
            if e_d < s_d:
                raise ScheduleValidationError("End date must be on or after start date.")
        if not parse_weekdays(weekdays):
            raise ScheduleValidationError("Select at least one weekday.")
        if interval_minutes < 1:
            raise ScheduleValidationError("Interval must be at least 1 minute.")
