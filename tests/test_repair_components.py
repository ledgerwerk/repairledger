"""Tests for repair component operations."""

from __future__ import annotations

from pathlib import Path

import pytest

from repairledger.errors import RepairledgerError
from repairledger.storage import (
    append_component,
    create_repair,
    initialize_project,
    list_versions,
    load_component_content,
    set_component,
    set_repair_status,
)


class TestRepairComponents:
    def test_set_increments_version(self, isolated_global_repairledger: dict[str, Path]) -> None:
        """component set increments version and writes post-mutation snapshot."""
        ws = initialize_project()
        repair = create_repair(
            ws,
            title="Test",
            target_tool="tool",
            observation_kind="tool_failure",
            severity="high",
        )
        assert repair.version == 1

        repair = set_component(ws, repair, "summary", "Updated summary.")
        assert repair.version == 2

        versions = list_versions(repair)
        assert "v0002" in versions

    def test_append_works(self, isolated_global_repairledger: dict[str, Path]) -> None:
        """component append appends with newline normalization."""
        ws = initialize_project()
        repair = create_repair(
            ws,
            title="Test",
            target_tool="tool",
            observation_kind="tool_failure",
            severity="high",
        )

        repair = set_component(ws, repair, "summary", "Line 1")
        repair = append_component(ws, repair, "summary", "Line 2")

        text = load_component_content(repair, "summary")
        assert "Line 1" in text
        assert "Line 2" in text

    def test_unknown_component_fails(self, isolated_global_repairledger: dict[str, Path]) -> None:
        """Unknown component fails with remediation."""
        ws = initialize_project()
        repair = create_repair(
            ws,
            title="Test",
            target_tool="tool",
            observation_kind="tool_failure",
            severity="high",
        )
        with pytest.raises(RepairledgerError, match="Unknown component"):
            set_component(ws, repair, "nonexistent", "text")

    def test_archived_blocks_edit(self, isolated_global_repairledger: dict[str, Path]) -> None:
        """Archived repair blocks edits."""
        ws = initialize_project()
        repair = create_repair(
            ws,
            title="Test",
            target_tool="tool",
            observation_kind="tool_failure",
            severity="high",
        )

        repair = set_repair_status(ws, repair, "archived", reason="Testing archive.")

        with pytest.raises(RepairledgerError, match="archived"):
            set_component(ws, repair, "summary", "New text")
