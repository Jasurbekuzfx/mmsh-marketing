"""Message Templates service with dynamic placeholder rendering."""

from __future__ import annotations

import re
from typing import Mapping, Optional

from app.core.exceptions import AppError
from app.database.campaign_repository import TemplateRepository
from app.database.connection import DatabaseManager
from app.database.models import MessageTemplate

TEMPLATE_PLACEHOLDERS: tuple[str, ...] = (
    "origin",
    "destination",
    "cargo",
    "weight",
    "vehicle",
    "price",
    "loading_date",
    "contact",
)

_PLACEHOLDER_PATTERN = re.compile(r"\{([a-zA-Z0-9_]+)\}")


class TemplateValidationError(AppError):
    """Raised when template validation fails."""


def render_template_text(body: str, variables: Mapping[str, str]) -> str:
    """Safely substitute supported placeholders without failing on unknown braces."""

    def _replace(match: re.Match[str]) -> str:
        key = match.group(1)
        if key in variables and str(variables[key]).strip():
            return str(variables[key]).strip()
        return match.group(0)

    return _PLACEHOLDER_PATTERN.sub(_replace, body)


class TemplateService:
    """CRUD and rendering logic for message templates."""

    def __init__(self, db: DatabaseManager) -> None:
        self._repo = TemplateRepository(db)

    def create_template(
        self,
        *,
        name: str,
        description: str = "",
        category: str = "general",
        body: str,
    ) -> MessageTemplate:
        clean_name = name.strip()
        clean_body = body.strip()
        if not clean_name:
            raise TemplateValidationError("Template name is required.")
        if not clean_body:
            raise TemplateValidationError("Template message text cannot be empty.")

        return self._repo.create(
            MessageTemplate(
                id=None,
                name=clean_name,
                description=description.strip(),
                category=category.strip() or "general",
                body=clean_body,
            )
        )

    def update_template(
        self,
        template_id: int,
        *,
        name: str,
        description: str = "",
        category: str = "general",
        body: str,
    ) -> MessageTemplate:
        clean_name = name.strip()
        clean_body = body.strip()
        if not clean_name:
            raise TemplateValidationError("Template name is required.")
        if not clean_body:
            raise TemplateValidationError("Template message text cannot be empty.")

        return self._repo.update(
            MessageTemplate(
                id=template_id,
                name=clean_name,
                description=description.strip(),
                category=category.strip() or "general",
                body=clean_body,
            )
        )

    def duplicate_template(self, template_id: int) -> MessageTemplate:
        orig = self._repo.get_by_id(template_id)
        if orig is None:
            raise TemplateValidationError("Template not found.")

        existing_names = {t.name for t in self._repo.list_all()}
        candidate = f"{orig.name} (Copy)"
        counter = 2
        while candidate in existing_names:
            candidate = f"{orig.name} (Copy {counter})"
            counter += 1

        return self._repo.create(
            MessageTemplate(
                id=None,
                name=candidate,
                description=orig.description,
                category=orig.category,
                body=orig.body,
            )
        )

    def delete_template(self, template_id: int) -> bool:
        return self._repo.delete(template_id)

    def get_template(self, template_id: int) -> Optional[MessageTemplate]:
        return self._repo.get_by_id(template_id)

    def list_templates(self, search_text: str = "") -> list[MessageTemplate]:
        return self._repo.list_all(search_text=search_text)

    def ensure_default_template(self) -> MessageTemplate:
        """Create or upgrade the default freight template with MMSH LOGISTIKA header & footer."""
        new_body = (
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
        )
        existing = self._repo.list_all()
        if existing:
            for t in existing:
                if t.name == "MMSH Standart Yuk E'loni" and t.body != new_body:
                    return self.update_template(
                        t.id,
                        name=t.name,
                        description=t.description,
                        category=t.category,
                        body=new_body,
                    )
            return existing[0]
        return self.create_template(
            name="MMSH Standart Yuk E'loni",
            description="Default freight announcement template",
            category="freight",
            body=new_body,
        )
