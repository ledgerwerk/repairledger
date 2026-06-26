"""Tests for guardrails."""

from __future__ import annotations

from repairledger.guardrails import (
    contains_placeholder_only,
    contains_unredacted_secret,
    has_concrete_suggested_fix,
    has_reproduction_signal,
    validate_observed_contents,
)


class TestGuardrails:
    def test_placeholder_detection(self) -> None:
        assert contains_placeholder_only("TBD")
        assert contains_placeholder_only("TODO: fill this in")
        assert contains_placeholder_only("<fill>")
        assert contains_placeholder_only("n/a")
        assert contains_placeholder_only("unknown")
        assert contains_placeholder_only("")
        assert not contains_placeholder_only("A real description.")

    def test_placeholder_detection_case_insensitive(self) -> None:
        assert contains_placeholder_only("tbd")
        assert contains_placeholder_only("N/A")

    def test_secret_detection(self) -> None:
        assert contains_unredacted_secret("api_key=sk-1234567890abcdef")
        assert contains_unredacted_secret(
            "token = ghp_abcdefghijklmnopqrstuvwxyz123456"
        )
        assert contains_unredacted_secret("Authorization: Bearer eyJhbGci")
        assert contains_unredacted_secret("password=supersecret")
        assert contains_unredacted_secret("secret = my-secret-value")
        assert not contains_unredacted_secret("No secrets here.")

    def test_reproduction_signal(self) -> None:
        assert has_reproduction_signal("1. Step one.\n2. Step two.")
        assert has_reproduction_signal("- bullet point\n- another")
        assert has_reproduction_signal("```\ncode block\n```")
        assert has_reproduction_signal("Not reproducible yet.")
        assert not has_reproduction_signal("")
        assert not has_reproduction_signal("Short.")

    def test_concrete_suggested_fix(self) -> None:
        assert has_concrete_suggested_fix("Add validation logic to the linting step.")
        assert has_concrete_suggested_fix("Make the parser field-aware.")
        assert has_concrete_suggested_fix("Remove the broken assertion.")
        assert not has_concrete_suggested_fix("")
        assert not has_concrete_suggested_fix("Fix the issue.")
        assert not has_concrete_suggested_fix("Maybe look into it.")

    def test_observed_rejects_missing_required(self) -> None:
        contents: dict[str, str] = {}
        metadata: dict[str, str] = {}
        issues = validate_observed_contents(contents, metadata)
        assert len(issues) > 0

    def test_observed_rejects_placeholder_required(self) -> None:
        contents = {
            "summary": "TBD",
            "context": "Some context.",
            "tool_call": "command",
            "expected_behavior": "Expected.",
            "actual_behavior": "Actual.",
            "reproduction": "1. Step one.\n2. Step two.",
            "impact": "This matters because it blocks workflow.",
            "suggested_fix": "Add validation logic.",
        }
        metadata = {
            "target_tool": "tool",
            "observation_kind": "tool_failure",
            "severity": "high",
        }
        issues = validate_observed_contents(contents, metadata)
        assert any("placeholder" in i.lower() for i in issues)

    def test_observed_rejects_identical_expected_actual(self) -> None:
        contents = {
            "summary": "A real summary.",
            "context": "Some context.",
            "tool_call": "command",
            "expected_behavior": "Same thing.",
            "actual_behavior": "Same thing.",
            "reproduction": "1. Step one.\n2. Step two.",
            "impact": "This matters because it blocks workflow.",
            "suggested_fix": "Add validation logic.",
        }
        metadata = {
            "target_tool": "tool",
            "observation_kind": "tool_failure",
            "severity": "high",
        }
        issues = validate_observed_contents(contents, metadata)
        assert any("identical" in i.lower() for i in issues)

    def test_observed_rejects_unredacted_secrets(self) -> None:
        contents = {
            "summary": "Found an API key.",
            "context": "api_key=sk-1234567890abcdef",
            "tool_call": "command",
            "expected_behavior": "Expected.",
            "actual_behavior": "Actual.",
            "reproduction": "1. Step one.\n2. Step two.",
            "impact": "This matters because it blocks workflow.",
            "suggested_fix": "Add validation logic.",
        }
        metadata = {
            "target_tool": "tool",
            "observation_kind": "tool_failure",
            "severity": "high",
        }
        issues = validate_observed_contents(contents, metadata)
        assert any("secret" in i.lower() for i in issues)

    def test_observed_accepts_valid_example(self) -> None:
        contents = {
            "summary": (
                "Taskledger rejected a plan because it contained "
                "the word `later` in contextual prose."
            ),
            "context": "The agent was entering a plan via the Taskledger skill.",
            "tool_call": "taskledger plan set --stdin",
            "expected_behavior": "Accept contextual use of the term.",
            "actual_behavior": "Rejected the full plan.",
            "reproduction": (
                "1. Submit plan with `later` in quoted context.\n"
                "2. Run lint.\n"
                "3. Observe rejection."
            ),
            "impact": "Blocks agent plan entry without content rewrite.",
            "suggested_fix": (
                "Make the banned-term lint field-aware or ignore quoted sections."
            ),
        }
        metadata = {
            "target_tool": "taskledger",
            "observation_kind": "validation_false_positive",
            "severity": "high",
        }
        issues = validate_observed_contents(contents, metadata)
        assert len(issues) == 0
