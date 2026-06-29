"""Typer CLI for Repairledger."""

from __future__ import annotations

import json as json_module
import os
import sys
from pathlib import Path
from typing import Any

import typer

from repairledger import __version__
from repairledger.bundle import (
    apply_structured_repair_bundle,
    load_bundle,
    validate_structured_repair_bundle,
)
from repairledger.constants import (
    DEFAULT_REPORT_STATUSES,
    VALID_OBSERVATION_KINDS,
    VALID_SEVERITIES,
)
from repairledger.errors import RepairledgerError
from repairledger.identity import repair_file_ref, repair_global_ref
from repairledger.models import AppContext
from repairledger.render import build_repair as render_build_repair
from repairledger.render import export_repair as render_export_repair
from repairledger.report import build_report, export_report
from repairledger.storage import (
    activate_repair,
    append_component,
    collect_inventory,
    compute_next_action,
    create_repair,
    diff_versions,
    doctor,
    get_active_repair_id,
    initialize_project,
    list_repairs,
    list_versions,
    load_component_content,
    load_component_contents,
    load_repair,
    load_workspace,
    repair_status_counts,
    require_explicit_repair,
    resolve_repair_id,
    set_component,
    set_repair_status,
    validate_repair,
)

app = typer.Typer(
    help="Structured versioned repair observations for agent-discovered tool failures.",
    no_args_is_help=True,
)
repair_app = typer.Typer(help="Repair observation commands")
component_app = typer.Typer(help="Repair component commands")
report_app = typer.Typer(help="Aggregate repair report commands")
repair_app.add_typer(component_app, name="component")
app.add_typer(repair_app, name="repair")
app.add_typer(report_app, name="report")

# ---- Global state ------------------------------------------------------------
_global_json: bool = False
_global_root: str | None = None
_global_cwd: str | None = None


def _app_ctx() -> AppContext:
    return AppContext(
        root=Path(_global_root) if _global_root else None,
        cwd=Path(_global_cwd) if _global_cwd else None,
        json_output=_global_json,
    )


def _json_result(command: str, result: dict[str, Any]) -> str:
    return json_module.dumps(
        {"ok": True, "command": command, "result": result, "events": []},
        indent=2,
    )


def _json_error(command: str, error: RepairledgerError) -> str:
    return json_module.dumps(
        {
            "ok": False,
            "command": command,
            "error": error.to_dict(),
        },
        indent=2,
    )


def _handle_result(command: str, result: dict[str, Any]) -> None:
    """Print result in JSON or human format."""
    if _global_json:
        print(_json_result(command, result))
    else:
        for key, value in result.items():
            if value is not None and value != "":
                print(f"{key}: {value}")


def _handle_error(command: str, error: RepairledgerError) -> None:
    """Handle an error in JSON or human format and exit."""
    if _global_json:
        print(_json_error(command, error))
    else:
        print(f"Error: {error.message}", file=sys.stderr)
        for line in error.remediation:
            print(f"  {line}", file=sys.stderr)
    raise typer.Exit(code=error.exit_code)


# ---- Callback ----------------------------------------------------------------


@app.callback()
def _main_callback(
    ctx: typer.Context,
    root: str | None = typer.Option(
        None,
        "--root",
        help=(
            "Deprecated: invocation context only. Repairledger no longer has a "
            "workspace root; use --cwd for invocation context."
        ),
    ),
    cwd: str | None = typer.Option(
        None, "--cwd", help="Current working directory (invocation context only)."
    ),
    json: bool = typer.Option(False, "--json", help="Output JSON envelopes."),
    version: bool = typer.Option(False, "--version", help="Show version and exit."),
) -> None:
    """Repairledger CLI."""
    global _global_json, _global_root, _global_cwd
    _global_json = json
    _global_root = root
    _global_cwd = cwd

    if root is not None:
        print(
            "warning: --root is deprecated and only affects invocation context.",
            file=sys.stderr,
        )

    if version:
        print(f"repairledger {__version__}")
        raise typer.Exit(code=0)

    # Store json flag in context for subcommands
    ctx.meta["json"] = json


def _is_config_override_set() -> bool:
    """Return True if the explicit REPAIRLEDGER_CONFIG override is set."""
    from repairledger.constants import GLOBAL_CONFIG_ENV

    return bool(os.environ.get(GLOBAL_CONFIG_ENV))


