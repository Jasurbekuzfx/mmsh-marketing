"""Service coordinating MMSH Board load synchronization and campaign creation."""

from __future__ import annotations

from typing import Optional

from app.database.board_repository import BoardRepository, SyncedBoardCargo
from app.database.campaign_repository import TemplateRepository
from app.database.connection import DatabaseManager
from app.database.models import Campaign, MessageTemplate, TelegramGroup
from app.database.telegram_repository import TelegramGroupFilter, TelegramGroupRepository
from app.integrations.mmsh_board_client import MMSHBoardClient
from app.services.campaign_service import CampaignService, CampaignValidationError


class BoardSyncService:
    """Pulls active loads from MMSH Board and converts them into Telegram campaigns."""

    COMBINED_TEMPLATE_NAME = "MMSH Birlashtirilgan Yuklar"

    def __init__(
        self,
        db: DatabaseManager,
        campaign_service: CampaignService,
        client: Optional[MMSHBoardClient] = None,
    ) -> None:
        self._repo = BoardRepository(db)
        self._groups = TelegramGroupRepository(db)
        self._templates = TemplateRepository(db)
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

    def mark_distributed(self, board_cargo_ids: list[str]) -> None:
        for bid in board_cargo_ids:
            self._repo.set_status(bid, "DISTRIBUTED")

    def get_eligible_groups(self) -> list[TelegramGroup]:
        return [
            g
            for g in self._groups.list_groups(
                TelegramGroupFilter(selected_only=True, can_post_only=True)
            )
            if g.id is not None and g.permits_promotional
        ]

    def _ensure_combined_template(self) -> MessageTemplate:
        new_body = (
            "🏢 **MMSH LOGISTIKA**\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            "🚛 DOLZARB YUKLAR:\n\n"
            "{cargo}\n\n"
            "📞 Aloqa: {contact}"
        )
        for t in self._templates.list_all():
            if t.name == self.COMBINED_TEMPLATE_NAME:
                if "MMSH LOGISTIKA" not in t.body:
                    return self._templates.update(
                        MessageTemplate(
                            id=t.id,
                            name=t.name,
                            description=t.description,
                            category=t.category,
                            body=new_body,
                        )
                    )
                return t
        return self._templates.create(
            MessageTemplate(
                id=None,
                name=self.COMBINED_TEMPLATE_NAME,
                description="Auto-created template for combined MMSH Board loads",
                category="freight",
                body=new_body,
            )
        )

    def create_campaign_for_load(
        self,
        board_cargo_id: str,
        *,
        account_id: Optional[int],
        template_id: Optional[int],
        contact_override: str = "",
        interval_minutes: int = 2,
        included_group_ids: Optional[list[int]] = None,
    ) -> Campaign:
        cargo = self._repo.get_cargo(board_cargo_id)
        if cargo is None:
            raise ValueError("Board load not found in local database.")

        if included_group_ids is None:
            included_group_ids = [g.id for g in self.get_eligible_groups() if g.id is not None]

        final_contact = contact_override.strip() or cargo.phone

        payload = {
            "origin": cargo.origin,
            "destination": cargo.destination,
            "cargo": f"{cargo.cargo_type} ({cargo.description})".strip(" ()"),
            "weight": cargo.weight,
            "vehicle": cargo.truck_type,
            "price": cargo.price or "Kelishilgan",
            "loading_date": cargo.loading_date,
            "contact": final_contact,
        }

        camp = self._campaigns.create_campaign(
            name=f"[{cargo.code}] {cargo.origin} -> {cargo.destination}",
            account_id=account_id,
            template_id=template_id,
            payload=payload,
            included_group_ids=included_group_ids,
            interval_seconds=max(1, int(interval_minutes)) * 60,
        )
        self._repo.link_campaign(board_cargo_id, camp.id, status="CAMPAIGN_CREATED")
        return camp

    def create_combined_campaign_for_loads(
        self,
        board_cargo_ids: list[str],
        *,
        account_id: Optional[int],
        template_id: Optional[int],
        contact_override: str = "",
        interval_minutes: int = 2,
        included_group_ids: Optional[list[int]] = None,
    ) -> Campaign:
        """Combine 1 or more MMSH Board loads into a single campaign with contact phone override."""
        if not board_cargo_ids:
            raise CampaignValidationError("Kamida bitta yukni tanlang.")

        if len(board_cargo_ids) == 1:
            return self.create_campaign_for_load(
                board_cargo_ids[0],
                account_id=account_id,
                template_id=template_id,
                contact_override=contact_override,
                interval_minutes=interval_minutes,
                included_group_ids=included_group_ids,
            )

        cargos: list[SyncedBoardCargo] = []
        for bid in board_cargo_ids:
            c = self._repo.get_cargo(bid)
            if c is not None:
                cargos.append(c)

        if not cargos:
            raise CampaignValidationError("Tanlangan yuklar topilmadi.")

        if included_group_ids is None:
            included_group_ids = [g.id for g in self.get_eligible_groups() if g.id is not None]

        lines: list[str] = []
        for idx, c in enumerate(cargos, start=1):
            desc = f"{c.cargo_type} ({c.description})".strip(" ()")
            price_str = c.price or "Kelishilgan"
            lines.append(
                f"{idx}) [{c.code}] {c.origin} ➔ {c.destination}\n"
                f"   📦 {desc} | ⚖️ {c.weight} | 🚚 {c.truck_type} | 💰 {price_str} | 📅 {c.loading_date}"
            )

        combined_tpl = self._ensure_combined_template()
        final_contact = contact_override.strip() or cargos[0].phone
        codes = ", ".join(c.code for c in cargos[:3])
        if len(cargos) > 3:
            codes += f" +{len(cargos) - 3}"

        camp = self._campaigns.create_campaign(
            name=f"Birlashtirilgan ({len(cargos)} yuk): {codes}",
            account_id=account_id,
            template_id=combined_tpl.id,
            payload={
                "cargo": "\n\n".join(lines),
                "contact": final_contact,
            },
            included_group_ids=included_group_ids,
            interval_seconds=max(1, int(interval_minutes)) * 60,
        )
        for c in cargos:
            self._repo.link_campaign(c.board_cargo_id, camp.id, status="CAMPAIGN_CREATED")
        return camp
