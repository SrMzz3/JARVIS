from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

try:
    import tomllib
except ModuleNotFoundError:
    import tomli as tomllib

AUTONOMY_LEVELS = ("strict", "balanced")


def default_home() -> Path:
    root = os.environ.get("OPENJARVIS_HOME")
    base = Path(root) if root else Path.home() / ".openjarvis"
    return Path(os.environ.get("JARVIS_HOME", base / "jarvis_core")).expanduser()


@dataclass(frozen=True)
class Settings:
    home: Path
    allowed_dirs: tuple[Path, ...]
    autonomy: str = "strict"
    consult_enabled: bool = False
    cross_check: int = 1

    @property
    def db_path(self) -> Path:
        return self.home / "jarvis.db"

    @property
    def settings_path(self) -> Path:
        return self.home / "settings.toml"


def load_settings(home: Path | None = None) -> Settings:
    home = (home or default_home()).expanduser()
    data = _read_toml(home / "settings.toml").get("permissions", {})
    autonomy = data.get("autonomy", "strict")
    if autonomy not in AUTONOMY_LEVELS:
        raise ValueError(f"autonomy must be one of {AUTONOMY_LEVELS}, got {autonomy!r}")
    dirs = data.get("allowed_dirs") or [str(Path.home() / "Jarvis")]
    consult = _read_toml(home / "settings.toml").get("consult", {})
    cross_check = int(consult.get("cross_check", 1))
    if not 1 <= cross_check <= 3:
        raise ValueError(f"cross_check must be between 1 and 3, got {cross_check}")
    return Settings(
        home=home,
        allowed_dirs=tuple(Path(d).expanduser().resolve() for d in dirs),
        autonomy=autonomy,
        consult_enabled=bool(consult.get("enabled", False)),
        cross_check=cross_check,
    )


def _read_toml(path: Path) -> dict:
    if not path.exists():
        return {}
    with path.open("rb") as fh:
        return tomllib.load(fh)
