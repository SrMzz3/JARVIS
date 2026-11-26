from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path


class Risk(str, Enum):
    READ = "read"
    WRITE = "write"
    DESTRUCTIVE = "destructive"
    EXTERNAL = "external"
    SYSTEM = "system"
    MEMORY = "memory"


class Verdict(str, Enum):
    ALLOW = "allow"
    ASK = "ask"
    DENY = "deny"


ALWAYS_ASK = (Risk.DESTRUCTIVE, Risk.EXTERNAL, Risk.SYSTEM)
PATH_RISKS = (Risk.READ, Risk.WRITE, Risk.DESTRUCTIVE)
PROTECTED_NAMES = (".env", ".netrc", "id_rsa", "id_ed25519")


@dataclass(frozen=True)
class Action:
    risk: Risk
    description: str
    tool: str = ""
    paths: tuple[Path, ...] = ()


@dataclass(frozen=True)
class Decision:
    verdict: Verdict
    reason: str


def default_protected(home: Path, jarvis_home: Path) -> tuple[Path, ...]:
    candidates = (
        home / ".ssh",
        home / ".gnupg",
        home / ".aws",
        home / ".config" / "gcloud",
        jarvis_home,
        Path("/etc"),
        Path("/boot"),
        Path("/root"),
        Path("/proc"),
        Path("/sys"),
    )
    home = home.resolve()
    return tuple(p for p in candidates if not home.is_relative_to(p.resolve()))


@dataclass
class Policy:
    allowed_dirs: tuple[Path, ...]
    autonomy: str = "strict"
    protected: tuple[Path, ...] = field(default=())

    def __post_init__(self) -> None:
        if self.autonomy not in ("strict", "balanced"):
            raise ValueError(f"unknown autonomy level: {self.autonomy!r}")
        self.allowed_dirs = tuple(_resolve(p) for p in self.allowed_dirs)
        self.protected = tuple(_resolve(p) for p in self.protected)

    def evaluate(self, action: Action) -> Decision:
        if not isinstance(action.risk, Risk):
            return Decision(Verdict.DENY, "unknown risk level")

        paths = tuple(_resolve(p) for p in action.paths)
        blocked = next((p for p in paths if self._is_protected(p)), None)
        if blocked is not None:
            return Decision(Verdict.DENY, f"protected location: {blocked}")

        if action.risk is Risk.MEMORY:
            return Decision(Verdict.ALLOW, "own memory, reviewable by the user")

        inside = all(self._is_allowed(p) for p in paths)
        if action.risk in PATH_RISKS and not inside:
            return self._outside(action)
        if action.risk in ALWAYS_ASK:
            return Decision(Verdict.ASK, f"{action.risk.value} actions need explicit approval")
        if action.risk is Risk.WRITE and self.autonomy == "strict":
            return Decision(Verdict.ASK, "strict mode: writes need approval")
        return Decision(Verdict.ALLOW, "within allowed directories")

    def _outside(self, action: Action) -> Decision:
        if action.risk is Risk.READ:
            return Decision(Verdict.ASK, "reading outside allowed directories")
        return Decision(Verdict.DENY, f"{action.risk.value} outside allowed directories")

    def _is_allowed(self, path: Path) -> bool:
        return any(path.is_relative_to(root) for root in self.allowed_dirs)

    def _is_protected(self, path: Path) -> bool:
        if path.name in PROTECTED_NAMES:
            return True
        return any(path.is_relative_to(root) for root in self.protected)


def _resolve(path: Path | str) -> Path:
    return Path(path).expanduser().resolve()
