from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class RepairledgerError(Exception):
    code: str
    message: str
    remediation: list[str] = field(default_factory=list)
    exit_code: int = 2

    def __str__(self) -> str:
        return self.message

    def to_dict(self) -> dict[str, object]:
        return {
            "code": self.code,
            "message": self.message,
            "remediation": self.remediation,
            "exit_code": self.exit_code,
        }
