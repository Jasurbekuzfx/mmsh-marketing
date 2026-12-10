"""Domain dataclasses corresponding to SQLite tables."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional


@dataclass(slots=True)
class TelegramAccount:
    id: Optional[int]
    label: str
    phone_masked: str
    session_name: str
    status: str = "disconnected"
    flood_wait_until: Optional[str] = None
    last_connected_at: Optional[str] = None
    created_at: Optional[str] = None
    tg_user_id: Optional[int] = None
    username: str = ""
    full_name: str = ""
    last_sync_at: Optional[str] = None
    last_error: str = ""


@dataclass(slots=True)
class TelegramGroup:
    id: Optional[int]
    account_id: int
    tg_group_id: int
    title: str
    username: Optional[str] = None
    group_type: str = "group"
    member_count: int = 0
    can_send_messages: bool = True
    slow_mode_seconds: int = 0
    category: str = "general"
    is_active: bool = True
    updated_at: Optional[str] = None
    notes: str = ""
    invite_link: str = ""
    is_selected: bool = False
    permits_promotional: bool = False


@dataclass(slots=True)
class FreightRate:
    id: Optional[int]
    origin: str
    destination: str
    vehicle_type: str
    cargo_type: str
    weight_tons: float
    volume_m3: float
    price: float
    currency: str
    rate_date: str
    source: str = "manual"
    notes: str = ""
    created_at: Optional[str] = None
    origin_country: str = ""
    origin_region: str = ""
    origin_city: str = ""
    destination_country: str = ""
    destination_region: str = ""
    destination_city: str = ""
    price_per_ton: float = 0.0


@dataclass(slots=True)
class MessageTemplate:
    id: Optional[int]
    name: str
    category: str
    body: str
    created_at: Optional[str] = None
    updated_at: Optional[str] = None
    description: str = ""


@dataclass(slots=True)
class Campaign:
    id: Optional[int]
    name: str
    account_id: Optional[int]
    template_id: Optional[int]
    status: str = "draft"
    daily_limit: int = 30
    interval_seconds: int = 120
    created_at: Optional[str] = None
    last_executed_at: Optional[str] = None
    payload_json: str = "{}"
    requires_manual_review: bool = False
    pause_reason: str = ""


@dataclass(slots=True)
class SendingRecord:
    id: Optional[int]
    campaign_id: Optional[int]
    account_id: Optional[int]
    group_id: Optional[int]
    status: str
    error_code: Optional[str] = None
    detail: str = ""
    sent_at: Optional[str] = None
    group_name: str = ""
    tg_message_id: Optional[int] = None


@dataclass(slots=True)
class CampaignSchedule:
    id: Optional[int]
    campaign_id: int
    schedule_type: str = "interval"
    cron_or_time: str = "09:00"
    start_date: str = ""
    end_date: str = ""
    daily_start_time: str = "09:00"
    daily_end_time: str = "18:00"
    weekdays: str = "0,1,2,3,4"
    interval_minutes: int = 30
    timezone: str = "Asia/Tashkent"
    status: str = "ACTIVE"
    is_enabled: bool = True
    next_run_at: Optional[str] = None
    last_run_at: Optional[str] = None
    is_running: bool = False


@dataclass(slots=True)
class ActivityLogEntry:
    id: Optional[int]
    module: str
    level: str
    message: str
    created_at: Optional[str] = None
