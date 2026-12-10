"""Service coordinating MMSH Board load synchronization and campaign creation."""

from __future__ import annotations

import re
from datetime import datetime
from typing import Optional

from app.database.board_repository import BoardRepository, SyncedBoardCargo
from app.database.campaign_repository import TemplateRepository
from app.database.connection import DatabaseManager
from app.database.models import Campaign, FreightRate, MessageTemplate, TelegramGroup
from app.database.freight_repository import FreightRateRepository
from app.database.telegram_repository import TelegramGroupFilter, TelegramGroupRepository
from app.integrations.mmsh_board_client import MMSHBoardClient
from app.services.campaign_service import CampaignService, CampaignValidationError
from app.services.freight_service import VEHICLE_TYPES

_KEYCAP_DIGITS = {
    "0": "0️⃣",
    "1": "1️⃣",
    "2": "2️⃣",
    "3": "3️⃣",
    "4": "4️⃣",
    "5": "5️⃣",
    "6": "6️⃣",
    "7": "7️⃣",
    "8": "8️⃣",
    "9": "9️⃣",
}

_FLAG_KEYWORDS: tuple[tuple[str, tuple[str, ...]], ...] = (
    (
        "🇺🇿",
        (
            "узбекистан", "uzbekistan", "ташкент", "tashkent", "тошкент", "самарканд",
            "samarqand", "samarkand", "фергана", "фаргона", "fargona", "наманган", "namangan",
            "андижан", "andijon", "бухара", "buxoro", "чирчик", "chirchiq", "чирчиқ",
            "ангрен", "angren", "навои", "navoiy", "джизак", "jizzax", "ургенч",
            "urganch", "нукус", "nukus", "карши", "qarshi", "термез", "termiz", "алмалык",
        ),
    ),
    (
        "🇷🇺",
        (
            "россия", "russia", "москва", "moscow", "тобольск", "tabolsk", "tobolsk",
            "дмитров", "dmitrov", "иваново", "иванова", "ivanovo", "воронеж", "voronezh",
            "смоленск", "smolensk", "сарапул", "sarapul", "одинцово", "odintsovo",
            "верхняя пышма", "верхния пишма", "крым", "саки", "казань", "kazan",
            "краснодар", "екатеринбург", "челябинск", "уфа", "новосибирск", "санкт",
        ),
    ),
    (
        "🇰🇿",
        (
            "казахстан", "kazakhstan", "алматы", "almaty", "алмата", "астана", "astana",
            "уральск", "uralsk", "шымкент", "shymkent", "караганда", "актобе", "атырау",
        ),
    ),
    (
        "🇧🇾",
        ("беларусь", "belarus", "минск", "minsk", "любань", "lyuban", "брест", "гомель"),
    ),
    (
        "🇨🇳",
        ("китай", "china", "маньчжурия", "manzhouli", "урумчи", "пекин", "шанхай", "иу"),
    ),
    (
        "🇹🇷",
        ("турция", "turkey", "стамбул", "istanbul", "анкара", "мерсин"),
    ),
    ("🇰🇬", ("кыргызстан", "бишкек", "bishkek", "ош")),
    ("🇹🇯", ("таджикистан", "душанбе", "dushanbe", "худжанд")),
)


def _extract_first_number(text: str) -> Optional[float]:
    if not text:
        return None
    cleaned = text.replace(",", "").replace(" ", "")
    m = re.search(r"\d+(?:\.\d+)?", cleaned)
    return float(m.group(0)) if m else None


def format_number_emoji(num: int) -> str:
    if num == 10:
        return "🔟"
    return "".join(_KEYCAP_DIGITS.get(ch, ch) for ch in str(num))


def add_country_flag(location: str) -> str:
    loc = " ".join(location.split()).strip()
    if not loc:
        return loc
    # Already has a regional indicator flag emoji
    if any(0x1F1E6 <= ord(ch) <= 0x1F1FF for ch in loc):
        return loc
    low = loc.lower()
    for flag, keywords in _FLAG_KEYWORDS:
        if any(kw in low for kw in keywords):
            return f"{flag} {loc}"
    return loc


def format_phone_display(phone: str) -> str:
    raw = phone.strip()
    digits = re.sub(r"\D", "", raw)
    if len(digits) == 12 and digits.startswith("998"):
        return f"+{digits[:3]} {digits[3:5]} {digits[5:8]} {digits[8:10]} {digits[10:12]}"
    return raw


def format_date_dmy(date_str: str) -> str:
    clean = date_str.strip()[:10]
    try:
        dt = datetime.strptime(clean, "%Y-%m-%d")
        return dt.strftime("%d.%m.%Y")
    except ValueError:
        return clean


