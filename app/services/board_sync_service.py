"""Service coordinating MMSH Board load synchronization and campaign creation."""

from __future__ import annotations

import re
from typing import Optional

from app.database.board_repository import BoardRepository, SyncedBoardCargo
from app.database.campaign_repository import TemplateRepository
from app.database.connection import DatabaseManager
from app.database.freight_repository import FreightRateRepository
from app.database.models import Campaign, FreightRate, MessageTemplate, TelegramGroup
from app.database.telegram_repository import TelegramGroupFilter, TelegramGroupRepository
from app.integrations.mmsh_board_client import MMSHBoardClient
from app.services.campaign_service import CampaignService, CampaignValidationError
from app.services.freight_service import VEHICLE_TYPES


def _extract_first_number(text: str) -> Optional[float]:
    if not text:
        return None
    cleaned = text.replace(",", "").replace(" ", "")
    m = re.search(r"\d+(?:\.\d+)?", cleaned)
    return float(m.group(0)) if m else None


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
        self._freight_repo = FreightRateRepository(db)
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

    def import_prices_to_analyzer(self, base_url: str) -> int:
        """Fetch active Board loads and import valid numeric prices into freight_rates."""
        self.sync_loads(base_url)
        existing_notes = {r.notes for r in self._freight_repo.list_filtered()}
        imported = 0
        for c in self._repo.list_cargos("ALL"):
            tag = f"MMSH-BOARD:{c.code}"
            if tag in existing_notes:
                continue
            price_num = _extract_first_number(c.price)
            if price_num is None or price_num <= 0:
                continue
            weight_num = _extract_first_number(c.weight) or 0.0
            vol_num = _extract_first_number(c.volume) or 0.0
            v_type = c.truck_type.upper() if c.truck_type.upper() in VEHICLE_TYPES else "TENT"
            curr = "USD"
            for cur_code in ("USD", "EUR", "RUB", "UZS", "KZT", "CNY", "TRY"):
                if cur_code in (c.price or "").upper():
                    curr = cur_code
                    break
            ppt = round(price_num / weight_num, 2) if weight_num > 0 else 0.0
            self._freight_repo.create(
                FreightRate(
                    id=None,
                    origin=c.origin,
                    destination=c.destination,
                    vehicle_type=v_type,
                    cargo_type=c.cargo_type or "General",
                    weight_tons=weight_num,
                    volume_m3=vol_num,
                    price=price_num,
                    currency=curr,
                    rate_date=c.loading_date or "2026-12-10",
                    source="mmsh_board",
                    notes=tag,
                    origin_city=c.origin,
                    destination_city=c.destination,
                    price_per_ton=ppt,
                )
            )
            imported += 1
        return imported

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

        if template_id is None:
            for t in self._templates.list_all():
                if t.name == "MMSH Standart Yuk E'loni":
                    template_id = t.id
                    break
            if template_id is None:
                created_tpl = self._templates.create(
                    MessageTemplate(
                        id=None,
                        name="MMSH Standart Yuk E'loni",
                        description="Default freight announcement template",
                        category="freight",
                        body=(
                            "🏢 **MMSH LOGISTIKA**\n"
                            "━━━━━━━━━━━━━━━━━━━━\n"
                            "🚛 YUK BOR: {origin} ➔ {destination}\n"
                            "📦 Yuk: {cargo}\n"
                            "⚖️ Og'irligi: {weight} | 🚚 Transport: {vehicle}\n"
                            "💰 Narxi: {price}\n"
                            "📅 Yuklash sanasi: {loading_date}\n"
                            "📞 Aloqa: {contact}"
                        ),
                    )
                )
                template_id = created_tpl.id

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

        if template_id is None:
            for t in self._templates.list_all():
                if t.name == "MMSH Standart Yuk E'loni":
                    template_id = t.id
                    break
            if template_id is None:
                created_tpl = self._templates.create(
                    MessageTemplate(
                        id=None,
                        name="MMSH Standart Yuk E'loni",
                        description="Default freight announcement template",
                        category="freight",
                        body=(
                            "🏢 **MMSH LOGISTIKA**\n"
                            "━━━━━━━━━━━━━━━━━━━━\n"
                            "🚛 YUK BOR: {origin} ➔ {destination}\n"
                            "📦 Yuk: {cargo}\n"
                            "⚖️ Og'irligi: {weight} | 🚚 Transport: {vehicle}\n"
                            "💰 Narxi: {price}\n"
                            "📅 Yuklash sanasi: {loading_date}\n"
                            "📞 Aloqa: {contact}"
                        ),
                    )
                )
                template_id = created_tpl.id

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
