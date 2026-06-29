"""Aggregate repair report generation."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from ledgercore.frontmatter import render_front_matter_text

from repairledger.constants import (
    DEFAULT_REPORT_STATUSES,
    DEFAULT_REPORTS_DIRNAME,
    REPAIRLEDGER_REPORT_SCHEMA,
)
from repairledger.identity import repair_global_ref
from repairledger.models import Repair, Workspace
from repairledger.storage import (
    exports_dir,
    latest_rendered_path,
    list_repairs,
    load_component_contents,
    now_iso,
)

SEVERITY_ORDER = {"critical": 0, "high": 1, "medium": 2, "low": 3, "info": 4}
STATUS_ORDER = {
    "observed": 0,
    "triaged": 1,
    "new": 2,
    "fixed": 3,
    "wont_fix": 4,
    "invalid": 5,
    "archived": 6,
}


def select_repairs(
    workspace: Any,
    *,
    target_tool: str | None = None,
    target_project: str | None = None,
    statuses: set[str] | None = None,
    include_archived: bool = False,
) -> list[Repair]:
    """Select repairs matching filters, sorted by severity/status/updated_at."""
    if statuses is None:
        statuses = DEFAULT_REPORT_STATUSES
    if not include_archived:
        statuses = statuses - {"archived"}

    repairs = list_repairs(workspace)

    filtered = []
    for r in repairs:
        if r.status not in statuses:
            continue
        if target_tool is not None:
            meta_tool = str(r.metadata.get("target_tool", ""))
            if meta_tool.lower() != target_tool.lower():
                continue
        if target_project is not None:
            meta_proj = str(r.metadata.get("target_project", ""))
            if meta_proj.lower() != target_project.lower():
                continue
        filtered.append(r)

    # Sort: severity ASC, status ASC, updated_at DESC
    filtered.sort(
        key=lambda r: (
            SEVERITY_ORDER.get(str(r.metadata.get("severity", "info")), 99),
            STATUS_ORDER.get(r.status, 99),
            str(r.metadata.get("updated_at", "") or ""),
        ),
    )
    # Reverse the third key (updated_at)
    # We need to group by severity and status, then reverse within groups
    # Simpler approach: sort by all three but negate timestamp using a helper
    # Actually let's just use a simple post-sort grouping approach
    from itertools import groupby

    result: list[Repair] = []
    filtered.sort(
        key=lambda r: (
            SEVERITY_ORDER.get(str(r.metadata.get("severity", "info")), 99),
            STATUS_ORDER.get(r.status, 99),
        ),
    )
    # Within each equal-key group, sort by updated_at descending
    for (_sev, _st), group in groupby(
        filtered,
        key=lambda r: (
            SEVERITY_ORDER.get(str(r.metadata.get("severity", "info")), 99),
            STATUS_ORDER.get(r.status, 99),
        ),
    ):
        group_list = list(group)
        group_list.sort(
            key=lambda r: str(r.metadata.get("updated_at", "") or ""),
            reverse=True,
        )
        result.extend(group_list)

    return result


def render_report_markdown(
    workspace: Any,
    repairs: list[Repair],
    *,
    target_tool: str | None = None,
    target_project: str | None = None,
    generated_at: str | None = None,
) -> str:
    """Render an aggregate report as Markdown."""
    ts = generated_at or now_iso()

    # Counts
    severity_counts: dict[str, int] = {}
    kind_counts: dict[str, int] = {}
    statuses_included: set[str] = set()
    for r in repairs:
        sev = str(r.metadata.get("severity", "unknown"))
        severity_counts[sev] = severity_counts.get(sev, 0) + 1
        kind = str(r.metadata.get("observation_kind", "unknown"))
        kind_counts[kind] = kind_counts.get(kind, 0) + 1
        statuses_included.add(r.status)

    body_parts: list[str] = []
    body_parts.append("# Repairledger Report")
    body_parts.append("")
    body_parts.append(f"- **Generated:** {ts}")
    body_parts.append(f"- **Repair count:** {len(repairs)}")
    body_parts.append(f"- **Statuses:** {', '.join(sorted(statuses_included))}")
    if target_tool:
        body_parts.append(f"- **Filtered by tool:** {target_tool}")
    if target_project:
        body_parts.append(f"- **Filtered by project:** {target_project}")
    body_parts.append("")

    # Severity counts
    body_parts.append("## Severity distribution")
    body_parts.append("")
    for sev in ("critical", "high", "medium", "low", "info"):
        count = severity_counts.get(sev, 0)
        if count:
            body_parts.append(f"- **{sev}:** {count}")
    body_parts.append("")

    # Kind counts
    body_parts.append("## Observation kind distribution")
    body_parts.append("")
    for kind in sorted(kind_counts.keys()):
        body_parts.append(f"- **{kind}:** {kind_counts[kind]}")
    body_parts.append("")

    # Individual repairs
    body_parts.append("## Repair observations")
    body_parts.append("")

    for i, repair in enumerate(repairs, 1):
        meta = repair.metadata
        contents = load_component_contents(repair)
        ledger_code = workspace.ledger_code

        body_parts.append(f"### {i}. {meta.get('title', 'Untitled')}")
        body_parts.append("")
        body_parts.append(
            f"- **ID:** {repair.repair_id} "
            f"({repair_global_ref(repair.repair_id, ledger_code=ledger_code)})"
        )
        body_parts.append(f"- **Status:** {repair.status}")
        body_parts.append(f"- **Severity:** {meta.get('severity', '')}")
        body_parts.append(f"- **Observation kind:** {meta.get('observation_kind', '')}")
        body_parts.append(f"- **Target tool:** {meta.get('target_tool', '')}")
        if meta.get("target_project"):
            body_parts.append(f"- **Target project:** {meta['target_project']}")
        body_parts.append(f"- **Version:** {repair.version}")

        # Rendered artifact path
        l_path = latest_rendered_path(repair.path)
        if l_path.exists():
            body_parts.append(f"- **Rendered artifact:** {l_path}")
        body_parts.append("")

        # Summary
        body_parts.append("**Summary:**")
        body_parts.append("")
        summary = contents.get("summary", "").strip()
        if summary:
            body_parts.append(summary)
        else:
            body_parts.append("*Not provided*")
        body_parts.append("")

        # Tool call / command
        tool_call = contents.get("tool_call", "").strip()
        if tool_call:
            body_parts.append("**Tool call / command:**")
            body_parts.append("")
            body_parts.append(f"```\n{tool_call}\n```")
            body_parts.append("")

        # Expected vs actual
        expected = contents.get("expected_behavior", "").strip()
        actual = contents.get("actual_behavior", "").strip()
        if expected:
            body_parts.append("**Expected behavior:**")
            body_parts.append("")
            body_parts.append(expected)
            body_parts.append("")
        if actual:
            body_parts.append("**Actual behavior:**")
            body_parts.append("")
            body_parts.append(actual)
            body_parts.append("")

        # Reproduction
        reproduction = contents.get("reproduction", "").strip()
        if reproduction:
            body_parts.append("**Reproduction:**")
            body_parts.append("")
            body_parts.append(reproduction)
            body_parts.append("")

        # Workaround
        workaround = contents.get("workaround", "").strip()
        if workaround:
            body_parts.append("**Workaround:**")
            body_parts.append("")
            body_parts.append(workaround)
            body_parts.append("")

        # Suggested fix
        suggested_fix = contents.get("suggested_fix", "").strip()
        if suggested_fix:
            body_parts.append("**Suggested fix:**")
            body_parts.append("")
            body_parts.append(suggested_fix)
            body_parts.append("")

        # Validation
        validation = contents.get("validation", "").strip()
        if validation:
            body_parts.append("**Validation plan:**")
            body_parts.append("")
            body_parts.append(validation)
            body_parts.append("")

        # Separator
        if i < len(repairs):
            body_parts.append("---")
            body_parts.append("")

    # Front matter
    front_matter: dict[str, object] = {
        "repairledger_schema": REPAIRLEDGER_REPORT_SCHEMA,
        "generated_at": ts,
        "repair_count": len(repairs),
        "status_filter": sorted(statuses_included) if statuses_included else None,
    }

    key_order = (
        "repairledger_schema",
        "generated_at",
        "repair_count",
        "status_filter",
    )

    body = "\n".join(body_parts)

    return render_front_matter_text(
        front_matter,
        body,
        key_order=key_order,
    )
def _report_default_path(workspace: Workspace) -> Path:
    """Return the default report path in the storage directory."""
    return workspace.repairledger_dir / DEFAULT_REPORTS_DIRNAME / "repairledger-report.md"


def build_report(
    workspace: Any,
    *,
    target_tool: str | None = None,
    target_project: str | None = None,
    statuses: set[str] | None = None,
    out: Path | None = None,
    print_report: bool = False,
) -> dict[str, Any]:
    """Build and optionally write a report to storage."""
    repairs = select_repairs(
        workspace,
        target_tool=target_tool,
        target_project=target_project,
        statuses=statuses,
    )
    rendered = render_report_markdown(
        workspace,
        repairs,
        target_tool=target_tool,
        target_project=target_project,
    )

    if out is not None:
        out_path = Path(out)
    else:
        out_path = _report_default_path(workspace)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(rendered)

    result: dict[str, Any] = {
        "path": str(out_path.resolve()),
        "repair_count": len(repairs),
        "rendered": rendered,
    }

    if print_report:
        print(rendered)

    return result


def export_report(
    workspace: Any,
    *,
    target_tool: str | None = None,
    target_project: str | None = None,
    statuses: set[str] | None = None,
    out: Path | None = None,
) -> dict[str, Any]:
    """Export a report to the global data path's exports directory.

    Default output: ``<data path>/exports/repairledger-report.md``. Pass
    ``--out`` to override the destination. The parent directory is created
    if missing.
    """
    repairs = select_repairs(
        workspace,
        target_tool=target_tool,
        target_project=target_project,
        statuses=statuses,
    )
    rendered = render_report_markdown(
        workspace,
        repairs,
        target_tool=target_tool,
        target_project=target_project,
    )

    if out is not None:
        out_path = Path(out)
    else:
        out_path = exports_dir(workspace) / "repairledger-report.md"

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(rendered)

    return {
        "path": str(out_path.resolve()),
        "repair_count": len(repairs),
        "rendered": rendered,
    }
