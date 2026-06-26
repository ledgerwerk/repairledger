"""Guardrails for observed repairs."""

from __future__ import annotations

import re
from typing import Any

SECRET_PATTERNS: list[re.Pattern[str]] = [
    re.compile(r"(?i)\bapi_key\s*[:=]\s*['\"]?[^'\"]+"),
    re.compile(r"(?i)\btoken\s*[:=]\s*['\"]?[^'\"]{8,}"),
    re.compile(r"(?i)\bpassword\s*[:=]\s*['\"]?[^'\"]+"),
    re.compile(r"(?i)\bsecret\s*[:=]\s*['\"]?[^'\"]{8,}"),
    re.compile(r"(?i)authorization:\s*bearer\s+\S+"),
    re.compile(r"(?i)\bghp_[a-zA-Z0-9]{36}\b"),
    re.compile(r"(?i)\bsk-[a-zA-Z0-9]{20,}\b"),
]

PLACEHOLDER_PATTERNS: list[re.Pattern[str]] = [
    re.compile(r"^\s*TBD\s*$", re.IGNORECASE),
    re.compile(r"^\s*TODO\s*:?", re.IGNORECASE),
    re.compile(r"^\s*<fill\s*(?:in|me)?\s*>\s*$", re.IGNORECASE),
    re.compile(r"^\s*(?:unknown|n/?a|not\s+available)\s*$", re.IGNORECASE),
]


def contains_placeholder_only(text: str) -> bool:
    """Check if text is only placeholder content."""
    stripped = text.strip()
    if not stripped:
        return True
    for pattern in PLACEHOLDER_PATTERNS:
        if pattern.match(stripped):
            return True
    return False


def contains_unredacted_secret(text: str) -> bool:
    """Check if text contains an unredacted secret pattern."""
    for pattern in SECRET_PATTERNS:
        if pattern.search(text):
            return True
    return False


def has_reproduction_signal(text: str) -> bool:
    """Check if reproduction text has meaningful content."""
    stripped = text.strip()
    if not stripped:
        return False
    # A numbered step, bullet point, a code fence, or a "not reproducible" explanation
    if re.search(r"^\d+\.\s", stripped, re.MULTILINE):
        return True
    if re.search(r"^[-*]\s", stripped, re.MULTILINE):
        return True
    if "```" in stripped:
        return True
    if re.search(r"(?i)not\s+reproducible", stripped):
        return True
    return len(stripped) > 100


def has_concrete_suggested_fix(text: str) -> bool:
    """Check if suggested_fix contains at least one concrete action."""
    stripped = text.strip()
    if not stripped:
        return False
    # Must be more than a vague sentence
    if len(stripped) < 20:
        return False
    # Must mention something actionable
    action_signals = [
        "add",
        "remove",
        "change",
        "update",
        "fix",
        "implement",
        "make",
        "allow",
        "reject",
        "accept",
        "ignore",
        "rewrite",
        "refactor",
        "test",
    ]
    text_lower = stripped.lower()
    for signal in action_signals:
        if signal in text_lower:
            return True
    return False


def validate_observed_contents(
    contents: dict[str, str],
    metadata: dict[str, Any],
) -> list[str]:
    """Validate component contents for observed status.

    Returns a list of remediation strings. Empty list means valid.
    """
    issues: list[str] = []

    # Required components are non-empty
    from repairledger.constants import COMPONENT_DEFINITIONS

    required_keys = {k for k, _, _, _, req in COMPONENT_DEFINITIONS if req}
    for key in required_keys:
        text = contents.get(key, "").strip()
        if not text:
            issues.append(f"Required component '{key}' is empty.")
        elif contains_placeholder_only(text):
            issues.append(
                f"Required component '{key}' contains only placeholder content."
            )

    # Summary is more than a placeholder
    summary = contents.get("summary", "").strip()
    if summary and contains_placeholder_only(summary):
        issues.append("Summary contains only placeholder content.")

    # tool_call is non-empty or explicitly says "not applicable"
    tool_call = contents.get("tool_call", "").strip()
    if tool_call and tool_call.lower() in ("n/a", "not applicable"):
        pass  # explicitly allowed
    elif not tool_call:
        issues.append("Tool call or command is empty (use 'not applicable' if none).")

    # expected and actual are non-empty and not identical
    expected = contents.get("expected_behavior", "").strip()
    actual = contents.get("actual_behavior", "").strip()
    if expected and actual and expected.lower() == actual.lower():
        issues.append(
            "Expected behavior and actual behavior are identical. "
            "They must differ for a meaningful repair observation."
        )

    # Reproduction has signal
    reproduction = contents.get("reproduction", "").strip()
    if reproduction and not has_reproduction_signal(reproduction):
        issues.append(
            "Reproduction steps lack actionable content. "
            "Add numbered steps, bullet points, a code block, "
            "or a 'not reproducible yet' explanation."
        )

    # Impact says why it matters
    impact = contents.get("impact", "").strip()
    if impact and len(impact) < 20:
        issues.append("Impact is too short. Explain why this matters.")

    # Suggested fix has concrete action
    suggested_fix = contents.get("suggested_fix", "").strip()
    if suggested_fix and not has_concrete_suggested_fix(suggested_fix):
        issues.append(
            "Suggested fix does not contain a concrete action. "
            "Add specific code, logic change, or test suggestion."
        )

    # No unredacted secrets
    for key, text in contents.items():
        if contains_unredacted_secret(text):
            issues.append(
                f"Component '{key}' may contain unredacted secrets "
                "(api_key, token, password, secret, bearer, etc.). "
                "Redact before marking as observed."
            )

    return issues
