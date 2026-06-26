"""Tests for repair reference selectors."""

from __future__ import annotations

import pytest

from repairledger.errors import RepairledgerError
from repairledger.identity import (
    format_repair_id,
    normalize_repair_selector,
    parse_repair_number,
)


class TestRepairRefs:
    def test_local_id_resolves(self) -> None:
        """Local ID resolves correctly."""
        result = normalize_repair_selector("repair-0001", ledger_code="rl")
        assert result == "repair-0001"

    def test_global_ref_resolves(self) -> None:
        """Global ref resolves correctly."""
        result = normalize_repair_selector("rl:repair-0001", ledger_code="rl")
        assert result == "repair-0001"

    def test_file_alias_resolves(self) -> None:
        """File alias resolves correctly."""
        result = normalize_repair_selector("rl-repair-0001", ledger_code="rl")
        assert result == "repair-0001"

    def test_uppercase_accepted(self) -> None:
        """Uppercase aliases accepted only as input compatibility."""
        result = normalize_repair_selector("RL-REPAIR-0001", ledger_code="rl")
        assert result == "repair-0001"

    def test_foreign_ref_rejected(self) -> None:
        """Foreign refs are rejected."""
        with pytest.raises((ValueError, RepairledgerError)):
            normalize_repair_selector("other:repair-0001", ledger_code="rl")

    def test_format_repair_id(self) -> None:
        assert format_repair_id(1) == "repair-0001"
        assert format_repair_id(42) == "repair-0042"
        assert format_repair_id(9999) == "repair-9999"

    def test_parse_repair_number(self) -> None:
        assert parse_repair_number("repair-0001") == 1
        assert parse_repair_number("repair-0042") == 42

    def test_parse_repair_number_invalid(self) -> None:
        with pytest.raises(ValueError):
            parse_repair_number("invalid")
