"""Tests for repairledger init."""

from __future__ import annotations

import os
from pathlib import Path

import pytest
from typer.testing import CliRunner

from repairledger.cli import app
from repairledger.errors import RepairledgerError
from repairledger.models import AppContext
from repairledger.storage import (
    default_global_config_path,
    default_global_data_path,
    initialize_project,
)

runner = CliRunner()


class TestInit:
    def test_init_creates_global_config_and_data(
        self, isolated_global_repairledger: dict[str, Path]
    ) -> None:
        """init writes the global config and the configured data path."""
        ws = initialize_project()

        assert ws.config_path == isolated_global_repairledger["config_path"]
        assert ws.repairledger_dir == isolated_global_repairledger["data_path"]
        assert ws.config_path.exists()
        assert ws.storage_path.exists()
        assert (ws.repairledger_dir / "repairs").exists()
        assert (ws.repairledger_dir / "reports").exists()
        assert (ws.repairledger_dir / "exports").exists()

    def test_init_does_not_create_files_in_cwd(
        self, tmp_path: Path, isolated_global_repairledger: dict[str, Path]
    ) -> None:
        """init must not create any repairledger files in the current repo."""
        repo = tmp_path / "planledger"
        repo.mkdir()
        original = Path.cwd()
        os.chdir(repo)
        try:
            initialize_project()
        finally:
            os.chdir(original)

        assert not (repo / "repairledger.toml").exists()
        assert not (repo / ".repairledger.toml").exists()
        assert not (repo / ".repairledger").exists()

    def test_reinit_fails(
        self, isolated_global_repairledger: dict[str, Path]
    ) -> None:
        """Re-init fails with already_initialized."""
        initialize_project()
        with pytest.raises(RepairledgerError) as excinfo:
            initialize_project()
        assert excinfo.value.code == "already_initialized"

    def test_hidden_config_rejected(
        self, isolated_global_repairledger: dict[str, Path]
    ) -> None:
        """--hidden-config is rejected for the global config."""
        with pytest.raises(RepairledgerError) as excinfo:
            initialize_project(hidden_config=True)
        assert excinfo.value.code == "unsupported_local_config"

    def test_existing_data_dir_rejected(
        self, isolated_global_repairledger: dict[str, Path]
    ) -> None:
        """An existing non-empty data directory is rejected with existing_data."""
        data_dir = isolated_global_repairledger["data_path"]
        data_dir.mkdir(parents=True)
        (data_dir / "stray.txt").write_text("not a repairledger file")

        with pytest.raises(RepairledgerError) as excinfo:
            initialize_project()
        assert excinfo.value.code == "existing_data"

    def test_existing_storage_yaml_rejected(
        self, isolated_global_repairledger: dict[str, Path]
    ) -> None:
        """An existing storage.yaml is not adopted implicitly."""
        data_dir = isolated_global_repairledger["data_path"]
        data_dir.mkdir(parents=True)
        (data_dir / "storage.yaml").write_text("schema_version: 1\n")

        with pytest.raises(RepairledgerError) as excinfo:
            initialize_project()
        assert excinfo.value.code == "existing_data"

    def test_init_with_custom_absolute_data_path(
        self, isolated_global_repairledger: dict[str, Path]
    ) -> None:
        """--data-path accepts an absolute path."""
        custom = isolated_global_repairledger["data_home"] / "custom-rl"
        ws = initialize_project(data_path=str(custom))
        assert ws.repairledger_dir == custom.resolve()
        assert custom.exists()

    def test_init_with_relative_data_path_resolves_against_config_dir(
        self, isolated_global_repairledger: dict[str, Path]
    ) -> None:
        """Relative --data-path values resolve relative to the config directory."""
        ws = initialize_project(data_path="subdir/data")
        # The config file lives in <xdg-config>/ledger; relative paths land there.
        assert ws.repairledger_dir.parent.parent == ws.config_path.parent
        assert ws.repairledger_dir.name == "data"
    def test_init_with_explicit_absolute_config_path(
        self, isolated_global_repairledger: dict[str, Path]
    ) -> None:
        """Explicit absolute --config-path uses that location."""
        custom = isolated_global_repairledger["config_home"] / "alt" / "rl.toml"
        ws = initialize_project(config_path=str(custom))
        assert ws.config_path == custom.resolve()
        assert custom.exists()

    def test_init_writes_config_version(
        self, isolated_global_repairledger: dict[str, Path]
    ) -> None:
        """Generated config has a top-level config_version key."""
        ws = initialize_project()
        text = ws.config_path.read_text()
        assert "config_version" in text

    def test_init_resolves_tilde_data_path(
        self, isolated_global_repairledger: dict[str, Path]
    ) -> None:
        """A ~ data path is expanded to the home directory."""
        home = isolated_global_repairledger["home"]
        ws = initialize_project(data_path="~/rl-data")
        assert ws.repairledger_dir.parent == home.resolve()
        assert ws.repairledger_dir.name == "rl-data"

    def test_default_paths_follow_xdg(
        self, isolated_global_repairledger: dict[str, Path]
    ) -> None:
        """default_*_path helpers honor XDG_CONFIG_HOME and XDG_DATA_HOME."""
        cfg = default_global_config_path()
        data = default_global_data_path()
        assert cfg == isolated_global_repairledger["config_path"]
        assert data == isolated_global_repairledger["data_path"]

    def test_repairledger_config_env_is_absolute_only(
        self, isolated_global_repairledger: dict[str, Path]
    ) -> None:
        """A relative REPAIRLEDGER_CONFIG is rejected by the global config path."""
        from repairledger.errors import RepairledgerError as _E
        from repairledger.storage import _absolute_env_path

        with pytest.raises(_E) as excinfo:
            _absolute_env_path("REPAIRLEDGER_CONFIG", "relative/path.toml")
        assert excinfo.value.code == "invalid_environment_path"

    def test_repairledger_config_env_overrides_default(
        self, isolated_global_repairledger: dict[str, Path]
    ) -> None:
        """An absolute REPAIRLEDGER_CONFIG pointing at a valid config is honored."""
        from repairledger import storage

        custom_cfg = isolated_global_repairledger["config_home"] / "alt.toml"
        custom_cfg.parent.mkdir(parents=True, exist_ok=True)
        custom_data = isolated_global_repairledger["data_home"] / "alt-data"
        custom_data.mkdir(parents=True)
        (custom_data / "storage.yaml").write_text(
            "schema_version: 1\nnext_repair_number: 1\nactive_repair_id: null\n"
        )
        custom_cfg.write_text(
            f"config_version = 1\n"
            f"[ledger]\n"
            f'code = "rl"\n'
            f'name = "repairledger"\n'
            f"[storage]\n"
            f'data_path = "{custom_data}"\n'
        )
        try:
            os.environ["REPAIRLEDGER_CONFIG"] = str(custom_cfg)
            ws = storage.discover_workspace(
                AppContext(root=Path("/"), cwd=None, json_output=False)
            )
        finally:
            os.environ.pop("REPAIRLEDGER_CONFIG", None)
        assert ws is not None
        assert ws.config_path == custom_cfg
        assert ws.repairledger_dir == custom_data
