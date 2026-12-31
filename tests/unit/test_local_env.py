from pathlib import Path

from aura.core.config import AppConfig, ConfigService, apply_env_overrides
from aura.core.env import load_dotenv


def test_load_dotenv_missing_file_is_noop(tmp_path: Path) -> None:
    assert load_dotenv(tmp_path / "nope.env") == {}


def test_load_dotenv_parses_and_respects_existing(monkeypatch, tmp_path: Path) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text(
        "# comment\nAURA_PROVIDER=ollama\nexport AURA_MODEL_NAME='qwen2.5-coder:3b'\n",
        encoding="utf-8",
    )
    monkeypatch.delenv("AURA_PROVIDER", raising=False)
    monkeypatch.delenv("AURA_MODEL_NAME", raising=False)
    applied = load_dotenv(env_file)
    assert applied["AURA_PROVIDER"] == "ollama"
    assert applied["AURA_MODEL_NAME"] == "qwen2.5-coder:3b"


def test_env_overrides_apply_to_default_settings(monkeypatch) -> None:
    monkeypatch.setenv("AURA_PROVIDER", "llamacpp")
    monkeypatch.setenv("AURA_MODEL_NAME", "local-model")
    cfg = apply_env_overrides(AppConfig())
    assert cfg.ai.provider == "llamacpp"
    assert cfg.ai.model_name == "local-model"


def test_env_fills_blank_config_values(monkeypatch) -> None:
    monkeypatch.setenv("AURA_MODEL_NAME", "env-model")
    monkeypatch.delenv("AURA_PROVIDER", raising=False)
    monkeypatch.delenv("AURA_BASE_URL", raising=False)
    monkeypatch.delenv("AURA_API_KEY", raising=False)
    cfg = AppConfig()
    cfg.ai.model_name = ""
    cfg = apply_env_overrides(cfg)
    assert cfg.ai.model_name == "env-model"


def test_saved_config_wins_over_env(monkeypatch) -> None:
    """A model chosen in the UI and saved to config.json survives .env."""
    monkeypatch.setenv("AURA_MODEL_NAME", "env-model")
    cfg = AppConfig()
    cfg.ai.model_name = "qwen2.5-coder:7b"
    cfg = apply_env_overrides(cfg)
    assert cfg.ai.model_name == "qwen2.5-coder:7b"


def test_saved_config_file_wins_over_env(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("AURA_MODEL_NAME", "env-model")
    svc = ConfigService(tmp_path / "config.json")
    svc.config.ai.model_name = "qwen2.5-coder:7b"
    svc.save()
    loaded = ConfigService(tmp_path / "config.json").load()
    assert loaded.ai.model_name == "qwen2.5-coder:7b"


def test_explicitly_saved_default_value_beats_env(tmp_path: Path, monkeypatch) -> None:
    """Choosing a value that equals the built-in default still beats .env."""
    monkeypatch.setenv("AURA_PROVIDER", "llamacpp")
    svc = ConfigService(tmp_path / "config.json")
    assert svc.config.ai.provider == "ollama"  # built-in default
    svc.mark_explicit("ai.provider")
    svc.save()
    loaded = ConfigService(tmp_path / "config.json").load()
    assert loaded.ai.provider == "ollama"


def test_broken_config_file_falls_back_to_defaults(tmp_path: Path) -> None:
    cfg_file = tmp_path / "config.json"
    cfg_file.write_text("{ not json", encoding="utf-8")
    svc = ConfigService(cfg_file)
    assert svc.load().ai.provider == "ollama"
