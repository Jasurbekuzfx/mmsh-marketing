"""Official Telethon MTProto gateway for account auth and group metadata sync."""

from __future__ import annotations

import asyncio
import logging
import re
from dataclasses import dataclass
from typing import Optional

from telethon import TelegramClient
from telethon.errors import (
    AuthKeyUnregisteredError,
    ChatWriteForbiddenError,
    FloodWaitError,
    PasswordHashInvalidError,
    PhoneCodeExpiredError,
    PhoneCodeInvalidError,
    PhoneNumberInvalidError,
    RPCError,
    SessionPasswordNeededError,
    SlowModeWaitError,
    UserBannedInChannelError,
)
from telethon.sessions import StringSession
from telethon.tl.types import Channel, Chat, PeerChannel, PeerChat

from app.core.exceptions import IntegrationError

logger = logging.getLogger("freight_intelligence.telegram")

_PHONE_RE = re.compile(r"^\+[1-9]\d{6,14}$")


class TelegramAuthError(IntegrationError):
    """Authentication or validation failure during Telegram login."""


class TwoFactorRequiredError(TelegramAuthError):
    """Raised when the account requires a 2FA cloud password."""


class TelegramRateLimitError(IntegrationError):
    """Raised when Telegram returns FloodWait."""

    def __init__(self, seconds: int) -> None:
        self.seconds = int(seconds)
        super().__init__(
            f"Telegram rate limit active (FloodWait: {self.seconds}s). Please wait before retrying."
        )


class SessionExpiredError(IntegrationError):
    """Raised when an existing session is no longer authorized."""


class TelegramNetworkError(IntegrationError):
    """Raised on network/socket failures communicating with Telegram."""


class TelegramPermissionError(IntegrationError):
    """Raised when sending to a group is forbidden or restricted by group rules."""


@dataclass(slots=True)
class TelegramProfile:
    tg_user_id: int
    username: str
    full_name: str
    session_string: str
    phone: str = ""


@dataclass(slots=True)
class RemoteGroupInfo:
    tg_group_id: int
    title: str
    username: Optional[str]
    invite_link: str
    group_type: str
    member_count: int
    can_send_messages: bool
    slow_mode_seconds: int


@dataclass(slots=True)
class PendingAuthState:
    session_name: str
    phone_number: str
    api_id: int
    api_hash: str
    phone_code_hash: str
    partial_session: str


def validate_phone_number(phone: str) -> str:
    cleaned = re.sub(r"[\s\-()]", "", phone.strip())
    if not _PHONE_RE.match(cleaned):
        raise TelegramAuthError(
            "Invalid international phone number. Use format +<country_code><number>, e.g. +998901234567."
        )
    return cleaned


def _extract_group_info(dialog) -> Optional[RemoteGroupInfo]:
    """Convert a Telethon dialog into RemoteGroupInfo if it is a group/supergroup/channel."""
    entity = dialog.entity
    if not (dialog.is_group or dialog.is_channel):
        return None

    username = getattr(entity, "username", None)
    invite_link = f"https://t.me/{username}" if username else ""
    member_count = int(getattr(entity, "participants_count", 0) or 0)
    slow_mode = int(getattr(entity, "slowmode_seconds", 0) or 0)

    if isinstance(entity, Channel):
        group_type = "supergroup" if getattr(entity, "megagroup", False) else "channel"
        if group_type == "channel":
            admin_rights = getattr(entity, "admin_rights", None)
            is_creator = bool(getattr(entity, "creator", False))
            can_send = is_creator or bool(admin_rights and getattr(admin_rights, "post_messages", False))
        else:
            banned = getattr(entity, "default_banned_rights", None)
            admin_rights = getattr(entity, "admin_rights", None)
            is_creator = bool(getattr(entity, "creator", False))
            if is_creator or admin_rights is not None:
                can_send = True
            elif banned is not None:
                can_send = not bool(getattr(banned, "send_messages", False))
            else:
                can_send = True
    elif isinstance(entity, Chat):
        group_type = "group"
        banned = getattr(entity, "default_banned_rights", None)
        can_send = not bool(getattr(banned, "send_messages", False)) if banned else True
    else:
        group_type = "group"
        can_send = True

    return RemoteGroupInfo(
        tg_group_id=int(entity.id),
        title=str(dialog.name or getattr(entity, "title", "Untitled Group")),
        username=username,
        invite_link=invite_link,
        group_type=group_type,
        member_count=member_count,
        can_send_messages=can_send,
        slow_mode_seconds=slow_mode,
    )


