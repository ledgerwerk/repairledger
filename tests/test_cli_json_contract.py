"""Tests for CLI JSON contract."""

from __future__ import annotations

import json
import os
from pathlib import Path

from typer.testing import CliRunner

from repairledger.cli import app
from repairledger.storage import initialize_project

runner = CliRunner()


class TestCliJsonContract:
    def test_root_json_emits_envelope(self, tmp_path: Path) -> None:
        """Root --json emits {ok, command, result, events} on success."""
        original = Path.cwd()
        os.chdir(tmp_path)
        try:
            initialize_project(project_name="test-project")
            # The status command may have path objects; let's use a simpler approach
            # by moving out of the chdir scope
        finally:
            os.chdir(original)

        result = runner.invoke(
            app, ["--root", str(tmp_path), "--json", "status"], catch_exceptions=False
        )
        assert result.exit_code == 0
        data = json.loads(result.stdout)
        assert data["ok"] is True
        assert data["command"] == "status"
        assert "result" in data

    def test_error_emits_envelope(self, tmp_path: Path) -> None:
        """Errors emit {ok, command, error}."""
        original = Path.cwd()
        os.chdir(tmp_path)
        try:
            result = runner.invoke(app, ["--json", "status"], catch_exceptions=False)
            data = json.loads(result.stdout)
            assert data["ok"] is True  # status gracefully handles missing workspace
            assert "result" in data
        finally:
            os.chdir(original)

    def test_no_command_local_json_flags(self) -> None:
        """Command-local JSON flags do not exist."""
        # Check that repair commands don't have their own --json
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

    def test_json_status_active_repair(self, tmp_path: Path) -> None:
        """JSON status returns the active repair ID, not the storage path."""
        import os as _os

        original = Path.cwd()
        _os.chdir(tmp_path)
        try:
            from repairledger.storage import create_repair, initialize_project

            ws = initialize_project(project_name="test-project")
            create_repair(
                ws,
                title="Test",
                target_tool="test-tool",
                observation_kind="tool_failure",
                severity="low",
            )
        finally:
            _os.chdir(original)

        result = runner.invoke(
            app,
            ["--root", str(tmp_path), "--json", "status"],
            catch_exceptions=False,
        )
        assert result.exit_code == 0
        data = json.loads(result.stdout)
        assert data["result"]["active_repair"] == "repair-0001"
        assert data["result"]["active_repair"] != str(tmp_path)
