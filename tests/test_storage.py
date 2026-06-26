"""Tests for storage operations."""

from __future__ import annotations

import os
from pathlib import Path

from repairledger.models import AppContext
from repairledger.storage import (
    allocate_repair_id,
    create_repair,
    discover_workspace,
    initialize_project,
    list_repairs,
    load_repair,
    preview_repair_id,
)


class TestStorage:
    def test_lifecycle(self, tmp_path: Path) -> None:
        """Full lifecycle: init, create, list, load."""
        original = Path.cwd()
        os.chdir(tmp_path)
        try:
            ws = initialize_project(project_name="test-project")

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
        finally:
            os.chdir(original)

    def test_preview_and_allocate(self, tmp_path: Path) -> None:
        """Preview returns next ID without allocating."""
        original = Path.cwd()
        os.chdir(tmp_path)
        try:
            ws = initialize_project(project_name="test-project")

            preview1 = preview_repair_id(ws)
            assert preview1 == "repair-0001"

            allocated = allocate_repair_id(ws)
            assert allocated == "repair-0001"

            preview2 = preview_repair_id(ws)
            assert preview2 == "repair-0002"
        finally:
            os.chdir(original)

    def test_discover_returns_none_without_workspace(self, tmp_path: Path) -> None:
        """Discover returns None when no workspace exists."""
        app_ctx = AppContext(root=tmp_path, cwd=None, json_output=False)
        ws = discover_workspace(app_ctx)
        assert ws is None
