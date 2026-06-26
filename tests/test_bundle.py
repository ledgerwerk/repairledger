"""Tests for structured bundle operations."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from repairledger.bundle import (
    apply_structured_repair_bundle,
    validate_structured_repair_bundle,
)
from repairledger.errors import RepairledgerError
from repairledger.storage import (
    initialize_project,
    load_repair,
)


class TestBundle:
    def test_create_dry_run_predicts_id(
        self, tmp_path: Path, sample_create_bundle: dict
    ) -> None:
        """Structured create dry-run predicts ID and refs without writing."""
        original = Path.cwd()
        os.chdir(tmp_path)
        try:
            ws = initialize_project(project_name="test-project")
            result = apply_structured_repair_bundle(
                ws, sample_create_bundle, dry_run=True
            )
            assert result["repair_id"] == "repair-0001"
            assert result["global_ref"] == "rl:repair-0001"
            assert result["file_ref"] == "rl-repair-0001"
            assert result["next_version"] == 1
            assert result["current_version"] is None
        finally:
            os.chdir(original)

    def test_create_writes_repair(
        self, tmp_path: Path, sample_create_bundle: dict
    ) -> None:
        """Structured create writes repair."""
        original = Path.cwd()
        os.chdir(tmp_path)
        try:
            ws = initialize_project(project_name="test-project")
            result = apply_structured_repair_bundle(ws, sample_create_bundle)
            assert result["repair_id"] == "repair-0001"
            assert result["version"] == 1

            repair = load_repair(ws, "repair-0001")
            assert repair.title == "Test repair"
        finally:
            os.chdir(original)

    def test_update_accepts_selectors(
        self, tmp_path: Path, sample_create_bundle: dict
    ) -> None:
        """Structured update accepts local, global, and file selectors."""
        original = Path.cwd()
        os.chdir(tmp_path)
        try:
            ws = initialize_project(project_name="test-project")
            apply_structured_repair_bundle(ws, sample_create_bundle)

            for selector in ["repair-0001", "rl:repair-0001", "rl-repair-0001"]:
                bundle = {
                    "schema": "repairledger.structured_repair.v1",
                    "operation": "update",
                    "repair_id": selector,
                    "reason": "Test update.",
                    "components": {"diagnosis": "Hypothesis."},
                }
                result = apply_structured_repair_bundle(ws, bundle)
                assert result["repair_id"] == "repair-0001"
        finally:
            os.chdir(original)

    def test_update_requires_reason(
        self, tmp_path: Path, sample_create_bundle: dict
    ) -> None:
        """Update requires reason."""
        original = Path.cwd()
        os.chdir(tmp_path)
        try:
            ws = initialize_project(project_name="test-project")
            apply_structured_repair_bundle(ws, sample_create_bundle)

            bundle = {
                "schema": "repairledger.structured_repair.v1",
                "operation": "update",
                "repair_id": "repair-0001",
                "components": {"diagnosis": "Test."},
            }
            issues = validate_structured_repair_bundle(bundle, ws)
            assert any("reason" in i.lower() for i in issues)
        finally:
            os.chdir(original)

    def test_unknown_component_fails(self, tmp_path: Path) -> None:
        """Unknown component fails."""
        original = Path.cwd()
        os.chdir(tmp_path)
        try:
            ws = initialize_project(project_name="test-project")
            bundle = {
                "schema": "repairledger.structured_repair.v1",
                "operation": "create",
                "repair": {
                    "title": "Test",
                    "target_tool": "tool",
                    "kind": "tool_failure",
                    "severity": "high",
                    "components": {"nonexistent": "text"},
                },
            }
            issues = validate_structured_repair_bundle(bundle, ws)
            assert any("unknown component" in i.lower() for i in issues)
        finally:
            os.chdir(original)

    def test_create_kind_maps_to_observation_kind(
        self, tmp_path: Path, sample_create_bundle: dict
    ) -> None:
        """Create bundle kind maps to stored observation_kind."""
        original = Path.cwd()
        os.chdir(tmp_path)
        try:
            ws = initialize_project(project_name="test-project")
            apply_structured_repair_bundle(ws, sample_create_bundle)
            repair = load_repair(ws, "repair-0001")
            assert repair.metadata["observation_kind"] == "tool_failure"
        finally:
            os.chdir(original)

    def test_create_observed_runs_guardrails(self, tmp_path: Path) -> None:
        """Structured create with observed status runs guardrails."""
        original = Path.cwd()
        os.chdir(tmp_path)
        try:
            ws = initialize_project(project_name="test-project")
            bundle = {
                "schema": "repairledger.structured_repair.v1",
                "operation": "create",
                "repair": {
                    "title": "Test",
                    "target_tool": "tool",
                    "kind": "tool_failure",
                    "severity": "high",
                    "status": "observed",
                    "components": {},
                },
            }
            with pytest.raises(RepairledgerError, match="guardrails"):
                apply_structured_repair_bundle(ws, bundle)
        finally:
            os.chdir(original)
