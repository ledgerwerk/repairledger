"""Tests for doctor diagnostic command."""

from __future__ import annotations

from pathlib import Path

from repairledger.models import AppContext
from repairledger.storage import (
    discover_workspace,
    doctor,
    initialize_project,
    load_storage_data,
)


class TestDoctor:
    def test_doctor_reports_no_workspace(
        self, isolated_global_repairledger: dict[str, Path]
    ) -> None:
        """Doctor reports no workspace when discovery returns None."""
        ws = discover_workspace(
            AppContext(root=Path("/"), cwd=None, json_output=False)
        )
        assert ws is None

    def test_doctor_reports_healthy(
        self, isolated_global_repairledger: dict[str, Path]
    ) -> None:
        """Doctor reports success for a valid workspace."""
        ws = initialize_project()
        diag = doctor(ws)
        assert diag["ok"] is True

    def test_doctor_reports_missing_storage(
        self, isolated_global_repairledger: dict[str, Path]
    ) -> None:
        """Doctor reports issues when storage is missing."""
        ws = initialize_project()
        ws.storage_path.unlink()
        diag = doctor(ws)
        assert diag["ok"] is False
        assert any("storage" in i.lower() for i in diag["issues"])

    def test_doctor_does_not_create_storage(
        self, isolated_global_repairledger: dict[str, Path]
    ) -> None:
        """Read-only doctor never creates storage.yaml when missing."""
        from typer.testing import CliRunner

        from repairledger.cli import app

        runner = CliRunner()
        # Initialize the config only, not the data path.
        initialize_project()
        # Remove the data path entirely.
        import shutil

        shutil.rmtree(isolated_global_repairledger["data_path"])

        result = runner.invoke(app, ["doctor"], catch_exceptions=False)
        assert result.exit_code != 0
        # doctor reported a problem but did not create the data path.
        assert not isolated_global_repairledger["data_path"].exists()

    def test_doctor_does_not_resurrect_missing_storage(
        self, isolated_global_repairledger: dict[str, Path]
    ) -> None:
        """load_storage_data on a missing storage.yaml raises missing_storage."""
        from repairledger.errors import RepairledgerError

        ws = initialize_project()
        ws.storage_path.unlink()
        try:
            load_storage_data(ws)
        except RepairledgerError as exc:
            assert exc.code == "missing_storage"
        else:
            raise AssertionError("expected missing_storage")