@app.command()
def init(
    project_name: str | None = typer.Option(
        None,
        "--project-name",
        help="Deprecated compatibility option; ignored.",
    ),
    repairledger_dir: str | None = typer.Option(
        None,
        "--repairledger-dir",
        help="Deprecated alias for --data-path.",
    ),
    hidden_config: bool = typer.Option(
        False,
        "--hidden-config",
        help="Unsupported. Rejected because Repairledger is user-global.",
    ),
    data_path: str | None = typer.Option(
        None,
        "--data-path",
        help="Global data directory for repair observations.",
    ),
    config_path: str | None = typer.Option(
        None,
        "--config-path",
        help="Absolute path to a custom global config file.",
    ),
) -> None:
    """Initialize the user-global Repairledger config and data path."""
    command = "init"
    if project_name is not None:
        print(
            "warning: --project-name is deprecated and ignored.",
            file=sys.stderr,
        )
    if repairledger_dir is not None and data_path is not None:
        e = RepairledgerError(
            code="conflicting_options",
            message="Use only one of --data-path or --repairledger-dir.",
            remediation=[
                "Prefer --data-path; --repairledger-dir is a deprecated alias."
            ],
        )
        _handle_error(command, e)
        return
    try:
        ctx = _app_ctx()
        ws = initialize_project(
            project_name=project_name,
            repairledger_dir=repairledger_dir,
            hidden_config=hidden_config,
            root=ctx.root or ctx.cwd,
            data_path=data_path,
            config_path=config_path,
        )
        _handle_result(
            command,
            {
                "config": str(ws.config_path),
                "data_path": str(ws.repairledger_dir),
                "storage": str(ws.storage_path),
                "status": "initialized",
            },
        )
    except RepairledgerError as e:
        _handle_error(command, e)

# ---- status ------------------------------------------------------------------


@app.command()
def status(
    check: bool = typer.Option(
        False, "--check", help="Exit with code 1 if workspace is unhealthy."
    ),
) -> None:
    """Show workspace status.

    Read-only: never creates storage.yaml or directories. A missing config
    reports ``workspace: false``; an invalid or missing config in combination
    with ``REPAIRLEDGER_CONFIG`` set produces a structured error envelope.
    """
    command = "status"
    try:
        ws = load_workspace(_app_ctx())
    except RepairledgerError as e:
        if e.code == "config_not_found" and not _is_config_override_set():
            if _global_json:
                print(_json_result(command, {"workspace": False}))
            else:
                print("Repairledger: not initialized")
            if check:
                raise typer.Exit(code=1) from None
            return
        _handle_error(command, e)
        return

    counts = repair_status_counts(ws)

    if _global_json:
        result = {
            "workspace": True,
            "config": str(ws.config_path),
            "data_path": str(ws.repairledger_dir),
            "storage": str(ws.storage_path),
            "active_repair": get_active_repair_id(ws),
            "repairs": counts,
        }
        print(_json_result(command, result))
    else:
        print("Repairledger: initialized")
        print(f"Config: {ws.config_path}")
        print(f"Data path: {ws.repairledger_dir}")
        print(f"Storage: {ws.storage_path}")
        total = sum(counts.values())
        print(f"Repairs: {total}")
        for status_key, count in sorted(counts.items()):
            if count:
                print(f"  {status_key}: {count}")

    if check:
        issues = []
        if not ws.config_path.exists():
            issues.append("Config file missing")
        if not ws.repairledger_dir.exists():
            issues.append("Data directory missing")
        if not ws.storage_path.exists():
            issues.append("Storage file missing")
        if issues:
            raise typer.Exit(code=1)

# ---- info --------------------------------------------------------------------


