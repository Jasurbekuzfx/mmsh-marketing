"""Automated tests for MMSH Board integration (mocked HTTP client)."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock

from app.database.connection import DatabaseManager
from app.database.models import TelegramAccount
from app.database.telegram_repository import (
    TelegramAccountRepository,
    TelegramGroupRepository,
)
from app.integrations.mmsh_board_client import BoardCargo
from app.integrations.session_store import EncryptedSessionStore
from app.integrations.telegram_gateway import RemoteGroupInfo
from app.services.board_sync_service import BoardSyncService
from app.services.campaign_service import CampaignService
from app.services.template_service import TemplateService


def test_board_sync_and_campaign_creation(tmp_path: Path) -> None:
    db = DatabaseManager(tmp_path / "board_test.db")
    db.initialize()
    sessions_dir = tmp_path / "sessions"
    store = EncryptedSessionStore(sessions_dir)
    gateway = MagicMock()

    tpl_service = TemplateService(db)
    camp_service = CampaignService(db=db, sessions_dir=sessions_dir, gateway=gateway, session_store=store)

    acc = TelegramAccountRepository(db).upsert_account(
        TelegramAccount(
            id=None,
            label="Main",
            phone_masked="+998 *** ** 67",
            session_name="tg_main",
            status="connected",
        )
    )
    store.save_session("tg_main", "valid_tok")

    grp_repo = TelegramGroupRepository(db)
    grp_repo.upsert_synced_groups(
        acc.id,
        [
            RemoteGroupInfo(
                tg_group_id=4001,
                title="Uzbekistan Cargo",
                username="uz_cargo",
                invite_link="https://t.me/uz_cargo",
                group_type="supergroup",
                member_count=500,
                can_send_messages=True,
                slow_mode_seconds=0,
            )
        ],
    )
    grp = grp_repo.list_groups()[0]
    grp_repo.set_selected(grp.id, True)
    grp_repo.set_promotional_permission(grp.id, True)

    tpl = tpl_service.create_template(
        name="Board Load Template",
        body="Yuk: {origin} -> {destination} | {cargo} | {weight} | {vehicle} | {price} | {loading_date} | {contact}",
    )

    mock_client = MagicMock()
    mock_client.fetch_active_cargos.return_value = [
        BoardCargo(
            board_cargo_id="cargo_1",
            code="MM-1001",
            origin="Tashkent",
            destination="Almaty",
            cargo_type="Textiles",
            description="20 pallets",
            truck_type="TENT",
            weight="20 t",
            volume="82 m3",
            price="2200 USD",
            loading_date="2026-12-12",
            phone="+998901234567",
            notes="Urgent",
        )
    ]

    board_service = BoardSyncService(db, camp_service, client=mock_client)
    total, added = board_service.sync_loads("http://localhost:4000")
    assert total == 1
    assert added == 1

    # Re-syncing same cargo should not count as newly added
    total2, added2 = board_service.sync_loads("http://localhost:4000")
    assert total2 == 1
    assert added2 == 0

    camp = board_service.create_campaign_for_load(
        "cargo_1",
        account_id=acc.id,
        template_id=tpl.id,
    )
    assert camp.id is not None
    assert "[MM-1001] Tashkent -> Almaty" == camp.name

    preview = camp_service.preview_campaign(camp.id)
    assert "Tashkent -> Almaty" in preview.rendered_message
    assert "+998901234567" in preview.rendered_message
    assert len(preview.eligible_groups) == 1

    gateway.send_group_message.return_value = 888
    res = camp_service.execute_campaign(camp.id, api_id=123, api_hash="abc")
    assert res.final_status == "COMPLETED"
    assert res.sent_count == 1
