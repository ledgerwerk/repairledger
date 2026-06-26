"""Tests for repair status transitions."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from repairledger.errors import RepairledgerError
from repairledger.storage import (
    create_repair,
    initialize_project,
    set_repair_status,
)


class TestRepairStatus:
    def test_valid_transition(self, tmp_path: Path) -> None:
        """Valid transitions pass."""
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
            assert repair.status == "new"

            repair = set_repair_status(
                ws, repair, "observed", reason="Complete enough."
            )
            assert repair.status == "observed"
        finally:
            os.chdir(original)

    def test_invalid_transition_fails(self, tmp_path: Path) -> None:
        """Invalid transitions fail with structured error."""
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

            # new -> fixed is invalid
            with pytest.raises(RepairledgerError, match="Cannot transition"):
                set_repair_status(ws, repair, "fixed", reason="Skip!")
        finally:
            os.chdir(original)

    def test_archived_is_immutable(self, tmp_path: Path) -> None:
        """Archived repairs cannot be changed."""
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

            repair = set_repair_status(ws, repair, "archived", reason="Done.")

            with pytest.raises(RepairledgerError, match="archived"):
                set_repair_status(ws, repair, "triaged", reason="Try again.")
        finally:
            os.chdir(original)

    def test_observed_accepts_guardrails(
        self, tmp_path: Path, sample_component_texts: dict[str, str]
    ) -> None:
        """observed requires valid content but not perfect analysis."""
        original = Path.cwd()
        os.chdir(tmp_path)
        try:
            ws = initialize_project(project_name="test-project")
            repair = create_repair(
                ws,
                title="Test",
                target_tool="taskledger",
                observation_kind="validation_false_positive",
                severity="high",
                component_texts=sample_component_texts,
            )
            # Should allow transition to observed with valid components
            repair = set_repair_status(
                ws, repair, "observed", reason="Has all required components."
            )
            assert repair.status == "observed"
        finally:
            os.chdir(original)

    def test_observed_does_not_require_build(
        self, tmp_path: Path, sample_component_texts: dict[str, str]
    ) -> None:
        """observed does not require repair build."""
        original = Path.cwd()
        os.chdir(tmp_path)
        try:
            ws = initialize_project(project_name="test-project")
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
        finally:
            os.chdir(original)
