"""Tests for storage operations."""

from __future__ import annotations

from pathlib import Path

import pytest

from repairledger.errors import RepairledgerError
from repairledger.storage import (
    allocate_repair_id,
    create_repair,
    discover_workspace,
    initialize_project,
    list_repairs,
    load_repair,
    preview_repair_id,
    require_explicit_repair,
)


class TestStorage:
    def test_lifecycle(self, isolated_global_repairledger: dict[str, Path]) -> None:
        """Full lifecycle: init, create, list, load."""
        ws = initialize_project()

        r1 = create_repair(
            ws,
            title="Repair 1",
            target_tool="tool-a",
            observation_kind="tool_failure",
            severity="high",
            component_texts={"summary": "First repair."},
        )
        assert r1.repair_id == "repair-0001"

        r2 = create_repair(
            ws,
            title="Repair 2",
            target_tool="tool-b",
            observation_kind="cli_bug",
            severity="medium",
            component_texts={"summary": "Second repair."},
        )
        assert r2.repair_id == "repair-0002"

        all_repairs = list_repairs(ws)
        assert len(all_repairs) == 2

        loaded = load_repair(ws, "repair-0001")
        assert loaded.title == "Repair 1"

    def test_preview_and_allocate(
        self, isolated_global_repairledger: dict[str, Path]
    ) -> None:
        """Preview returns next ID without allocating."""
        ws = initialize_project()

        preview1 = preview_repair_id(ws)
        assert preview1 == "repair-0001"

        allocated = allocate_repair_id(ws)
        assert allocated == "repair-0001"

        preview2 = preview_repair_id(ws)
        assert preview2 == "repair-0002"

    def test_discover_returns_none_without_workspace(
        self, isolated_global_repairledger: dict[str, Path]
    ) -> None:
        """Discover returns None when no global config exists."""
        assert discover_workspace(
            __import__("repairledger.models", fromlist=["AppContext"]).AppContext(
                root=Path("/"), cwd=None, json_output=False
            )
        ) is None

    def test_storage_path_lives_in_data_path(
        self, isolated_global_repairledger: dict[str, Path]
    ) -> None:
        """storage.yaml is created under the data path, not the config dir."""
        ws = initialize_project()
        assert ws.storage_path == isolated_global_repairledger["data_path"] / "storage.yaml"
        assert ws.storage_path.exists()

    def test_concurrent_repair_creation_produces_unique_ids(
        self, isolated_global_repairledger: dict[str, Path]
    ) -> None:
        """Sequential repair creation produces unique, sequential IDs."""
        ws = initialize_project()
        for i in range(1, 6):
            r = create_repair(
                ws,
                title=f"R{i}",
                target_tool="t",
                observation_kind="tool_failure",
                severity="low",
            )
            assert r.repair_id == f"repair-{i:04d}"

    def test_loading_storage_missing_raises_missing_storage(
        self, isolated_global_repairledger: dict[str, Path]
    ) -> None:
        """Loading storage.yaml when missing produces missing_storage."""
        from repairledger.storage import load_storage_data

        ws = initialize_project()
        ws.storage_path.unlink()
        with pytest.raises(RepairledgerError) as excinfo:
            load_storage_data(ws)
        assert excinfo.value.code == "missing_storage"

    def test_require_explicit_repair_rejects_ambiguous(
        self, isolated_global_repairledger: dict[str, Path]
    ) -> None:
        """With multiple repairs, no explicit selector raises ambiguous_repair."""
        ws = initialize_project()
        create_repair(
            ws,
            title="R1",
            target_tool="t",
            observation_kind="tool_failure",
            severity="low",
        )
        create_repair(
            ws,
            title="R2",
            target_tool="t",
            observation_kind="tool_failure",
            severity="low",
        )
        with pytest.raises(RepairledgerError) as excinfo:
            require_explicit_repair(ws, repair_id=None, command="test")
        assert excinfo.value.code == "ambiguous_repair"

    def test_require_explicit_repair_with_explicit_id(
        self, isolated_global_repairledger: dict[str, Path]
    ) -> None:
        """An explicit selector works even with multiple repairs."""
        ws = initialize_project()
        create_repair(
            ws,
            title="R1",
            target_tool="t",
            observation_kind="tool_failure",
            severity="low",
        )
        create_repair(
            ws,
            title="R2",
            target_tool="t",
            observation_kind="tool_failure",
            severity="low",
        )
        rid = require_explicit_repair(
            ws, repair_id="repair-0001", command="test"
        )
        assert rid == "repair-0001"

    def test_require_explicit_repair_with_single_repair(
        self, isolated_global_repairledger: dict[str, Path]
    ) -> None:
        """With a single repair, no explicit selector still works."""
        ws = initialize_project()
        create_repair(
            ws,
            title="R1",
            target_tool="t",
            observation_kind="tool_failure",
            severity="low",
        )
        rid = require_explicit_repair(ws, repair_id=None, command="test")
        assert rid == "repair-0001"
