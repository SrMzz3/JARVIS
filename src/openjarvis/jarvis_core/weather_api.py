"""Consulta a API pública Open-Meteo usando requests no backend Python."""
from __future__ import annotations

import requests

GEOCODING_URL = "https://geocoding-api.open-meteo.com/v1/search"
FORECAST_URL = "https://api.open-meteo.com/v1/forecast"


class WeatherAPIError(RuntimeError):
    """Erro ao consultar ou interpretar a API meteorológica."""


def get_weather(city: str) -> dict:
    city = city.strip()
    if not city:
        raise ValueError("Informe o nome de uma cidade.")
    try:
        location_response = requests.get(
            GEOCODING_URL,
            params={"name": city, "count": 1, "language": "pt", "format": "json"},
            timeout=10,
        )
        location_response.raise_for_status()
        locations = location_response.json().get("results") or []
        if not locations:
            raise WeatherAPIError(f"Não encontrei a cidade: {city}.")

        location = locations[0]
        weather_response = requests.get(
            FORECAST_URL,
            params={
                "latitude": location["latitude"],
                "longitude": location["longitude"],
                "current": "temperature_2m,relative_humidity_2m,apparent_temperature,precipitation,weather_code,wind_speed_10m",
                "timezone": "auto",
            },
            timeout=10,
        )
        weather_response.raise_for_status()
        current = weather_response.json().get("current")
        if not current:
            raise WeatherAPIError("A API não retornou as condições atuais.")
        return {
            "city": location.get("name", city),
            "region": location.get("admin1", ""),
            "country": location.get("country", ""),
            "current": current,
            "source": "Open-Meteo",
        }
    except requests.Timeout as exc:
        raise WeatherAPIError("A consulta do clima demorou demais. Tente novamente.") from exc
    except requests.RequestException as exc:
        raise WeatherAPIError("Não foi possível consultar o serviço meteorológico.") from exc
    except (KeyError, TypeError) as exc:
        raise WeatherAPIError("A resposta do serviço meteorológico veio em formato inesperado.") from exc
