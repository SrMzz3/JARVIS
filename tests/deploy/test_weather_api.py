from unittest.mock import Mock

import requests

from openjarvis.jarvis_core import weather_api


def test_weather_calls_external_api_from_python(monkeypatch):
    location = Mock()
    location.json.return_value = {"results": [{"name": "Campos do Jordão", "latitude": -22.7, "longitude": -45.6, "country": "Brasil"}]}
    forecast = Mock()
    forecast.json.return_value = {"current": {"temperature_2m": 18, "relative_humidity_2m": 60}}
    calls = []

    def fake_get(url, **kwargs):
        calls.append((url, kwargs))
        return location if "geocoding" in url else forecast

    monkeypatch.setattr(requests, "get", fake_get)
    result = weather_api.get_weather("Campos do Jordão")
    assert result["source"] == "Open-Meteo"
    assert result["current"]["temperature_2m"] == 18
    assert len(calls) == 2
    assert all(call[1]["timeout"] == 10 for call in calls)


def test_weather_timeout_is_handled(monkeypatch):
    def timeout(*args, **kwargs):
        raise requests.Timeout("timeout")

    monkeypatch.setattr(requests, "get", timeout)
    try:
        weather_api.get_weather("Campos do Jordão")
    except weather_api.WeatherAPIError as exc:
        assert "demorou demais" in str(exc)
    else:
        raise AssertionError("WeatherAPIError esperado")
