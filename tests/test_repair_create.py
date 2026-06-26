"""Tests for repair creation."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from repairledger.errors import RepairledgerError
from repairledger.identity import repair_file_ref, repair_global_ref
from repairledger.storage import (
    create_repair,
    get_active_repair_id,
    initialize_project,
    load_component_contents,
    repair_dir,
)


class TestRepairCreate:
    def test_log_creates_repair(
        self, tmp_path: Path, sample_component_texts: dict[str, str]
    ) -> None:
        """repairledger log creates repair-0001 with metadata and component files."""
        original = Path.cwd()
        os.chdir(tmp_path)
        try:
            ws = initialize_project(project_name="test-project")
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

            # Check component files
            contents = load_component_contents(repair)
            assert "summary" in contents
            assert contents["summary"] == sample_component_texts["summary"]
        finally:
            os.chdir(original)

    def test_create_activates_repair(
        self, tmp_path: Path, sample_component_texts: dict[str, str]
    ) -> None:
        """New repair becomes active."""
        original = Path.cwd()
        os.chdir(tmp_path)
        try:
            ws = initialize_project(project_name="test-project")
            repair = create_repair(
                ws,
                title="Test repair",
                target_tool="test-tool",
                observation_kind="tool_failure",
                severity="high",
            )
            active = get_active_repair_id(ws)
            assert active == repair.repair_id
        finally:
            os.chdir(original)

    def test_metadata_uses_local_id(self, tmp_path: Path) -> None:
        """Stored metadata has local ID only. Global and file refs are derived."""
        original = Path.cwd()
        os.chdir(tmp_path)
        try:
            ws = initialize_project(project_name="test-project")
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
        finally:
            os.chdir(original)

    def test_metadata_uses_record_kind(self, tmp_path: Path) -> None:
        """Stored metadata uses record_kind and observation_kind."""
        original = Path.cwd()
        os.chdir(tmp_path)
        try:
            ws = initialize_project(project_name="test-project")
            repair = create_repair(
                ws,
                title="Test repair",
                target_tool="test-tool",
                observation_kind="tool_failure",
                severity="high",
            )
            assert repair.metadata["record_kind"] == "repair"
            assert repair.metadata["observation_kind"] == "tool_failure"
        finally:
            os.chdir(original)

    def test_unknown_component_does_not_allocate_or_write(self, tmp_path: Path) -> None:
        """create_repair with unknown component key fails before ID allocation."""
        original = Path.cwd()
        os.chdir(tmp_path)
        try:
            ws = initialize_project(project_name="test-project")
            with pytest.raises(RepairledgerError, match="Unknown component"):
                create_repair(
                    ws,
                    title="Bad repair",
                    target_tool="test-tool",
                    observation_kind="tool_failure",
                    severity="medium",
                    component_texts={"nonexistent_key": "some text"},
                )
            # No repair directory should exist
            r_dir = repair_dir(ws, "repair-0001")
            assert not r_dir.exists()
            # Counter should not have been incremented
            assert get_active_repair_id(ws) is None
        finally:
            os.chdir(original)

    def test_observed_failure_does_not_create_record(self, tmp_path: Path) -> None:
        """create_repair with status=observed but invalid contents fails atomically."""
        original = Path.cwd()
        os.chdir(tmp_path)
        try:
            ws = initialize_project(project_name="test-project")
            # Contents with empty required fields should fail guardrails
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
            # No repair directory should exist
            r_dir = repair_dir(ws, "repair-0001")
            assert not r_dir.exists()
            # Counter should not have been incremented
            assert get_active_repair_id(ws) is None
        finally:
            os.chdir(original)