@app.command()
def info(
    repair: str | None = typer.Option(None, "--repair", help="Repair ID."),
    paths_only: bool = typer.Option(
        False, "--paths-only", help="Only show file paths."
    ),
    no_components: bool = typer.Option(
        False, "--no-components", help="Skip component contents."
    ),
) -> None:
    """Show workspace or repair information."""
    command = "info"
    try:
        ws = load_workspace(_app_ctx())
    except RepairledgerError as e:
        _handle_error(command, e)
        return

    if repair:
        rid = resolve_repair_id(ws, repair)
        rep = load_repair(ws, rid)

        if _global_json:
            result = {
                "id": rep.repair_id,
                "title": rep.title,
                "status": rep.status,
                "version": rep.version,
                "path": str(rep.path),
                "metadata": rep.metadata,
            }
            if not no_components:
                result["components"] = load_component_contents(rep)
            if paths_only:
                result = {
                    "id": rep.repair_id,
                    "path": str(rep.path),
                    "metadata_path": str(rep.path / "repair.yaml"),
                    "components_dir": str(rep.path / "components"),
                    "rendered_dir": str(rep.path / "rendered"),
                    "versions_dir": str(rep.path / "versions"),
                }
            print(_json_result(command, result))
        else:
            if paths_only:
                print(f"ID: {rep.repair_id}")
                print(f"Path: {rep.path}")
                print(f"Metadata: {rep.path / 'repair.yaml'}")
                print(f"Components: {rep.path / 'components'}")
                print(f"Rendered: {rep.path / 'rendered'}")
                print(f"Versions: {rep.path / 'versions'}")
            else:
                print(f"ID: {rep.repair_id}")
                print(f"Title: {rep.title}")
                print(f"Status: {rep.status}")
                print(f"Version: {rep.version}")
                print(f"Target tool: {rep.metadata.get('target_tool', '')}")
                print(f"Observation kind: {rep.metadata.get('observation_kind', '')}")
                print(f"Severity: {rep.metadata.get('severity', '')}")
                print(f"Path: {rep.path}")
    else:
        inventory = collect_inventory(ws)
        if _global_json:
            print(_json_result(command, inventory))
        else:
            print(f"Config: {inventory['config_path']}")
            print(f"Storage: {inventory['storage_path']}")
            print(f"Repairs: {inventory['repair_count']}")
            for r in inventory.get("repairs", []):
                print(f"  {r.get('id')}: {r.get('title', '')} [{r.get('status', '')}]")


# ---- doctor ------------------------------------------------------------------


@app.command(name="doctor")
def doctor_cmd() -> None:
    """Run workspace diagnostics."""
    command = "doctor"
    try:
        ws = load_workspace(_app_ctx())
        diag = doctor(ws)
    except RepairledgerError as e:
        if _global_json:
            print(_json_result(command, {"ok": False, "issues": [e.message]}))
        else:
            print(f"Issues: {e.message}")
        raise typer.Exit(code=1) from None

    if _global_json:
        print(_json_result(command, diag))
    else:
        if diag["ok"]:
            print("Workspace is healthy.")
        else:
            print(f"Found {len(diag['issues'])} issue(s):")
            for issue in diag["issues"]:
                print(f"  - {issue}")
        raise typer.Exit(code=0 if diag["ok"] else 1)


# ---- next-action -------------------------------------------------------------


@app.command(name="next-action")
def next_action_cmd(
    repair_id: str | None = typer.Argument(None, help="Repair ID (optional)."),
) -> None:
    """Show the next recommended action."""
    command = "next-action"
    try:
        ws = load_workspace(_app_ctx())
    except RepairledgerError as e:
        if e.code == "config_not_found" and not _is_config_override_set():
            result = {
                "repair_id": None,
                "next_item": "init",
                "component": None,
                "reason": "No workspace config exists.",
                "next_command": "repairledger init",
            }
            if _global_json:
                print(_json_result(command, result))
            else:
                for k, v in result.items():
                    if v is not None:
                        print(f"{k}: {v}")
            return
        _handle_error(command, e)
        return

    action = compute_next_action(ws, repair_id)
    if _global_json:
        print(_json_result(command, action))
    else:
        for k, v in action.items():
            if v is not None:
                print(f"{k}: {v}")


# ---- log ---------------------------------------------------------------------


