# Repairledger Skill

See [SKILL.md](./SKILL.md) for the full agent skill documentation.

This directory contains the Repairledger coding-agent skill, including:

- **SKILL.md**: Full agent instructions for using Repairledger during primary coding tasks.

Repairledger is a **user-global** ledger: a single config at
`~/.config/ledger/repairledger.toml` and a single data path at
`~/.local/share/ledger/repairledger/`. Agents log observations from any
source repository without writing into the current source tree.
