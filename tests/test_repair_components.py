"""Tests for repair component operations."""

from __future__ import annotations

import os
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
)


class TestRepairComponents:
    def test_set_increments_version(self, tmp_path: Path) -> None:
        """component set increments version and writes post-mutation snapshot."""
        original = Path.cwd()
        os.chdir(tmp_path)
        try:
            ws = initialize_project(project_name="test-project")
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
        finally:
            os.chdir(original)

    def test_append_works(self, tmp_path: Path) -> None:
        """component append appends with newline normalization."""
        original = Path.cwd()
        os.chdir(tmp_path)
        try:
            ws = initialize_project(project_name="test-project")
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
        finally:
            os.chdir(original)

    def test_unknown_component_fails(self, tmp_path: Path) -> None:
        """Unknown component fails with remediation."""
        original = Path.cwd()
        os.chdir(tmp_path)
        try:
            ws = initialize_project(project_name="test-project")
            repair = create_repair(
                ws,
                title="Test",
                target_tool="tool",
                observation_kind="tool_failure",
                severity="high",
            )
            with pytest.raises(RepairledgerError, match="Unknown component"):
                set_component(ws, repair, "nonexistent", "text")
        finally:
            os.chdir(original)

    def test_archived_blocks_edit(self, tmp_path: Path) -> None:
        """Archived repair blocks edits."""
        original = Path.cwd()
        os.chdir(tmp_path)
        try:
            ws = initialize_project(project_name="test-project")
            repair = create_repair(
                ws,
                title="Test",
                target_tool="tool",
                observation_kind="tool_failure",
                severity="high",
            )

            from repairledger.storage import set_repair_status

            repair = set_repair_status(
                ws, repair, "archived", reason="Testing archive."
            )

            with pytest.raises(RepairledgerError, match="archived"):
                set_component(ws, repair, "summary", "New text")
        finally:
            os.chdir(original)
