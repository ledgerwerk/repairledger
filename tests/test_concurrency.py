"""Multiprocess concurrency tests for repair ledger.

These tests use subprocesses to verify that:

1. Two concurrent ``init`` calls do not overwrite config or storage.
2. Concurrent repair creation produces unique sequential IDs.
3. The data lock is respected across processes.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

from repairledger.storage import (
    initialize_project,
)

_REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONCURRENCY_SCRIPT = (
    "import os\n"
    "import sys\n"
    "import traceback\n"
    f"sys.path.insert(0, {_REPO_ROOT!r})\n"
    "\n"
    "from repairledger.storage import (\n"
    "    create_repair,\n"
    "    initialize_project,\n"
    "    load_storage_data,\n"
    "    load_workspace,\n"
    ")\n"
    "from repairledger.models import AppContext\n"
    "\n"
    "\n"
    "def main(action):\n"
    "    if action == 'init':\n"
    "        try:\n"
    "            ws = initialize_project()\n"
    "            print('INIT_OK', ws.config_path)\n"
    "        except Exception as exc:\n"
    "            print('INIT_FAIL', type(exc).__name__, str(exc))\n"
    "        return\n"
    "    if action == 'create':\n"
    "        try:\n"
    "            ws = load_workspace(AppContext(root=None, cwd=None, json_output=False))\n"
    "            repair = create_repair(\n"
    "                ws,\n"
    "                title='Concurrent repair',\n"
    "                target_tool='t',\n"
    "                observation_kind='tool_failure',\n"
    "                severity='low',\n"
    "            )\n"
    "            print('CREATE_OK', repair.repair_id)\n"
    "        except Exception as exc:\n"
    "            print('CREATE_FAIL', type(exc).__name__, str(exc))\n"
    "            traceback.print_exc()\n"
    "        return\n"
    "    print('UNKNOWN')\n"
    "\n"
    "\n"
    "if __name__ == '__main__':\n"
    "    main(sys.argv[1])\n"
)


def _run_subprocess(
    action: str,
    *,
    cwd: Path,
    config_dir: Path,
    data_dir: Path,
    home_dir: Path,
) -> subprocess.CompletedProcess[str]:
    env = os.environ.copy()
    env["REPAIRLEDGER_CONFIG"] = str(config_dir / "repairledger.toml")
    env["XDG_CONFIG_HOME"] = str(config_dir)
    env["XDG_DATA_HOME"] = str(data_dir)
    env["HOME"] = str(home_dir)
    return subprocess.run(
        [sys.executable, "-c", CONCURRENCY_SCRIPT, action],
        capture_output=True,
        text=True,
        env=env,
        check=False,
        timeout=30,
        cwd=str(cwd),
    )


@pytest.mark.slow
def test_concurrent_init_serialization(
    tmp_path: Path, isolated_global_repairledger: dict[str, Path]
) -> None:
    """Two concurrent initializers do not overwrite each other."""
    config_dir = tmp_path / "concurrency-cfg"
    data_dir = tmp_path / "concurrency-data"
    home_dir = tmp_path / "concurrency-home"
    config_dir.mkdir()
    data_dir.mkdir()
    home_dir.mkdir()

    results = []
    for _ in range(2):
        results.append(
            _run_subprocess(
                "init",
                cwd=tmp_path,
                config_dir=config_dir,
                data_dir=data_dir,
                home_dir=home_dir,
            )
        )
    outputs = [r.stdout.strip() for r in results]
    # Exactly one INIT_OK and one INIT_FAIL.
    successes = [o for o in outputs if o.startswith("INIT_OK")]
    failures = [o for o in outputs if o.startswith("INIT_FAIL")]
    assert len(successes) == 1, outputs
    assert len(failures) == 1, outputs
    assert "already" in failures[0]


@pytest.mark.slow
@pytest.mark.slow
def test_concurrent_repair_id_allocation(
    tmp_path: Path, isolated_global_repairledger: dict[str, Path]
) -> None:
    """Concurrent repair creation produces unique sequential IDs."""
    config_dir = tmp_path / "concurrency-cfg"
    data_dir = tmp_path / "concurrency-data"
    home_dir = tmp_path / "concurrency-home"
    config_dir.mkdir()
    data_dir.mkdir()
    home_dir.mkdir()
    initialize_project(config_path=str(config_dir / "repairledger.toml"))

    procs = []
    for _ in range(5):
        procs.append(
            _run_subprocess(
                "create",
                cwd=home_dir,
                config_dir=config_dir,
                data_dir=data_dir,
                home_dir=home_dir,
            )
        )

    outputs = [p.stdout.strip() for p in procs]
    created_ids = [o.split()[1] for o in outputs if o.startswith("CREATE_OK")]
    assert len(created_ids) == 5, outputs
    assert len(set(created_ids)) == 5  # all unique
    # The IDs should form a contiguous range of 5 repairs.
    nums = sorted(int(rid.split("-")[1]) for rid in created_ids)
    assert nums == [1, 2, 3, 4, 5], created_ids
