"""Tests for workspace config discovery."""

from __future__ import annotations

import os
from pathlib import Path

from repairledger.models import AppContext
from repairledger.storage import discover_workspace, initialize_project


class TestConfigDiscovery:
    def test_visible_config_discovered(self, tmp_path: Path) -> None:
        """Visible config discovered from nested directory."""
        original = Path.cwd()
        os.chdir(tmp_path)
        try:
            ws = initialize_project(project_name="test-project")
            nested = tmp_path / "a" / "b"
            nested.mkdir(parents=True)

            app_ctx = AppContext(root=nested, cwd=None, json_output=False)
            discovered = discover_workspace(app_ctx)
            assert discovered is not None
            assert discovered.config_path == ws.config_path
        finally:
            os.chdir(original)

    def test_hidden_config_discovered(self, tmp_path: Path) -> None:
        """Hidden config discovered from nested directory."""
        original = Path.cwd()
        os.chdir(tmp_path)
        try:
            ws = initialize_project(project_name="test-project", hidden_config=True)
            nested = tmp_path / "a" / "b"
            nested.mkdir(parents=True)

            app_ctx = AppContext(root=nested, cwd=None, json_output=False)
            discovered = discover_workspace(app_ctx)
            assert discovered is not None
            assert discovered.config_path == ws.config_path
        finally:
            os.chdir(original)

    def test_relative_storage_path(self, tmp_path: Path) -> None:
        """Relative external storage path resolves relative to config root."""
        original = Path.cwd()
        os.chdir(tmp_path)
        try:
            ws = initialize_project(
                project_name="test-project",
                repairledger_dir=".my_repairledger",
            )
            assert ws.repairledger_dir.name == ".my_repairledger"
            assert ws.repairledger_dir.parent == tmp_path
        finally:
            os.chdir(original)
