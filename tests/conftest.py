"""Shared fixtures for repairledger tests."""

from __future__ import annotations

import os
import tempfile
from collections.abc import Generator
from pathlib import Path
from typing import Any

import pytest

from repairledger.models import AppContext


@pytest.fixture
def tmp_workspace() -> Generator[tuple[Path, Path]]:
    """Create a temporary workspace with an initialized repairledger."""
    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        original = Path.cwd()
        os.chdir(tmp_path)

        from repairledger.storage import initialize_project

        ws = initialize_project(project_name="test-project")

        yield tmp_path, ws.repairledger_dir

        os.chdir(original)


@pytest.fixture
def app_context(tmp_path: Path) -> AppContext:
    """Create a default AppContext pointing at a temp directory."""
    return AppContext(root=tmp_path, cwd=None, json_output=False)


@pytest.fixture
def json_app_context(tmp_path: Path) -> AppContext:
    """Create a JSON-output AppContext."""
    return AppContext(root=tmp_path, cwd=None, json_output=True)


@pytest.fixture
def sample_component_texts() -> dict[str, str]:
    """Return valid component texts for a complete observed repair."""
    return {
        "summary": (
            "Taskledger rejected a plan because it contained "
            "the word `later` in contextual prose."
        ),
        "context": "The agent was entering a plan via the Taskledger skill.",
        "tool_call": "taskledger plan set --stdin",
        "expected_behavior": (
            "The lint should accept harmless contextual use of the term."
        ),
        "actual_behavior": "The lint rejected the full plan.",
        "reproduction": (
            "1. Submit a plan containing `later` in context.\n"
            "2. Run plan lint.\n"
            "3. Observe rejection."
        ),
        "impact": "Blocks agent plan entry without content rewrite.",
        "suggested_fix": (
            "Make the banned-term lint field-aware or ignore context sections."
        ),
    }


@pytest.fixture
def sample_create_bundle() -> dict[str, Any]:
    """Return a valid create bundle."""
    return {
        "schema": "repairledger.structured_repair.v1",
        "operation": "create",
        "repair": {
            "title": "Test repair",
            "target_tool": "test-tool",
            "kind": "tool_failure",
            "severity": "high",
            "status": "new",
            "target_project": "test-project",
            "components": {
                "summary": "A test repair summary.",
                "context": "Test context.",
                "tool_call": "test command",
                "expected_behavior": "Expected result.",
                "actual_behavior": "Actual result.",
                "reproduction": "1. Step one.\n2. Step two.",
                "impact": "This matters.",
                "suggested_fix": "Add validation logic.",
            },
        },
    }


@pytest.fixture
def sample_update_bundle() -> dict[str, Any]:
    """Return a valid update bundle."""
    return {
        "schema": "repairledger.structured_repair.v1",
        "operation": "update",
        "repair_id": "repair-0001",
        "reason": "Adding diagnosis.",
        "status": "triaged",
        "components": {
            "diagnosis": "Root cause hypothesis.",
        },
    }
