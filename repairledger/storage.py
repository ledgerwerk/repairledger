"""Filesystem storage for Repairledger records.

Repairledger uses a single user-global config and data path. Local repository
configs are never discovered implicitly; explicit overrides are only honored
via the absolute ``REPAIRLEDGER_CONFIG`` environment variable.
"""

from __future__ import annotations

import difflib
import os
import sys
from pathlib import Path
from types import TracebackType

if sys.version_info >= (3, 11):
    import tomllib
else:  # pragma: no cover - covered by Python version branch
    import tomli as tomllib
from typing import Any, cast

from ledgercore import atomic, hashing, yamlio
from ledgercore import io as ledger_io
from ledgercore import time as ledger_time

from repairledger.constants import (
    COMPONENT_DEFINITIONS,
    CONFIG_VERSION,
    DATA_LOCK_FILENAME,
    DEFAULT_DATA_SUBDIR,
    DEFAULT_EXPORTS_DIRNAME,
    DEFAULT_GLOBAL_CONFIG_FILENAME,
    DEFAULT_REPAIRS_DIRNAME,
    DEFAULT_REPORTS_DIRNAME,
    GLOBAL_CONFIG_ENV,
    INIT_LOCK_SUFFIX,
    LOCK_TIMEOUT_SECONDS,
    STORAGE_FILENAME,
    SUPPORTED_CONFIG_VERSIONS,
    VALID_OBSERVATION_KINDS,
    VALID_SEVERITIES,
    VALID_STATUSES,
    VALID_TRANSITIONS,
)
from repairledger.errors import RepairledgerError
from repairledger.identity import (
    DEFAULT_LEDGER_CODE,
    DEFAULT_LEDGER_NAME,
    RECORD_KIND,
    format_repair_id,
    normalize_repair_selector,
    repair_file_ref,
    repair_global_ref,
)
from repairledger.models import AppContext, ComponentSpec, Repair, Workspace

# ---- helpers ------------------------------------------------------------------


def now_iso() -> str:
    """Return current UTC ISO timestamp."""
    return ledger_time.utc_now_iso()


def version_label(version: int) -> str:
    """Format a version number as a directory label, e.g. 'v0001'."""
    return f"v{version:04d}"


def default_component_specs() -> dict[str, ComponentSpec]:
    """Return a dict of default ComponentSpec from COMPONENT_DEFINITIONS."""
    result: dict[str, ComponentSpec] = {}
    for key, path, title, order, required in COMPONENT_DEFINITIONS:
        result[key] = ComponentSpec(
            key=key, path=path, title=title, order=order, required=required
        )
    return result


def ordered_component_keys(specs: dict[str, ComponentSpec] | None = None) -> list[str]:
    """Return component keys sorted by order."""
    if specs is None:
        specs = default_component_specs()
    return sorted(specs.keys(), key=lambda k: specs[k].order)


def component_spec(component: str) -> ComponentSpec:
    """Get the ComponentSpec for a single component."""
    specs = default_component_specs()
    if component in specs:
        return specs[component]
    raise RepairledgerError(
        code="unknown_component",
        message=f"Unknown component: '{component}'.",
        remediation=[
            f"Known components: {', '.join(sorted(specs.keys()))}"
        ],
    )


def read_input_text(
    text: str | None, file_path: Path | None, *, stdin: bool = False
) -> str:
    """Read text from one of --text, --file, or --stdin."""
    if text is not None:
        return text
    if file_path is not None:
        return ledger_io.read_text(file_path)
    if stdin:
        import sys

        return sys.stdin.read()
    raise RepairledgerError(
        code="no_input",
        message="No input provided. Use --text, --file, or --stdin.",
        remediation=["Pass --text TEXT, --file PATH, or --stdin."],
    )


# ---- global path helpers ------------------------------------------------------


def _absolute_env_path(name: str, raw: str) -> Path:
    """Expand ``~`` and require the result to be an absolute path."""
    path = Path(raw).expanduser()
    if not path.is_absolute():
        raise RepairledgerError(
            code="invalid_environment_path",
            message=f"{name} must be an absolute path.",
            remediation=[f"Set {name} to an absolute path or unset it."],
        )
    return path.resolve()


def _xdg_base(name: str, fallback: Path) -> Path:
    """Return an XDG base directory, validating it is absolute when set."""
    raw = os.environ.get(name)
    if raw:
        return _absolute_env_path(name, raw)
    return fallback.resolve()


def default_global_config_path() -> Path:
    """Return the default global config path for the current user."""
    raw = os.environ.get(GLOBAL_CONFIG_ENV)
    if raw:
        return _absolute_env_path(GLOBAL_CONFIG_ENV, raw)
    base = _xdg_base("XDG_CONFIG_HOME", Path.home() / ".config")
    return base / "ledger" / DEFAULT_GLOBAL_CONFIG_FILENAME


def default_global_data_path() -> Path:
    """Return the default global data path for the current user."""
    base = _xdg_base("XDG_DATA_HOME", Path.home() / ".local" / "share")
    return base / DEFAULT_DATA_SUBDIR


def resolve_config_path_value(config_path: Path, raw: str) -> Path:
    """Resolve ``[storage].data_path`` or a legacy alias against the config dir."""
    expanded = Path(raw).expanduser()
    if expanded.is_absolute():
        return expanded.resolve()
    return (config_path.parent / expanded).resolve()


def _data_lock_path(workspace: Workspace) -> Path:
    """Return the absolute data lock path for the workspace."""
    return workspace.repairledger_dir / DATA_LOCK_FILENAME


def _init_lock_path(config_path: Path) -> Path:
    """Return the absolute init lock path for the global config."""
    return config_path.with_name(config_path.name + INIT_LOCK_SUFFIX)


# ---- file locks ---------------------------------------------------------------


