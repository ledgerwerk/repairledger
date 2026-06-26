"""Tests for skill files."""

from __future__ import annotations

from pathlib import Path


class TestSkillFiles:
    def test_skill_md_exists(self) -> None:
        """skills/repairledger/SKILL.md exists."""
        skill_path = Path("skills/repairledger/SKILL.md")
        assert skill_path.exists(), f"{skill_path} not found"

    def test_skill_mentions_redaction(self) -> None:
        """Skill mentions secret redaction."""
        skill_path = Path("skills/repairledger/SKILL.md")
        content = skill_path.read_text()
        assert "redact" in content.lower() or "redaction" in content.lower()

    def test_skill_documents_bundle_workflow(self) -> None:
        """Skill documents structured bundle workflow."""
        skill_path = Path("skills/repairledger/SKILL.md")
        content = skill_path.read_text()
        assert "structured_repair" in content or "structured" in content.lower()

    def test_skill_documents_report_export(self) -> None:
        """Skill documents aggregate report export."""
        skill_path = Path("skills/repairledger/SKILL.md")
        content = skill_path.read_text()
        assert "report export" in content

    def test_skill_does_not_claim_fixes_tools(self) -> None:
        """Skill does not claim Repairledger fixes tools directly."""
        skill_path = Path("skills/repairledger/SKILL.md")
        content = skill_path.read_text()
        # Should say it records observations, not fixes
        assert "does not fix" in content.lower() or "record" in content.lower()
