"""Tests for repair status transitions."""

from __future__ import annotations

from pathlib import Path

import pytest

from repairledger.errors import RepairledgerError
from repairledger.storage import create_repair, initialize_project, set_repair_status


class TestRepairStatus:
    def test_valid_transition(self, isolated_global_repairledger: dict[str, Path]) -> None:
        """Valid transitions pass."""
        ws = initialize_project()
        repair = create_repair(
            ws,
            title="Test",
            target_tool="tool",
            observation_kind="tool_failure",
            severity="high",
        )
        assert repair.status == "new"

        repair = set_repair_status(ws, repair, "observed", reason="Complete enough.")
        assert repair.status == "observed"

    def test_invalid_transition_fails(
        self, isolated_global_repairledger: dict[str, Path]
    ) -> None:
        """Invalid transitions fail with structured error."""
        ws = initialize_project()
        repair = create_repair(
            ws,
            title="Test",
            target_tool="tool",
            observation_kind="tool_failure",
            severity="high",
        )
        with pytest.raises(RepairledgerError, match="Cannot transition"):
            set_repair_status(ws, repair, "fixed", reason="Skip!")

    def test_archived_is_immutable(
        self, isolated_global_repairledger: dict[str, Path]
    ) -> None:
        """Archived repairs cannot be changed."""
        ws = initialize_project()
        repair = create_repair(
            ws,
            title="Test",
            target_tool="tool",
            observation_kind="tool_failure",
            severity="high",
        )
        repair = set_repair_status(ws, repair, "archived", reason="Done.")
        with pytest.raises(RepairledgerError, match="archived"):
            set_repair_status(ws, repair, "triaged", reason="Try again.")

    def test_observed_accepts_guardrails(
        self,
        isolated_global_repairledger: dict[str, Path],
        sample_component_texts: dict[str, str],
    ) -> None:
        """observed requires valid content but not perfect analysis."""
        ws = initialize_project()
        repair = create_repair(
            ws,
            title="Test",
            target_tool="taskledger",
            observation_kind="validation_false_positive",
            severity="high",
            component_texts=sample_component_texts,
        )
        repair = set_repair_status(ws, repair, "observed", reason="Has all required components.")
        assert repair.status == "observed"

    def test_observed_does_not_require_build(
        self,
        isolated_global_repairledger: dict[str, Path],
        sample_component_texts: dict[str, str],
    ) -> None:
        """observed does not require repair build."""
        ws = initialize_project()
        repair = create_repair(
            ws,
            title="Test",
            target_tool="taskledger",
            observation_kind="validation_false_positive",
            severity="high",
            component_texts=sample_component_texts,
            status="observed",
        )
        assert repair.status == "observed"
        assert repair.version == 1
