"""Automated tests for startup application login authentication."""

from __future__ import annotations

from app.ui.views.login_dialog import verify_app_credentials


def test_app_login_credentials() -> None:
    assert verify_app_credentials("mmsh", "mmsh2019") is True
    assert verify_app_credentials(" mmsh ", "mmsh2019") is True
    assert verify_app_credentials("admin", "mmsh2019") is False
    assert verify_app_credentials("mmsh", "wrong") is False
    assert verify_app_credentials("", "") is False
