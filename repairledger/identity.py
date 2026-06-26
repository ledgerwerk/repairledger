from __future__ import annotations

from typing import Any

DEFAULT_LEDGER_CODE = "rl"
DEFAULT_LEDGER_NAME = "repairledger"
RECORD_KIND = "repair"


def format_repair_id(number: int) -> str:
    """Format a repair number as a local ID string.

    >>> format_repair_id(1)
    'repair-0001'
    """
    return f"repair-{number:04d}"


def parse_repair_number(repair_id: str) -> int:
    """Parse a local repair ID and return the numeric part.

    >>> parse_repair_number('repair-0001')
    1
    """
    if not repair_id.startswith("repair-"):
        raise ValueError(f"Invalid repair ID: {repair_id}")
    num_str = repair_id[len("repair-") :]
    if not num_str.isdigit():
        raise ValueError(f"Invalid repair ID numeric part: {repair_id}")
    return int(num_str)


def ledger_code_from_config(config: dict[str, Any]) -> str:
    """Extract the ledger code from the config."""
    ledger = config.get("ledger", {})
    if isinstance(ledger, dict):
        return str(ledger.get("code", DEFAULT_LEDGER_CODE))
    return DEFAULT_LEDGER_CODE


def ledger_name_from_config(config: dict[str, Any]) -> str:
    """Extract the ledger name from the config."""
    ledger = config.get("ledger", {})
    if isinstance(ledger, dict):
        return str(ledger.get("name", DEFAULT_LEDGER_NAME))
    return DEFAULT_LEDGER_NAME


def repair_global_ref(repair_id: str, *, ledger_code: str) -> str:
    """Format a global ref for a repair, e.g. 'rl:repair-0001'."""
    return f"{ledger_code}:{repair_id}"


def repair_file_ref(repair_id: str, *, ledger_code: str) -> str:
    """Format a file-safe ref for a repair, e.g. 'rl-repair-0001'."""
    return f"{ledger_code}-{repair_id}"


def normalize_repair_selector(value: str, *, ledger_code: str) -> str:
    """Normalize any selector to a local repair ID.

    Accepts:
      - local: repair-0001
      - global: rl:repair-0001
      - file: rl-repair-0001
      - uppercase: RL-REPAIR-0001
    """
    from ledgercore.refs import parse_resource_ref

    try:
        ref = parse_resource_ref(
            value,
            default_ledger=ledger_code,
            width=4,
            allow_file_alias=True,
            allow_legacy_alias=True,
            allowed_ledgers={ledger_code},
            allowed_kinds={"repair"},
        )
        return ref.local_id
    except Exception:
        raise ValueError(f"Cannot parse repair selector: {value}") from None
