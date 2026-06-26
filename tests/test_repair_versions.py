"""Tests for repair version snapshots."""

from __future__ import annotations

import os
from pathlib import Path

from repairledger.storage import (
    create_repair,
    diff_versions,
    initialize_project,
    list_versions,
    set_component,
)


class TestRepairVersions:
    def test_create_creates_v1_snapshot(self, tmp_path: Path) -> None:
        """Create writes versions/v0001 as complete post-create snapshot."""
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
                component_texts={"summary": "Test summary."},
            )

            versions = list_versions(repair)
            assert "v0001" in versions

            snap_dir = repair.path / "versions" / "v0001"
            assert (snap_dir / "repair.yaml").exists()
            assert (snap_dir / "components").exists()
        finally:
            os.chdir(original)

    def test_mutation_creates_v2_snapshot(self, tmp_path: Path) -> None:
        """Mutation writes versions/v0002 as complete post-mutation snapshot."""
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
                component_texts={"summary": "v1 summary."},
            )

            repair = set_component(ws, repair, "summary", "v2 summary.")

            versions = list_versions(repair)
            assert "v0002" in versions

            snap_dir = repair.path / "versions" / "v0002"
            assert (snap_dir / "repair.yaml").exists()
        finally:
            os.chdir(original)

    def test_versions_lists_all(self, tmp_path: Path) -> None:
        """repair versions lists versions."""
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
                component_texts={"summary": "v1 summary."},
            )

            repair = set_component(ws, repair, "summary", "v2 summary.")
            repair = set_component(ws, repair, "summary", "v3 summary.")

            versions = list_versions(repair)
            assert versions == ["v0001", "v0002", "v0003"]
        finally:
            os.chdir(original)

    def test_diff_shows_differences(self, tmp_path: Path) -> None:
        """repair diff shows component and metadata differences."""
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
                component_texts={"summary": "v1 summary."},
            )

            repair = set_component(ws, repair, "summary", "v2 summary.")

            diff_text = diff_versions(repair, "v0001", "v0002")
            assert "v1" in diff_text or "summary" in diff_text
        finally:
            os.chdir(original)
