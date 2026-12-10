"""Automated tests for Phase 4: Advertising Campaigns & Message Templates."""

from __future__ import annotations

import threading
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from app.database.connection import DatabaseManager
from app.database.models import TelegramAccount
from app.database.telegram_repository import (
    TelegramAccountRepository,
    TelegramGroupRepository,
)
from app.integrations.session_store import EncryptedSessionStore
from app.integrations.telegram_gateway import (
    RemoteGroupInfo,
    TelegramPermissionError,
    TelegramRateLimitError,
)
from app.services.campaign_service import CampaignService, CampaignValidationError
from app.services.template_service import (
    TemplateService,
    TemplateValidationError,
    render_template_text,
)


@pytest.fixture()
def phase4_env(tmp_path: Path):
    db = DatabaseManager(tmp_path / "phase4_test.db")
    db.initialize()
    sessions_dir = tmp_path / "sessions"
    store = EncryptedSessionStore(sessions_dir)
    gateway = MagicMock()

    tpl_service = TemplateService(db)
    camp_service = CampaignService(db=db, sessions_dir=sessions_dir, gateway=gateway, session_store=store)

    # Seed one connected account and 3 groups
    acc_repo = TelegramAccountRepository(db)
    acc = acc_repo.upsert_account(
        TelegramAccount(
            id=None,
            label="Dispatch Main",
            phone_masked="+998 *** ** 67",
            session_name="tg_main",
            status="connected",
            tg_user_id=10001,
            username="dispatch_main",
            full_name="Dispatch Main",
        )
    )
    store.save_session("tg_main", "encrypted_valid_session")

    grp_repo = TelegramGroupRepository(db)
    grp_repo.upsert_synced_groups(
        acc.id,
        [
            RemoteGroupInfo(
                tg_group_id=2001,
                title="Cargo Exchange UZ",
                username="cargo_uz",
                invite_link="https://t.me/cargo_uz",
                group_type="supergroup",
                member_count=1500,
                can_send_messages=True,
                slow_mode_seconds=10,
            ),
            RemoteGroupInfo(
                tg_group_id=2002,
                title="Almaty Logistics Hub",
                username="almaty_log",
                invite_link="https://t.me/almaty_log",
                group_type="supergroup",
                member_count=900,
                can_send_messages=True,
                slow_mode_seconds=0,
            ),
            RemoteGroupInfo(
                tg_group_id=2003,
                title="Read-Only News Channel",
                username="news_ro",
                invite_link="https://t.me/news_ro",
                group_type="channel",
                member_count=4000,
                can_send_messages=False,
                slow_mode_seconds=0,
            ),
        ],
    )
    groups = grp_repo.list_groups()
    # Mark first two as permitting promotional posts; third lacks posting permission
    for g in groups:
        if g.tg_group_id in (2001, 2002):
            grp_repo.set_promotional_permission(g.id, True)

    return db, tpl_service, camp_service, gateway, acc, groups


def test_template_crud_and_placeholder_replacement(phase4_env) -> None:
    _db, tpl_service, _cs, _gw, _acc, _groups = phase4_env

    with pytest.raises(TemplateValidationError):
        tpl_service.create_template(name="", body="Hello")
    with pytest.raises(TemplateValidationError):
        tpl_service.create_template(name="Valid", body="   ")

    tpl = tpl_service.create_template(
        name="Reefer Offer",
        description="Cold chain announcement",
        category="freight",
        body="Route: {origin} -> {destination} | {cargo} ({weight}) | {vehicle} | {price} | {loading_date} | {contact} {unknown}",
    )
    assert tpl.id is not None

    rendered = render_template_text(
        tpl.body,
        {
            "origin": "Tashkent",
            "destination": "Almaty",
            "cargo": "Produce",
            "weight": "20t",
            "vehicle": "REFRIGERATOR",
            "price": "2400 USD",
            "loading_date": "2026-12-15",
            "contact": "@dispatch",
        },
    )
    assert "Tashkent -> Almaty" in rendered
    assert "REFRIGERATOR" in rendered
    assert "{unknown}" in rendered

    updated = tpl_service.update_template(
        tpl.id, name="Reefer Offer v2", description="Updated", category="cold", body="New {origin}"
    )
    assert updated.name == "Reefer Offer v2"

    dup = tpl_service.duplicate_template(tpl.id)
    assert dup.name == "Reefer Offer v2 (Copy)"
    assert tpl_service.delete_template(dup.id) is True


def test_campaign_crud_group_selection_and_permission_validation(phase4_env) -> None:
    _db, tpl_service, camp_service, _gw, acc, groups = phase4_env
    tpl = tpl_service.create_template(name="Cargo Offer", body="From {origin} to {destination}")

    g_uz = next(g for g in groups if g.tg_group_id == 2001)
    g_alm = next(g for g in groups if g.tg_group_id == 2002)
    g_ro = next(g for g in groups if g.tg_group_id == 2003)

    camp = camp_service.create_campaign(
        name="UZ-KZ Run",
        account_id=acc.id,
        template_id=tpl.id,
        payload={"origin": "Tashkent", "destination": "Almaty"},
        included_group_ids=[g_uz.id, g_alm.id, g_ro.id],
        excluded_group_ids=[g_alm.id],
    )
    preview = camp_service.preview_campaign(camp.id)
    assert preview.rendered_message == "From Tashkent to Almaty"
    # Only g_uz is eligible; g_alm is excluded; g_ro lacks posting permission
    assert [g.id for g in preview.eligible_groups] == [g_uz.id]
    assert len(preview.skipped_groups) == 2

    dup = camp_service.duplicate_campaign(camp.id)
    assert dup.name == "UZ-KZ Run (Copy)"
    assert camp_service.delete_campaign(dup.id) is True


