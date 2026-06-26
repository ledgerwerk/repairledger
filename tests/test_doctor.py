"""Tests for doctor diagnostic command."""

from __future__ import annotations

import os
from pathlib import Path

from repairledger.models import AppContext
from repairledger.storage import discover_workspace, doctor, initialize_project


class TestDoctor:
    def test_doctor_reports_missing_config(self, tmp_path: Path) -> None:
        """Doctor reports missing config when no workspace exists."""
        app_ctx = AppContext(root=tmp_path, cwd=None, json_output=False)
        ws = discover_workspace(app_ctx)
        assert ws is None

    def test_doctor_reports_healthy(self, tmp_path: Path) -> None:
        """Doctor reports success for a valid workspace."""
        original = Path.cwd()
        os.chdir(tmp_path)
        try:
            ws = initialize_project(project_name="test-project")
            diag = doctor(ws)
            assert diag["ok"] is True
        finally:
            os.chdir(original)

    def test_doctor_reports_missing_storage(self, tmp_path: Path) -> None:
        """Doctor reports issues when storage is missing."""
        original = Path.cwd()
        os.chdir(tmp_path)
        try:
            ws = initialize_project(project_name="test-project")
            # Remove storage file
            ws.storage_path.unlink()
            diag = doctor(ws)
            assert diag["ok"] is False
            assert any("storage" in i.lower() for i in diag["issues"])
        finally:
            os.chdir(original)