@app.command()
def log(
    title: str = typer.Option(..., "--title", help="Repair title."),
    target_tool: str = typer.Option(..., "--target-tool", help="Affected tool name."),
    kind: str = typer.Option(
        ...,
        "--kind",
        help=f"Observation kind. Valid: {', '.join(sorted(VALID_OBSERVATION_KINDS))}",
    ),
    severity: str = typer.Option(
        ...,
        "--severity",
        help=f"Severity. Valid: {', '.join(sorted(VALID_SEVERITIES))}",
    ),
    target_project: str | None = typer.Option(
        None, "--target-project", help="Target project name."
    ),
    discovered_during: str | None = typer.Option(
        None, "--discovered-during", help="What was happening when discovered."
    ),
    related_ref: list[str] | None = typer.Option(  # noqa: B008
        None, "--related-ref", help="Related reference (repeatable)."
    ),
    tag: list[str] | None = typer.Option(None, "--tag", help="Tag (repeatable)."),  # noqa: B008
    summary: str | None = typer.Option(None, "--summary"),
    context: str | None = typer.Option(None, "--context"),
    tool_call: str | None = typer.Option(None, "--tool-call"),
    expected: str | None = typer.Option(None, "--expected"),
    actual: str | None = typer.Option(None, "--actual"),
    reproduction: str | None = typer.Option(None, "--reproduction"),
    impact: str | None = typer.Option(None, "--impact"),
    workaround: str | None = typer.Option(None, "--workaround"),
    diagnosis: str | None = typer.Option(None, "--diagnosis"),
    suggested_fix: str | None = typer.Option(None, "--suggested-fix"),
    validation: str | None = typer.Option(None, "--validation"),
    status: str = typer.Option("new", "--status", help="Initial status."),
) -> None:
    """Convenience command to log a repair observation."""
    command = "log"
    try:
        ws = load_workspace(_app_ctx())
    except RepairledgerError as e:
        _handle_error(command, e)
        return

    component_texts: dict[str, str] = {}
    for key, text in [
        ("summary", summary),
        ("context", context),
        ("tool_call", tool_call),
        ("expected_behavior", expected),
        ("actual_behavior", actual),
        ("reproduction", reproduction),
        ("impact", impact),
        ("workaround", workaround),
        ("diagnosis", diagnosis),
        ("suggested_fix", suggested_fix),
        ("validation", validation),
    ]:
        if text is not None:
            component_texts[key] = text

    try:
        repair = create_repair(
            ws,
            title=title,
            target_tool=target_tool,
            observation_kind=kind,
            severity=severity,
            target_project=target_project,
            discovered_during=discovered_during,
            related_refs=related_ref or None,
            tags=tag or None,
            status=status,
            component_texts=component_texts or None,
        )

    except RepairledgerError as e:
        _handle_error(command, e)
        return

    ledger_code = ws.ledger_code
    result = {
        "repair_id": repair.repair_id,
        "global_ref": repair_global_ref(repair.repair_id, ledger_code=ledger_code),
        "file_ref": repair_file_ref(repair.repair_id, ledger_code=ledger_code),
        "version": repair.version,
    }
    _handle_result(command, result)


# ---- repair activate ---------------------------------------------------------


@repair_app.command()
def activate(
    repair_id: str = typer.Argument(..., help="Repair ID to activate."),
) -> None:
    """Set a repair as the active repair."""
    command = "repair activate"
    try:
        ws = load_workspace(_app_ctx())
        repair = activate_repair(ws, repair_id)
        _handle_result(
            command,
            {
                "active_repair": repair.repair_id,
                "title": repair.title,
            },
        )
    except RepairledgerError as e:
        _handle_error(command, e)


# ---- repair list -------------------------------------------------------------


@repair_app.command("list")
def list_cmd(
    status_filter: list[str] | None = typer.Option(  # noqa: B008
        None, "--status", help="Filter by status (repeatable)."
    ),
    target_tool: str | None = typer.Option(
        None, "--target-tool", help="Filter by target tool."
    ),
    kind: str | None = typer.Option(None, "--kind", help="Filter by observation kind."),
    severity: str | None = typer.Option(None, "--severity", help="Filter by severity."),
) -> None:
    """List repair observations."""
    command = "repair list"
    try:
        ws = load_workspace(_app_ctx())
    except RepairledgerError as e:
        _handle_error(command, e)
        return

    status_set: set[str] | None = set(status_filter) if status_filter else None
    repairs = list_repairs(
        ws,
        status=status_set,
        target_tool=target_tool,
        kind=kind,
        severity=severity,
    )

    if _global_json:
        result = {
            "count": len(repairs),
            "repairs": [
                {
                    "id": r.repair_id,
                    "title": r.title,
                    "status": r.status,
                    "version": r.version,
                    "target_tool": r.metadata.get("target_tool"),
                    "observation_kind": r.metadata.get("observation_kind"),
                    "severity": r.metadata.get("severity"),
                }
                for r in repairs
            ],
        }
        print(_json_result(command, result))
    else:
        print(f"Repairs: {len(repairs)}")
        for r in repairs:
            print(f"  {r.repair_id}: {r.title} [{r.status}] v{r.version}")


# ---- repair show -------------------------------------------------------------


