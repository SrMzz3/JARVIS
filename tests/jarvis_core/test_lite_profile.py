from pathlib import Path

from openjarvis.core.config import load_config

PROFILE = Path(__file__).parents[2] / "configs" / "openjarvis" / "jarvis-lite.toml"


def test_lite_profile_loads_and_avoids_heavy_features(tmp_path, monkeypatch):
    monkeypatch.setenv("OPENJARVIS_HOME", str(tmp_path / "oj"))
    cfg = load_config(PROFILE)
    assert cfg.engine.default == "ollama"
    assert cfg.agent.context_from_memory is False
    assert cfg.tools.mcp.enabled is False
    assert cfg.analytics.enabled is False
    assert cfg.telemetry.enabled is False
    assert cfg.intelligence.max_tokens <= 512


def test_lite_requirements_exclude_heavy_packages():
    text = (PROFILE.parents[2] / "requirements-lite.txt").read_text().lower()
    for heavy in ("datasets", "nvidia", "posthog", "torch", "numpy", "google", "openai"):
        assert heavy not in text
