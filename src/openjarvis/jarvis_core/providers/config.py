from __future__ import annotations

import re
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Callable
from urllib.parse import urlparse

from openjarvis.jarvis_core.providers.base import Provider
from openjarvis.jarvis_core.providers.openai_compat import OpenAICompatible
from openjarvis.jarvis_core.providers.router import Limits
from openjarvis.jarvis_core.settings import _read_toml

LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}
ENV_NAME = re.compile(r"^[A-Z_][A-Z0-9_]*$")

KINDS: dict[str, Callable[..., Provider]] = {"openai_compatible": OpenAICompatible}


@dataclass(frozen=True)
class Loaded:
    providers: list[Provider]
    limits: dict[str, Limits]


def load_providers(home: Path) -> Loaded:
    entries = list(_read_toml(home / "providers.toml").get("providers", []))
    # Cloud providers are configured once through the hosting environment,
    # not copied into each account's private directory.
    # Accept both current and legacy Google variable names. Prefer GEMINI_API_KEY
    # when both are present so one credential never creates duplicate providers.
    gemini_key_env = next(
        (name for name in ("GEMINI_API_KEY", "GOOGLE_API_KEY") if os.getenv(name, "").strip()),
        None,
    )
    if gemini_key_env:
        entries.append({"name": "gemini", "base_url": "https://generativelanguage.googleapis.com/v1beta/openai",
                        "model": os.getenv("GEMINI_MODEL", "gemini-2.5-flash"),
                        "api_key_env": gemini_key_env, "timeout": 25, "per_minute": 10})
    if os.getenv("OPENAI_API_KEY", "").strip():
        entries.append({"name": "openai", "base_url": os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1"),
                        "model": os.getenv("OPENAI_MODEL", "gpt-4.1-mini"),
                        "api_key_env": "OPENAI_API_KEY", "timeout": 30, "per_minute": 10})
    if os.getenv("GROQ_API_KEY", "").strip():
        entries.append({"name": "groq", "base_url": "https://api.groq.com/openai/v1",
                        "model": os.getenv("GROQ_MODEL", "openai/gpt-oss-20b"),
                        "api_key_env": "GROQ_API_KEY", "timeout": 20, "per_minute": 10})
    ollama_url = os.getenv("OLLAMA_BASE_URL", "").strip()
    # Ollama is only added when its endpoint is explicitly configured.
    # On Render, localhost would be the cloud container, not the user's PC;
    # remote use therefore requires a private HTTPS tunnel URL.
    if ollama_url:
        entries.append({"name": "ollama", "base_url": ollama_url,
                        "model": os.getenv("OLLAMA_MODEL", "qwen2.5:1.5b"),
                        "api_key_env": os.getenv("OLLAMA_API_KEY_ENV", ""),
                        "timeout": float(os.getenv("OLLAMA_TIMEOUT", "90"))})
    providers: list[Provider] = []
    limits: dict[str, Limits] = {}
    for entry in entries:
        if not entry.get("enabled", True):
            continue
        name = _required(entry, "name")
        if name in limits:
            raise ValueError(f"provedor repetido: {name}")
        providers.append(_build(name, entry))
        limits[name] = Limits(entry.get("daily_requests"), entry.get("per_minute"))
    return Loaded(providers, limits)


def _build(name: str, entry: dict) -> Provider:
    if "api_key" in entry:
        raise ValueError(f"{name}: não coloque a chave no arquivo; use api_key_env com o nome da variável")
    kind = entry.get("kind", "openai_compatible")
    if kind not in KINDS:
        raise ValueError(f"{name}: tipo de provedor desconhecido ({kind})")
    base_url = _required(entry, "base_url", name)
    _check_url(name, base_url)
    key_env = entry.get("api_key_env", "")
    if key_env and not ENV_NAME.match(key_env):
        raise ValueError(f"{name}: api_key_env deve ser o NOME de uma variável de ambiente")
    return KINDS[kind](
        name=name, base_url=base_url, model=_required(entry, "model", name),
        api_key_env=key_env, timeout=float(entry.get("timeout", 30)),
    )


def _check_url(name: str, url: str) -> None:
    parsed = urlparse(url)
    if parsed.scheme == "https" and parsed.hostname:
        return
    if parsed.scheme == "http" and parsed.hostname in LOCAL_HOSTS:
        return
    raise ValueError(f"{name}: base_url precisa ser https (ou http apenas em localhost)")


def _required(entry: dict, key: str, owner: str = "provedor") -> str:
    value = entry.get(key)
    if not value or not isinstance(value, str):
        raise ValueError(f"{owner}: campo obrigatório ausente: {key}")
    return value
