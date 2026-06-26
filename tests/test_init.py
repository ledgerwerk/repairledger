"""Tests for repairledger init."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from repairledger.errors import RepairledgerError
from repairledger.models import AppContext
from repairledger.storage import discover_workspace, initialize_project


class TestInit:
    def test_init_creates_config(self, tmp_path: Path) -> None:
        """repairledger init creates config, storage, and storage.yaml."""
        original = Path.cwd()
        os.chdir(tmp_path)
        try:
            ws = initialize_project(project_name="test-project")
            assert ws.config_path.exists()
            assert ws.repairledger_dir.exists()
            assert ws.storage_path.exists()
            assert ws.config_path.name == "repairledger.toml"
        finally:
            os.chdir(original)

    def test_hidden_config(self, tmp_path: Path) -> None:
        """--hidden-config creates .repairledger.toml."""
        original = Path.cwd()
        os.chdir(tmp_path)
        try:
            ws = initialize_project(project_name="test-project", hidden_config=True)
            assert ws.config_path.name == ".repairledger.toml"
        finally:
            os.chdir(original)

    def test_reinit_fails(self, tmp_path: Path) -> None:
        """Re-init fails clearly."""
        original = Path.cwd()
        os.chdir(tmp_path)
        try:
            initialize_project(project_name="test-project")
            with pytest.raises(RepairledgerError, match="already"):
                initialize_project(project_name="test-project")
        finally:
            os.chdir(original)

    def test_discover_from_nested_dir(self, tmp_path: Path) -> None:
        """Visible config discovered from nested directory."""
        original = Path.cwd()
        os.chdir(tmp_path)
        try:
            ws = initialize_project(project_name="test-project")
            nested = tmp_path / "subdir" / "deep"
            nested.mkdir(parents=True)

            app_ctx = AppContext(root=nested, cwd=None, json_output=False)
            discovered = discover_workspace(app_ctx)
            assert discovered is not None
            assert discovered.config_path == ws.config_path
        finally:
            os.chdir(original)
