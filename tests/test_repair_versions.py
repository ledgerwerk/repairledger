"""Tests for repair version snapshots."""

from __future__ import annotations

from pathlib import Path

from repairledger.storage import (
    create_repair,
    diff_versions,
    initialize_project,
    list_versions,
    set_component,
)


class TestRepairVersions:
    def test_create_creates_v1_snapshot(
        self, isolated_global_repairledger: dict[str, Path]
    ) -> None:
        """Create writes versions/v0001 as complete post-create snapshot."""
        ws = initialize_project()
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

    def test_mutation_creates_v2_snapshot(
        self, isolated_global_repairledger: dict[str, Path]
    ) -> None:
        """Mutation writes versions/v0002 as complete post-mutation snapshot."""
        ws = initialize_project()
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

    def test_versions_lists_all(
        self, isolated_global_repairledger: dict[str, Path]
    ) -> None:
        """repair versions lists versions."""
        ws = initialize_project()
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

    def test_diff_shows_differences(
        self, isolated_global_repairledger: dict[str, Path]
    ) -> None:
        """repair diff shows component and metadata differences."""
        ws = initialize_project()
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
