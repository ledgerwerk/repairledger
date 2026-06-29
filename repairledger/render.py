"""Render repair observations as standalone Markdown artifacts."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from ledgercore.frontmatter import render_front_matter_text

from repairledger.constants import RENDERED_REPAIR_SCHEMA
from repairledger.identity import repair_file_ref, repair_global_ref
from repairledger.models import Repair
from repairledger.storage import (
    latest_rendered_path,
    load_component_contents,
    now_iso,
    versioned_rendered_path,
)


def render_repair_markdown(
    repair: Repair,
    *,
    include_empty: bool = False,
    generated_at: str | None = None,
    ledger_code: str = "rl",
) -> str:
    """Render a repair as a standalone Markdown document with YAML front matter."""
    meta = repair.metadata
    contents = load_component_contents(repair)
    ts = generated_at or now_iso()

    front_matter: dict[str, object] = {
        "repairledger_schema": RENDERED_REPAIR_SCHEMA,
        "repair_id": repair.repair_id,
        "id": repair.repair_id,
        "record_kind": meta.get("record_kind", "repair"),
        "ledger_code": ledger_code,
        "global_ref": repair_global_ref(repair.repair_id, ledger_code=ledger_code),
        "file_ref": repair_file_ref(repair.repair_id, ledger_code=ledger_code),
        "title": meta.get("title", ""),
        "status": meta.get("status", "new"),
        "version": meta.get("version", 1),
        "target_tool": meta.get("target_tool", ""),
        "target_project": meta.get("target_project", ""),
        "observation_kind": meta.get("observation_kind", ""),
        "severity": meta.get("severity", ""),
        "generated_at": ts,
    }

    related_refs = meta.get("related_refs", [])
    if related_refs:
        front_matter["related_refs"] = related_refs

    key_order = (
        "repairledger_schema",
        "repair_id",
        "id",
        "record_kind",
        "ledger_code",
        "global_ref",
        "file_ref",
        "title",
        "status",
        "version",
        "target_tool",
        "target_project",
        "observation_kind",
        "severity",
        "generated_at",
    )

    # Build body
    body_parts: list[str] = []

    # Info table
    body_parts.append(f"# {meta.get('title', '')}")
    body_parts.append("")
    body_parts.append(
        f"- **ID:** {repair.repair_id} "
        f"({repair_global_ref(repair.repair_id, ledger_code=ledger_code)})"
    )
    body_parts.append(f"- **Version:** {meta.get('version', 1)}")
    body_parts.append(f"- **Status:** {meta.get('status', 'new')}")
    body_parts.append(f"- **Target tool:** {meta.get('target_tool', '')}")
    body_parts.append(f"- **Observation kind:** {meta.get('observation_kind', '')}")
    body_parts.append(f"- **Severity:** {meta.get('severity', '')}")
    if meta.get("target_project"):
        body_parts.append(f"- **Target project:** {meta['target_project']}")
    if meta.get("discovered_during"):
        body_parts.append(f"- **Discovered during:** {meta['discovered_during']}")
    body_parts.append("")

    # Components in order
    body_parts.append("## Components")
    body_parts.append("")

    comp_order = sorted(
        repair.components.keys(), key=lambda k: repair.components[k].order
    )
    for key in comp_order:
        spec = repair.components[key]
        text = contents.get(key, "").strip()
        if not text and not include_empty:
            continue
        title = spec.title
        body_parts.append(f"### {title}")
        body_parts.append("")
        if text:
            body_parts.append(text)
        else:
            body_parts.append("*Empty*")
        body_parts.append("")

    # History
    history = meta.get("history", [])
    if history:
        body_parts.append("## Change history")
        body_parts.append("")
        for entry in history:
            v = entry.get("version", "?")
            st = entry.get("status", "?")
            ts_entry = entry.get("timestamp", "?")
            reason = entry.get("reason", "")
            components_changed = entry.get("changed_components", [])
            comps_str = (
                f" ({', '.join(components_changed)})" if components_changed else ""
            )
            body_parts.append(f"- **v{v}** ({ts_entry}) → `{st}`{comps_str}: {reason}")

    body = "\n".join(body_parts)

    return render_front_matter_text(
        front_matter,
        body,
        key_order=key_order,
    )


def _write_rendered_artifact(
    repair: Repair,
    rendered_text: str,
    ledger_code: str,
) -> None:
    """Write both versioned and latest rendered artifacts."""
    version = repair.version
    latest_path = latest_rendered_path(repair.path)
    versioned_path = versioned_rendered_path(repair.path, repair.repair_id, version)

    latest_path.parent.mkdir(parents=True, exist_ok=True)
    versioned_path.parent.mkdir(parents=True, exist_ok=True)

    with open(latest_path, "w") as f:
        f.write(rendered_text)
    with open(versioned_path, "w") as f:
        f.write(rendered_text)


def build_repair(
    workspace: Any,
    repair_id: str,
    *,
    out: Path | None = None,
    include_empty: bool = False,
    print_repair: bool = False,
) -> dict[str, Any]:
    """Build rendered artifacts for a repair.

    Returns a dict with 'path' and 'rendered' keys.
    """
    from repairledger.storage import load_repair

    repair = load_repair(workspace, repair_id)
    rendered = render_repair_markdown(
        repair,
        include_empty=include_empty,
        ledger_code=workspace.ledger_code,
    )

    _write_rendered_artifact(repair, rendered, workspace.ledger_code)

    result: dict[str, Any] = {
        "rendered": rendered,
        "latest_path": str(latest_rendered_path(repair.path)),
        "versioned_path": str(
            versioned_rendered_path(repair.path, repair.repair_id, repair.version)
        ),
    }

    if out is not None:
        out = Path(out)
        out.write_text(rendered)
        result["out_path"] = str(out.resolve())

    if print_repair:
        print(rendered)

    return result


def export_repair(
    workspace: Any,
    repair_id: str,
    *,
    out: Path | None = None,
    include_empty: bool = False,
) -> dict[str, Any]:
    """Export a repair Markdown artifact to a file.

    Default output: ``<data path>/exports/<repair_id>.md``. Pass ``--out`` to
    override the destination. The parent directory is created if missing.
    """
    from repairledger.storage import exports_dir, load_repair

    repair = load_repair(workspace, repair_id)
    rendered = render_repair_markdown(
        repair,
        include_empty=include_empty,
        ledger_code=workspace.ledger_code,
    )

    if out is not None:
        out_path = Path(out)
    else:
        out_path = exports_dir(workspace) / f"{repair.repair_id}.md"

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(rendered)

    return {
        "path": str(out_path.resolve()),
        "rendered": rendered,
    }
