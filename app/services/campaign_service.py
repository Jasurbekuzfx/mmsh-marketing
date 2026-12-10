"""Advertising Campaigns & controlled Sending Engine service."""

from __future__ import annotations

import json
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional

from app.core.exceptions import AppError
from app.database.campaign_repository import (
    CampaignRepository,
    SendingHistoryRepository,
    TemplateRepository,
)
from app.database.connection import DatabaseManager
from app.database.models import Campaign, SendingRecord, TelegramGroup
from app.database.telegram_repository import (
    TelegramAccountRepository,
    TelegramGroupRepository,
)
from app.integrations.session_store import EncryptedSessionStore
from app.integrations.telegram_gateway import (
    SessionExpiredError,
    TelegramGateway,
    TelegramPermissionError,
    TelegramRateLimitError,
)
from app.services.template_service import render_template_text
from app.services.telegram_service import resolve_api_credentials


class CampaignValidationError(AppError):
    """Raised when a campaign cannot be saved or started due to validation/safety rules."""


@dataclass(slots=True)
class CampaignPreview:
    campaign: Campaign
    rendered_message: str
    eligible_groups: list[TelegramGroup]
    skipped_groups: list[tuple[TelegramGroup, str]]


@dataclass(slots=True)
class ExecutionResult:
    campaign_id: int
    final_status: str
    sent_count: int
    skipped_count: int
    failed_count: int
    paused_reason: str = ""