@repair_app.command()
def show(
    repair_id: str | None = typer.Argument(
        None, help="Repair ID (uses active if omitted)."
    ),
    repair: str | None = typer.Option(None, "--repair", help="Repair ID."),
    component: str | None = typer.Option(
        None, "--component", help="Show only this component."
    ),
    rendered: bool = typer.Option(False, "--rendered", help="Show rendered Markdown."),
) -> None:
    """Show a repair observation."""
    command = "repair show"
    try:
        ws = load_workspace(_app_ctx())
        rid = resolve_repair_id(ws, repair_id or repair)
        rep = load_repair(ws, rid)
    except RepairledgerError as e:
        _handle_error(command, e)
        return

    if component:
        text = load_component_content(rep, component)
        if _global_json:
            result = {
                "repair_id": rid,
                "component": component,
                "content": text,
            }
            print(_json_result(command, result))
        else:
            print(text)
        return

    if rendered:
        from repairledger.render import render_repair_markdown

        md = render_repair_markdown(rep, ledger_code=ws.ledger_code)
        if _global_json:
            result = {"repair_id": rid, "markdown": md}
            print(_json_result(command, result))
        else:
            print(md)
        return

    if _global_json:
        show_result: dict[str, Any] = {
            "id": rid,
            "title": rep.title,
            "status": rep.status,
            "version": rep.version,
            "target_tool": rep.metadata.get("target_tool"),
            "observation_kind": rep.metadata.get("observation_kind"),
            "severity": rep.metadata.get("severity"),
            "metadata": dict(rep.metadata),
            "components": load_component_contents(rep),
        }
        print(_json_result(command, show_result))
    else:
        print(f"ID: {rid}")
        print(f"Title: {rep.title}")
        print(f"Status: {rep.status}")
        print(f"Version: {rep.version}")
        print(f"Target tool: {rep.metadata.get('target_tool', '')}")
        print(f"Observation kind: {rep.metadata.get('observation_kind', '')}")
        print(f"Severity: {rep.metadata.get('severity', '')}")
        print(f"Target project: {rep.metadata.get('target_project', '')}")
        print(f"Path: {rep.path}")


# ---- repair status -----------------------------------------------------------


@repair_app.command(name="status")
def status_cmd(
    repair_id: str | None = typer.Argument(
        None, help="Repair ID (uses active if omitted)."
    ),
    repair: str | None = typer.Option(None, "--repair", help="Repair ID."),
    new_status: str = typer.Argument(..., help="New status."),
    reason: str = typer.Option(..., "--reason", help="Reason for status change."),
) -> None:
    """Change the status of a repair."""
    command = "repair status"
    try:
        ws = load_workspace(_app_ctx())
        rid = require_explicit_repair(ws, repair_id=repair_id or repair, command=command)
        rep = load_repair(ws, rid)

        # Validate guardrails for observed
        if new_status == "observed":
            issues = validate_repair(rep, for_observed=True)
            if issues:
                raise RepairledgerError(
                    code="guardrails_failed",
                    message="Guardrails failed for observed status.",
                    remediation=issues,
                )

        updated = set_repair_status(ws, rep, new_status, reason=reason)
        ledger_code = ws.ledger_code
        _handle_result(
            command,
            {
                "repair_id": rid,
                "status": updated.status,
                "version": updated.version,
                "global_ref": repair_global_ref(rid, ledger_code=ledger_code),
            },
        )
    except RepairledgerError as e:
        _handle_error(command, e)
# ---- repair archive ----------------------------------------------------------


@repair_app.command()
def archive(
    repair_id: str | None = typer.Argument(
        None, help="Repair ID (uses active if omitted)."
    ),
    repair: str | None = typer.Option(None, "--repair", help="Repair ID."),
    reason: str = typer.Option(..., "--reason", help="Reason for archiving."),
) -> None:
    """Archive a repair."""
    command = "repair archive"
    try:
        ws = load_workspace(_app_ctx())
        rid = require_explicit_repair(ws, repair_id=repair_id or repair, command=command)
        rep = load_repair(ws, rid)
        updated = set_repair_status(ws, rep, "archived", reason=reason)
        _handle_result(
            command,
            {
                "repair_id": rid,
                "status": updated.status,
                "version": updated.version,
            },
        )
    except RepairledgerError as e:
        _handle_error(command, e)

# ---- repair build ------------------------------------------------------------


@repair_app.command()
def build(
    repair_id: str | None = typer.Argument(
        None, help="Repair ID (uses active if omitted)."
    ),
    repair: str | None = typer.Option(None, "--repair", help="Repair ID."),
    out: str | None = typer.Option(None, "--out", help="Output file path."),
    print_repair: bool = typer.Option(
        False, "--print", help="Print rendered Markdown to stdout."
    ),
    include_empty: bool = typer.Option(
        False, "--include-empty", help="Include empty components."
    ),
) -> None:
    """Build rendered artifacts for a repair."""
    command = "repair build"
    try:
        ws = load_workspace(_app_ctx())
        rid = require_explicit_repair(ws, repair_id=repair_id or repair, command=command)
        out_path = Path(out) if out else None
        result = render_build_repair(
            ws,
            rid,
            out=out_path,
            include_empty=include_empty,
            print_repair=print_repair,
        )
        if _global_json:
            print(_json_result(command, result))
        else:
            print(f"Latest: {result['latest_path']}")
            print(f"Versioned: {result['versioned_path']}")
            if out:
                print(f"Output: {result['out_path']}")
    except RepairledgerError as e:
        _handle_error(command, e)

