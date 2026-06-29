---
name: repairledger
description: Repairledger is a user-global CLI for recording durable repair observations during primary coding-agent tasks. Use it when you discover a tool failure, validation false positive, unclear contract, missing documentation, skill gap, workflow pain, or concrete improvement opportunity.
license: Apache-2.0
compatibility: opencode
metadata:
  audience: coding-agents
  workflow: release-management
---

# Repairledger Agent Skill

Repairledger is a user-global CLI for recording durable repair observations. A single config lives at `~/.config/ledger/repairledger.toml` and a single data path at `~/.local/share/ledger/repairledger/`. You can run `repairledger log` from any source repository without writing into the current source tree.

## When to use Repairledger

- A tool or command returned an unexpected error.
- Lint or validation rejected something it should have accepted.
- Documentation was missing or misleading.
- A workflow step was unnecessarily difficult.
- You identified an improvement that would help future agents.

## When NOT to use Repairledger

- Do not replace an issue tracker. Repairledger records observations; humans create formal issues.
- Do not fix tools directly. Just record the observation.
- Do not block the primary task. Log quickly and continue.
- Do not store secrets or raw credentials.

## Important note on global config

> Do not initialize Repairledger inside the current source repository. Repairledger is user-global. If `repairledger --json status` reports missing config, run `repairledger init`; it creates the global config and data path.

If you are working in a source repo and need to log an observation:

```bash
# From inside any source repo
repairledger --json status   # no --root needed
repairledger log --title "..." --target-tool mytool --kind ... --severity ... --summary "..."
```

## Workflow

### 1. Check status and init

```bash
repairledger --json status
repairledger init
```

### 2. Log an observation

Use `repairledger log` for simple cases:

```bash
repairledger log \
  --title "Tool X rejects valid input" \
  --target-tool tool-x \
  --kind validation_false_positive \
  --severity high \
  --summary "Tool X rejected a valid config." \
  --context "The agent was configuring tool-x." \
  --tool-call "tool-x validate config.yaml" \
  --expected "Config should pass." \
  --actual "Config was rejected." \
  --reproduction "1. Run validate. 2. Observe rejection." \
  --impact "Blocks agent workflow." \
  --suggested-fix "Make validation field-aware." \
  --status observed
```

`repairledger log` returns the new repair ID in JSON. Capture it for later
mutating commands.

### 3. Use structured bundles for complex observations

```bash
cat <<'JSON' | repairledger repair apply --file -
{
  "schema": "repairledger.structured_repair.v1",
  "operation": "create",
  "repair": {
    "title": "Taskledger lint rejects 'later' in quoted context",
    "target_tool": "taskledger",
    "target_project": "taskledger",
    "kind": "validation_false_positive",
    "severity": "high",
    "status": "observed",
    "discovered_during": "Using taskledger skill to implement feature A",
    "related_refs": ["tl:task-0024"],
    "tags": ["lint", "agent-workflow"],
    "components": {
      "summary": "Taskledger rejected a plan because it contained the word 'later' in contextual prose.",
      "context": "The agent was entering a plan via the Taskledger skill.",
      "tool_call": "taskledger plan set --stdin",
      "expected_behavior": "The lint should reject vague scheduling terms only in actionable timing fields.",
      "actual_behavior": "The lint rejected the full plan because 'later' appeared in unrelated context.",
      "reproduction": "1. Submit a plan containing 'later' in a quoted example or context section.\n2. Run plan lint.\n3. Observe rejection.",
      "impact": "The agent could not store a valid implementation plan without rewriting harmless context.",
      "workaround": "Replace the word with a synonym before submitting the plan.",
      "diagnosis": "The lint likely scans raw full text instead of field-aware sections.",
      "suggested_fix": "Make the banned-term lint field-aware or ignore quoted/context sections.",
      "validation": "Add a regression test proving 'later' in context is accepted while 'later' in actionable scheduling remains rejected."
    }
  }
}
JSON
```

### 4. Validate and build

```bash
repairledger repair validate --repair repair-0001 --for-observed
repairledger repair build --repair repair-0001
```

When more than one repair exists, the mutating `repair build` command
requires an explicit `--repair REPAIR_ID`. Always pass the ID returned by
`repairledger log`.

### 5. Export the report

```bash
repairledger report export
# Writes ~/.local/share/ledger/repairledger/exports/repairledger-report.md
```

## Secret redaction rules

Before marking as `observed`, ensure:

- No `api_key=`, `token=`, `password=`, `secret=` or similar unredacted patterns.
- No `Authorization: Bearer <token>` headers.
- Replace secrets with `<redacted>` or environment variable references.

## Important notes

- Repairledger does not fix tools directly. It records observations.
- Always run the primary task first, then export the report.
- The aggregate report is the handoff artifact for human maintainers.
- Repairledger is user-global. Never create a `repairledger.toml` inside a
  source repository.
