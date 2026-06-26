from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal, cast

RepairStatus = Literal[
    "new",
    "observed",
    "triaged",
    "fixed",
    "wont_fix",
    "invalid",
    "archived",
]


@dataclass
class AppContext:
    root: Path | None
    cwd: Path | None
    json_output: bool


@dataclass
class Workspace:
    root: Path
    config_path: Path
    repairledger_dir: Path
    storage_path: Path
    config: dict[str, Any]

    @property
    def ledger_code(self) -> str:
        from repairledger.identity import ledger_code_from_config

        return ledger_code_from_config(self.config)


@dataclass
class ComponentSpec:
    key: str
    path: str
    title: str
    order: int
    required: bool
    sha256: str | None = None


@dataclass
class Repair:
    repair_id: str
    path: Path
    metadata: dict[str, Any]
    components: dict[str, ComponentSpec] = field(default_factory=dict)

    @property
    def title(self) -> str:
        return str(self.metadata.get("title") or "")

    @property
    def status(self) -> RepairStatus:
        value = self.metadata.get("status", "new")
        if not isinstance(value, str):
            return "new"
        return cast(RepairStatus, value)

    @property
    def version(self) -> int:
        return int(self.metadata.get("version", 0))
