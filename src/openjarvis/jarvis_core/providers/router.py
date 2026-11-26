from __future__ import annotations

import time
from collections import defaultdict, deque
from dataclasses import dataclass, field
from typing import Callable, Sequence

from openjarvis.jarvis_core.providers.base import (
    AuthError,
    Provider,
    ProviderError,
    ProviderUnavailable,
    RateLimited,
)
from openjarvis.jarvis_core.providers.ledger import Ledger

DEFAULT_RATE_LIMIT_COOLDOWN = 60.0
BREAKER_THRESHOLD = 3
BREAKER_COOLDOWN = 300.0
AUTH_COOLDOWN = 86400.0


@dataclass(frozen=True)
class Limits:
    daily_requests: int | None = None
    per_minute: int | None = None


@dataclass(frozen=True)
class Attempt:
    provider: str
    ok: bool
    detail: str


@dataclass(frozen=True)
class Answer:
    text: str
    provider: str
    model: str


class NoProviderAvailable(Exception):
    def __init__(self, attempts: Sequence[Attempt]):
        self.attempts = tuple(attempts)
        super().__init__(summarize(self.attempts))


def summarize(attempts: Sequence[Attempt]) -> str:
    if not attempts:
        return "nenhum provedor configurado"
    return "; ".join(f"{a.provider}: {a.detail}" for a in attempts)


@dataclass
class Status:
    name: str
    used_today: int
    daily_limit: int | None
    blocked_reason: str | None = None
    blocked_for: float = 0.0


class Router:
    def __init__(
        self,
        providers: Sequence[Provider],
        ledger: Ledger,
        limits: dict[str, Limits] | None = None,
        clock: Callable[[], float] = time.time,
    ):
        self._providers = list(providers)
        self._ledger = ledger
        self._limits = limits or {}
        self._clock = clock
        self._recent: dict[str, deque[float]] = defaultdict(deque)
        self.last_attempts: tuple[Attempt, ...] = ()

    @property
    def ledger(self) -> Ledger:
        return self._ledger

    @property
    def names(self) -> list[str]:
        return [p.name for p in self._providers]

    def ask_many(self, prompt: str, count: int = 1) -> list[Answer]:
        answers: list[Answer] = []
        attempts: list[Attempt] = []
        for provider in self._providers:
            if len(answers) >= count:
                break
            skipped = self._skip_reason(provider.name)
            if skipped:
                attempts.append(Attempt(provider.name, False, skipped))
                continue
            answer = self._try(provider, prompt, attempts)
            if answer:
                answers.append(answer)
        self.last_attempts = tuple(attempts)
        if not answers:
            raise NoProviderAvailable(attempts)
        return answers

    def ask(self, prompt: str) -> Answer:
        return self.ask_many(prompt, 1)[0]

    def status(self) -> list[Status]:
        report = []
        for provider in self._providers:
            block = self._ledger.blocked(provider.name)
            limit = self._limits.get(provider.name, Limits()).daily_requests
            report.append(Status(
                provider.name, self._ledger.used_today(provider.name), limit,
                block.reason if block else None,
                max(block.until - self._clock(), 0.0) if block else 0.0,
            ))
        return report

    def _skip_reason(self, name: str) -> str | None:
        block = self._ledger.blocked(name)
        if block:
            return f"em pausa ({block.reason}, volta em {max(int(block.until - self._clock()), 1)}s)"
        limits = self._limits.get(name, Limits())
        if limits.daily_requests is not None and self._ledger.used_today(name) >= limits.daily_requests:
            return "cota diária esgotada"
        if limits.per_minute is not None and self._minute_load(name) >= limits.per_minute:
            return "limite por minuto atingido"
        return None

    def _minute_load(self, name: str) -> int:
        window, now = self._recent[name], self._clock()
        while window and now - window[0] >= 60:
            window.popleft()
        return len(window)

    def _try(self, provider: Provider, prompt: str, attempts: list[Attempt]) -> Answer | None:
        name = provider.name
        self._ledger.record_request(name)
        self._recent[name].append(self._clock())
        try:
            completion = provider.complete(prompt)
        except RateLimited as err:
            self._ledger.block(name, err.retry_after or DEFAULT_RATE_LIMIT_COOLDOWN, "limite de uso")
            attempts.append(Attempt(name, False, "limite de uso atingido"))
        except AuthError as err:
            self._ledger.block(name, AUTH_COOLDOWN, "credencial")
            attempts.append(Attempt(name, False, str(err)))
        except ProviderUnavailable as err:
            if self._ledger.register_failure(name) >= BREAKER_THRESHOLD:
                self._ledger.block(name, BREAKER_COOLDOWN, "instável")
            attempts.append(Attempt(name, False, str(err)))
        except ProviderError as err:
            attempts.append(Attempt(name, False, str(err)))
        else:
            self._ledger.clear_failures(name)
            attempts.append(Attempt(name, True, "ok"))
            return Answer(completion.text, name, completion.model)
        return None
