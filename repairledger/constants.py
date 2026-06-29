from __future__ import annotations

COMPONENT_DEFINITIONS: tuple[tuple[str, str, str, int, bool], ...] = (
    ("summary", "components/00-summary.md", "Summary", 0, True),
    ("context", "components/10-context.md", "Context", 10, True),
    ("tool_call", "components/20-tool-call.md", "Tool call or command", 20, True),
    (
        "expected_behavior",
        "components/30-expected-behavior.md",
        "Expected behavior",
        30,
        True,
    ),
    (
        "actual_behavior",
        "components/40-actual-behavior.md",
        "Actual behavior",
        40,
        True,
    ),
    (
        "reproduction",
        "components/50-reproduction.md",
        "Reproduction steps",
        50,
        True,
    ),
    ("impact", "components/60-impact.md", "Impact", 60, True),
    (
        "workaround",
        "components/70-workaround.md",
        "Workaround",
        70,
        False,
    ),
    (
        "diagnosis",
        "components/80-diagnosis.md",
        "Diagnosis or hypothesis",
        80,
        False,
    ),
    (
        "suggested_fix",
        "components/90-suggested-fix.md",
        "Suggested fix",
        90,
        True,
    ),
    (
        "validation",
        "components/95-validation.md",
        "Validation plan",
        95,
        False,
    ),
    ("notes", "components/99-notes.md", "Notes", 99, False),
)

VALID_STATUSES: set[str] = {
    "new",
    "observed",
    "triaged",
    "fixed",
    "wont_fix",
    "invalid",
    "archived",
}

VALID_TRANSITIONS: dict[str, set[str]] = {
    "new": {"observed", "triaged", "invalid", "archived"},
    "observed": {"triaged", "fixed", "wont_fix", "invalid", "archived"},
    "triaged": {"fixed", "wont_fix", "invalid", "archived", "observed"},
    "fixed": {"triaged", "archived"},
    "wont_fix": {"triaged", "archived"},
    "invalid": {"triaged", "archived"},
    "archived": set(),
}

VALID_OBSERVATION_KINDS: set[str] = {
    "tool_failure",
    "cli_bug",
    "validation_false_positive",
    "validation_false_negative",
    "prompt_gap",
    "skill_gap",
    "docs_gap",
    "ux_pain",
    "flaky_behavior",
    "performance",
    "integration_gap",
    "data_loss_risk",
    "improvement",
    "other",
}

VALID_SEVERITIES: set[str] = {"info", "low", "medium", "high", "critical"}

REPAIRLEDGER_CONFIG_FILENAMES = ("repairledger.toml", ".repairledger.toml")
DEFAULT_REPAIRLEDGER_CONFIG_FILENAME = "repairledger.toml"
DEFAULT_REPAIRLEDGER_DIR = ".repairledger"
STORAGE_FILENAME = "storage.yaml"

RENDERED_REPAIR_SCHEMA = "repairledger.rendered_repair.v1"
REPAIRLEDGER_REPORT_SCHEMA = "repairledger.report.v1"
DEFAULT_REPORT_STATUSES = {"new", "observed", "triaged"}
REPAIRLEDGER_BUNDLE_SCHEMA = "repairledger.structured_repair.v1"

# Global config / data path constants
GLOBAL_CONFIG_ENV = "REPAIRLEDGER_CONFIG"
DEFAULT_CONFIG_SUBDIR = "ledger"
DEFAULT_GLOBAL_CONFIG_FILENAME = "repairledger.toml"
DEFAULT_DATA_SUBDIR = "ledger/repairledger"
DEFAULT_EXPORTS_DIRNAME = "exports"
DEFAULT_REPORTS_DIRNAME = "reports"
DEFAULT_REPAIRS_DIRNAME = "repairs"
DATA_LOCK_FILENAME = ".repairledger.lock"
INIT_LOCK_SUFFIX = ".lock"
LOCK_TIMEOUT_SECONDS = 10.0
SUPPORTED_CONFIG_VERSIONS: tuple[int, ...] = (1,)
CONFIG_VERSION = 1
