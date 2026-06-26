"""Structured JSON bundle create/update for Repairledger."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any, cast

from ledgercore import io as ledger_io

from repairledger.constants import (
    COMPONENT_DEFINITIONS,
    REPAIRLEDGER_BUNDLE_SCHEMA,
    VALID_OBSERVATION_KINDS,
    VALID_SEVERITIES,
    VALID_STATUSES,
)
from repairledger.errors import RepairledgerError
from repairledger.identity import (
    normalize_repair_selector,
    repair_file_ref,
    repair_global_ref,
)
from repairledger.storage import (
    create_repair,
    load_repair,
    preview_repair_id,
    set_component,
    set_repair_status,
    validate_repair,
)


def load_bundle(path: Path) -> dict[str, Any]:
    """Load a structured bundle from a file path or stdin."""
    if str(path) == "-":
        raw = sys.stdin.read()
    else:
        raw = ledger_io.read_text(path, normalize=False)
    return cast(dict[str, Any], json.loads(raw))


def _validate_create_bundle(
    repair_data: dict[str, Any],
) -> list[str]:
    """Validate a create bundle's repair data."""
    issues: list[str] = []

    if not isinstance(repair_data, dict):
        issues.append("repair must be an object for create operations.")
        return issues

    if not repair_data.get("title"):
        issues.append("repair.title is required.")
    if not repair_data.get("target_tool"):
        issues.append("repair.target_tool is required.")
    if not repair_data.get("kind"):
        issues.append("repair.kind is required.")
    if not repair_data.get("severity"):
        issues.append("repair.severity is required.")

    kind = repair_data.get("kind", "")
    if kind and kind not in VALID_OBSERVATION_KINDS:
        issues.append(
            f"Unknown kind '{kind}'. "
            f"Valid: {', '.join(sorted(VALID_OBSERVATION_KINDS))}."
        )

    severity = repair_data.get("severity", "")
    if severity and severity not in VALID_SEVERITIES:
        issues.append(
            f"Unknown severity '{severity}'. "
            f"Valid: {', '.join(sorted(VALID_SEVERITIES))}."
        )

    status = repair_data.get("status", "new")
    if status and status not in VALID_STATUSES:
        issues.append(
            f"Unknown status '{status}'. Valid: {', '.join(sorted(VALID_STATUSES))}."
        )

    related_refs = repair_data.get("related_refs")
    if related_refs is not None and not isinstance(related_refs, list):
        issues.append("repair.related_refs must be an array of strings.")
    tags = repair_data.get("tags")
    if tags is not None and not isinstance(tags, list):
        issues.append("repair.tags must be an array of strings.")

    components = repair_data.get("components", {})
    if components:
        known_keys = {c[0] for c in COMPONENT_DEFINITIONS}
        for key in components:
            if key not in known_keys:
                issues.append(f"Unknown component key '{key}'.")

    return issues


def _validate_update_bundle(
    bundle: dict[str, Any],
) -> list[str]:
    """Validate an update bundle."""
    issues: list[str] = []

    if not bundle.get("repair_id"):
        issues.append("repair_id is required for update operations.")
    if not bundle.get("reason"):
        issues.append("reason is required for update operations.")

    components = bundle.get("components", {})
    if components:
        known_keys = {c[0] for c in COMPONENT_DEFINITIONS}
        for key in components:
            if key not in known_keys:
                issues.append(f"Unknown component key '{key}'.")

    status = bundle.get("status")
    if status and status not in VALID_STATUSES:
        issues.append(
            f"Unknown status '{status}'. Valid: {', '.join(sorted(VALID_STATUSES))}."
        )

    return issues


def validate_structured_repair_bundle(
    bundle: dict[str, Any],
    workspace: Any = None,
) -> list[str]:
    """Validate a structured repair bundle.

    Returns a list of remediation strings. Empty list means valid.
    """
    issues: list[str] = []

    schema = bundle.get("schema")
    if schema != REPAIRLEDGER_BUNDLE_SCHEMA:
        issues.append(
            f"Invalid schema '{schema}'. Expected '{REPAIRLEDGER_BUNDLE_SCHEMA}'."
        )

    operation = bundle.get("operation")
    if operation not in ("create", "update"):
        issues.append("operation must be 'create' or 'update'.")

    if operation == "create":
        issues.extend(_validate_create_bundle(bundle.get("repair", {})))
    elif operation == "update":
        issues.extend(_validate_update_bundle(bundle))

    return issues


