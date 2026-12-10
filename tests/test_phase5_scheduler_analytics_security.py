"""Automated tests for Phase 5: Scheduler, Analytics & Reports, and Security & Backup."""

from __future__ import annotations

import threading
import zipfile
from datetime import datetime
from pathlib import Path
from unittest.mock import MagicMock
from zoneinfo import ZoneInfo

import openpyxl
import pytest

from app.database.connection import DatabaseManager
from app.database.models import TelegramAccount
from app.database.scheduler_repository import SchedulerRepository
from app.database.telegram_repository import (
    TelegramAccountRepository,
    TelegramGroupRepository,
)
from app.integrations.session_store import EncryptedSessionStore
from app.integrations.telegram_gateway import RemoteGroupInfo, TelegramRateLimitError
from app.services.analytics_service import AnalyticsFilter, AnalyticsService
from app.services.backup_service import BackupService, BackupValidationError
from app.services.campaign_service import CampaignService
from app.services.excel_export_service import export_analytics_report_xlsx
from app.services.scheduler_service import (
    ScheduleValidationError,
    SchedulerService,
    compute_next_execution,
)
from app.services.template_service import TemplateService


@pytest.fixture()
def phase5_env(tmp_path: Path):
    db_path = tmp_path / "phase5_test.db"
    db = DatabaseManager(db_path)
    db.initialize()
    sessions_dir = tmp_path / "sessions"
    store = EncryptedSessionStore(sessions_dir)
    gateway = MagicMock()

    tpl_service = TemplateService(db)
    camp_service = CampaignService(db=db, sessions_dir=sessions_dir, gateway=gateway, session_store=store)
    sched_service = SchedulerService(db=db, campaign_service=camp_service)
    analytics_service = AnalyticsService(db=db)

    acc_repo = TelegramAccountRepository(db)
    acc = acc_repo.upsert_account(
        TelegramAccount(
            id=None,
            label="Main",
            phone_masked="+998 *** ** 67",
            session_name="tg_main",
            status="connected",
            tg_user_id=101,
            username="main_uz",
            full_name="Main Dispatch",
        )
    )
    store.save_session("tg_main", "valid_session")

    grp_repo = TelegramGroupRepository(db)
    grp_repo.upsert_synced_groups(
        acc.id,
        [
            RemoteGroupInfo(
                tg_group_id=3001,
                title="Cargo Central Asia",
                username="cargo_ca",
                invite_link="https://t.me/cargo_ca",
                group_type="supergroup",
                member_count=1000,
                can_send_messages=True,
                slow_mode_seconds=0,
            ),
        ],
    )
    grp = grp_repo.list_groups()[0]
    grp_repo.set_promotional_permission(grp.id, True)

    tpl = tpl_service.create_template(name="Daily Offer", body="Route {origin} -> {destination}")
    camp = camp_service.create_campaign(
        name="Scheduled Route",
        account_id=acc.id,
        template_id=tpl.id,
        payload={"origin": "Tashkent", "destination": "Almaty"},
        included_group_ids=[grp.id],
    )

    return db, db_path, camp_service, sched_service, analytics_service, gateway, camp, grp


def test_schedule_creation_editing_weekdays_and_timezone(phase5_env) -> None:
    _db, _dbp, _cs, sched_service, _an, _gw, camp, _grp = phase5_env

    # Invalid timezone rejected
    with pytest.raises(ScheduleValidationError):
        sched_service.create_schedule(
            campaign_id=camp.id,
            start_date="2026-12-10",
            end_date="2026-12-20",
            daily_start_time="09:00",
            daily_end_time="18:00",
            weekdays="0,1,2",
            interval_minutes=30,
            timezone_name="Invalid/Zone",
        )

    # Create schedule for Mon/Wed/Fri (0,2,4) in Asia/Tashkent
    sched = sched_service.create_schedule(
        campaign_id=camp.id,
        start_date="2026-12-10",
        end_date="2026-12-31",
        daily_start_time="09:00",
        daily_end_time="18:00",
        weekdays="0,2,4",
        interval_minutes=15,
        timezone_name="Asia/Tashkent",
    )
    assert sched.id is not None
    assert sched.timezone == "Asia/Tashkent"

    # Thursday 2026-12-10 10:00+05:00 -> next weekday is Friday 2026-12-11 09:00+05:00
    tz = ZoneInfo("Asia/Tashkent")
    thu_now = datetime(2026, 12, 10, 10, 0, tzinfo=tz)
    nxt = compute_next_execution(sched, now_dt=thu_now)
    assert nxt is not None
    assert nxt.weekday() == 4
    assert nxt.hour == 9 and nxt.minute == 0

    # Edit interval to 60 minutes
    updated = sched_service.update_schedule(
        sched.id,
        campaign_id=camp.id,
        start_date="2026-12-10",
        end_date="2026-12-31",
        daily_start_time="09:00",
        daily_end_time="18:00",
        weekdays="3,4",
        interval_minutes=60,
        timezone_name="Asia/Tashkent",
    )
    assert updated.interval_minutes == 60


