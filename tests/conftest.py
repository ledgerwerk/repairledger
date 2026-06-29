"""Shared fixtures for repairledger tests.

The autouse ``isolated_global_repairledger`` fixture ensures every test runs
with ``HOME``, ``XDG_CONFIG_HOME``, and ``XDG_DATA_HOME`` pointed at a
temporary directory, and clears ``REPAIRLEDGER_CONFIG``. Tests must never
touch the real user home.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest


@pytest.fixture(autouse=True)
def isolated_global_repairledger(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> dict[str, Path]:
    """Point all XDG/HOME variables at ``tmp_path`` for the duration of the test."""
    config_home = tmp_path / "xdg-config"
    data_home = tmp_path / "xdg-data"
    home = tmp_path / "home"
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(config_home))
    monkeypatch.setenv("XDG_DATA_HOME", str(data_home))
    monkeypatch.delenv("REPAIRLEDGER_CONFIG", raising=False)
    return {
        "home": home,
        "config_home": config_home,
        "data_home": data_home,
        "config_path": config_home / "ledger" / "repairledger.toml",
        "data_path": data_home / "ledger" / "repairledger",
    }


@pytest.fixture
def app_context(tmp_path: Path):
    """Create a default AppContext pointing at a temp directory."""
    from repairledger.models import AppContext

    return AppContext(root=tmp_path, cwd=None, json_output=False)


@pytest.fixture
def json_app_context(tmp_path: Path):
    """Create a JSON-output AppContext."""
    from repairledger.models import AppContext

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
