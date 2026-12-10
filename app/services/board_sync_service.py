"""Service coordinating MMSH Board load synchronization and campaign creation."""

from __future__ import annotations

from typing import Optional

from app.database.board_repository import BoardRepository, SyncedBoardCargo
from app.database.connection import DatabaseManager
from app.database.models import Campaign
from app.database.telegram_repository import TelegramGroupFilter, TelegramGroupRepository
from app.integrations.mmsh_board_client import MMSHBoardClient
from app.services.campaign_service import CampaignService


class BoardSyncService:
    """Pulls active loads from MMSH Board and converts them into Telegram campaigns."""

    def __init__(
        self,
        db: DatabaseManager,
        campaign_service: CampaignService,
        client: Optional[MMSHBoardClient] = None,
    ) -> None:
        self._repo = BoardRepository(db)
        self._groups = TelegramGroupRepository(db)
        self._campaigns = campaign_service
        self._client = client or MMSHBoardClient()

    def test_connection(self, base_url: str) -> dict:
        return self._client.check_health(base_url)

    def sync_loads(self, base_url: str) -> tuple[int, int]:
        cargos = self._client.fetch_active_cargos(base_url)
        newly_added = self._repo.upsert_cargos(cargos)
        self._groups.log_activity(
            "MMSH Board",
            "INFO",
            f"Fetched {len(cargos)} active loads from MMSH Board ({newly_added} new).",
        )
        return len(cargos), newly_added

    def list_loads(self, status: str = "ALL") -> list[SyncedBoardCargo]:
        return self._repo.list_cargos(status=status)

    def mark_skipped(self, board_cargo_id: str) -> None:
        self._repo.set_status(board_cargo_id, "SKIPPED")

    def create_campaign_for_load(
        self,
        board_cargo_id: str,
        *,
        account_id: Optional[int],
        template_id: Optional[int],
        included_group_ids: Optional[list[int]] = None,
    ) -> Campaign:
        cargo = self._repo.get_cargo(board_cargo_id)
        if cargo is None:
            raise ValueError("Board load not found in local database.")

        if included_group_ids is None:
            # Use currently selected & promotional-permitted groups from Groups Manager
            eligible = [
                g.id
                for g in self._groups.list_groups(TelegramGroupFilter(selected_only=True, can_post_only=True))
                if g.id is not None and g.permits_promotional
            ]
            included_group_ids = eligible

        payload = {
            "origin": cargo.origin,
            "destination": cargo.destination,
            "cargo": f"{cargo.cargo_type} ({cargo.description})".strip(" ()"),
            "weight": cargo.weight,
            "vehicle": cargo.truck_type,
            "price": cargo.price or "Kelishilgan",
            "loading_date": cargo.loading_date,
            "contact": cargo.phone,
        }

        camp = self._campaigns.create_campaign(
            name=f"[{cargo.code}] {cargo.origin} -> {cargo.destination}",
            account_id=account_id,
            template_id=template_id,
            payload=payload,
            included_group_ids=included_group_ids,
        )
        self._repo.link_campaign(board_cargo_id, camp.id, status="CAMPAIGN_CREATED")
        return camp