def test_duplicate_execution_prevention_and_restart_recovery(phase5_env) -> None:
    db, _dbp, _cs, sched_service, _an, gateway, camp, _grp = phase5_env
    tz = ZoneInfo("Asia/Tashkent")

    sched = sched_service.create_schedule(
        campaign_id=camp.id,
        start_date="2026-12-10",
        end_date="2026-12-20",
        daily_start_time="09:00",
        daily_end_time="18:00",
        weekdays="0,1,2,3,4,5,6",
        interval_minutes=30,
        timezone_name="Asia/Tashkent",
    )

    # Simulate stale is_running=1 left from crash and recover
    repo = SchedulerRepository(db)
    repo.set_running(sched.id, True)
    recovered = sched_service.recover_on_startup()
    assert recovered == 1

    # Force next_run_at to a past timestamp
    due_time = datetime(2026, 12, 10, 9, 0, tzinfo=tz)
    repo.update_run_times(sched.id, None, due_time.isoformat(), status="ACTIVE")

    gateway.send_group_message.return_value = 9001
    ran1 = sched_service.run_due_schedules(now_dt=due_time)
    assert ran1 == [sched.id]
    assert gateway.send_group_message.call_count == 1

    # Calling again at the same timestamp must NOT execute a duplicate
    ran2 = sched_service.run_due_schedules(now_dt=due_time)
    assert ran2 == []
    assert gateway.send_group_message.call_count == 1


def test_scheduler_respects_pause_stop_and_floodwait(phase5_env) -> None:
    db, _dbp, camp_service, sched_service, _an, gateway, camp, _grp = phase5_env
    tz = ZoneInfo("Asia/Tashkent")
    repo = SchedulerRepository(db)

    sched = sched_service.create_schedule(
        campaign_id=camp.id,
        start_date="2026-12-10",
        end_date="2026-12-20",
        daily_start_time="09:00",
        daily_end_time="18:00",
        weekdays="0,1,2,3,4,5,6",
        interval_minutes=10,
    )
    due_time = datetime(2026, 12, 10, 9, 0, tzinfo=tz)
    repo.update_run_times(sched.id, None, due_time.isoformat(), status="ACTIVE")

    # Emergency stop event prevents execution
    stop_ev = threading.Event()
    stop_ev.set()
    assert sched_service.run_due_schedules(now_dt=due_time, stop_event=stop_ev) == []

    # Paused campaign pauses schedule without sending
    camp_service.pause_campaign(camp.id)
    assert sched_service.run_due_schedules(now_dt=due_time) == []
    assert repo.get_by_id(sched.id).status == "PAUSED"

    # Reactivate campaign & schedule, then trigger FloodWait
    camp_service.clear_manual_review(camp.id)
    camp_service._campaigns.update_execution_state(camp.id, status="DRAFT", requires_manual_review=False, pause_reason="")
    sched_service.resume_schedule(sched.id)
    repo.update_run_times(sched.id, None, due_time.isoformat(), status="ACTIVE")

    gateway.send_group_message.side_effect = TelegramRateLimitError(120)
    sched_service.run_due_schedules(now_dt=due_time)
    assert camp_service.get_campaign(camp.id).requires_manual_review is True
    assert repo.get_by_id(sched.id).status == "PAUSED"


def test_analytics_calculations_and_excel_export(phase5_env, tmp_path: Path) -> None:
    _db, _dbp, camp_service, _ss, analytics_service, gateway, camp, grp = phase5_env

    gateway.send_group_message.return_value = 777
    camp_service.execute_campaign(camp.id, api_id=123, api_hash="abc")

    report = analytics_service.generate_report(AnalyticsFilter())
    assert report.total_campaigns == 1
    assert report.completed_campaigns == 1
    assert report.total_sent == 1
    assert report.total_failed == 0
    assert report.success_rate == 100.0
    assert len(report.campaign_performance) == 1
    assert len(report.group_performance) == 1
    assert report.group_performance[0].group_id == grp.id

    xlsx_path = tmp_path / "analytics.xlsx"
    export_analytics_report_xlsx(xlsx_path, report)
    wb = openpyxl.load_workbook(xlsx_path)
    assert wb.sheetnames == [
        "Summary",
        "Campaign Statistics",
        "Group Statistics",
        "Sending History",
    ]
    assert wb["Summary"].cell(row=6, column=2).value == 1  # Total Sent Messages


def test_backup_creation_validation_and_restore(phase5_env, tmp_path: Path) -> None:
    _db, db_path, camp_service, _ss, _an, _gw, camp, _grp = phase5_env
    cfg_path = tmp_path / "config.json"
    cfg_path.write_text('{"theme": "dark", "timezone": "Asia/Tashkent"}', encoding="utf-8")

    bak_zip = tmp_path / "backup.zip"
    BackupService.create_backup(db_path=db_path, config_path=cfg_path, output_zip=bak_zip)
    assert bak_zip.exists()

    manifest = BackupService.validate_backup(bak_zip)
    assert "db_sha256" in manifest

    # Tampered archive must be rejected by checksum validation
    bad_zip = tmp_path / "tampered.zip"
    with zipfile.ZipFile(bak_zip, "r") as src, zipfile.ZipFile(bad_zip, "w") as dst:
        for item in src.infolist():
            data = src.read(item.filename)
            if item.filename == BackupService.DB_ENTRY:
                data = b"corrupted" + data[9:]
            dst.writestr(item, data)
    with pytest.raises(BackupValidationError):
        BackupService.validate_backup(bad_zip)

    # Modify DB (delete campaign), then restore backup and verify campaign returns
    camp_service.delete_campaign(camp.id)
    assert camp_service.get_campaign(camp.id) is None

    BackupService.restore_backup(
        zip_path=bak_zip,
        target_db_path=db_path,
        target_config_path=cfg_path,
    )
    assert camp_service.get_campaign(camp.id) is not None
