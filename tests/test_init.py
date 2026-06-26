"""Tests for repairledger init."""

from __future__ import annotations

import os
from pathlib import Path

import pytest
from typer.testing import CliRunner

from repairledger.cli import app
from repairledger.errors import RepairledgerError
from repairledger.models import AppContext
from repairledger.storage import discover_workspace, initialize_project

runner = CliRunner()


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

    def test_init_with_root_option(self, tmp_path: Path) -> None:
        """repairledger --root PATH init initializes in PATH, not cwd."""
        target = tmp_path / "target"
        target.mkdir()
        original_cwd = Path.cwd()
        # Change to a different directory to ensure init does not use cwd
        other = tmp_path / "other"
        other.mkdir()
        os.chdir(other)
        try:
            result = runner.invoke(
                app,
                ["--root", str(target), "init", "--project-name", "test-root-init"],
                catch_exceptions=False,
            )
            assert result.exit_code == 0
            assert (target / "repairledger.toml").exists()
            assert not (other / "repairledger.toml").exists()
        finally:
            os.chdir(original_cwd)

    def test_init_with_cwd_option(self, tmp_path: Path) -> None:
        """repairledger --cwd PATH init initializes in the cwd path."""
        target = tmp_path / "target"
        target.mkdir()
        original_cwd = Path.cwd()
        other = tmp_path / "other"
        other.mkdir()
        os.chdir(other)
        try:
            result = runner.invoke(
                app,
                ["--cwd", str(target), "init", "--project-name", "test-cwd-init"],
                catch_exceptions=False,
            )
            assert result.exit_code == 0
            assert (target / "repairledger.toml").exists()
            assert not (other / "repairledger.toml").exists()
        finally:
            os.chdir(original_cwd)

    def test_init_root_takes_precedence_over_cwd(self, tmp_path: Path) -> None:
        """--root takes precedence over --cwd for init."""
        root_target = tmp_path / "root-target"
        cwd_target = tmp_path / "cwd-target"
        root_target.mkdir()
        cwd_target.mkdir()
        original_cwd = Path.cwd()
        os.chdir(tmp_path)
        try:
            result = runner.invoke(
                app,
                [
                    "--root",
                    str(root_target),
                    "--cwd",
                    str(cwd_target),
                    "init",
                    "--project-name",
                    "precedence-test",
                ],
                catch_exceptions=False,
            )
            assert result.exit_code == 0
            assert (root_target / "repairledger.toml").exists()
            assert not (cwd_target / "repairledger.toml").exists()
        finally:
            os.chdir(original_cwd)
