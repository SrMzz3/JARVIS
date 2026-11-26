import json

import httpx
import pytest

from openjarvis.jarvis_core.providers import (
    AuthError,
    OpenAICompatible,
    ProviderError,
    ProviderUnavailable,
    RateLimited,
)

SECRET = "sk-SEGREDO-123"


def provider(handler, key_env="MINHA_CHAVE", environ=None):
    environ = {"MINHA_CHAVE": SECRET} if environ is None else environ
    return OpenAICompatible(
        "teste", "https://api.exemplo.test/v1/", "modelo-x", api_key_env=key_env,
        transport=httpx.MockTransport(handler), environ=environ,
    )


def reply(text="olá"):
    return lambda request: httpx.Response(200, json={"choices": [{"message": {"content": text}}]})


def test_successful_completion_and_request_shape():
    seen = {}

    def handler(request):
        seen["url"], seen["auth"] = str(request.url), request.headers.get("authorization")
        seen["body"] = json.loads(request.content)
        return reply("  Resposta  ")(request)

    result = provider(handler).complete("qual a capital da França?")
    assert result.text == "Resposta" and result.model == "modelo-x"
    assert seen["url"] == "https://api.exemplo.test/v1/chat/completions"
    assert seen["auth"] == f"Bearer {SECRET}"
    assert seen["body"]["model"] == "modelo-x"
    roles = [m["role"] for m in seen["body"]["messages"]]
    assert roles == ["system", "user"]
    assert seen["body"]["messages"][1]["content"] == "qual a capital da França?"


def test_no_authorization_header_for_keyless_local_servers():
    seen = {}

    def handler(request):
        seen["headers"] = dict(request.headers)
        return reply()(request)

    provider(handler, key_env="").complete("oi")
    assert "authorization" not in seen["headers"]


def test_missing_key_fails_before_any_request():
    calls = []

    def handler(request):
        calls.append(request)
        return reply()(request)

    with pytest.raises(AuthError, match="MINHA_CHAVE"):
        provider(handler, environ={}).complete("oi")
    assert calls == []


@pytest.mark.parametrize("header, expected", [
    ("30", 30.0), ("0", 1.0), ("999999", 86400.0), ("abc", None), (None, None),
])
def test_rate_limit_reads_retry_after(header, expected):
    headers = {"retry-after": header} if header is not None else {}
    handler = lambda request: httpx.Response(429, headers=headers)
    with pytest.raises(RateLimited) as caught:
        provider(handler).complete("oi")
    assert caught.value.retry_after == expected


@pytest.mark.parametrize("status, error", [
    (401, AuthError), (403, AuthError), (500, ProviderUnavailable),
    (503, ProviderUnavailable), (400, ProviderError), (404, ProviderError),
])
def test_status_codes_map_to_error_types(status, error):
    with pytest.raises(error) as caught:
        provider(lambda request: httpx.Response(status, text="falha")).complete("oi")
    assert type(caught.value) is error


@pytest.mark.parametrize("failure", [httpx.ConnectTimeout("t"), httpx.ConnectError("c"), httpx.ReadError("r")])
def test_network_failures_are_unavailable(failure):
    def handler(request):
        raise failure

    with pytest.raises(ProviderUnavailable):
        provider(handler).complete("oi")


@pytest.mark.parametrize("body", [
    {"choices": []}, {"choices": [{"message": {}}]}, {"erro": "x"},
    {"choices": [{"message": {"content": "   "}}]}, {"choices": [{"message": {"content": 5}}]},
])
def test_malformed_or_empty_responses_are_errors(body):
    with pytest.raises(ProviderError):
        provider(lambda request: httpx.Response(200, json=body)).complete("oi")


def test_non_json_response_is_an_error():
    with pytest.raises(ProviderError):
        provider(lambda request: httpx.Response(200, text="<html>")).complete("oi")


def test_the_key_never_leaks_into_error_messages():
    echo = lambda request: httpx.Response(400, text=f"chave inválida: {SECRET}")
    with pytest.raises(ProviderError) as caught:
        provider(echo).complete("oi")
    assert SECRET not in str(caught.value) and "***" in str(caught.value)
    for status in (401, 429, 500):
        with pytest.raises(Exception) as other:
            provider(lambda request, s=status: httpx.Response(s, text=SECRET)).complete("oi")
        assert SECRET not in str(other.value)