class CampaignService:
    """Manages advertising campaigns, group selection, preview, and controlled sending."""

    def __init__(
        self,
        db: DatabaseManager,
        sessions_dir: Path,
        gateway: Optional[TelegramGateway] = None,
        session_store: Optional[EncryptedSessionStore] = None,
    ) -> None:
        self._campaigns = CampaignRepository(db)
        self._templates = TemplateRepository(db)
        self._accounts = TelegramAccountRepository(db)
        self._groups = TelegramGroupRepository(db)
        self._history = SendingHistoryRepository(db)
        self._store = session_store or EncryptedSessionStore(sessions_dir)
        self._gateway = gateway or TelegramGateway()

    # ---- Campaign CRUD ----

    def create_campaign(
        self,
        *,
        name: str,
        account_id: Optional[int],
        template_id: Optional[int],
        payload: dict[str, str],
        included_group_ids: list[int],
        excluded_group_ids: list[int] | None = None,
        daily_limit: int = 30,
        interval_seconds: int = 120,
    ) -> Campaign:
        clean_name = name.strip()
        if not clean_name:
            raise CampaignValidationError("Campaign name is required.")
        if account_id is None:
            raise CampaignValidationError("Please select an authorized Telegram account.")
        if template_id is None:
            raise CampaignValidationError("Please select a message template.")

        camp = self._campaigns.create(
            Campaign(
                id=None,
                name=clean_name,
                account_id=account_id,
                template_id=template_id,
                status="DRAFT",
                daily_limit=max(1, int(daily_limit)),
                interval_seconds=max(5, int(interval_seconds)),
                payload_json=json.dumps(payload, ensure_ascii=False),
            )
        )
        self._campaigns.set_campaign_groups(camp.id, included_group_ids, excluded_group_ids)
        self._groups.log_activity(
            "Advertising Campaigns",
            "INFO",
            f"Created campaign '{camp.name}' (#{camp.id}) with {len(included_group_ids)} selected groups.",
        )
        return camp

    def update_campaign(
        self,
        campaign_id: int,
        *,
        name: str,
        account_id: Optional[int],
        template_id: Optional[int],
        payload: dict[str, str],
        included_group_ids: list[int],
        excluded_group_ids: list[int] | None = None,
        daily_limit: int = 30,
        interval_seconds: int = 120,
    ) -> Campaign:
        existing = self._campaigns.get_by_id(campaign_id)
        if existing is None:
            raise CampaignValidationError("Campaign not found.")
        clean_name = name.strip()
        if not clean_name:
            raise CampaignValidationError("Campaign name is required.")

        updated = self._campaigns.update(
            Campaign(
                id=campaign_id,
                name=clean_name,
                account_id=account_id,
                template_id=template_id,
                status=existing.status,
                daily_limit=max(1, int(daily_limit)),
                interval_seconds=max(5, int(interval_seconds)),
                payload_json=json.dumps(payload, ensure_ascii=False),
                requires_manual_review=existing.requires_manual_review,
                pause_reason=existing.pause_reason,
            )
        )
        self._campaigns.set_campaign_groups(campaign_id, included_group_ids, excluded_group_ids)
        return updated

    def duplicate_campaign(self, campaign_id: int) -> Campaign:
        orig = self._campaigns.get_by_id(campaign_id)
        if orig is None:
            raise CampaignValidationError("Campaign not found.")
        links = self._campaigns.get_campaign_group_links(campaign_id)
        included = [g.id for g, exc in links if not exc and g.id is not None]
        excluded = [g.id for g, exc in links if exc and g.id is not None]

        copy = self._campaigns.create(
            Campaign(
                id=None,
                name=f"{orig.name} (Copy)",
                account_id=orig.account_id,
                template_id=orig.template_id,
                status="DRAFT",
                daily_limit=orig.daily_limit,
                interval_seconds=orig.interval_seconds,
                payload_json=orig.payload_json,
            )
        )
        self._campaigns.set_campaign_groups(copy.id, included, excluded)
        return copy

    def delete_campaign(self, campaign_id: int) -> bool:
        return self._campaigns.delete(campaign_id)

    def get_campaign(self, campaign_id: int) -> Optional[Campaign]:
        return self._campaigns.get_by_id(campaign_id)

    def list_campaigns(self) -> list[Campaign]:
        return self._campaigns.list_all()

    def get_campaign_group_links(self, campaign_id: int) -> list[tuple[TelegramGroup, bool]]:
        return self._campaigns.get_campaign_group_links(campaign_id)

    def set_group_promotional_permission(self, group_id: int, permits: bool) -> None:
        self._groups.set_promotional_permission(group_id, permits)

    def clear_manual_review(self, campaign_id: int) -> None:
        camp = self._campaigns.get_by_id(campaign_id)
        if camp is None:
            return
        self._campaigns.update_execution_state(
            campaign_id,
            status="PAUSED" if camp.status == "PAUSED" else camp.status,
            requires_manual_review=False,
            pause_reason="",
        )
        self._groups.log_activity(
            "Advertising Campaigns",
            "INFO",
            f"Manual review cleared for campaign #{campaign_id}.",
        )

    def pause_campaign(self, campaign_id: int, reason: str = "Paused by user") -> None:
        self._campaigns.update_execution_state(
            campaign_id,
            status="PAUSED",
            pause_reason=reason,
        )

    def stop_campaign(self, campaign_id: int, reason: str = "Stopped by user") -> None:
        self._campaigns.update_execution_state(
            campaign_id,
            status="STOPPED",
            pause_reason=reason,
        )

    # ---- Preview & Permission Validation ----

    def preview_campaign(self, campaign_id: int) -> CampaignPreview:
        camp = self._campaigns.get_by_id(campaign_id)
        if camp is None:
            raise CampaignValidationError("Campaign not found.")
        if camp.template_id is None:
            raise CampaignValidationError("Campaign has no message template assigned.")
        tpl = self._templates.get_by_id(camp.template_id)
        if tpl is None:
            raise CampaignValidationError("Assigned message template no longer exists.")

        try:
            payload = json.loads(camp.payload_json or "{}")
        except json.JSONDecodeError:
            payload = {}

        rendered = render_template_text(tpl.body, payload)
        links = self._campaigns.get_campaign_group_links(campaign_id)

        eligible: list[TelegramGroup] = []
        skipped: list[tuple[TelegramGroup, str]] = []
        for grp, is_excluded in links:
            if is_excluded:
                skipped.append((grp, "Excluded by user"))
            elif not grp.can_send_messages:
                skipped.append((grp, "Account lacks posting permission"))
            elif not grp.permits_promotional:
                skipped.append((grp, "Group does not permit promotional posts"))
            elif self._history.has_sent_to_group(campaign_id, grp.id):
                skipped.append((grp, "Already sent in this campaign (duplicate prevented)"))
            else:
                eligible.append(grp)

        return CampaignPreview(
            campaign=camp,
            rendered_message=rendered,
            eligible_groups=eligible,
            skipped_groups=skipped,
        )

    # ---- Controlled Sending Engine ----

    def execute_campaign(
        self,
        campaign_id: int,
        *,
        api_id: Optional[int] = None,
        api_hash: Optional[str] = None,
        stop_event: Optional[threading.Event] = None,
        pause_event: Optional[threading.Event] = None,
        delay_seconds: float = 0.0,
        on_progress: Optional[Callable[[int, int, str], None]] = None,
    ) -> ExecutionResult:
        """Execute a campaign with strict permission, duplicate, FloodWait, and stop checks."""
        camp = self._campaigns.get_by_id(campaign_id)
        if camp is None:
            raise CampaignValidationError("Campaign not found.")
        if camp.requires_manual_review:
            raise CampaignValidationError(
                f"Campaign #{campaign_id} requires manual review before resuming: {camp.pause_reason}"
            )
        if camp.account_id is None:
            raise CampaignValidationError("No Telegram account assigned.")

        account = self._accounts.get_by_id(camp.account_id)
        if account is None or account.status != "connected":
            raise CampaignValidationError("Assigned Telegram account is not connected.")

        session_str = self._store.load_session(account.session_name)
        if not session_str:
            raise CampaignValidationError("No encrypted Telegram session found for this account.")

        resolved_id, resolved_hash = resolve_api_credentials(api_id, api_hash, self._store)
        preview = self.preview_campaign(campaign_id)

        # Record skipped groups transparently
        skipped_count = 0
        for grp, reason in preview.skipped_groups:
            self._history.record(
                campaign_id=campaign_id,
                account_id=account.id,
                group_id=grp.id,
                group_name=grp.title,
                status="SKIPPED",
                detail=reason,
            )
            skipped_count += 1

        targets = preview.eligible_groups[: camp.daily_limit]
        if not targets:
            self._campaigns.update_execution_state(
                campaign_id, status="COMPLETED", touch_last_executed=True
            )
            return ExecutionResult(
                campaign_id=campaign_id,
                final_status="COMPLETED",
                sent_count=0,
                skipped_count=skipped_count,
                failed_count=0,
            )

        self._campaigns.update_execution_state(
            campaign_id, status="RUNNING", pause_reason="", touch_last_executed=True
        )

        sent_count = 0
        failed_count = 0
        total = len(targets)

        for idx, grp in enumerate(targets, start=1):
            if stop_event is not None and stop_event.is_set():
                self._campaigns.update_execution_state(
                    campaign_id, status="STOPPED", pause_reason="Emergency stop triggered"
                )
                self._history.record(
                    campaign_id=campaign_id,
                    account_id=account.id,
                    group_id=grp.id,
                    group_name=grp.title,
                    status="PAUSED",
                    detail="Stopped before dispatch due to emergency stop.",
                )
                return ExecutionResult(
                    campaign_id=campaign_id,
                    final_status="STOPPED",
                    sent_count=sent_count,
                    skipped_count=skipped_count,
                    failed_count=failed_count,
                    paused_reason="Emergency stop triggered",
                )

            if pause_event is not None and pause_event.is_set():
                self._campaigns.update_execution_state(
                    campaign_id, status="PAUSED", pause_reason="Paused by operator"
                )
                return ExecutionResult(
                    campaign_id=campaign_id,
                    final_status="PAUSED",
                    sent_count=sent_count,
                    skipped_count=skipped_count,
                    failed_count=failed_count,
                    paused_reason="Paused by operator",
                )

            # Double-check duplicate prevention right before sending
            if self._history.has_sent_to_group(campaign_id, grp.id):
                self._history.record(
                    campaign_id=campaign_id,
                    account_id=account.id,
                    group_id=grp.id,
                    group_name=grp.title,
                    status="SKIPPED",
                    detail="Duplicate message prevented.",
                )
                skipped_count += 1
                continue

            sent_this_step = False
            try:
                msg_id = self._gateway.send_group_message(
                    session_string=session_str,
                    api_id=resolved_id,
                    api_hash=resolved_hash,
                    tg_group_id=grp.tg_group_id,
                    message_text=preview.rendered_message,
                    group_type=grp.group_type,
                )
                self._history.record(
                    campaign_id=campaign_id,
                    account_id=account.id,
                    group_id=grp.id,
                    group_name=grp.title,
                    status="SENT",
                    tg_message_id=msg_id,
                    detail="Dispatched successfully",
                )
                sent_count += 1
                sent_this_step = True
                if on_progress:
                    on_progress(idx, total, f"Yuborildi -> {grp.title} (msg_id={msg_id})")
            except TelegramRateLimitError as exc:
                # Immediately pause entire campaign and require manual review
                reason = f"FloodWait ({exc.seconds}s): {exc}"
                self._campaigns.update_execution_state(
                    campaign_id,
                    status="PAUSED",
                    requires_manual_review=True,
                    pause_reason=reason,
                )
                self._history.record(
                    campaign_id=campaign_id,
                    account_id=account.id,
                    group_id=grp.id,
                    group_name=grp.title,
                    status="PAUSED",
                    error_code="FLOOD_WAIT",
                    detail=reason,
                )
                self._groups.log_activity("Advertising Campaigns", "WARNING", reason)
                return ExecutionResult(
                    campaign_id=campaign_id,
                    final_status="PAUSED",
                    sent_count=sent_count,
                    skipped_count=skipped_count,
                    failed_count=failed_count,
                    paused_reason=reason,
                )
            except SessionExpiredError as exc:
                reason = f"Account restriction/session expired: {exc}"
                self._campaigns.update_execution_state(
                    campaign_id,
                    status="PAUSED",
                    requires_manual_review=True,
                    pause_reason=reason,
                )
                self._history.record(
                    campaign_id=campaign_id,
                    account_id=account.id,
                    group_id=grp.id,
                    group_name=grp.title,
                    status="PAUSED",
                    error_code="SESSION_EXPIRED",
                    detail=reason,
                )
                return ExecutionResult(
                    campaign_id=campaign_id,
                    final_status="PAUSED",
                    sent_count=sent_count,
                    skipped_count=skipped_count,
                    failed_count=failed_count,
                    paused_reason=reason,
                )
            except TelegramPermissionError as exc:
                # Do NOT retry rejected/prohibited messages automatically
                self._history.record(
                    campaign_id=campaign_id,
                    account_id=account.id,
                    group_id=grp.id,
                    group_name=grp.title,
                    status="FAILED",
                    error_code="PERMISSION_DENIED",
                    detail=str(exc),
                )
                failed_count += 1
                if on_progress:
                    on_progress(idx, total, f"FAILED (Permission) -> {grp.title}")
            except Exception as exc:
                self._history.record(
                    campaign_id=campaign_id,
                    account_id=account.id,
                    group_id=grp.id,
                    group_name=grp.title,
                    status="FAILED",
                    error_code="SEND_ERROR",
                    detail=str(exc),
                )
                failed_count += 1
                if on_progress:
                    on_progress(idx, total, f"FAILED -> {grp.title}: {exc}")

            if sent_this_step and delay_seconds > 0 and idx < total:
                if on_progress:
                    mins = max(1, round(delay_seconds / 60)) if delay_seconds >= 60 else 0
                    wait_txt = f"{mins} daq" if mins else f"{int(delay_seconds)} s"
                    on_progress(idx, total, f"Keyingi guruhgacha {wait_txt} kutilmoqda...")
                if stop_event is not None:
                    stop_event.wait(timeout=delay_seconds)
                else:
                    time.sleep(delay_seconds)

        self._campaigns.update_execution_state(
            campaign_id, status="COMPLETED", touch_last_executed=True
        )
        return ExecutionResult(
            campaign_id=campaign_id,
            final_status="COMPLETED",
            sent_count=sent_count,
            skipped_count=skipped_count,
            failed_count=failed_count,
        )

    def list_history(
        self,
        campaign_id: Optional[int] = None,
        status: str = "ALL",
        search_text: str = "",
    ) -> list[SendingRecord]:
        return self._history.list_history(
            campaign_id=campaign_id,
            status=status,
            search_text=search_text,
        )
