from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol


class ProviderError(Exception):
    pass


class ProviderUnavailable(ProviderError):
    pass


class AuthError(ProviderError):
    pass


class RateLimited(ProviderError):
    def __init__(self, message: str = "limite atingido", retry_after: float | None = None):
        super().__init__(message)
        self.retry_after = retry_after


@dataclass(frozen=True)
class Completion:
    text: str
    model: str


class Provider(Protocol):
    name: str

    def complete(self, prompt: str) -> Completion: ...