def format_weight_display(weight: str) -> str:
    w = " ".join(weight.split()).strip()
    if not w:
        return "—"
    w = re.sub(r"\s*(тонн|тонна|тн|t|т)\.?$", "", w, flags=re.IGNORECASE).strip()
    return f"{w} т"


def format_price_display(price: str) -> str:
    p = " ".join(price.split()).strip()
    if not p:
        return "Запрос"
    low = p.lower()
    if "запрос" in low:
        return "Запрос"
    if "келиш" in low or "договор" in low:
        return "Договорная"
    m = re.fullmatch(r"(\d[\d\s]*)(?:\s*\$)?(\s*\+)?", p)
    if m:
        num = int(m.group(1).replace(" ", ""))
        formatted_num = f"{num:,}".replace(",", " ")
        plus = " +" if m.group(2) else ""
        return f"{formatted_num} ${plus}"
    return p


def clean_cargo_description(cargo_type: str, description: str) -> str:
    c_type = re.sub(r"📦\s*груз\s*:\s*", "", cargo_type, flags=re.IGNORECASE).strip()
    desc = re.sub(r"📦\s*груз\s*:\s*", "", description, flags=re.IGNORECASE)
    desc = " ".join(desc.replace("\n", " ").split()).strip()
    if not desc or desc.lower() == c_type.lower():
        return c_type
    if c_type.lower() in desc.lower():
        return desc
    return f"{c_type} ({desc})"


def format_board_load_block(index: int, cargo: SyncedBoardCargo, contact_phone: str) -> str:
    """Format a single MMSH Board cargo into the clean numbered ad block."""
    num_emoji = format_number_emoji(index)
    origin = add_country_flag(cargo.origin)
    dest = add_country_flag(cargo.destination)
    cargo_txt = clean_cargo_description(cargo.cargo_type, cargo.description)
    weight_txt = format_weight_display(cargo.weight)
    price_txt = format_price_display(cargo.price)
    date_txt = format_date_dmy(cargo.loading_date)
    phone_txt = format_phone_display(contact_phone)

    return (
        f"{num_emoji} {origin} ➜ {dest}\n"
        f"📦 {cargo_txt}\n"
        f"⚖️ {weight_txt} | 🚛 {cargo.truck_type}\n"
        f"💰 {price_txt} | 📅 {date_txt}\n"
        f"📞 {phone_txt}"
    )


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
            "🚛 **DOLZARB YUKLAR**\n\n"
            "{cargo}\n\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            "🏢 **MMSH LOGISTIKA**\n"
            "🚛 Надёжная логистика — выгодные направления!"
        )
        for t in self._templates.list_all():
            if t.name == self.COMBINED_TEMPLATE_NAME:
                if t.body != new_body:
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
                            "🚛 **DOLZARB YUK**\n\n"
                            "1️⃣ {origin} ➜ {destination}\n"
                            "📦 {cargo}\n"
                            "⚖️ {weight} | 🚛 {vehicle}\n"
                            "💰 {price} | 📅 {loading_date}\n"
                            "📞 {contact}\n\n"
                            "━━━━━━━━━━━━━━━━━━━━\n"
                            "🏢 **MMSH LOGISTIKA**\n"
                            "🚛 Надёжная логистика — выгодные направления!"
                        ),
                    )
                )
                template_id = created_tpl.id

        final_contact = format_phone_display(contact_override.strip() or cargo.phone)

        payload = {
            "origin": add_country_flag(cargo.origin),
            "destination": add_country_flag(cargo.destination),
            "cargo": clean_cargo_description(cargo.cargo_type, cargo.description),
            "weight": format_weight_display(cargo.weight),
            "vehicle": cargo.truck_type,
            "price": format_price_display(cargo.price),
            "loading_date": format_date_dmy(cargo.loading_date),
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
        """Combine 1 or more MMSH Board loads into a single clean MMSH LOGISTIKA ad."""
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

        blocks = [
            format_board_load_block(idx, c, contact_override.strip() or c.phone)
            for idx, c in enumerate(cargos, start=1)
        ]

        combined_tpl = self._ensure_combined_template()
        final_contact = format_phone_display(contact_override.strip() or cargos[0].phone)
        codes = ", ".join(c.code for c in cargos[:3])
        if len(cargos) > 3:
            codes += f" +{len(cargos) - 3}"

        camp = self._campaigns.create_campaign(
            name=f"Birlashtirilgan ({len(cargos)} yuk): {codes}",
            account_id=account_id,
            template_id=combined_tpl.id,
            payload={
                "cargo": "\n\n".join(blocks),
                "contact": final_contact,
            },
            included_group_ids=included_group_ids,
            interval_seconds=max(1, int(interval_minutes)) * 60,
        )
        for c in cargos:
            self._repo.link_campaign(c.board_cargo_id, camp.id, status="CAMPAIGN_CREATED")
        return camp
