import pytest

from openjarvis.jarvis_core.providers import load_providers


def write(tmp_path, text):
    (tmp_path / "providers.toml").write_text(text)
    return tmp_path


ENTRY = '''
[[providers]]
name = "{name}"
base_url = "{url}"
model = "m"
{extra}
'''


def entry(name="a", url="https://api.test/v1", extra=""):
    return ENTRY.format(name=name, url=url, extra=extra)


def test_missing_file_means_no_providers(tmp_path):
    loaded = load_providers(tmp_path)
    assert loaded.providers == [] and loaded.limits == {}


def test_order_limits_and_disabled_entries(tmp_path):
    text = (entry("primeiro", extra='daily_requests = 50\nper_minute = 5')
            + entry("desligado", extra="enabled = false") + entry("segundo"))
    loaded = load_providers(write(tmp_path, text))
    assert [p.name for p in loaded.providers] == ["primeiro", "segundo"]
    assert loaded.limits["primeiro"].daily_requests == 50
    assert loaded.limits["primeiro"].per_minute == 5
    assert loaded.limits["segundo"].daily_requests is None


def test_plain_http_is_only_allowed_for_localhost(tmp_path):
    assert load_providers(write(tmp_path, entry(url="http://127.0.0.1:11434/v1"))).providers
    assert load_providers(write(tmp_path, entry(url="http://localhost:11434/v1"))).providers
    with pytest.raises(ValueError, match="https"):
        load_providers(write(tmp_path, entry(url="http://api.exemplo.com/v1")))
    with pytest.raises(ValueError, match="https"):
        load_providers(write(tmp_path, entry(url="ftp://x")))


def test_literal_keys_in_the_file_are_rejected(tmp_path):
    with pytest.raises(ValueError, match="api_key_env"):
        load_providers(write(tmp_path, entry(extra='api_key = "sk-123"')))


@pytest.mark.parametrize("extra", ['api_key_env = "sk-minha-chave-123"', 'api_key_env = "minuscula"'])
def test_key_env_must_be_a_variable_name(tmp_path, extra):
    with pytest.raises(ValueError, match="NOME"):
        load_providers(write(tmp_path, entry(extra=extra)))


def test_invalid_entries_are_reported(tmp_path):
    with pytest.raises(ValueError, match="repetido"):
        load_providers(write(tmp_path, entry("x") + entry("x")))
    with pytest.raises(ValueError, match="desconhecido"):
        load_providers(write(tmp_path, entry(extra='kind = "magia"')))
    with pytest.raises(ValueError, match="model"):
        load_providers(write(tmp_path, '[[providers]]\nname = "a"\nbase_url = "https://x.test"\n'))
    with pytest.raises(ValueError, match="name"):
        load_providers(write(tmp_path, '[[providers]]\nbase_url = "https://x.test"\nmodel = "m"\n'))


def test_example_file_ships_disabled(tmp_path):
    from pathlib import Path

    example = Path(__file__).parents[2] / "configs" / "openjarvis" / "jarvis-providers.example.toml"
    (tmp_path / "providers.toml").write_text(example.read_text())
    assert load_providers(tmp_path).providers == []


def test_environment_providers_are_loaded_without_account_provider_file(tmp_path, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-gemini")
    monkeypatch.setenv("GROQ_API_KEY", "test-groq")
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    monkeypatch.setenv("JARVIS_DEPLOYMENT", "online")
    monkeypatch.delenv("OLLAMA_BASE_URL", raising=False)
    loaded = load_providers(tmp_path)
    assert [p.name for p in loaded.providers] == ["gemini", "groq"]
    assert loaded.limits["gemini"].per_minute == 10


def test_online_ollama_requires_explicit_remote_url(tmp_path, monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    monkeypatch.setenv("JARVIS_DEPLOYMENT", "online")
    monkeypatch.delenv("OLLAMA_BASE_URL", raising=False)
    assert load_providers(tmp_path).providers == []
    monkeypatch.setenv("OLLAMA_BASE_URL", "https://ollama.example.test/v1")
    assert [p.name for p in load_providers(tmp_path).providers] == ["ollama"]


def test_local_ollama_can_be_configured_explicitly(tmp_path, monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    monkeypatch.setenv("JARVIS_DEPLOYMENT", "local")
    monkeypatch.setenv("OLLAMA_BASE_URL", "http://127.0.0.1:11434/v1")
    assert [p.name for p in load_providers(tmp_path).providers] == ["ollama"]


def test_openai_and_google_legacy_environment_keys_are_supported(tmp_path, monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    monkeypatch.delenv("OLLAMA_BASE_URL", raising=False)
    monkeypatch.setenv("GOOGLE_API_KEY", "test-google")
    monkeypatch.setenv("OPENAI_API_KEY", "test-openai")
    monkeypatch.setenv("JARVIS_DEPLOYMENT", "online")
    loaded = load_providers(tmp_path)
    assert [provider.name for provider in loaded.providers] == ["gemini", "openai"]
    assert loaded.providers[0]._key_env == "GOOGLE_API_KEY"
    assert loaded.providers[1]._key_env == "OPENAI_API_KEY"
    assert loaded.providers[1]._model == "gpt-4.1-mini"


def test_gemini_key_takes_precedence_over_google_alias(tmp_path, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "primary")
    monkeypatch.setenv("GOOGLE_API_KEY", "alias")
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    monkeypatch.delenv("OLLAMA_BASE_URL", raising=False)
    loaded = load_providers(tmp_path)
    assert [provider.name for provider in loaded.providers] == ["gemini"]
    assert loaded.providers[0]._key_env == "GEMINI_API_KEY"
