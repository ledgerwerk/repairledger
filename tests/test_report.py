"""Tests for aggregate report generation."""

from __future__ import annotations

import os
from pathlib import Path

from repairledger.report import (
    export_report,
    select_repairs,
)
from repairledger.storage import (
    create_repair,
    initialize_project,
    set_repair_status,
)


class TestReport:
    def _create_observed_repair(
        self, ws, title: str, target_tool: str, severity: str, texts: dict[str, str]
    ) -> None:
        create_repair(
            ws,
            title=title,
            target_tool=target_tool,
            observation_kind="tool_failure",
            severity=severity,
            component_texts=texts,
            status="observed",
        )

    def test_report_export_writes_file(
        self, tmp_path: Path, sample_component_texts: dict[str, str]
    ) -> None:
        """Report export writes WORKSPACE_ROOT/repairledger-report.md."""
        original = Path.cwd()
        os.chdir(tmp_path)
        try:
            ws = initialize_project(project_name="test-project")
            self._create_observed_repair(
                ws, "Test repair", "test-tool", "high", sample_component_texts
            )

            result = export_report(ws)
            report_path = tmp_path / "repairledger-report.md"
            assert report_path.exists()
            assert result["path"] == str(report_path)
        finally:
            os.chdir(original)

    def test_report_filters_by_tool(
        self, tmp_path: Path, sample_component_texts: dict[str, str]
    ) -> None:
        """Report filters by target tool when supplied."""
        original = Path.cwd()
        os.chdir(tmp_path)
        try:
            ws = initialize_project(project_name="test-project")
            self._create_observed_repair(
                ws, "Tool A issue", "tool-a", "high", sample_component_texts
            )
            self._create_observed_repair(
                ws, "Tool B issue", "tool-b", "medium", sample_component_texts
            )

            repairs = select_repairs(ws, target_tool="tool-a")
            assert len(repairs) == 1
            assert repairs[0].metadata["target_tool"] == "tool-a"
        finally:
            os.chdir(original)

    def test_report_excludes_fixed_by_default(
        self, tmp_path: Path, sample_component_texts: dict[str, str]
    ) -> None:
        """Report excludes fixed, wont_fix, invalid, and archived by default."""
        original = Path.cwd()
        os.chdir(tmp_path)
        try:
            ws = initialize_project(project_name="test-project")

            create_repair(
                ws,
                title="Observed",
                target_tool="tool",
                observation_kind="tool_failure",
                severity="high",
                component_texts=sample_component_texts,
                status="observed",
            )

            r2 = create_repair(
                ws,
                title="Fixed",
                target_tool="tool",
                observation_kind="tool_failure",
                severity="high",
                component_texts=sample_component_texts,
            )
            r2 = set_repair_status(ws, r2, "observed", reason="Test observed.")
            r2 = set_repair_status(ws, r2, "fixed", reason="Fixed in v2.")

            repairs = select_repairs(ws)
            assert len(repairs) == 1
            assert repairs[0].repair_id == "repair-0001"
        finally:
            os.chdir(original)

    def test_report_sorts_by_severity(
        self, tmp_path: Path, sample_component_texts: dict[str, str]
    ) -> None:
        """Report sorts by severity and updated time."""
        original = Path.cwd()
        os.chdir(tmp_path)
        try:
            ws = initialize_project(project_name="test-project")

            self._create_observed_repair(
                ws, "Low issue", "tool", "low", sample_component_texts
            )
            self._create_observed_repair(
                ws, "Critical issue", "tool", "critical", sample_component_texts
            )

            repairs = select_repairs(ws)
            assert len(repairs) == 2
            assert repairs[0].metadata["severity"] == "critical"
        finally:
            os.chdir(original)

    def test_report_export_no_tool(
        self, tmp_path: Path, sample_component_texts: dict[str, str]
    ) -> None:
        """Report export works without --target-tool."""
        original = Path.cwd()
        os.chdir(tmp_path)
        try:
            ws = initialize_project(project_name="test-project")
            self._create_observed_repair(
                ws, "Test", "tool", "high", sample_component_texts
            )

            export_report(ws)
            report_path = tmp_path / "repairledger-report.md"
            assert report_path.exists()

            # Verify content includes reproduction and suggested fix
            content = report_path.read_text()
            assert "Reproduction" in content or "reproduction" in content.lower()
            assert "suggested_fix" in content or "suggested" in content.lower()
        finally:
            os.chdir(original)