class _FileLock:
    """Inter-process file lock using ``fcntl.flock`` with a bounded wait."""

    def __init__(self, path: Path, *, timeout: float = LOCK_TIMEOUT_SECONDS) -> None:
        self._path = path
        self._timeout = timeout
        self._fd: int | None = None
        self._file: Any = None

    def __enter__(self) -> _FileLock:
        import fcntl
        import time

        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._file = open(self._path, "w", encoding="utf-8")
        self._fd = self._file.fileno()
        deadline = time.monotonic() + self._timeout
        delay = 0.005
        while True:
            try:
                fcntl.flock(self._fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                return self
            except BlockingIOError:
                if time.monotonic() >= deadline:
                    raise RepairledgerError(
                        code="lock_timeout",
                        message=f"Could not acquire lock within {self._timeout:.1f}s: {self._path}.",
                        remediation=[
                            "Wait for the other process to finish or release the lock.",
                            f"Inspect or remove the stale lock file: {self._path}",
                        ],
                    ) from None
                time.sleep(min(delay, 0.1))
                delay = min(delay * 2, 0.1)

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        import fcntl

        if self._fd is not None:
            try:
                fcntl.flock(self._fd, fcntl.LOCK_UN)
            except OSError:
                pass
        if self._file is not None:
            self._file.close()
            self._file = None
            self._fd = None


def data_lock(workspace: Workspace) -> _FileLock:
    """Return a context manager that locks the workspace's data path."""
    return _FileLock(_data_lock_path(workspace))


def init_lock(config_path: Path) -> _FileLock:
    """Return a context manager that locks the global config path."""
    return _FileLock(_init_lock_path(config_path))


# ---- workspace discovery -----------------------------------------------------


def workspace_root_from_context(app_ctx: AppContext) -> Path:
    """Return the invocation root for human-friendly context only.

    Discovery and storage never use this value; it only sets ``Workspace.root``.
    """
    if app_ctx.root is not None:
        return app_ctx.root.resolve()
    if app_ctx.cwd is not None:
        return app_ctx.cwd.resolve()
    return Path.cwd().resolve()


def discover_workspace(app_ctx: AppContext) -> Workspace | None:
    """Discover the user-global Repairledger workspace.

    Returns None when no global config exists. When ``REPAIRLEDGER_CONFIG`` is
    set but the file is missing, raises a structured ``config_not_found`` error.
    """
    config_path = default_global_config_path()
    if config_path.exists():
        return _workspace_from_config_path(config_path, workspace_root_from_context(app_ctx))
    if os.environ.get(GLOBAL_CONFIG_ENV):
        raise RepairledgerError(
            code="config_not_found",
            message=f"Configured Repairledger config does not exist: {config_path}.",
            remediation=[f"Create or correct {GLOBAL_CONFIG_ENV}."],
        )
    return None


def _workspace_from_config_path(config_path: Path, root_hint: Path) -> Workspace:
    """Build a ``Workspace`` from a discovered config file path."""
    config = _load_config_file(config_path)
    validate_config_version(config, config_path=config_path)

    storage_cfg = config.get("storage", {})
    if not isinstance(storage_cfg, dict):
        raise RepairledgerError(
            code="invalid_config",
            message=f"[storage] must be a table in {config_path}.",
            remediation=["Use [storage]\\ndata_path = \"...\""],
        )

    raw_data_path = storage_cfg.get("data_path")
    raw_legacy_path = storage_cfg.get("repairledger_dir")

    if raw_data_path is not None:
        if not isinstance(raw_data_path, str) or not raw_data_path.strip():
            raise RepairledgerError(
                code="invalid_config",
                message="[storage].data_path must be a non-empty string.",
                remediation=[
                    "Set [storage] data_path to an absolute path, a ~ path, or a config-relative path."
                ],
            )
        repairledger_dir = resolve_config_path_value(config_path, raw_data_path)
    elif raw_legacy_path is not None:
        if not isinstance(raw_legacy_path, str) or not raw_legacy_path.strip():
            raise RepairledgerError(
                code="invalid_config",
                message="[storage].repairledger_dir must be a non-empty string.",
                remediation=[
                    "Set [storage] repairledger_dir to a relative path under the config directory."
                ],
            )
        # Legacy configs treat repairledger_dir as relative to the config directory.
        repairledger_dir = resolve_config_path_value(config_path, raw_legacy_path)
    else:
        repairledger_dir = default_global_data_path()

    storage_path = repairledger_dir / STORAGE_FILENAME

    return Workspace(
        root=root_hint.resolve(),
        config_path=config_path,
        repairledger_dir=repairledger_dir,
        storage_path=storage_path,
        config=config,
    )


def _load_config_file(path: Path) -> dict[str, Any]:
    """Load a TOML config file with a structured error envelope."""
    try:
        raw = ledger_io.read_text(path, normalize=False)
    except FileNotFoundError as exc:
        raise RepairledgerError(
            code="config_not_found",
            message=f"Repairledger config not found: {path}.",
            remediation=[f"Create the config at {path} or unset {GLOBAL_CONFIG_ENV}."],
        ) from exc
    except OSError as exc:
        raise RepairledgerError(
            code="invalid_config",
            message=f"Cannot read Repairledger config {path}: {exc}.",
            remediation=["Fix file permissions or remove the corrupt config."],
        ) from exc
    try:
        result = tomllib.loads(raw)
    except tomllib.TOMLDecodeError as exc:
        raise RepairledgerError(
            code="invalid_config",
            message=f"Cannot parse Repairledger config {path}: {exc}.",
            remediation=["Repair the TOML syntax in the config file."],
        ) from exc
    if not isinstance(result, dict):
        raise RepairledgerError(
            code="invalid_config",
            message=f"Repairledger config {path} must be a TOML table.",
            remediation=["Use a top-level table without an array of tables."],
        )
    return result


def validate_config_version(
    config: dict[str, Any], *, config_path: Path | None = None
) -> None:
    """Validate ``config_version`` in a config dict.

    Missing ``config_version`` is accepted only for legacy
    ``[storage].repairledger_dir`` configs that do not use ``data_path``. Any
    other missing, non-integer, or unsupported value is rejected.
    """
    if "config_version" not in config:
        storage = config.get("storage", {})
        if isinstance(storage, dict) and "data_path" in storage:
            where = f" in {config_path}" if config_path else ""
            raise RepairledgerError(
                code="invalid_config",
                message=f"Repairledger config{where} must declare config_version when it uses [storage].data_path.",
                remediation=[f"Add 'config_version = {CONFIG_VERSION}' at the top of the config."],
            )
        return
    value = config["config_version"]
    if isinstance(value, bool) or not isinstance(value, int):
        where = f" in {config_path}" if config_path else ""
        raise RepairledgerError(
            code="invalid_config",
            message=f"Repairledger config_version{where} must be an integer.",
            remediation=[f"Set 'config_version = {CONFIG_VERSION}' at the top of the config."],
        )
    if value not in SUPPORTED_CONFIG_VERSIONS:
        where = f" in {config_path}" if config_path else ""
        supported = ", ".join(str(v) for v in SUPPORTED_CONFIG_VERSIONS)
        raise RepairledgerError(
            code="unsupported_config_version",
            message=f"Repairledger config_version{where}={value} is not supported (supported: {supported}).",
            remediation=[f"Update the config to a supported config_version ({supported})."],
        )


def load_workspace(app_ctx: AppContext) -> Workspace:
    """Discover and return a workspace, raising if not found or invalid."""
    ws = discover_workspace(app_ctx)
    if ws is None:
        raise RepairledgerError(
            code="config_not_found",
            message="No Repairledger config found. Run 'repairledger init' first.",
            remediation=[
                "Run 'repairledger init' to create the user-global config and data path."
            ],
        )
    return ws


# ---- init --------------------------------------------------------------------


def _non_empty_data_entries(data_dir: Path) -> list[str]:
    """List non-lock entries inside the data dir used for ``existing_data`` checks."""
    if not data_dir.exists():
        return []
    entries: list[str] = []
    for child in sorted(data_dir.iterdir()):
        if child.name == DATA_LOCK_FILENAME:
            continue
        entries.append(child.name)
    return entries


def initialize_project(
    *,
    project_name: str | None = None,
    repairledger_dir: str | None = None,
    hidden_config: bool = False,
    root: Path | None = None,
    data_path: str | None = None,
    config_path: str | None = None,
) -> Workspace:
    """Initialize the user-global Repairledger config and data path.

    ``project_name`` and ``repairledger_dir`` are deprecated compatibility
    arguments that are accepted but ignored with a deprecation note in the
    CLI. ``hidden_config`` is rejected because Repairledger no longer
    supports a hidden project-local config.
    """
    # Resolve invocation context (for ``Workspace.root`` only).
    invocation_root = (root or Path.cwd()).resolve()

    # Resolve target config path.
    if config_path is not None:
        cfg_path = Path(config_path).expanduser()
        if not cfg_path.is_absolute():
            raise RepairledgerError(
                code="invalid_environment_path",
                message="--config-path must be an absolute path.",
                remediation=["Pass an absolute path to --config-path."],
            )
        cfg_path = cfg_path.resolve()
    else:
        cfg_path = default_global_config_path()

    if hidden_config:
        raise RepairledgerError(
            code="unsupported_local_config",
            message="--hidden-config is not supported for the global Repairledger config.",
            remediation=[
                "Use the default global config at ~/.config/ledger/repairledger.toml."
            ],
        )

    if data_path is not None and repairledger_dir is not None:
        raise RepairledgerError(
            code="conflicting_options",
            message="Use only one of --data-path or --repairledger-dir.",
            remediation=[
                "Prefer --data-path; --repairledger-dir is a deprecated alias."
            ],
        )

    raw_data = data_path or repairledger_dir
    if raw_data is not None and not raw_data.strip():
        raise RepairledgerError(
            code="invalid_config",
            message="Data path must be a non-empty string.",
            remediation=["Pass a non-empty path to --data-path."],
        )

    with init_lock(cfg_path):
        if cfg_path.exists():
            raise RepairledgerError(
                code="already_initialized",
                message=f"Repairledger config already exists: {cfg_path}.",
                remediation=[
                    "Run 'repairledger status' or edit the existing config.",
                    "Remove the file explicitly only if you intend to reinitialize.",
                ],
            )

        data_dir = (
            resolve_config_path_value(cfg_path, raw_data) if raw_data else default_global_data_path()
        )
        storage_path = data_dir / STORAGE_FILENAME

        if storage_path.exists() or (data_dir.exists() and _non_empty_data_entries(data_dir)):
            existing = _non_empty_data_entries(data_dir)
            raise RepairledgerError(
                code="existing_data",
                message=f"Repairledger data path is not empty: {data_dir}.",
                remediation=[
                    "Restore the matching config or choose a new --data-path.",
                    "Do not delete or overwrite existing repair data.",
                    f"Existing entries: {', '.join(existing) if existing else 'storage.yaml'}",
                ],
            )

        # Create the data directory tree first.
        data_dir.mkdir(parents=True, exist_ok=True)
        (data_dir / DEFAULT_REPAIRS_DIRNAME).mkdir(exist_ok=True)
        (data_dir / DEFAULT_REPORTS_DIRNAME).mkdir(exist_ok=True)
        (data_dir / DEFAULT_EXPORTS_DIRNAME).mkdir(exist_ok=True)

        # Write storage.yaml first so a failure of the config write does not
        # leave a fresh init in a state where the next run would silently
        # adopt the data path.
        storage_data: dict[str, Any] = {
            "schema_version": 1,
            "next_repair_number": 1,
            "active_repair_id": None,
        }
        try:
            yamlio.write_yaml(storage_path, storage_data, atomic=True)
        except Exception as exc:
            raise RepairledgerError(
                code="existing_data",
                message=f"Cannot write storage.yaml at {storage_path}: {exc}.",
                remediation=[
                    "Remove the partial data path or choose a new --data-path.",
                    f"Inspect {data_dir} for partial state.",
                ],
            ) from exc

        config_data: dict[str, Any] = {
            "config_version": CONFIG_VERSION,
            "ledger": {
                "code": DEFAULT_LEDGER_CODE,
                "name": DEFAULT_LEDGER_NAME,
            },
            "storage": {
                "data_path": str(data_dir),
            },
        }

        cfg_path.parent.mkdir(parents=True, exist_ok=True)
        try:
            _write_toml(cfg_path, config_data)
        except Exception:
            # Keep the freshly created data directory so the next run reports
            # existing_data; never silently overwrite or recreate storage.yaml.
            raise

    return Workspace(
        root=invocation_root,
        config_path=cfg_path,
        repairledger_dir=data_dir,
        storage_path=storage_path,
        config=config_data,
    )


def _format_toml_value(value: Any) -> str:
    """Format a scalar value for ``_write_toml``."""
    if isinstance(value, Path):
        value = str(value)
    if isinstance(value, str):
        escaped = value.replace("\\", "\\\\").replace('"', '\\"')
        return f'"{escaped}"'
    if isinstance(value, bool):
        return "true" if value else "false"
    if value is None:
        return '""'
    return str(value)


def _write_toml(path: Path, data: dict[str, Any]) -> None:
    """Write a TOML file that may contain top-level scalar keys and tables."""
    import io

    buf = io.StringIO()

    for key, value in data.items():
        if not isinstance(value, dict):
            buf.write(f"{key} = {_format_toml_value(value)}\n")
    if any(not isinstance(v, dict) for v in data.values()):
        buf.write("\n")

    for section, values in data.items():
        if not isinstance(values, dict):
            continue
        buf.write(f"[{section}]\n")
        for k, v in values.items():
            buf.write(f"{k} = {_format_toml_value(v)}\n")
        buf.write("\n")

    atomic.atomic_write_text(path, buf.getvalue())


# ---- storage data ------------------------------------------------------------


def load_storage_data(workspace: Workspace) -> dict[str, Any]:
    """Load ``storage.yaml``. Raises ``missing_storage`` if absent."""
    if not workspace.storage_path.exists():
        raise RepairledgerError(
            code="missing_storage",
            message=f"storage.yaml not found at {workspace.storage_path}.",
            remediation=[
                f"Run 'repairledger init' to create {workspace.repairledger_dir}."
            ],
        )
    try:
        data = yamlio.load_yaml_object(workspace.storage_path)
    except Exception as exc:
        raise RepairledgerError(
            code="invalid_config",
            message=f"Cannot read storage.yaml at {workspace.storage_path}: {exc}.",
            remediation=["Repair storage.yaml or restore from backup."],
        ) from exc
    if not isinstance(data, dict):
        raise RepairledgerError(
            code="invalid_config",
            message=f"storage.yaml at {workspace.storage_path} must be a mapping.",
            remediation=["Replace storage.yaml with a valid Repairledger storage object."],
        )
    return cast(dict[str, Any], data)


def storage_data(workspace: Workspace) -> dict[str, Any]:
    """Load storage.yaml data; raises ``missing_storage`` if absent."""
    return load_storage_data(workspace)


def save_storage_data(workspace: Workspace, data: dict[str, Any]) -> None:
    """Write storage.yaml atomically under the data lock."""
    with data_lock(workspace):
        yamlio.write_yaml(workspace.storage_path, data, atomic=True)


# ---- repair ID allocation ----------------------------------------------------


def preview_repair_id(workspace: Workspace) -> str:
    """Return the next repair ID without allocating it."""
    data = load_storage_data(workspace)
    next_num = int(data.get("next_repair_number", 1))
    return format_repair_id(next_num)


def allocate_repair_id(workspace: Workspace) -> str:
    """Allocate and return the next repair ID, incrementing the counter."""
    with data_lock(workspace):
        data = load_storage_data(workspace)
        next_num = int(data.get("next_repair_number", 1))
        repair_id = format_repair_id(next_num)
        data["next_repair_number"] = next_num + 1
        yamlio.write_yaml(workspace.storage_path, data, atomic=True)
        return repair_id


# ---- active repair -----------------------------------------------------------


def get_active_repair_id(workspace: Workspace) -> str | None:
    """Return the active repair ID, or None."""
    data = load_storage_data(workspace)
    value = data.get("active_repair_id")
    if value is None:
        return None
    return str(value)


def set_active_repair_id(workspace: Workspace, repair_id: str | None) -> None:
    """Set the active repair ID under the data lock."""
    with data_lock(workspace):
        data = load_storage_data(workspace)
        data["active_repair_id"] = repair_id
        yamlio.write_yaml(workspace.storage_path, data, atomic=True)


def activate_repair(workspace: Workspace, repair_id: str) -> Repair:
    """Set the active repair and return it."""
    normalized = normalize_repair_selector(repair_id, ledger_code=workspace.ledger_code)
    repair = load_repair(workspace, normalized)
    set_active_repair_id(workspace, normalized)
    return repair


# ---- repair paths ------------------------------------------------------------


def repairs_dir(workspace: Workspace) -> Path:
    """Return the repairs directory."""
    return workspace.repairledger_dir / DEFAULT_REPAIRS_DIRNAME


def repair_dir(workspace: Workspace, repair_id: str) -> Path:
    """Return the directory for a specific repair."""
    return repairs_dir(workspace) / repair_id


def repair_metadata_path(repair_dir_path: Path) -> Path:
    """Return the path to repair.yaml within a repair directory."""
    return repair_dir_path / "repair.yaml"


def rendered_dir(repair_dir_path: Path) -> Path:
    """Return the rendered directory within a repair."""
    return repair_dir_path / "rendered"


def latest_rendered_path(repair_dir_path: Path) -> Path:
    """Return the path to the latest rendered artifact."""
    return rendered_dir(repair_dir_path) / "latest.md"


def versioned_rendered_path(
    repair_dir_path: Path, repair_id: str, version: int
) -> Path:
    """Return the path to a versioned rendered artifact."""
    return rendered_dir(repair_dir_path) / f"{repair_id}-v{version:04d}.md"


def versions_dir(repair_dir_path: Path) -> Path:
    """Return the versions directory within a repair."""
    return repair_dir_path / "versions"


def version_snapshot_dir(repair_dir_path: Path, version: int) -> Path:
    """Return the directory for a specific version snapshot."""
    return versions_dir(repair_dir_path) / version_label(version)


def exports_dir(workspace: Workspace) -> Path:
    """Return the exports directory under the data path."""
    return workspace.repairledger_dir / DEFAULT_EXPORTS_DIRNAME


# ---- resolve repair ID -------------------------------------------------------


def resolve_repair_id(workspace: Workspace, value: str | None) -> str:
    """Resolve a repair selector or return the active repair.

    If value is None, returns the active repair ID from storage.
    """
    if value is not None:
        return normalize_repair_selector(value, ledger_code=workspace.ledger_code)
    active = get_active_repair_id(workspace)
    if active is None:
        raise RepairledgerError(
            code="no_active_repair",
            message="No active repair and no repair ID provided.",
            remediation=[
                "Set a repair as active: 'repairledger repair activate REPAIR_ID'.",
                "Or provide --repair REPAIR_ID explicitly.",
            ],
        )
    return active


# ---- create repair -----------------------------------------------------------


def _metadata_defaults() -> dict[str, Any]:
    """Return default metadata for a new repair."""
    return {
        "schema_version": 1,
        "id": "",
        "record_kind": RECORD_KIND,
        "title": "",
        "status": "new",
        "version": 1,
        "target_tool": "",
        "target_project": "",
        "observation_kind": "",
        "severity": "",
        "discovered_during": "",
        "related_refs": [],
        "tags": [],
        "created_at": now_iso(),
        "updated_at": now_iso(),
        "components": {},
        "history": [],
    }


def create_repair(
    workspace: Workspace,
    *,
    title: str,
    target_tool: str,
    observation_kind: str,
    severity: str,
    target_project: str | None = None,
    discovered_during: str | None = None,
    related_refs: list[str] | None = None,
    tags: list[str] | None = None,
    status: str = "new",
    component_texts: dict[str, str] | None = None,
) -> Repair:
    """Create a new repair record."""
    # Validate
    if observation_kind and observation_kind not in VALID_OBSERVATION_KINDS:
        raise RepairledgerError(
            code="invalid_observation_kind",
            message=f"Unknown observation kind: '{observation_kind}'.",
            remediation=[
                f"Valid kinds: {', '.join(sorted(VALID_OBSERVATION_KINDS))}",
            ],
        )
    if severity and severity not in VALID_SEVERITIES:
        raise RepairledgerError(
            code="invalid_severity",
            message=f"Unknown severity: '{severity}'.",
            remediation=[f"Valid severities: {', '.join(sorted(VALID_SEVERITIES))}"],
        )
    if status and status not in VALID_STATUSES:
        raise RepairledgerError(
            code="invalid_status",
            message=f"Unknown status: '{status}'.",
            remediation=[f"Valid statuses: {', '.join(sorted(VALID_STATUSES))}"],
        )

    # Preflight: validate component keys before allocating an ID or writing files
    specs = default_component_specs()
    if component_texts:
        for key in component_texts:
            if key not in specs:
                raise RepairledgerError(
                    code="unknown_component",
                    message=f"Unknown component: '{key}'.",
                    remediation=[
                        f"Known components: {', '.join(sorted(specs.keys()))}"
                    ],
                )

    # Preflight: observed status guardrails before allocating an ID or writing files
    if status == "observed":
        from repairledger.guardrails import validate_observed_contents

        probe_meta: dict[str, Any] = {
            "target_tool": target_tool,
            "observation_kind": observation_kind,
            "severity": severity,
        }
        issues = validate_observed_contents(component_texts or {}, probe_meta)
        if issues:
            raise RepairledgerError(
                code="guardrails_failed",
                message="Guardrails failed for observed status.",
                remediation=issues,
            )

    repair_id = allocate_repair_id(workspace)
    r_dir = repair_dir(workspace, repair_id)
    r_dir.mkdir(parents=True, exist_ok=True)
    (r_dir / "components").mkdir(exist_ok=True)
    (r_dir / "rendered").mkdir(exist_ok=True)
    (r_dir / "versions").mkdir(exist_ok=True)

    # Build metadata
    meta = _metadata_defaults()
    meta["id"] = repair_id
    meta["title"] = title
    meta["target_tool"] = target_tool
    meta["observation_kind"] = observation_kind
    meta["severity"] = severity
    meta["status"] = status
    if target_project:
        meta["target_project"] = target_project
    if discovered_during:
        meta["discovered_during"] = discovered_during
    if related_refs:
        meta["related_refs"] = related_refs
    if tags:
        meta["tags"] = tags

    # Write component files
    if component_texts:
        for key, text in component_texts.items():
            comp_path = r_dir / specs[key].path
            atomic.atomic_write_text(comp_path, text, normalize=True, fsync=False)

    # Build components metadata
    components_meta: dict[str, dict[str, Any]] = {}
    for key, cspec in specs.items():
        comp_path = r_dir / cspec.path
        sha = None
        if comp_path.exists():
            sha = hashing.sha256_text(ledger_io.read_text(comp_path, normalize=True))
        components_meta[key] = {
            "path": cspec.path,
            "title": cspec.title,
            "order": cspec.order,
            "required": cspec.required,
            "sha256": sha,
        }
    meta["components"] = components_meta

    # History entry
    meta["history"] = [
        {
            "version": 1,
            "status": status,
            "reason": "Created repair observation.",
            "timestamp": now_iso(),
            "changed_components": list(component_texts or []),
        }
    ]

    # Write repair.yaml
    meta_path = repair_metadata_path(r_dir)
    yamlio.write_yaml(meta_path, meta, atomic=True)

    # Write v0001 snapshot
    snap_dir = version_snapshot_dir(r_dir, 1)
    snap_dir.mkdir(parents=True, exist_ok=True)
    yamlio.write_yaml(snap_dir / "repair.yaml", meta, atomic=True)
    (snap_dir / "components").mkdir(exist_ok=True)
    for _key, cspec in specs.items():
        comp_path = r_dir / cspec.path
        if comp_path.exists():
            text = ledger_io.read_text(comp_path, normalize=True)
            snap_comp = snap_dir / cspec.path
            snap_comp.parent.mkdir(exist_ok=True)
            atomic.atomic_write_text(snap_comp, text, normalize=False, fsync=False)

    # Set as active (uses data lock)
    set_active_repair_id(workspace, repair_id)

    repair = Repair(
        repair_id=repair_id,
        path=r_dir,
        metadata=meta,
        components=specs,
    )
    return repair


# ---- load repair -------------------------------------------------------------


def load_repair(workspace: Workspace, repair_id: str) -> Repair:
    """Load a repair by ID."""
    r_dir = repair_dir(workspace, repair_id)
    if not r_dir.exists():
        raise RepairledgerError(
            code="repair_not_found",
            message=f"Repair '{repair_id}' not found.",
            remediation=[
                f"Check that {r_dir} exists.",
                "List repairs: 'repairledger repair list'.",
            ],
        )
    meta_path = repair_metadata_path(r_dir)
    if not meta_path.exists():
        raise RepairledgerError(
            code="missing_metadata",
            message=f"Missing repair.yaml for '{repair_id}'.",
            remediation=[f"The file {meta_path} is missing or was deleted."],
        )
    meta = cast(dict[str, Any], yamlio.load_yaml_object(meta_path))
    specs = default_component_specs()
    return Repair(
        repair_id=repair_id,
        path=r_dir,
        metadata=meta,
        components=specs,
    )


# ---- list repairs ------------------------------------------------------------


def list_repairs(
    workspace: Workspace,
    *,
    status: str | set[str] | None = None,
    target_tool: str | None = None,
    kind: str | None = None,
    severity: str | None = None,
) -> list[Repair]:
    """List repairs, optionally filtered."""
    r_dir = repairs_dir(workspace)
    if not r_dir.exists():
        return []

    statuses: set[str] | None = None
    if isinstance(status, str):
        statuses = {status}
    elif isinstance(status, set):
        statuses = status

    result: list[Repair] = []
    for entry in sorted(r_dir.iterdir()):
        if not entry.is_dir():
            continue
        repair_id = entry.name
        try:
            repair = load_repair(workspace, repair_id)
        except Exception:
            continue

        # Filter by status
        if statuses is not None and repair.status not in statuses:
            continue

        # Filter by target_tool
        if target_tool is not None:
            meta_tool = str(repair.metadata.get("target_tool", ""))
            if meta_tool.lower() != target_tool.lower():
                continue

        # Filter by kind (observation_kind)
        if kind is not None:
            meta_kind = str(repair.metadata.get("observation_kind", ""))
            if meta_kind.lower() != kind.lower():
                continue

        # Filter by severity
        if severity is not None:
            meta_sev = str(repair.metadata.get("severity", ""))
            if meta_sev.lower() != severity.lower():
                continue

        result.append(repair)

    # Sort by updated_at descending
    result.sort(
        key=lambda r: str(r.metadata.get("updated_at", "")),
        reverse=True,
    )
    return result


# ---- component operations ----------------------------------------------------


def _get_component_path(repair: Repair, component: str) -> Path:
    """Get the filesystem path for a component."""
    if component not in repair.components:
        raise RepairledgerError(
            code="unknown_component",
            message=f"Unknown component: '{component}'.",
            remediation=[
                f"Known components: {', '.join(sorted(repair.components.keys()))}"
            ],
        )
    return repair.path / repair.components[component].path


def load_component_content(repair: Repair, component: str) -> str:
    """Load the content of a single component."""
    if component not in repair.components:
        raise RepairledgerError(
            code="unknown_component",
            message=f"Unknown component: '{component}'.",
            remediation=[
                f"Known components: {', '.join(sorted(repair.components.keys()))}"
            ],
        )
    comp_path = repair.path / repair.components[component].path
    if not comp_path.exists():
        return ""
    return ledger_io.read_text(comp_path, normalize=True)


def load_component_contents(repair: Repair) -> dict[str, str]:
    """Load all component contents for a repair."""
    result: dict[str, str] = {}
    for key in repair.components:
        result[key] = load_component_content(repair, key)
    return result


def _assert_not_archived(repair: Repair) -> None:
    """Raise if the repair is archived."""
    if repair.status == "archived":
        raise RepairledgerError(
            code="archived",
            message=f"Repair '{repair.repair_id}' is archived and immutable.",
            remediation=["Unarchive is not supported in v1."],
        )


def set_component(
    workspace: Workspace,
    repair: Repair,
    component: str,
    text: str,
    *,
    reason: str | None = None,
) -> Repair:
    """Set a component's content, incrementing version."""
    _assert_not_archived(repair)

    specs = default_component_specs()
    if component not in specs:
        raise RepairledgerError(
            code="unknown_component",
            message=f"Unknown component: '{component}'.",
            remediation=[f"Known components: {', '.join(sorted(specs.keys()))}"],
        )

    comp_path = _get_component_path(repair, component)
    atomic.atomic_write_text(comp_path, text, normalize=True, fsync=False)

    # Update metadata
    new_version = repair.version + 1
    meta = dict(repair.metadata)
    meta["version"] = new_version
    meta["updated_at"] = now_iso()

    # Update component sha256 in metadata
    comps_meta = dict(meta.get("components", {}))
    comp_entry = dict(comps_meta.get(component, {}))
    comp_entry["sha256"] = hashing.sha256_text(text)
    comps_meta[component] = comp_entry
    meta["components"] = comps_meta

    # History
    history = list(meta.get("history", []))
    history.append(
        {
            "version": new_version,
            "status": meta.get("status", "new"),
            "reason": reason or f"Set component '{component}'.",
            "timestamp": now_iso(),
            "changed_components": [component],
        }
    )
    meta["history"] = history

    # Write metadata
    meta_path = repair_metadata_path(repair.path)
    yamlio.write_yaml(meta_path, meta, atomic=True)

    # Write snapshot
    _write_version_snapshot(repair.path, meta, specs, new_version)

    return Repair(
        repair_id=repair.repair_id,
        path=repair.path,
        metadata=meta,
        components=repair.components,
    )


def append_component(
    workspace: Workspace,
    repair: Repair,
    component: str,
    text: str,
    *,
    reason: str | None = None,
) -> Repair:
    """Append to a component's content, incrementing version."""
    _assert_not_archived(repair)

    current = load_component_content(repair, component)
    new_text: str
    if current and not current.endswith("\n"):
        new_text = current + "\n" + text
    else:
        new_text = current + text

    return set_component(
        workspace,
        repair,
        component,
        new_text,
        reason=reason or f"Appended to component '{component}'.",
    )


# ---- status transitions ------------------------------------------------------


def set_repair_status(
    workspace: Workspace,
    repair: Repair,
    new_status: str,
    *,
    reason: str,
) -> Repair:
    """Change the status of a repair, validating transitions."""
    _assert_not_archived(repair)

    current = repair.status

    if new_status not in VALID_STATUSES:
        raise RepairledgerError(
            code="invalid_status",
            message=f"Unknown status: '{new_status}'.",
            remediation=[f"Valid statuses: {', '.join(sorted(VALID_STATUSES))}"],
        )

    allowed = VALID_TRANSITIONS.get(current, set())
    if new_status not in allowed:
        raise RepairledgerError(
            code="invalid_transition",
            message=f"Cannot transition from '{current}' to '{new_status}'.",
            remediation=[
                f"Allowed transitions from '{current}': {', '.join(sorted(allowed))}",
            ],
        )

    new_version = repair.version + 1
    meta = dict(repair.metadata)
    meta["status"] = new_status
    meta["version"] = new_version
    meta["updated_at"] = now_iso()

    history = list(meta.get("history", []))
    history.append(
        {
            "version": new_version,
            "status": new_status,
            "reason": reason,
            "timestamp": now_iso(),
            "changed_components": [],
        }
    )
    meta["history"] = history

    meta_path = repair_metadata_path(repair.path)
    yamlio.write_yaml(meta_path, meta, atomic=True)

    _write_version_snapshot(repair.path, meta, repair.components, new_version)

    return Repair(
        repair_id=repair.repair_id,
        path=repair.path,
        metadata=meta,
        components=repair.components,
    )


# ---- version snapshots -------------------------------------------------------


def _write_version_snapshot(
    repair_dir_path: Path,
    meta: dict[str, Any],
    specs: dict[str, ComponentSpec],
    version: int,
) -> Path:
    """Write a complete post-mutation version snapshot."""
    snap_dir = version_snapshot_dir(repair_dir_path, version)
    snap_dir.mkdir(parents=True, exist_ok=True)

    # Write repair.yaml
    yamlio.write_yaml(snap_dir / "repair.yaml", meta, atomic=True)

    # Write components
    (snap_dir / "components").mkdir(exist_ok=True)
    for _key, cspec in specs.items():
        comp_path = repair_dir_path / cspec.path
        if comp_path.exists():
            text = ledger_io.read_text(comp_path, normalize=True)
            snap_comp = snap_dir / cspec.path
            snap_comp.parent.mkdir(exist_ok=True)
            atomic.atomic_write_text(snap_comp, text, normalize=False, fsync=False)

    return snap_dir


def parse_version(value: str) -> int:
    """Parse a version label like 'v0001' into an integer."""
    if not value.startswith("v"):
        raise ValueError(f"Invalid version label: {value}")
    num_str = value[1:]
    if not num_str.isdigit():
        raise ValueError(f"Invalid version label: {value}")
    return int(num_str)


def list_versions(repair: Repair) -> list[str]:
    """List version labels for a repair, sorted ascending."""
    v_dir = versions_dir(repair.path)
    if not v_dir.exists():
        return []
    entries = [e.name for e in v_dir.iterdir() if e.is_dir() and e.name.startswith("v")]
    entries.sort(key=lambda v: parse_version(v))
    return entries


def diff_versions(
    repair: Repair,
    from_version: str,
    to_version: str,
) -> str:
    """Diff two versions of a repair, returning a text diff."""
    parse_version(from_version)  # validate
    parse_version(to_version)  # validate

    v_dir = versions_dir(repair.path)
    from_dir = v_dir / from_version
    to_dir = v_dir / to_version

    if not from_dir.exists():
        raise RepairledgerError(
            code="version_not_found",
            message=f"Version '{from_version}' not found.",
            remediation=[f"Versions: {', '.join(list_versions(repair))}"],
        )
    if not to_dir.exists():
        raise RepairledgerError(
            code="version_not_found",
            message=f"Version '{to_version}' not found.",
            remediation=[f"Versions: {', '.join(list_versions(repair))}"],
        )

    result: list[str] = []
    result.append(f"--- repair.yaml ({from_version})")
    result.append(f"+++ repair.yaml ({to_version})")

    from_meta_path = from_dir / "repair.yaml"
    to_meta_path = to_dir / "repair.yaml"

    from_meta = yamlio.load_yaml_object(from_meta_path)
    to_meta = yamlio.load_yaml_object(to_meta_path)

    from_lines = _yaml_to_diff_lines(from_meta)
    to_lines = _yaml_to_diff_lines(to_meta)

    diff = difflib.unified_diff(
        from_lines,
        to_lines,
        fromfile=f"repair.yaml ({from_version})",
        tofile=f"repair.yaml ({to_version})",
        lineterm="",
    )
    result.extend(diff)

    # Diff components
    from_comp_dir = from_dir / "components"
    to_comp_dir = to_dir / "components"

    all_comp_keys: set[str] = set()
    if from_comp_dir.exists():
        all_comp_keys.update(
            p.stem for p in from_comp_dir.iterdir() if p.suffix == ".md"
        )
    if to_comp_dir.exists():
        all_comp_keys.update(p.stem for p in to_comp_dir.iterdir() if p.suffix == ".md")

    for _key in sorted(all_comp_keys):
        # Find actual filenames
        from_text = ""
        to_text = ""
        from_path: Path | None = None
        to_path: Path | None = None

        if from_comp_dir.exists():
            for p in from_comp_dir.iterdir():
                if p.stem == _key and p.suffix == ".md":
                    from_text = ledger_io.read_text(p, normalize=True)
                    from_path = p
                    break
        if to_comp_dir.exists():
            for p in to_comp_dir.iterdir():
                if p.stem == _key and p.suffix == ".md":
                    to_text = ledger_io.read_text(p, normalize=True)
                    to_path = p
                    break

        fname = _key
        if from_text != to_text or (from_path is None) != (to_path is None):
            result.append("")
            result.append(f"--- components/{fname}.md ({from_version})")
            result.append(f"+++ components/{fname}.md ({to_version})")
            diff = difflib.unified_diff(
                from_text.splitlines(keepends=True) if from_text else [],
                to_text.splitlines(keepends=True) if to_text else [],
                fromfile=f"components/{fname}.md ({from_version})",
                tofile=f"components/{fname}.md ({to_version})",
                lineterm="",
            )
            result.extend(diff)

    return "\n".join(result)


def _yaml_to_diff_lines(data: dict[str, Any]) -> list[str]:
    """Convert a dict to lines for diffing, sorting by key."""
    import yaml

    lines = yaml.dump(data, default_flow_style=False, sort_keys=True).splitlines(
        keepends=True
    )
    return [line.rstrip("\n") for line in lines]


# ---- validation --------------------------------------------------------------


def validate_repair(
    repair: Repair,
    *,
    for_observed: bool = False,
) -> list[str]:
    """Validate a repair, returning a list of remediation strings.

    When for_observed is True, run full guardrails for observed status.
    Returns empty list if valid.
    """
    from repairledger.guardrails import validate_observed_contents

    issues: list[str] = []

    if for_observed:
        # Check required fields
        meta = repair.metadata
        if not meta.get("target_tool"):
            issues.append("target_tool is required but is empty.")
        if not meta.get("observation_kind"):
            issues.append("observation_kind is required but is empty.")
        elif meta["observation_kind"] not in VALID_OBSERVATION_KINDS:
            issues.append(
                f"Unknown observation_kind: '{meta['observation_kind']}'. "
                f"Valid: {', '.join(sorted(VALID_OBSERVATION_KINDS))}."
            )
        if not meta.get("severity"):
            issues.append("severity is required but is empty.")
        elif meta["severity"] not in VALID_SEVERITIES:
            issues.append(
                f"Unknown severity: '{meta['severity']}'. "
                f"Valid: {', '.join(sorted(VALID_SEVERITIES))}."
            )

        # Check components
        contents = load_component_contents(repair)
        guardrails_issues = validate_observed_contents(contents, meta)
        issues.extend(guardrails_issues)

    return issues


# ---- apply mutations ---------------------------------------------------------


def apply_repair_mutations(
    workspace: Workspace,
    repair: Repair,
    *,
    status: str | None = None,
    component_texts: dict[str, str] | None = None,
    reason: str | None = None,
) -> Repair:
    """Apply multiple mutations to a repair in sequence.

    Increments version once if any mutation is applied.
    """
    _assert_not_archived(repair)

    current = repair

    if component_texts:
        for key, text in component_texts.items():
            current = set_component(
                workspace,
                current,
                key,
                text,
                reason=reason or f"Set component '{key}'.",
            )

    if status is not None:
        rsn = reason or f"Changed status to '{status}'."
        current = set_repair_status(workspace, current, status, reason=rsn)

    return current


# ---- repair to dict ----------------------------------------------------------


def repair_to_dict(repair: Repair, *, ledger_code: str) -> dict[str, Any]:
    """Convert a repair to a dict, including derived refs and component contents."""
    result: dict[str, Any] = dict(repair.metadata)
    result["global_ref"] = repair_global_ref(repair.repair_id, ledger_code=ledger_code)
    result["file_ref"] = repair_file_ref(repair.repair_id, ledger_code=ledger_code)
    result["component_contents"] = load_component_contents(repair)
    return result


# ---- reporting helpers -------------------------------------------------------


def repair_status_counts(workspace: Workspace) -> dict[str, int]:
    """Return counts of repairs by status."""
    counts: dict[str, int] = {s: 0 for s in VALID_STATUSES}
    r_dir = repairs_dir(workspace)
    if not r_dir.exists():
        return counts
    for entry in r_dir.iterdir():
        if not entry.is_dir():
            continue
        try:
            meta = yamlio.load_yaml_object(entry / "repair.yaml")
            status = str(meta.get("status", ""))
            if status in counts:
                counts[status] += 1
        except Exception:
            continue
    return counts


# ---- doctor ------------------------------------------------------------------


def doctor(workspace: Workspace) -> dict[str, Any]:
    """Run diagnostics on a workspace.

    Returns a dict with 'ok' and 'issues' keys.
    """
    issues: list[str] = []

    if not workspace.config_path.exists():
        issues.append(f"Config file not found: {workspace.config_path}")

    if not workspace.repairledger_dir.exists():
        issues.append(f"Storage directory not found: {workspace.repairledger_dir}")
    elif _non_empty_data_entries(workspace.repairledger_dir):
        # Only check storage.yaml when the directory already has content.
        pass

    if not workspace.storage_path.exists():
        issues.append(f"Storage file not found: {workspace.storage_path}")
    else:
        try:
            yamlio.load_yaml_object(workspace.storage_path)
        except Exception as e:
            issues.append(f"Cannot read storage.yaml: {e}")

    # Check repairs
    r_dir = repairs_dir(workspace)
    if r_dir.exists():
        for entry in sorted(r_dir.iterdir()):
            if not entry.is_dir():
                continue
            meta_path = entry / "repair.yaml"
            if not meta_path.exists():
                issues.append(f"Missing repair.yaml in {entry.name}")

    return {"ok": len(issues) == 0, "issues": issues}


# ---- collect inventory -------------------------------------------------------


def collect_inventory(workspace: Workspace) -> dict[str, Any]:
    """Collect an inventory of workspace contents."""
    r_dir = repairs_dir(workspace)
    repairs_list: list[dict[str, Any]] = []
    if r_dir.exists():
        for entry in sorted(r_dir.iterdir()):
            if not entry.is_dir():
                continue
            try:
                meta = yamlio.load_yaml_object(entry / "repair.yaml")
                repairs_list.append(
                    {
                        "id": meta.get("id"),
                        "title": meta.get("title"),
                        "status": meta.get("status"),
                        "version": meta.get("version"),
                        "observation_kind": meta.get("observation_kind"),
                        "severity": meta.get("severity"),
                    }
                )
            except Exception:
                pass

    return {
        "config_path": str(workspace.config_path),
        "data_path": str(workspace.repairledger_dir),
        "storage_path": str(workspace.storage_path),
        "repair_count": len(repairs_list),
        "repairs": repairs_list,
    }


# ---- next action -------------------------------------------------------------


def compute_next_action(
    workspace: Workspace,
    repair_id: str | None = None,
) -> dict[str, Any]:
    """Compute the next recommended action for an agent.

    Read-only: never creates files. Uses ``workspace.config_path`` and
    ``workspace.storage_path`` directly to detect missing or initialized state.
    """
    if not workspace.config_path.exists():
        return {
            "repair_id": None,
            "next_item": "init",
            "component": None,
            "reason": "No Repairledger config exists. Run 'repairledger init'.",
            "next_command": "repairledger init",
        }

    if not workspace.storage_path.exists():
        return {
            "repair_id": None,
            "next_item": "doctor",
            "component": None,
            "reason": "Global config exists but storage.yaml is missing.",
            "next_command": "repairledger doctor",
        }

    r_dir = repairs_dir(workspace)
    if not r_dir.exists() or not any(r_dir.iterdir()):
        return {
            "repair_id": None,
            "next_item": "create_repair",
            "component": None,
            "reason": "No repairs exist. Log an observation with 'repairledger log'.",
            "next_command": "repairledger log --title ... --target-tool ...",
        }

    # Resolve repair
    try:
        rid = resolve_repair_id(workspace, repair_id)
    except RepairledgerError:
        # Multiple repairs, no active
        all_repairs = list_repairs(workspace)
        if len(all_repairs) > 1:
            return {
                "repair_id": None,
                "next_item": "specify_repair",
                "component": None,
                "reason": "Multiple repairs exist but no active repair is set.",
                "next_command": "repairledger repair activate REPAIR_ID",
            }
        return {
            "repair_id": None,
            "next_item": "create_repair",
            "component": None,
            "reason": "No active repair. Create one with 'repairledger log'.",
            "next_command": "repairledger log --title ... --target-tool ...",
        }

    repair = load_repair(workspace, rid)

    # Check status
    if repair.status in ("fixed", "wont_fix", "invalid", "archived"):
        return {
            "repair_id": rid,
            "next_item": "report_ready",
            "component": None,
            "reason": f"Repair is {repair.status}. Consider exporting the report.",
            "next_command": "repairledger report export",
        }

    # Check for missing required components
    contents = load_component_contents(repair)
    if repair.status == "new":
        for key, cspec in repair.components.items():
            if cspec.required and not contents.get(key, "").strip():
                return {
                    "repair_id": rid,
                    "next_item": "fill_component",
                    "component": key,
                    "reason": f"Required component '{key}' is empty.",
                    "next_command": "repairledger repair component set"
                    f" {key} --stdin --repair {rid}",
                }

    # Check guardrails if trying to reach observed
    if repair.status in ("new",):
        return {
            "repair_id": rid,
            "next_item": "mark_observed",
            "component": None,
            "reason": "Required components are filled. Set status to 'observed'.",
            "next_command": f"repairledger repair status {rid} observed --reason '...'",
        }

    if repair.status == "observed":
        # Check if built
        latest = latest_rendered_path(repair.path)
        if not latest.exists():
            return {
                "repair_id": rid,
                "next_item": "build_repair",
                "component": None,
                "reason": "Repair is observed but not yet built.",
                "next_command": f"repairledger repair build --repair {rid}",
            }
        return {
            "repair_id": rid,
            "next_item": "report_ready",
            "component": None,
            "reason": "Repair is ready for report export.",
            "next_command": "repairledger report export",
        }

    return {
        "repair_id": rid,
        "next_item": "handoff_ready",
        "component": None,
        "reason": "All actions complete. Export the aggregate report.",
        "next_command": "repairledger report export",
    }


# ---- multi-repair mutation guard --------------------------------------------


def require_explicit_repair(
    workspace: Workspace,
    *,
    repair_id: str | None,
    command: str,
) -> str:
    """Resolve a repair ID and reject ambiguous mutations when multiple repairs exist.

    A global ``active_repair_id`` is a convenience for read-only navigation
    and the single-repair case. Mutating commands that pass ``repair_id=None``
    while more than one repair exists must be rejected with
    ``ambiguous_repair`` to prevent one agent from mutating another agent's
    repair.
    """
    if repair_id is not None:
        return normalize_repair_selector(repair_id, ledger_code=workspace.ledger_code)

    if not workspace.storage_path.exists():
        # Fall through to the standard error envelope.
        return resolve_repair_id(workspace, None)

    try:
        data = load_storage_data(workspace)
        all_repairs = list_repairs(workspace)
    except RepairledgerError:
        return resolve_repair_id(workspace, None)

    if len(all_repairs) <= 1:
        return resolve_repair_id(workspace, None)

    active = data.get("active_repair_id")
    raise RepairledgerError(
        code="ambiguous_repair",
        message=(
            f"{command} requires an explicit --repair REPAIR_ID when multiple repairs exist "
            f"(active repair '{active}' is advisory only)."
        ),
        remediation=[
            "Pass --repair REPAIR_ID to disambiguate the target repair.",
            "Use 'repairledger repair list' to inspect available repairs.",
        ],
    )
