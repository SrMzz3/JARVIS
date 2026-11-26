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
