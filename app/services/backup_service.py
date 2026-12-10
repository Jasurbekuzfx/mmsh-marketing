"""Backup, restore, and security diagnostics service."""

from __future__ import annotations

import hashlib
import importlib.metadata
import json
import shutil
import sqlite3
import tempfile
import zipfile
from datetime import datetime, timezone
from pathlib import Path

from app import __app_name__, __version__
from app.core.exceptions import AppError


class BackupValidationError(AppError):
    """Raised when a backup archive fails integrity or checksum validation."""


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


class BackupService:
    """Creates, validates, and restores SQLite + config backups."""

    DB_ENTRY = "freight_intelligence.db"
    CONFIG_ENTRY = "config.json"
    MANIFEST_ENTRY = "manifest.json"

    @staticmethod
    def create_backup(
        *,
        db_path: Path,
        config_path: Path,
        output_zip: Path,
    ) -> Path:
        if not db_path.exists():
            raise BackupValidationError("Source database file does not exist.")

        output_zip.parent.mkdir(parents=True, exist_ok=True)

        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            snap_db = tmp_dir / BackupService.DB_ENTRY

            src_conn = sqlite3.connect(db_path, timeout=15.0)
            dst_conn = sqlite3.connect(snap_db)
            try:
                src_conn.backup(dst_conn)
            finally:
                dst_conn.close()
                src_conn.close()

            checksum = _sha256_file(snap_db)
            manifest = {
                "app": __app_name__,
                "version": __version__,
                "created_at_utc": datetime.now(timezone.utc).isoformat(),
                "db_sha256": checksum,
            }
            manifest_path = tmp_dir / BackupService.MANIFEST_ENTRY
            manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")

            with zipfile.ZipFile(output_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
                zf.write(snap_db, arcname=BackupService.DB_ENTRY)
                zf.write(manifest_path, arcname=BackupService.MANIFEST_ENTRY)
                if config_path.exists():
                    zf.write(config_path, arcname=BackupService.CONFIG_ENTRY)

        return output_zip

    @staticmethod
    def validate_backup(zip_path: Path) -> dict:
        if not zip_path.exists() or not zipfile.is_zipfile(zip_path):
            raise BackupValidationError("Selected file is not a valid ZIP backup archive.")

        with zipfile.ZipFile(zip_path, "r") as zf:
            names = set(zf.namelist())
            if BackupService.DB_ENTRY not in names or BackupService.MANIFEST_ENTRY not in names:
                raise BackupValidationError("Backup archive is missing required database or manifest.")

            try:
                manifest = json.loads(zf.read(BackupService.MANIFEST_ENTRY).decode("utf-8"))
            except Exception as exc:
                raise BackupValidationError("Backup manifest is corrupted.") from exc

            expected_sha = manifest.get("db_sha256", "")
            with tempfile.TemporaryDirectory() as tmp:
                extracted_db = Path(tmp) / BackupService.DB_ENTRY
                extracted_db.write_bytes(zf.read(BackupService.DB_ENTRY))

                actual_sha = _sha256_file(extracted_db)
                if not expected_sha or actual_sha != expected_sha:
                    raise BackupValidationError("Database checksum verification failed.")

                conn = sqlite3.connect(extracted_db)
                try:
                    row = conn.execute("PRAGMA integrity_check;").fetchone()
                    if not row or str(row[0]).lower() != "ok":
                        raise BackupValidationError("SQLite integrity check failed.")
                finally:
                    conn.close()

        return manifest

    @staticmethod
    def restore_backup(
        *,
        zip_path: Path,
        target_db_path: Path,
        target_config_path: Path,
    ) -> dict:
        manifest = BackupService.validate_backup(zip_path)

        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            with zipfile.ZipFile(zip_path, "r") as zf:
                extracted_db = tmp_dir / BackupService.DB_ENTRY
                extracted_db.write_bytes(zf.read(BackupService.DB_ENTRY))

                target_db_path.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(extracted_db, target_db_path)

                if BackupService.CONFIG_ENTRY in zf.namelist():
                    extracted_cfg = tmp_dir / BackupService.CONFIG_ENTRY
                    extracted_cfg.write_bytes(zf.read(BackupService.CONFIG_ENTRY))
                    target_config_path.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(extracted_cfg, target_config_path)

        return manifest


def get_dependency_versions() -> list[tuple[str, str]]:
    """Return installed versions of key application dependencies."""
    packages = ("PySide6", "pyqtgraph", "Telethon", "openpyxl", "cryptography", "pytest")
    versions: list[tuple[str, str]] = []
    for pkg in packages:
        try:
            ver = importlib.metadata.version(pkg)
        except importlib.metadata.PackageNotFoundError:
            ver = "Not Installed"
        versions.append((pkg, ver))
    return versions
