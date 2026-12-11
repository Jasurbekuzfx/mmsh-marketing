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
    assert "TASHKENT 🇺🇿 -> ALMATY 🇰🇿" in preview.rendered_message
    assert "+998901234567" in preview.rendered_message
    assert len(preview.eligible_groups) == 1

    gateway.send_group_message.return_value = 888
    res = camp_service.execute_campaign(camp.id, api_id=123, api_hash="abc")
    assert res.final_status == "COMPLETED"
    assert res.sent_count == 1


def test_combine_multiple_loads_and_contact_override(tmp_path: Path) -> None:
    db = DatabaseManager(tmp_path / "board_combine.db")
    db.initialize()
    sessions_dir = tmp_path / "sessions"
    store = EncryptedSessionStore(sessions_dir)
    gateway = MagicMock()

    tpl_service = TemplateService(db)
    default_tpl = tpl_service.ensure_default_template()
    assert default_tpl.id is not None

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
                tg_group_id=5001,
                title="Cargo Group",
                username="cargo_g",
                invite_link="https://t.me/cargo_g",
                group_type="supergroup",
                member_count=200,
                can_send_messages=True,
                slow_mode_seconds=0,
            )
        ],
    )
    grp = grp_repo.list_groups()[0]
    grp_repo.set_selected(grp.id, True)
    grp_repo.set_promotional_permission(grp.id, True)

    mock_client = MagicMock()
    mock_client.fetch_active_cargos.return_value = [
        BoardCargo(
            board_cargo_id="c1",
            code="MM-2001",
            origin="Tashkent",
            destination="Almaty",
            cargo_type="Textiles",
            description="",
            truck_type="TENT",
            weight="20 t",
            volume="82 m3",
            price="2000 USD",
            loading_date="2026-12-12",
            phone="+998900000001",
            notes="",
        ),
        BoardCargo(
            board_cargo_id="c2",
            code="MM-2002",
            origin="Samarkand",
            destination="Moscow",
            cargo_type="Produce",
            description="",
            truck_type="REFRIGERATOR",
            weight="18 t",
            volume="80 m3",
            price="4100 USD",
            loading_date="2026-12-13",
            phone="+998900000002",
            notes="",
        ),
    ]

    board_service = BoardSyncService(db, camp_service, client=mock_client)
    board_service.sync_loads("http://localhost:4000")

    combined = board_service.create_combined_campaign_for_loads(
        ["c1", "c2"],
        account_id=acc.id,
        template_id=default_tpl.id,
        contact_override="+998909998877",
    )
    preview = camp_service.preview_campaign(combined.id)
    assert "🏢 **MMSH LOGISTIKA**" in preview.rendered_message
    assert "🔵 **MM-2001 | TASHKENT 🇺🇿 ➜ ALMATY 🇰🇿**" in preview.rendered_message
    assert "🔵 **MM-2002 | SAMARKAND 🇺🇿 ➜ MOSCOW 🇷🇺**" in preview.rendered_message
    assert "📅 Юклаш: 12.12.2026" in preview.rendered_message
    assert preview.rendered_message.count("📞 **+998909998877**") == 2
    assert "+998900000001" not in preview.rendered_message
    assert "+998900000002" not in preview.rendered_message


def test_board_selected_loads_persistence(tmp_path: Path) -> None:
    db = DatabaseManager(tmp_path / "board_selected.db")
    db.initialize()
    sessions_dir = tmp_path / "sessions"
    store = EncryptedSessionStore(sessions_dir)
    camp_service = CampaignService(db=db, sessions_dir=sessions_dir, gateway=MagicMock(), session_store=store)

    mock_client = MagicMock()
    mock_client.fetch_active_cargos.return_value = [
        BoardCargo(
            board_cargo_id="s1",
            code="MM-77",
            origin="Ангрен",
            destination="Дмитров",
            cargo_type="Маргарин",
            description="📦 Груз: Маргарин +5©",
            truck_type="REFRIGERATOR",
            weight="20",
            volume="",
            price="Цена запрос",
            loading_date="2026-12-10",
            phone="+998992701737",
            notes="",
        ),
        BoardCargo(
            board_cargo_id="s2",
            code="MM-65",
            origin="Наманган",
            destination="Воронеж",
            cargo_type="Текстиль",
            description="",
            truck_type="MEGA",
            weight="22",
            volume="105",
            price="3200",
            loading_date="2026-12-10",
            phone="+998992701737",
            notes="",
        ),
    ]

    board_service = BoardSyncService(db, camp_service, client=mock_client)
    board_service.sync_loads("http://localhost:4000")

    # Initially nothing is selected
    assert board_service.list_selected_loads() == []

    # Select only s1
    board_service.set_cargo_selected("s1", True)
    selected = board_service.list_selected_loads()
    assert [c.board_cargo_id for c in selected] == ["s1"]

    # Re-syncing preserves selection
    board_service.sync_loads("http://localhost:4000")
    assert [c.board_cargo_id for c in board_service.list_selected_loads()] == ["s1"]

    # Bulk select/clear
    board_service.set_cargos_selected(["s1", "s2"], True)
    assert len(board_service.list_selected_loads()) == 2
    board_service.set_cargos_selected(["s1", "s2"], False)
    assert board_service.list_selected_loads() == []
