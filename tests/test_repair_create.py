"""Tests for repair creation."""

from __future__ import annotations

from pathlib import Path

import pytest
from typer.testing import CliRunner

from repairledger.cli import app
from repairledger.errors import RepairledgerError
from repairledger.identity import repair_file_ref, repair_global_ref
from repairledger.storage import (
    create_repair,
    get_active_repair_id,
    initialize_project,
    load_component_contents,
    repair_dir,
)

runner = CliRunner()


class TestRepairCreate:
    def test_log_creates_repair(
        self, isolated_global_repairledger: dict[str, Path], sample_component_texts: dict[str, str]
    ) -> None:
        """create_repair makes repair-0001 with metadata and component files."""
        ws = initialize_project()
        repair = create_repair(
            ws,
            title="Test repair",
            target_tool="test-tool",
            observation_kind="tool_failure",
            severity="high",
            component_texts=sample_component_texts,
        )
        assert repair.repair_id == "repair-0001"
        assert repair.path.exists()
        assert (repair.path / "repair.yaml").exists()
        assert (repair.path / "components").exists()

        contents = load_component_contents(repair)
        assert "summary" in contents
        assert contents["summary"] == sample_component_texts["summary"]

    def test_create_activates_repair(
        self, isolated_global_repairledger: dict[str, Path]
    ) -> None:
        """New repair becomes active."""
        ws = initialize_project()
        repair = create_repair(
            ws,
            title="Test repair",
            target_tool="test-tool",
            observation_kind="tool_failure",
            severity="high",
        )
        active = get_active_repair_id(ws)
        assert active == repair.repair_id

    def test_metadata_uses_local_id(
        self, isolated_global_repairledger: dict[str, Path]
    ) -> None:
        """Stored metadata has local ID only. Global and file refs are derived."""
        ws = initialize_project()
        repair = create_repair(
            ws,
            title="Test repair",
            target_tool="test-tool",
            observation_kind="tool_failure",
            severity="high",
        )
        assert repair.metadata["id"] == "repair-0001"

        ledger_code = ws.ledger_code
        gref = repair_global_ref(repair.repair_id, ledger_code=ledger_code)
        fref = repair_file_ref(repair.repair_id, ledger_code=ledger_code)
        assert gref == "rl:repair-0001"
        assert fref == "rl-repair-0001"

    def test_metadata_uses_record_kind(
        self, isolated_global_repairledger: dict[str, Path]
    ) -> None:
        """Stored metadata uses record_kind and observation_kind."""
        ws = initialize_project()
        repair = create_repair(
            ws,
            title="Test repair",
            target_tool="test-tool",
            observation_kind="tool_failure",
            severity="high",
        )
        assert repair.metadata["record_kind"] == "repair"
        assert repair.metadata["observation_kind"] == "tool_failure"

    def test_unknown_component_does_not_allocate_or_write(
        self, isolated_global_repairledger: dict[str, Path]
    ) -> None:
        """create_repair with unknown component key fails before ID allocation."""
        ws = initialize_project()
        with pytest.raises(RepairledgerError, match="Unknown component"):
            create_repair(
                ws,
                title="Bad repair",
                target_tool="test-tool",
                observation_kind="tool_failure",
                severity="medium",
                component_texts={"nonexistent_key": "some text"},
            )
        r_dir = repair_dir(ws, "repair-0001")
        assert not r_dir.exists()
        assert get_active_repair_id(ws) is None

    def test_observed_failure_does_not_create_record(
        self, isolated_global_repairledger: dict[str, Path]
    ) -> None:
        """create_repair with status=observed but invalid contents fails atomically."""
        ws = initialize_project()
        empty_contents = {"summary": "", "context": ""}
        with pytest.raises(RepairledgerError, match="Guardrails failed"):
            create_repair(
                ws,
                title="Bad observed repair",
                target_tool="test-tool",
                observation_kind="tool_failure",
                severity="medium",
                status="observed",
                component_texts=empty_contents,
            )
        r_dir = repair_dir(ws, "repair-0001")
        assert not r_dir.exists()
        assert get_active_repair_id(ws) is None

    def test_log_from_other_repo_writes_global_data(
        self,
        tmp_path: Path,
        isolated_global_repairledger: dict[str, Path],
    ) -> None:
        """`repairledger log` from another repo writes to the global data path."""
        initialize_project()
        repo = tmp_path / "planledger"
        repo.mkdir()

        result = runner.invoke(
            app,
            [
                "--cwd",
                str(repo),
                "log",
                "--title",
                "Taskledger lint false positive",
                "--target-tool",
                "taskledger",
                "--target-project",
                "taskledger",
                "--kind",
                "validation_false_positive",
                "--severity",
                "high",
                "--summary",
                "Taskledger rejected valid plan context.",
            ],
            catch_exceptions=False,
        )

        assert result.exit_code == 0, result.stdout
        repair_dir_path = isolated_global_repairledger["data_path"] / "repairs" / "repair-0001"
        assert repair_dir_path.exists()
        # No files in the source repo.
        assert not (repo / "repairledger.toml").exists()
        assert not (repo / ".repairledger.toml").exists()
        assert not (repo / ".repairledger").exists()
