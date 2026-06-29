"""Tests for CLI JSON contract."""

from __future__ import annotations

import json
import os
from pathlib import Path

from typer.testing import CliRunner

from repairledger.cli import app
from repairledger.storage import create_repair, initialize_project

runner = CliRunner()


class TestCliJsonContract:
    def test_status_from_unrelated_repo_uses_global_config(
        self,
        tmp_path: Path,
        isolated_global_repairledger: dict[str, Path],
    ) -> None:
        """`status` from an unrelated repo finds the global config."""
        initialize_project()
        repo = tmp_path / "planledger"
        repo.mkdir()

        result = runner.invoke(
            app,
            ["--cwd", str(repo), "--json", "status"],
            catch_exceptions=False,
        )

        assert result.exit_code == 0, result.stdout
        data = json.loads(result.stdout)
        assert data["result"]["workspace"] is True
        assert data["result"]["config"] == str(isolated_global_repairledger["config_path"])
        assert data["result"]["data_path"] == str(isolated_global_repairledger["data_path"])
        assert data["result"]["storage"] == str(
            isolated_global_repairledger["data_path"] / "storage.yaml"
        )

    def test_error_emits_envelope(self, isolated_global_repairledger: dict[str, Path]) -> None:
        """Missing config without override returns workspace: false."""
        result = runner.invoke(app, ["--json", "status"], catch_exceptions=False)
        data = json.loads(result.stdout)
        assert data["ok"] is True
        assert data["result"]["workspace"] is False

    def test_no_command_local_json_flags(self) -> None:
        """Command-local JSON flags do not exist."""
        result = runner.invoke(app, ["repair", "list", "--help"])
        assert "--json" not in result.stdout

    def test_documented_commands_exist(self) -> None:
        """Every documented command exists as the expected name."""
        for args in [
            ["doctor", "--help"],
            ["repair", "status", "--help"],
            ["repair", "validate", "--help"],
            ["repair", "diff", "--help"],
        ]:
            result = runner.invoke(app, args)
            assert result.exit_code == 0, result.output

    def test_json_status_active_repair(
        self, isolated_global_repairledger: dict[str, Path]
    ) -> None:
        """JSON status returns the active repair ID, not the storage path."""
        ws = initialize_project()
        create_repair(
            ws,
            title="Test",
            target_tool="test-tool",
            observation_kind="tool_failure",
            severity="low",
        )

        result = runner.invoke(
            app, ["--json", "status"], catch_exceptions=False
        )
        assert result.exit_code == 0
        data = json.loads(result.stdout)
        assert data["result"]["active_repair"] == "repair-0001"

    def test_status_human_uses_data_path_label(
        self, isolated_global_repairledger: dict[str, Path]
    ) -> None:
        """Human status output mentions 'Data path' rather than the local root."""
        initialize_project()
        result = runner.invoke(app, ["status"], catch_exceptions=False)
        assert result.exit_code == 0
        assert "Data path" in result.stdout
        assert "Repairledger: initialized" in result.stdout

    def test_status_missing_config_without_override(
        self, isolated_global_repairledger: dict[str, Path]
    ) -> None:
        """`status` without a global config reports uninitialized, exit 0."""
        result = runner.invoke(app, ["status"], catch_exceptions=False)
        assert result.exit_code == 0
        assert "not initialized" in result.stdout.lower()

    def test_init_emits_config_data_path_storage(
        self, isolated_global_repairledger: dict[str, Path]
    ) -> None:
        """`init --json` returns config, data_path, and storage fields."""
        result = runner.invoke(app, ["--json", "init"], catch_exceptions=False)
        assert result.exit_code == 0, result.stdout
        data = json.loads(result.stdout)
        result_dict = data["result"]
        assert result_dict["status"] == "initialized"
        assert "config" in result_dict
        assert "data_path" in result_dict
        assert "storage" in result_dict
        # storage is the full path to storage.yaml, not just the directory.
        assert result_dict["storage"].endswith("storage.yaml")

    def test_init_writes_to_global_paths(
        self, isolated_global_repairledger: dict[str, Path]
    ) -> None:
        """`init` without cwd writes to the global config and data paths."""
        result = runner.invoke(app, ["init"], catch_exceptions=False)
        assert result.exit_code == 0
        assert isolated_global_repairledger["config_path"].exists()
        assert isolated_global_repairledger["data_path"].exists()

    def test_status_with_explicit_invalid_override(
        self, isolated_global_repairledger: dict[str, Path]
    ) -> None:
        """With REPAIRLEDGER_CONFIG set to a missing file, status returns a structured error."""
        try:
            os.environ["REPAIRLEDGER_CONFIG"] = str(
                isolated_global_repairledger["config_home"] / "absent.toml"
            )
            result = runner.invoke(app, ["--json", "status"], catch_exceptions=False)
            assert result.exit_code != 0
            data = json.loads(result.stdout)
            assert data["ok"] is False
            assert data["error"]["code"] == "config_not_found"
        finally:
            os.environ.pop("REPAIRLEDGER_CONFIG", None)