def test_sending_engine_duplicate_prevention_and_history(phase4_env) -> None:
    _db, tpl_service, camp_service, gateway, acc, groups = phase4_env
    tpl = tpl_service.create_template(name="Offer", body="Cargo {origin}->{destination}")
    g_uz = next(g for g in groups if g.tg_group_id == 2001)
    g_alm = next(g for g in groups if g.tg_group_id == 2002)

    camp = camp_service.create_campaign(
        name="No Dupes",
        account_id=acc.id,
        template_id=tpl.id,
        payload={"origin": "Tashkent", "destination": "Almaty"},
        included_group_ids=[g_uz.id, g_alm.id],
    )

    gateway.send_group_message.side_effect = [101, 102]
    res1 = camp_service.execute_campaign(camp.id, api_id=123, api_hash="abc")
    assert res1.final_status == "COMPLETED"
    assert res1.sent_count == 2
    assert gateway.send_group_message.call_count == 2

    # Re-running the same campaign must prevent duplicate sends to g_uz and g_alm
    res2 = camp_service.execute_campaign(camp.id, api_id=123, api_hash="abc")
    assert res2.sent_count == 0
    assert res2.skipped_count == 2
    assert gateway.send_group_message.call_count == 2

    history = camp_service.list_history(campaign_id=camp.id)
    assert sum(1 for h in history if h.status == "SENT") == 2
    assert sum(1 for h in history if h.status == "SKIPPED") == 2


def test_floodwait_pauses_and_requires_manual_review(phase4_env) -> None:
    _db, tpl_service, camp_service, gateway, acc, groups = phase4_env
    tpl = tpl_service.create_template(name="Offer FW", body="Cargo {origin}")
    g_uz = next(g for g in groups if g.tg_group_id == 2001)
    g_alm = next(g for g in groups if g.tg_group_id == 2002)

    camp = camp_service.create_campaign(
        name="FW Test",
        account_id=acc.id,
        template_id=tpl.id,
        payload={"origin": "Tashkent"},
        included_group_ids=[g_uz.id, g_alm.id],
    )

    gateway.send_group_message.side_effect = TelegramRateLimitError(60)
    res = camp_service.execute_campaign(camp.id, api_id=123, api_hash="abc")
    assert res.final_status == "PAUSED"
    assert "FloodWait" in res.paused_reason

    reloaded = camp_service.get_campaign(camp.id)
    assert reloaded.status == "PAUSED"
    assert reloaded.requires_manual_review is True

    # Must refuse to resume until manual review is cleared
    with pytest.raises(CampaignValidationError):
        camp_service.execute_campaign(camp.id, api_id=123, api_hash="abc")

    camp_service.clear_manual_review(camp.id)
    gateway.send_group_message.side_effect = [501, 502]
    res_resume = camp_service.execute_campaign(camp.id, api_id=123, api_hash="abc")
    assert res_resume.final_status == "COMPLETED"
    assert res_resume.sent_count == 2


def test_emergency_stop_and_pause_resume_and_no_retry_on_prohibited(phase4_env) -> None:
    _db, tpl_service, camp_service, gateway, acc, groups = phase4_env
    tpl = tpl_service.create_template(name="Offer Stop", body="Cargo {origin}")
    g_uz = next(g for g in groups if g.tg_group_id == 2001)
    g_alm = next(g for g in groups if g.tg_group_id == 2002)

    camp = camp_service.create_campaign(
        name="Stop & Pause",
        account_id=acc.id,
        template_id=tpl.id,
        payload={"origin": "Tashkent"},
        included_group_ids=[g_uz.id, g_alm.id],
    )

    # Emergency stop before first send
    stop_ev = threading.Event()
    stop_ev.set()
    res_stop = camp_service.execute_campaign(camp.id, api_id=123, api_hash="abc", stop_event=stop_ev)
    assert res_stop.final_status == "STOPPED"
    assert res_stop.sent_count == 0

    # Pause after first send, then resume
    pause_ev = threading.Event()

    def _send_and_pause(*_args, **_kwargs):
        pause_ev.set()
        return 701

    gateway.send_group_message.side_effect = _send_and_pause
    res_pause = camp_service.execute_campaign(camp.id, api_id=123, api_hash="abc", pause_event=pause_ev)
    assert res_pause.final_status == "PAUSED"
    assert res_pause.sent_count == 1

    # Resume: first group already SENT -> skipped; second group rejected -> FAILED (not retried)
    gateway.send_group_message.side_effect = TelegramPermissionError("Prohibited")
    res_resumed = camp_service.execute_campaign(camp.id, api_id=123, api_hash="abc")
    assert res_resumed.final_status == "COMPLETED"
    assert res_resumed.failed_count == 1
    assert res_resumed.skipped_count == 1


def test_failed_send_does_not_wait_interval(phase4_env) -> None:
    import time

    _db, tpl_service, camp_service, gateway, acc, groups = phase4_env
    tpl = tpl_service.create_template(name="No Wait On Fail", body="Cargo {origin}")
    g_uz = next(g for g in groups if g.tg_group_id == 2001)
    g_alm = next(g for g in groups if g.tg_group_id == 2002)

    camp = camp_service.create_campaign(
        name="Fail Fast",
        account_id=acc.id,
        template_id=tpl.id,
        payload={"origin": "Tashkent"},
        included_group_ids=[g_uz.id, g_alm.id],
    )

    gateway.send_group_message.side_effect = RuntimeError("Entity error")
    t0 = time.perf_counter()
    res = camp_service.execute_campaign(camp.id, api_id=123, api_hash="abc", delay_seconds=10.0)
    elapsed = time.perf_counter() - t0
    assert res.failed_count == 2
    assert elapsed < 1.0