# ---- repair export -----------------------------------------------------------


@repair_app.command()
def export(
    repair_id: str | None = typer.Argument(
        None, help="Repair ID (uses active if omitted)."
    ),
    repair: str | None = typer.Option(None, "--repair", help="Repair ID."),
    out: str | None = typer.Option(None, "--out", help="Output file path."),
    include_empty: bool = typer.Option(
        False, "--include-empty", help="Include empty components."
    ),
) -> None:
    """Export a repair Markdown artifact to the workspace root."""
    command = "repair export"
    try:
        ws = load_workspace(_app_ctx())
        rid = resolve_repair_id(ws, repair_id or repair)
        out_path = Path(out) if out else None
        result = render_export_repair(
            ws,
            rid,
            out=out_path,
            include_empty=include_empty,
        )
        if _global_json:
            print(_json_result(command, result))
        else:
            print(f"Exported: {result['path']}")
    except RepairledgerError as e:
        _handle_error(command, e)


# ---- repair validate ---------------------------------------------------------


@repair_app.command(name="validate")
def validate_cmd(
    repair_id: str | None = typer.Argument(
        None, help="Repair ID (uses active if omitted)."
    ),
    repair: str | None = typer.Option(None, "--repair", help="Repair ID."),
    for_observed: bool = typer.Option(
        False, "--for-observed", help="Run full observed-status guardrails."
    ),
) -> None:
    """Validate a repair observation."""
    command = "repair validate"
    try:
        ws = load_workspace(_app_ctx())
        rid = resolve_repair_id(ws, repair_id or repair)
        rep = load_repair(ws, rid)
        issues = validate_repair(rep, for_observed=for_observed)

        if _global_json:
            result = {
                "repair_id": rid,
                "valid": len(issues) == 0,
                "issues": issues,
            }
            print(_json_result(command, result))
        else:
            if issues:
                print(f"Found {len(issues)} issue(s):")
                for i, issue in enumerate(issues, 1):
                    print(f"  {i}. {issue}")
            else:
                print("Validation passed.")

        if issues:
            raise typer.Exit(code=1)
    except RepairledgerError as e:
        _handle_error(command, e)


# ---- repair versions ---------------------------------------------------------


@repair_app.command()
def versions(
    repair_id: str | None = typer.Argument(
        None, help="Repair ID (uses active if omitted)."
    ),
    repair: str | None = typer.Option(None, "--repair", help="Repair ID."),
) -> None:
    """List versions of a repair."""
    command = "repair versions"
    try:
        ws = load_workspace(_app_ctx())
        rid = resolve_repair_id(ws, repair_id or repair)
        rep = load_repair(ws, rid)
        vers = list_versions(rep)

        if _global_json:
            result = {"repair_id": rid, "versions": vers, "current": rep.version}
            print(_json_result(command, result))
        else:
            print(f"Repair: {rid}")
            print(f"Current version: {rep.version}")
            print("Snapshots:")
            for v in vers:
                print(f"  {v}")
    except RepairledgerError as e:
        _handle_error(command, e)


# ---- repair diff -------------------------------------------------------------


@repair_app.command(name="diff")
def diff_cmd(
    repair_id: str | None = typer.Argument(
        None, help="Repair ID (uses active if omitted)."
    ),
    repair: str | None = typer.Option(None, "--repair", help="Repair ID."),
    from_version: str = typer.Option(
        ..., "--from", help="From version label (e.g. v0001)."
    ),
    to_version: str = typer.Option(..., "--to", help="To version label (e.g. v0002)."),
) -> None:
    """Show diff between two versions of a repair."""
    command = "repair diff"
    try:
        ws = load_workspace(_app_ctx())
        rid = resolve_repair_id(ws, repair_id or repair)
        rep = load_repair(ws, rid)
        output = diff_versions(rep, from_version, to_version)

        if _global_json:
            result = {
                "repair_id": rid,
                "from": from_version,
                "to": to_version,
                "diff": output,
            }
            print(_json_result(command, result))
        else:
            print(output)
    except RepairledgerError as e:
        _handle_error(command, e)


# ---- repair apply ------------------------------------------------------------


