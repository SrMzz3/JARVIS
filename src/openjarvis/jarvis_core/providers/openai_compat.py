from __future__ import annotations

import os
from typing import Mapping

import httpx

from openjarvis.jarvis_core.providers.base import (
    AuthError,
    Completion,
    ProviderError,
    ProviderUnavailable,
    RateLimited,
)

CONSULTANT_PROMPT = (
    "Você é um consultor. Responda de forma curta e objetiva, no idioma da pergunta. "
    "Se não tiver certeza ou não souber, diga isso claramente em vez de inventar."
)
MAX_RETRY_AFTER = 86400.0


class OpenAICompatible:
    def __init__(
        self,
        name: str,
        base_url: str,
        model: str,
        api_key_env: str = "",
        timeout: float = 30.0,
        max_tokens: int = 400,
        transport: httpx.BaseTransport | None = None,
        environ: Mapping[str, str] | None = None,
    ):
        self.name = name
        self._url = base_url.rstrip("/") + "/chat/completions"
        self._model = model
        self._key_env = api_key_env
        self._timeout = timeout
        self._max_tokens = max_tokens
        self._transport = transport
        self._environ = environ if environ is not None else os.environ

    def complete(self, prompt: str) -> Completion:
        key = self._key()
        headers = {"Authorization": f"Bearer {key}"} if key else {}
        body = {
            "model": self._model,
            "max_tokens": self._max_tokens,
            "temperature": 0.2,
            "messages": [
                {"role": "system", "content": CONSULTANT_PROMPT},
                {"role": "user", "content": prompt},
            ],
        }
        response = self._post(body, headers, key)
        return self._parse(response, key)

    def _key(self) -> str:
        if not self._key_env:
            return ""
        key = self._environ.get(self._key_env, "").strip()
        if not key:
            raise AuthError(f"variável {self._key_env} não definida")
        return key

    def _post(self, body: dict, headers: dict, key: str) -> httpx.Response:
        try:
            with httpx.Client(timeout=self._timeout, transport=self._transport) as client:
                response = client.post(self._url, json=body, headers=headers)
        except httpx.TimeoutException:
            raise ProviderUnavailable("tempo esgotado") from None
        except httpx.HTTPError as err:
            raise ProviderUnavailable(f"falha de conexão ({type(err).__name__})") from None
        status = response.status_code
        if status == 429:
            raise RateLimited("limite de uso atingido", _retry_after(response))
        if status in (401, 403):
            raise AuthError(f"credencial recusada (HTTP {status})")
        if status >= 500:
            raise ProviderUnavailable(f"erro do servidor (HTTP {status})")
        if status >= 400:
            raise ProviderError(f"pedido recusado (HTTP {status}): {_snippet(response, key)}")
        return response

    def _parse(self, response: httpx.Response, key: str) -> Completion:
        try:
            text = response.json()["choices"][0]["message"]["content"]
        except (ValueError, KeyError, IndexError, TypeError):
            raise ProviderError("resposta em formato inesperado") from None
        if not isinstance(text, str) or not text.strip():
            raise ProviderError("resposta vazia")
        return Completion(text.strip(), self._model)


def _retry_after(response: httpx.Response) -> float | None:
    try:
        seconds = float(response.headers.get("retry-after", ""))
    except ValueError:
        return None
    return min(max(seconds, 1.0), MAX_RETRY_AFTER)


def _snippet(response: httpx.Response, key: str) -> str:
    text = response.text[:200]
    return text.replace(key, "***") if key else text