def apply_structured_repair_bundle(
    workspace: Any,
    bundle: dict[str, Any],
    *,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Apply a structured repair bundle.

    Returns a dict with operation results.
    """
    operation = bundle["operation"]

    if operation == "create":
        return _apply_create_bundle(workspace, bundle, dry_run=dry_run)
    elif operation == "update":
        return _apply_update_bundle(workspace, bundle, dry_run=dry_run)
    else:
        raise RepairledgerError(
            code="invalid_operation",
            message=f"Unknown operation: '{operation}'.",
            remediation=["Use 'create' or 'update'."],
        )


def _apply_create_bundle(
    workspace: Any,
    bundle: dict[str, Any],
    *,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Apply a create bundle."""
    repair_data = bundle.get("repair", {})
    status = repair_data.get("status", "new")

    if dry_run:
        repair_id = preview_repair_id(workspace)
        return {
            "repair_id": repair_id,
            "global_ref": repair_global_ref(
                repair_id, ledger_code=workspace.ledger_code
            ),
            "file_ref": repair_file_ref(repair_id, ledger_code=workspace.ledger_code),
            "current_version": None,
            "next_version": 1,
            "component_keys": list(repair_data.get("components", {}).keys()),
        }

    # Run guardrails if status is observed
    if status == "observed":
        from repairledger.guardrails import validate_observed_contents

        contents = repair_data.get("components", {})
        issues = validate_observed_contents(contents, repair_data)
        if issues:
            raise RepairledgerError(
                code="guardrails_failed",
                message="Observed status requires guardrails to pass.",
                remediation=issues,
            )

    repair = create_repair(
        workspace,
        title=repair_data.get("title", ""),
        target_tool=repair_data.get("target_tool", ""),
        observation_kind=repair_data.get("kind", ""),
        severity=repair_data.get("severity", ""),
        target_project=repair_data.get("target_project"),
        discovered_during=repair_data.get("discovered_during"),
        related_refs=repair_data.get("related_refs"),
        tags=repair_data.get("tags"),
        status=status,
        component_texts=repair_data.get("components"),
    )

    return {
        "repair_id": repair.repair_id,
        "global_ref": repair_global_ref(
            repair.repair_id, ledger_code=workspace.ledger_code
        ),
        "file_ref": repair_file_ref(
            repair.repair_id, ledger_code=workspace.ledger_code
        ),
        "version": repair.version,
        "component_keys": list((repair_data.get("components") or {}).keys()),
    }


def _apply_update_bundle(
    workspace: Any,
    bundle: dict[str, Any],
    *,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Apply an update bundle."""
    ledger_code = workspace.ledger_code
    raw_id = bundle["repair_id"]
    repair_id = normalize_repair_selector(raw_id, ledger_code=ledger_code)
    reason = bundle.get("reason", "Applied structured update bundle.")

    if dry_run:
        repair = load_repair(workspace, repair_id)
        return {
            "repair_id": repair_id,
            "global_ref": repair_global_ref(repair_id, ledger_code=ledger_code),
            "file_ref": repair_file_ref(repair_id, ledger_code=ledger_code),
            "current_version": repair.version,
            "next_version": repair.version + 1,
            "component_keys": list(bundle.get("components", {}).keys()),
        }

    repair = load_repair(workspace, repair_id)
    component_texts = bundle.get("components", {})
    status = bundle.get("status")

    # Apply mutations
    for key, text in component_texts.items():
        repair = set_component(workspace, repair, key, text, reason=reason)

    if status is not None:
        # Validate guardrails for observed
        if status == "observed":
            issues = validate_repair(repair, for_observed=True)
            if issues:
                raise RepairledgerError(
                    code="guardrails_failed",
                    message="Observed status requires guardrails to pass.",
                    remediation=issues,
                )

        repair = set_repair_status(workspace, repair, status, reason=reason)

    return {
        "repair_id": repair_id,
        "global_ref": repair_global_ref(repair_id, ledger_code=ledger_code),
        "file_ref": repair_file_ref(repair_id, ledger_code=ledger_code),
        "version": repair.version,
        "component_keys": list(component_texts.keys()),
    }