@repair_app.command()
def apply(
    file: str = typer.Option(
        ..., "--file", help="Path to JSON bundle, or '-' for stdin."
    ),
    dry_run: bool = typer.Option(False, "--dry-run", help="Validate without writing."),
) -> None:
    """Apply a structured JSON bundle."""
    command = "repair apply"
    try:
        ws = load_workspace(_app_ctx())
    except RepairledgerError as e:
        _handle_error(command, e)
        return

    try:
        bundle_path = Path(file)
        bundle = load_bundle(bundle_path)
    except Exception as e:
        _handle_error(
            command,
            RepairledgerError(
                code="invalid_json",
                message=f"Cannot load bundle: {e}",
            ),
        )
        return

    issues = validate_structured_repair_bundle(bundle, ws)
    if issues:
        _handle_error(
            command,
            RepairledgerError(
                code="invalid_bundle",
                message="Bundle validation failed.",
                remediation=issues,
            ),
        )
        return

    try:
        result = apply_structured_repair_bundle(ws, bundle, dry_run=dry_run)
        if _global_json:
            print(_json_result(command, result))
        else:
            for k, v in result.items():
                print(f"{k}: {v}")
    except RepairledgerError as e:
        _handle_error(command, e)


# ---- repair component list ---------------------------------------------------


@component_app.command("list")
def component_list_cmd(
    repair_id: str | None = typer.Argument(
        None, help="Repair ID (uses active if omitted)."
    ),
    repair: str | None = typer.Option(None, "--repair", help="Repair ID."),
) -> None:
    """List components of a repair."""
    command = "repair component list"
    try:
        ws = load_workspace(_app_ctx())
        rid = resolve_repair_id(ws, repair_id or repair)
        rep = load_repair(ws, rid)
        contents = load_component_contents(rep)

        if _global_json:
            result = {
                "repair_id": rid,
                "components": [
                    {
                        "key": key,
                        "title": spec.title,
                        "required": spec.required,
                        "order": spec.order,
                        "path": str(rep.path / spec.path),
                        "has_content": bool(contents.get(key, "").strip()),
                    }
                    for key, spec in sorted(
                        rep.components.items(),
                        key=lambda x: x[1].order,
                    )
                ],
            }
            print(_json_result(command, result))
        else:
            print(f"Components for {rid}:")
            for key, spec in sorted(rep.components.items(), key=lambda x: x[1].order):
                has_content = bool(contents.get(key, "").strip())
                marker = "✓" if has_content else " "
                req = "(required)" if spec.required else ""
                print(f"  {marker} {key}: {spec.title} {req}")
    except RepairledgerError as e:
        _handle_error(command, e)


# ---- repair component show ---------------------------------------------------


@component_app.command("show")
def component_show_cmd(
    component: str = typer.Argument(..., help="Component key."),
    repair_id: str | None = typer.Option(None, "--repair", help="Repair ID."),
) -> None:
    """Show the content of a single component."""
    command = "repair component show"
    try:
        ws = load_workspace(_app_ctx())
        rid = resolve_repair_id(ws, repair_id)
        rep = load_repair(ws, rid)
        text = load_component_content(rep, component)

        if _global_json:
            result = {
                "repair_id": rid,
                "component": component,
                "content": text,
            }
            print(_json_result(command, result))
        else:
            print(text)
    except RepairledgerError as e:
        _handle_error(command, e)


# ---- repair component set ----------------------------------------------------


@component_app.command("set")
def component_set_cmd(
    component: str = typer.Argument(..., help="Component key."),
    repair_id: str | None = typer.Option(None, "--repair", help="Repair ID."),
    text: str | None = typer.Option(None, "--text", help="Text content."),
    file: str | None = typer.Option(None, "--file", help="Read from file."),
    stdin: bool = typer.Option(False, "--stdin", help="Read from stdin."),
    reason: str | None = typer.Option(None, "--reason", help="Reason for change."),
) -> None:
    """Set a component's content."""
    command = "repair component set"
    try:
        ws = load_workspace(_app_ctx())
        rid = require_explicit_repair(ws, repair_id=repair_id, command=command)
        rep = load_repair(ws, rid)
        content = read_input_text(text, Path(file) if file else None, stdin=stdin)

        updated = set_component(ws, rep, component, content, reason=reason)
        ledger_code = ws.ledger_code

        result = {
            "repair_id": rid,
            "component": component,
            "version": updated.version,
            "global_ref": repair_global_ref(rid, ledger_code=ledger_code),
        }
        if _global_json:
            print(_json_result(command, result))
        else:
            for k, v in result.items():
                print(f"{k}: {v}")
    except RepairledgerError as e:
        _handle_error(command, e)