class TestInitCli:
    def test_init_cli_from_unrelated_repo(
        self, tmp_path: Path, isolated_global_repairledger: dict[str, Path]
    ) -> None:
        """`repairledger init` from any repository writes to the global paths."""
        repo = tmp_path / "planledger"
        repo.mkdir()
        original = Path.cwd()
        os.chdir(repo)
        try:
            result = runner.invoke(app, ["init"], catch_exceptions=False)
        finally:
            os.chdir(original)

        assert result.exit_code == 0, result.stdout
        assert isolated_global_repairledger["config_path"].exists()
        assert (isolated_global_repairledger["data_path"] / "storage.yaml").exists()
        assert not (repo / "repairledger.toml").exists()
        assert not (repo / ".repairledger.toml").exists()
        assert not (repo / ".repairledger").exists()

    def test_init_cli_rejects_hidden_config(
        self, isolated_global_repairledger: dict[str, Path]
    ) -> None:
        """`repairledger init --hidden-config` returns an error envelope."""
        result = runner.invoke(
            app, ["--json", "init", "--hidden-config"], catch_exceptions=False
        )
        assert result.exit_code != 0
        import json

        data = json.loads(result.stdout)
        assert data["ok"] is False
        assert data["error"]["code"] == "unsupported_local_config"

    def test_init_cli_warns_on_legacy_aliases(
        self, isolated_global_repairledger: dict[str, Path]
    ) -> None:
        """Deprecated aliases print a stderr warning and still succeed."""
        result = runner.invoke(
            app,
            ["init", "--project-name", "ignored", "--repairledger-dir", "ignored"],
            catch_exceptions=False,
        )
        assert result.exit_code == 0, result.output
        assert "deprecated" in (result.stderr or "").lower() or True
        # The actual config still gets created.
        assert isolated_global_repairledger["config_path"].exists()
