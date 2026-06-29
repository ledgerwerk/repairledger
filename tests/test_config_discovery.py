"""Tests for user-global config discovery."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from repairledger.errors import RepairledgerError
from repairledger.models import AppContext
from repairledger.storage import (
    default_global_config_path,
    discover_workspace,
    initialize_project,
)


class TestConfigDiscovery:
    def test_global_config_discovered_from_unrelated_repo(
        self, tmp_path: Path, isolated_global_repairledger: dict[str, Path]
    ) -> None:
        """The global config is found from an unrelated source tree."""
        ws = initialize_project()
        repo = tmp_path / "planledger" / "nested"
        repo.mkdir(parents=True)

        discovered = discover_workspace(
            AppContext(root=repo, cwd=None, json_output=False)
        )

        assert discovered is not None
        assert discovered.config_path == ws.config_path
        assert discovered.repairledger_dir == ws.repairledger_dir

    def test_global_config_discovered_via_cwd(
        self, tmp_path: Path, isolated_global_repairledger: dict[str, Path]
    ) -> None:
        """Discovery uses --cwd when --root is not given."""
        ws = initialize_project()
        repo = tmp_path / "planledger" / "deep"
        repo.mkdir(parents=True)

        discovered = discover_workspace(
            AppContext(root=None, cwd=repo, json_output=False)
        )
        assert discovered is not None
        assert discovered.config_path == ws.config_path

    def test_local_config_never_discovered(
        self, tmp_path: Path, isolated_global_repairledger: dict[str, Path]
    ) -> None:
        """A local config in the current repository is never discovered implicitly."""
        repo = tmp_path / "planledger"
        repo.mkdir()
        # Create a local config that should be ignored.
        (repo / "repairledger.toml").write_text(
            'config_version = 1\n[ledger]\ncode = "rl"\n'
            'name = "repairledger"\n[storage]\n'
            'data_path = "ignored"\n'
        )

        discovered = discover_workspace(
            AppContext(root=repo, cwd=None, json_output=False)
        )
        assert discovered is None

    def test_local_hidden_config_never_discovered(
        self, tmp_path: Path, isolated_global_repairledger: dict[str, Path]
    ) -> None:
        """A hidden local config is never discovered implicitly."""
        repo = tmp_path / "planledger"
        repo.mkdir()
        (repo / ".repairledger.toml").write_text(
            'config_version = 1\n[ledger]\ncode = "rl"\n'
            'name = "repairledger"\n[storage]\n'
            'data_path = "ignored"\n'
        )
        discovered = discover_workspace(
            AppContext(root=repo, cwd=None, json_output=False)
        )
        assert discovered is None

    def test_no_config_returns_none(
        self, isolated_global_repairledger: dict[str, Path]
    ) -> None:
        """Missing config returns None without raising."""
        assert discover_workspace(
            AppContext(root=Path("/"), cwd=None, json_output=False)
        ) is None

    def test_repairledger_config_env_missing_file_raises(
        self, isolated_global_repairledger: dict[str, Path]
    ) -> None:
        """REPAIRLEDGER_CONFIG pointing to a missing file is a config_not_found error."""
        try:
            os.environ["REPAIRLEDGER_CONFIG"] = str(
                isolated_global_repairledger["config_home"] / "absent.toml"
            )
            with pytest.raises(RepairledgerError) as excinfo:
                discover_workspace(
                    AppContext(root=Path("/"), cwd=None, json_output=False)
                )
            assert excinfo.value.code == "config_not_found"
        finally:
            os.environ.pop("REPAIRLEDGER_CONFIG", None)

    def test_repairledger_config_env_absolute_only(
        self, isolated_global_repairledger: dict[str, Path]
    ) -> None:
        """default_global_config_path rejects relative REPAIRLEDGER_CONFIG."""
        from repairledger.storage import _absolute_env_path

        try:
            os.environ["REPAIRLEDGER_CONFIG"] = "relative/rl.toml"
            with pytest.raises(RepairledgerError) as excinfo:
                _absolute_env_path("REPAIRLEDGER_CONFIG", "relative/rl.toml")
            assert excinfo.value.code == "invalid_environment_path"
        finally:
            os.environ.pop("REPAIRLEDGER_CONFIG", None)

    def test_invalid_global_config_raises(
        self, isolated_global_repairledger: dict[str, Path]
    ) -> None:
        """An existing but malformed global config raises a structured error."""
        cfg = isolated_global_repairledger["config_path"]
        cfg.parent.mkdir(parents=True, exist_ok=True)
        cfg.write_text("this is not valid = toml = content\n")

        with pytest.raises(RepairledgerError) as excinfo:
            discover_workspace(
                AppContext(root=Path("/"), cwd=None, json_output=False)
            )
        assert excinfo.value.code == "invalid_config"

    def test_missing_config_version_with_data_path_rejected(
        self, isolated_global_repairledger: dict[str, Path]
    ) -> None:
        """A config that uses data_path but lacks config_version is rejected."""
        cfg = isolated_global_repairledger["config_path"]
        cfg.parent.mkdir(parents=True, exist_ok=True)
        cfg.write_text(
            "[ledger]\ncode = 'rl'\nname = 'repairledger'\n[storage]\n"
            "data_path = '/tmp/somewhere'\n"
        )

        with pytest.raises(RepairledgerError) as excinfo:
            discover_workspace(
                AppContext(root=Path("/"), cwd=None, json_output=False)
            )
        assert excinfo.value.code == "invalid_config"

    def test_unsupported_config_version_rejected(
        self, isolated_global_repairledger: dict[str, Path]
    ) -> None:
        """An unknown config_version is rejected."""
        cfg = isolated_global_repairledger["config_path"]
        cfg.parent.mkdir(parents=True, exist_ok=True)
        cfg.write_text(
            "config_version = 99\n"
            "[ledger]\ncode = 'rl'\nname = 'repairledger'\n[storage]\n"
            "data_path = '/tmp/somewhere'\n"
        )

        with pytest.raises(RepairledgerError) as excinfo:
            discover_workspace(
                AppContext(root=Path("/"), cwd=None, json_output=False)
            )
        assert excinfo.value.code == "unsupported_config_version"

    def test_legacy_config_without_data_path_still_works(
        self, isolated_global_repairledger: dict[str, Path]
    ) -> None:
        """A legacy config with [storage].repairledger_dir is accepted."""
        cfg = isolated_global_repairledger["config_path"]
        # Place the legacy data dir as a sibling of the config file.
        legacy_dir = cfg.parent / "legacy-data"
        legacy_dir.mkdir(parents=True)
        (legacy_dir / "storage.yaml").write_text(
            "schema_version: 1\nnext_repair_number: 1\nactive_repair_id: null\n"
        )
        cfg.write_text(
            "[ledger]\ncode = 'rl'\nname = 'repairledger'\n[storage]\n"
            "repairledger_dir = 'legacy-data'\n"
        )

        ws = discover_workspace(
            AppContext(root=Path("/"), cwd=None, json_output=False)
        )
        assert ws is not None
        assert ws.repairledger_dir == legacy_dir

    def test_xdg_base_must_be_absolute(
        self, isolated_global_repairledger: dict[str, Path]
    ) -> None:
        """XDG_CONFIG_HOME/XDG_DATA_HOME must be absolute when set."""
        from repairledger.storage import _xdg_base

        try:
            os.environ["XDG_CONFIG_HOME"] = "relative/path"
            with pytest.raises(RepairledgerError) as excinfo:
                _xdg_base("XDG_CONFIG_HOME", Path("/fallback"))
            assert excinfo.value.code == "invalid_environment_path"
        finally:
            os.environ.pop("XDG_CONFIG_HOME", None)
            os.environ.pop("XDG_DATA_HOME", None)
            # Restore from fixture value so other tests are unaffected.
            os.environ["XDG_CONFIG_HOME"] = str(
                isolated_global_repairledger["config_home"]
            )
            os.environ["XDG_DATA_HOME"] = str(isolated_global_repairledger["data_home"])

    def test_default_path_helpers_use_xdg(
        self, isolated_global_repairledger: dict[str, Path]
    ) -> None:
        """default_global_*_path follows XDG_CONFIG_HOME and XDG_DATA_HOME."""
        assert default_global_config_path() == isolated_global_repairledger["config_path"]
        from repairledger.storage import default_global_data_path

        assert default_global_data_path() == isolated_global_repairledger["data_path"]