# ---- repair component append -------------------------------------------------


@component_app.command("append")
def component_append_cmd(
    component: str = typer.Argument(..., help="Component key."),
    repair_id: str | None = typer.Option(None, "--repair", help="Repair ID."),
    text: str | None = typer.Option(None, "--text", help="Text content."),
    file: str | None = typer.Option(None, "--file", help="Read from file."),
    stdin: bool = typer.Option(False, "--stdin", help="Read from stdin."),
    reason: str | None = typer.Option(None, "--reason", help="Reason for change."),
) -> None:
    """Append to a component's content."""
    command = "repair component append"
    try:
        ws = load_workspace(_app_ctx())
        rid = require_explicit_repair(ws, repair_id=repair_id, command=command)
        rep = load_repair(ws, rid)
        content = read_input_text(text, Path(file) if file else None, stdin=stdin)

        updated = append_component(ws, rep, component, content, reason=reason)
        ledger_code = ws.ledger_code

        result = {
            "repair_id": rid,
            "component": component,
            "version": updated.version,
            "global_ref": repair_global_ref(rid, ledger_code=ledger_code),
        }
        if _global_json:
            print(_json_result(command, result))
        else:
            for k, v in result.items():
                print(f"{k}: {v}")
    except RepairledgerError as e:
        _handle_error(command, e)

# ---- report build ------------------------------------------------------------


@report_app.command("build")
def build_report_cmd(
    target_tool: str | None = typer.Option(
        None, "--target-tool", help="Filter by target tool."
    ),
    target_project: str | None = typer.Option(
        None, "--target-project", help="Filter by target project."
    ),
    status_filter: list[str] | None = typer.Option(  # noqa: B008
        None, "--status", help="Include status (repeatable)."
    ),
    out: str | None = typer.Option(None, "--out", help="Output file path."),
    print_report: bool = typer.Option(False, "--print", help="Print report to stdout."),
) -> None:
    """Build an aggregate report to the storage directory."""
    command = "report build"
    try:
        ws = load_workspace(_app_ctx())
    except RepairledgerError as e:
        _handle_error(command, e)
        return

    statuses = set(status_filter) if status_filter else DEFAULT_REPORT_STATUSES
    out_path = Path(out) if out else None

    try:
        result = build_report(
            ws,
            target_tool=target_tool,
            target_project=target_project,
            statuses=statuses,
            out=out_path,
            print_report=print_report,
        )
        if _global_json:
            print(_json_result(command, result))
        else:
            print(f"Report: {result['path']}")
            print(f"Repairs: {result['repair_count']}")
    except RepairledgerError as e:
        _handle_error(command, e)


# ---- report export -----------------------------------------------------------


@report_app.command("export")
def export_report_cmd(
    target_tool: str | None = typer.Option(
        None, "--target-tool", help="Filter by target tool."
    ),
    target_project: str | None = typer.Option(
        None, "--target-project", help="Filter by target project."
    ),
    status_filter: list[str] | None = typer.Option(  # noqa: B008
        None, "--status", help="Include status (repeatable)."
    ),
    out: str | None = typer.Option(None, "--out", help="Output file path."),
) -> None:
    """Export an aggregate report to the workspace root."""
    command = "report export"
    try:
        ws = load_workspace(_app_ctx())
    except RepairledgerError as e:
        _handle_error(command, e)
        return

    statuses = set(status_filter) if status_filter else DEFAULT_REPORT_STATUSES
    out_path = Path(out) if out else None

    try:
        result = export_report(
            ws,
            target_tool=target_tool,
            target_project=target_project,
            statuses=statuses,
            out=out_path,
        )
        if _global_json:
            print(_json_result(command, result))
        else:
            print(f"Exported: {result['path']}")
            print(f"Repairs: {result['repair_count']}")
    except RepairledgerError as e:
        _handle_error(command, e)


# ---- Helper: read_input_text -------------------------------------------------


def read_input_text(
    text: str | None,
    file_path: Path | None,
    *,
    stdin: bool = False,
) -> str:
    """Read text from one of --text, --file, or --stdin."""
    if text is not None:
        return text
    if file_path is not None:
        from ledgercore import io as ledger_io

        return ledger_io.read_text(file_path)
    if stdin:
        return sys.stdin.read()
    raise RepairledgerError(
        code="no_input",
        message="No input provided.",
        remediation=["Use --text TEXT, --file PATH, or --stdin."],
    )