class TelegramGateway:
    """Handles official Telethon MTProto operations without logging sensitive credentials."""

    def __init__(self) -> None:
        self._pending: dict[str, PendingAuthState] = {}

    @staticmethod
    def _run_coro(coro):
        return asyncio.run(coro)

    def request_login_code(
        self,
        session_name: str,
        phone_number: str,
        api_id: int,
        api_hash: str,
    ) -> str:
        """Send an official Telegram login code and store transient auth state in memory."""
        clean_phone = validate_phone_number(phone_number)
        if not api_id or api_id <= 0 or not api_hash.strip():
            raise TelegramAuthError("Valid Telegram API ID and API Hash are required.")

        async def _op() -> PendingAuthState:
            client = TelegramClient(StringSession(), api_id, api_hash.strip())
            try:
                await client.connect()
                sent = await client.send_code_request(clean_phone)
                return PendingAuthState(
                    session_name=session_name,
                    phone_number=clean_phone,
                    api_id=api_id,
                    api_hash=api_hash.strip(),
                    phone_code_hash=sent.phone_code_hash,
                    partial_session=client.session.save(),
                )
            except PhoneNumberInvalidError as exc:
                raise TelegramAuthError("The phone number is not valid on Telegram.") from exc
            except FloodWaitError as exc:
                raise TelegramRateLimitError(exc.seconds) from exc
            except (OSError, ConnectionError, TimeoutError) as exc:
                raise TelegramNetworkError(f"Network error contacting Telegram: {exc}") from exc
            except RPCError as exc:
                raise IntegrationError(f"Telegram API error: {exc}") from exc
            finally:
                await client.disconnect()

        state = self._run_coro(_op())
        self._pending[session_name] = state
        logger.info("Requested Telegram login code for session=%s", session_name)
        return clean_phone

    def verify_login_code(
        self,
        session_name: str,
        code: str,
        password_2fa: Optional[str] = None,
    ) -> TelegramProfile:
        """Verify login code (and optional 2FA password) and return authorized profile."""
        state = self._pending.get(session_name)
        if state is None:
            raise TelegramAuthError("No active login request found. Please request a new code.")

        clean_code = code.strip()
        if not clean_code and not password_2fa:
            raise TelegramAuthError("Please enter the login code sent by Telegram.")

        async def _op() -> TelegramProfile:
            client = TelegramClient(
                StringSession(state.partial_session),
                state.api_id,
                state.api_hash,
            )
            try:
                await client.connect()
                try:
                    await client.sign_in(
                        phone=state.phone_number,
                        code=clean_code,
                        phone_code_hash=state.phone_code_hash,
                    )
                except SessionPasswordNeededError as exc:
                    if not password_2fa:
                        # Update partial session so 2FA can be completed on next submit
                        state.partial_session = client.session.save()
                        raise TwoFactorRequiredError(
                            "Two-factor authentication is enabled. Please enter your 2FA password."
                        ) from exc
                    await client.sign_in(password=password_2fa)

                me = await client.get_me()
                if me is None:
                    raise TelegramAuthError("Failed to retrieve authorized Telegram profile.")

                full_name = " ".join(
                    part for part in (getattr(me, "first_name", ""), getattr(me, "last_name", "")) if part
                ).strip()
                session_str = client.session.save()
                return TelegramProfile(
                    tg_user_id=int(me.id),
                    username=str(getattr(me, "username", "") or ""),
                    full_name=full_name or str(getattr(me, "username", "") or f"User {me.id}"),
                    session_string=session_str,
                )
            except TwoFactorRequiredError:
                raise
            except (PhoneCodeInvalidError, PhoneCodeExpiredError) as exc:
                raise TelegramAuthError("Invalid or expired Telegram login code.") from exc
            except PasswordHashInvalidError as exc:
                raise TelegramAuthError("Incorrect two-factor authentication password.") from exc
            except FloodWaitError as exc:
                raise TelegramRateLimitError(exc.seconds) from exc
            except (OSError, ConnectionError, TimeoutError) as exc:
                raise TelegramNetworkError(f"Network error during verification: {exc}") from exc
            except RPCError as exc:
                raise IntegrationError(f"Telegram API error: {exc}") from exc
            finally:
                await client.disconnect()

        profile = self._run_coro(_op())
        self._pending.pop(session_name, None)
        logger.info("Authorized Telegram session=%s (tg_user_id=%s)", session_name, profile.tg_user_id)
        return profile

    def sync_groups(
        self,
        session_string: str,
        api_id: int,
        api_hash: str,
    ) -> tuple[TelegramProfile, list[RemoteGroupInfo]]:
        """Fetch accessible dialogs/groups for an authorized session without reading messages."""
        if not session_string:
            raise SessionExpiredError("No session found. Please authorize the account.")
        if not api_id or api_id <= 0 or not api_hash.strip():
            raise TelegramAuthError("Valid Telegram API ID and API Hash are required to sync.")

        async def _op() -> tuple[TelegramProfile, list[RemoteGroupInfo]]:
            client = TelegramClient(StringSession(session_string), api_id, api_hash.strip())
            try:
                await client.connect()
                if not await client.is_user_authorized():
                    raise SessionExpiredError("Telegram session has expired. Please re-authorize.")

                me = await client.get_me()
                if me is None:
                    raise SessionExpiredError("Unable to load Telegram profile; session expired.")

                full_name = " ".join(
                    part for part in (getattr(me, "first_name", ""), getattr(me, "last_name", "")) if part
                ).strip()
                profile = TelegramProfile(
                    tg_user_id=int(me.id),
                    username=str(getattr(me, "username", "") or ""),
                    full_name=full_name or str(getattr(me, "username", "") or f"User {me.id}"),
                    session_string=client.session.save(),
                )

                groups: list[RemoteGroupInfo] = []
                async for dialog in client.iter_dialogs():
                    info = _extract_group_info(dialog)
                    if info is not None:
                        groups.append(info)
                return profile, groups
            except SessionExpiredError:
                raise
            except AuthKeyUnregisteredError as exc:
                raise SessionExpiredError("Telegram session was revoked or expired.") from exc
            except FloodWaitError as exc:
                raise TelegramRateLimitError(exc.seconds) from exc
            except (OSError, ConnectionError, TimeoutError) as exc:
                raise TelegramNetworkError(f"Network error syncing groups: {exc}") from exc
            except RPCError as exc:
                raise IntegrationError(f"Telegram API error: {exc}") from exc
            finally:
                await client.disconnect()

        return self._run_coro(_op())

    def start_qr_login(
        self,
        session_name: str,
        api_id: int,
        api_hash: str,
        on_qr_url,
        stop_event=None,
    ) -> TelegramProfile:
        """Authorize via official Telegram QR code (Devices -> Link Desktop Device)."""
        if not api_id or api_id <= 0 or not api_hash.strip():
            raise TelegramAuthError(
                "Telegram API ID / API Hash not configured. Open Advanced (API Settings) once."
            )

        async def _op() -> TelegramProfile:
            client = TelegramClient(StringSession(), api_id, api_hash.strip())
            try:
                await client.connect()
                qr = await client.qr_login()
                on_qr_url(qr.url)

                while True:
                    if stop_event is not None and stop_event.is_set():
                        raise TelegramAuthError("QR login cancelled.")
                    try:
                        await qr.wait(timeout=5.0)
                        break
                    except asyncio.TimeoutError:
                        # Refresh QR token if expired, otherwise keep polling
                        if stop_event is not None and stop_event.is_set():
                            raise TelegramAuthError("QR login cancelled.")
                        try:
                            await qr.recreate()
                            on_qr_url(qr.url)
                        except Exception:
                            pass

                me = await client.get_me()
                if me is None:
                    raise TelegramAuthError("Failed to retrieve authorized Telegram profile.")
                full_name = " ".join(
                    part for part in (getattr(me, "first_name", ""), getattr(me, "last_name", "")) if part
                ).strip()
                return TelegramProfile(
                    tg_user_id=int(me.id),
                    username=str(getattr(me, "username", "") or ""),
                    full_name=full_name or str(getattr(me, "username", "") or f"User {me.id}"),
                    session_string=client.session.save(),
                    phone=str(getattr(me, "phone", "") or ""),
                )
            except SessionPasswordNeededError as exc:
                self._pending[session_name] = PendingAuthState(
                    session_name=session_name,
                    phone_number="",
                    api_id=api_id,
                    api_hash=api_hash.strip(),
                    phone_code_hash="",
                    partial_session=client.session.save(),
                )
                raise TwoFactorRequiredError(
                    "Two-factor authentication is enabled. Please enter your 2FA password."
                ) from exc
            except FloodWaitError as exc:
                raise TelegramRateLimitError(exc.seconds) from exc
            except (OSError, ConnectionError, TimeoutError) as exc:
                raise TelegramNetworkError(f"Network error during QR login: {exc}") from exc
            except RPCError as exc:
                raise IntegrationError(f"Telegram API error: {exc}") from exc
            finally:
                await client.disconnect()

        return self._run_coro(_op())

    def complete_qr_2fa(self, session_name: str, password_2fa: str) -> TelegramProfile:
        """Complete QR login when 2FA cloud password is required."""
        state = self._pending.get(session_name)
        if state is None:
            raise TelegramAuthError("No pending QR 2FA session found.")
        if not password_2fa:
            raise TelegramAuthError("Please enter your 2FA password.")

        async def _op() -> TelegramProfile:
            client = TelegramClient(
                StringSession(state.partial_session), state.api_id, state.api_hash
            )
            try:
                await client.connect()
                await client.sign_in(password=password_2fa)
                me = await client.get_me()
                if me is None:
                    raise TelegramAuthError("Failed to retrieve Telegram profile.")
                full_name = " ".join(
                    part for part in (getattr(me, "first_name", ""), getattr(me, "last_name", "")) if part
                ).strip()
                return TelegramProfile(
                    tg_user_id=int(me.id),
                    username=str(getattr(me, "username", "") or ""),
                    full_name=full_name or str(getattr(me, "username", "") or f"User {me.id}"),
                    session_string=client.session.save(),
                    phone=str(getattr(me, "phone", "") or ""),
                )
            except PasswordHashInvalidError as exc:
                raise TelegramAuthError("Incorrect two-factor authentication password.") from exc
            except FloodWaitError as exc:
                raise TelegramRateLimitError(exc.seconds) from exc
            except (OSError, ConnectionError, TimeoutError) as exc:
                raise TelegramNetworkError(f"Network error during 2FA: {exc}") from exc
            except RPCError as exc:
                raise IntegrationError(f"Telegram API error: {exc}") from exc
            finally:
                await client.disconnect()

        profile = self._run_coro(_op())
        self._pending.pop(session_name, None)
        return profile

    def send_group_message(
        self,
        session_string: str,
        api_id: int,
        api_hash: str,
        tg_group_id: int,
        message_text: str,
        group_type: str = "supergroup",
    ) -> int:
        """Send a single message to an authorized Telegram group and return message_id."""
        if not session_string:
            raise SessionExpiredError("No session found. Please authorize the account.")
        if not api_id or api_id <= 0 or not api_hash.strip():
            raise TelegramAuthError("Valid Telegram API ID and API Hash are required to send.")
        if not message_text.strip():
            raise IntegrationError("Cannot send an empty message.")

        if tg_group_id > 0:
            if group_type in ("supergroup", "channel"):
                target_peer: object = PeerChannel(tg_group_id)
            elif group_type == "group":
                target_peer = PeerChat(tg_group_id)
            else:
                target_peer = tg_group_id
        else:
            target_peer = tg_group_id

        async def _op() -> int:
            client = TelegramClient(StringSession(session_string), api_id, api_hash.strip())
            try:
                await client.connect()
                if not await client.is_user_authorized():
                    raise SessionExpiredError("Telegram session has expired. Please re-authorize.")
                try:
                    entity = await client.get_input_entity(target_peer)
                except ValueError:
                    await client.get_dialogs()
                    entity = await client.get_input_entity(target_peer)
                sent = await client.send_message(entity, message_text)
                return int(getattr(sent, "id", 0) or 0)
            except SessionExpiredError:
                raise
            except AuthKeyUnregisteredError as exc:
                raise SessionExpiredError("Telegram session was revoked or expired.") from exc
            except FloodWaitError as exc:
                raise TelegramRateLimitError(exc.seconds) from exc
            except (ChatWriteForbiddenError, UserBannedInChannelError, SlowModeWaitError) as exc:
                raise TelegramPermissionError(f"Group posting restricted: {exc}") from exc
            except (OSError, ConnectionError, TimeoutError) as exc:
                raise TelegramNetworkError(f"Network error sending message: {exc}") from exc
            except RPCError as exc:
                raise IntegrationError(f"Telegram API error: {exc}") from exc
            finally:
                await client.disconnect()

        return self._run_coro(_op())

    def start_qr_login(
        self,
        session_name: str,
        api_id: int,
        api_hash: str,
        on_qr_url,
        stop_event=None,
    ) -> TelegramProfile:
        """Authorize via official Telegram QR code (Devices -> Link Desktop Device)."""
        if not api_id or api_id <= 0 or not api_hash.strip():
            raise TelegramAuthError(
                "Telegram API ID / API Hash not configured. Open Advanced (API Settings) once."
            )

        async def _op() -> TelegramProfile:
            client = TelegramClient(StringSession(), api_id, api_hash.strip())
            try:
                await client.connect()
                qr = await client.qr_login()
                on_qr_url(qr.url)

                while True:
                    if stop_event is not None and stop_event.is_set():
                        raise TelegramAuthError("QR login cancelled.")
                    try:
                        await qr.wait(timeout=5.0)
                        break
                    except asyncio.TimeoutError:
                        # Refresh QR token if expired, otherwise keep polling
                        if stop_event is not None and stop_event.is_set():
                            raise TelegramAuthError("QR login cancelled.")
                        try:
                            await qr.recreate()
                            on_qr_url(qr.url)
                        except Exception:
                            pass

                me = await client.get_me()
                if me is None:
                    raise TelegramAuthError("Failed to retrieve authorized Telegram profile.")
                full_name = " ".join(
                    part for part in (getattr(me, "first_name", ""), getattr(me, "last_name", "")) if part
                ).strip()
                return TelegramProfile(
                    tg_user_id=int(me.id),
                    username=str(getattr(me, "username", "") or ""),
                    full_name=full_name or str(getattr(me, "username", "") or f"User {me.id}"),
                    session_string=client.session.save(),
                    phone=str(getattr(me, "phone", "") or ""),
                )
            except SessionPasswordNeededError as exc:
                self._pending[session_name] = PendingAuthState(
                    session_name=session_name,
                    phone_number="",
                    api_id=api_id,
                    api_hash=api_hash.strip(),
                    phone_code_hash="",
                    partial_session=client.session.save(),
                )
                raise TwoFactorRequiredError(
                    "Two-factor authentication is enabled. Please enter your 2FA password."
                ) from exc
            except FloodWaitError as exc:
                raise TelegramRateLimitError(exc.seconds) from exc
            except (OSError, ConnectionError, TimeoutError) as exc:
                raise TelegramNetworkError(f"Network error during QR login: {exc}") from exc
            except RPCError as exc:
                raise IntegrationError(f"Telegram API error: {exc}") from exc
            finally:
                await client.disconnect()

        return self._run_coro(_op())

    def complete_qr_2fa(self, session_name: str, password_2fa: str) -> TelegramProfile:
        """Complete QR login when 2FA cloud password is required."""
        state = self._pending.get(session_name)
        if state is None:
            raise TelegramAuthError("No pending QR 2FA session found.")
        if not password_2fa:
            raise TelegramAuthError("Please enter your 2FA password.")

        async def _op() -> TelegramProfile:
            client = TelegramClient(
                StringSession(state.partial_session), state.api_id, state.api_hash
            )
            try:
                await client.connect()
                await client.sign_in(password=password_2fa)
                me = await client.get_me()
                if me is None:
                    raise TelegramAuthError("Failed to retrieve Telegram profile.")
                full_name = " ".join(
                    part for part in (getattr(me, "first_name", ""), getattr(me, "last_name", "")) if part
                ).strip()
                return TelegramProfile(
                    tg_user_id=int(me.id),
                    username=str(getattr(me, "username", "") or ""),
                    full_name=full_name or str(getattr(me, "username", "") or f"User {me.id}"),
                    session_string=client.session.save(),
                    phone=str(getattr(me, "phone", "") or ""),
                )
            except PasswordHashInvalidError as exc:
                raise TelegramAuthError("Incorrect two-factor authentication password.") from exc
            except FloodWaitError as exc:
                raise TelegramRateLimitError(exc.seconds) from exc
            except (OSError, ConnectionError, TimeoutError) as exc:
                raise TelegramNetworkError(f"Network error during 2FA: {exc}") from exc
            except RPCError as exc:
                raise IntegrationError(f"Telegram API error: {exc}") from exc
            finally:
                await client.disconnect()

        profile = self._run_coro(_op())
        self._pending.pop(session_name, None)
        return profile
