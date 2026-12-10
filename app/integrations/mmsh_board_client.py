"""HTTP client for MMSH BOARD (/api/health and /api/cargos/board)."""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Any

from app.core.exceptions import IntegrationError


@dataclass(slots=True)
class BoardCargo:
    board_cargo_id: str
    code: str
    origin: str
    destination: str
    cargo_type: str
    description: str
    truck_type: str
    weight: str
    volume: str
    price: str
    loading_date: str
    phone: str
    notes: str


class MMSHBoardClient:
    """Connects to an MMSH BOARD backend API to check health and fetch active cargos."""

    def __init__(self, timeout_seconds: float = 10.0) -> None:
        self._timeout = timeout_seconds

    @staticmethod
    def _normalize_url(base_url: str) -> str:
        cleaned = base_url.strip().rstrip("/")
        if not cleaned.startswith(("http://", "https://")):
            raise IntegrationError("MMSH Board URL must start with http:// or https://")
        return cleaned

    def _get_json(self, url: str) -> dict[str, Any]:
        req = urllib.request.Request(
            url,
            headers={"Accept": "application/json", "User-Agent": "MMSH-Freight-Intelligence-Pro/0.1"},
        )
        try:
            with urllib.request.urlopen(req, timeout=self._timeout) as resp:
                raw = resp.read().decode("utf-8")
                if raw.lstrip().startswith("<"):
                    raise IntegrationError(
                        "HTML sahifa qaytdi (JSON emas). Vercel frontend URL o'rniga Backend API manzilini kiriting "
                        "(masalan: https://...-backend.onrender.com yoki http://localhost:4000)."
                    )
                return json.loads(raw)
        except urllib.error.HTTPError as exc:
            raise IntegrationError(f"MMSH Board HTTP {exc.code}: {exc.reason}") from exc
        except urllib.error.URLError as exc:
            raise IntegrationError(f"Cannot reach MMSH Board: {exc.reason}") from exc
        except (json.JSONDecodeError, UnicodeDecodeError) as exc:
            raise IntegrationError(f"Invalid JSON response from MMSH Board: {exc}") from exc

    def check_health(self, base_url: str) -> dict[str, Any]:
        url = f"{self._normalize_url(base_url)}/api/health"
        return self._get_json(url)

    def fetch_active_cargos(self, base_url: str) -> list[BoardCargo]:
        url = f"{self._normalize_url(base_url)}/api/cargos/board"
        data = self._get_json(url)
        raw_cargos = data.get("cargos", [])
        if not isinstance(raw_cargos, list):
            raise IntegrationError("Unexpected MMSH Board payload: 'cargos' is not a list.")

        result: list[BoardCargo] = []
        for item in raw_cargos:
            if not isinstance(item, dict):
                continue
            loading_raw = str(item.get("loadingDate") or "")
            loading_date = loading_raw[:10] if len(loading_raw) >= 10 else loading_raw
            truck_raw = str(item.get("truckType") or "TENT").upper()
            truck_type = "REFRIGERATOR" if truck_raw == "REF" else truck_raw
            result.append(
                BoardCargo(
                    board_cargo_id=str(item.get("id") or ""),
                    code=str(item.get("code") or ""),
                    origin=str(item.get("origin") or ""),
                    destination=str(item.get("destination") or ""),
                    cargo_type=str(item.get("cargoType") or ""),
                    description=str(item.get("description") or ""),
                    truck_type=truck_type,
                    weight=str(item.get("weight") or ""),
                    volume=str(item.get("volume") or ""),
                    price=str(item.get("price") or ""),
                    loading_date=loading_date,
                    phone=str(item.get("phone") or ""),
                    notes=str(item.get("notes") or ""),
                )
            )
        return result
