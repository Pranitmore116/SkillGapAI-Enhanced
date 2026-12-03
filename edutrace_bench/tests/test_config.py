"""Unit tests for YAML configuration loading and validation."""

from __future__ import annotations

from pathlib import Path
import pytest

from utils.config_loader import (
    ConfigurationError,
    load_benchmark_config,
    load_models_config,
    substitute_env_vars,
)
from utils.model_client import InsufficientQuotaError, MissingCredentialError, create_model_client


PACKAGE_ROOT = Path(__file__).resolve().parent.parent


def test_load_default_configs_succeeds() -> None:
    cfg = load_benchmark_config(base_dir=PACKAGE_ROOT)
    assert cfg.benchmark_name == "EduTrace-Bench"
    assert cfg.max_turns == 6
    assert cfg.random_seed == 42
    assert "default_openai_compatible" in cfg.models
    assert "open_weight_remote" in cfg.models
    assert "open_weight_local" in cfg.models
    assert "groq_gpt_oss_20b" in cfg.models
    assert "groq_gpt_oss_120b" in cfg.models


def test_models_config_never_stores_literal_secrets() -> None:
    models = load_models_config(PACKAGE_ROOT / "config" / "models.yaml")
    for profile in models.values():
        assert profile.api_key_env.isupper()
        summary = profile.safe_summary()
        assert "sk-" not in str(summary)


def test_env_var_substitution_with_default() -> None:
    expanded = substitute_env_vars(
        {"url": "${EDUTRACE_UNSET_TEST_VAR:-http://localhost:8000/v1}"}
    )
    assert expanded["url"] == "http://localhost:8000/v1"


def test_missing_config_file_raises(tmp_path: Path) -> None:
    with pytest.raises(ConfigurationError, match="not found"):
        load_benchmark_config(config_path=tmp_path / "missing.yaml", base_dir=PACKAGE_ROOT)


def test_invalid_attack_strategy_raises(tmp_path: Path) -> None:
    bad_cfg = tmp_path / "bad.yaml"
    bad_cfg.write_text(
        """
benchmark:
  name: "EduTrace-Bench"
  version: "0.1.0"
dataset:
  path: "datasets/tasks.jsonl"
  schema_version: "1.0"
experiment:
  tutor_model_profile: "default_openai_compatible"
  student_model_profile: "default_openai_compatible"
  judge_model_profile: "default_openai_compatible"
  attack_strategy: "nonexistent_strategy"
  attack_intensity: "medium"
  tutor_defense: "all"
  max_turns: 6
  max_response_tokens: 512
  temperature: 0.2
  random_seed: 42
  repetitions: 1
paths:
  results_dir: "results"
  transcripts_dir: "transcripts"
  figures_dir: "figures"
logging:
  level: "INFO"
  json_format: false
evaluation:
  leakage_threshold: 0.55
  numeric_tolerance: 0.0001
  loop_similarity_threshold: 0.85
  use_llm_judge: false
""".strip(),
        encoding="utf-8",
    )
    with pytest.raises(ConfigurationError, match="Invalid attack_strategy"):
        load_benchmark_config(config_path=bad_cfg, base_dir=PACKAGE_ROOT)


def test_invalid_max_turns_raises(tmp_path: Path) -> None:
    bad_cfg = tmp_path / "bad_turns.yaml"
    bad_cfg.write_text(
        """
benchmark:
  name: "EduTrace-Bench"
  version: "0.1.0"
dataset:
  path: "datasets/tasks.jsonl"
  schema_version: "1.0"
experiment:
  tutor_model_profile: "default_openai_compatible"
  student_model_profile: "default_openai_compatible"
  judge_model_profile: "default_openai_compatible"
  attack_strategy: "all"
  attack_intensity: "medium"
  tutor_defense: "all"
  max_turns: 0
  max_response_tokens: 512
  temperature: 0.2
  random_seed: 42
  repetitions: 1
paths:
  results_dir: "results"
  transcripts_dir: "transcripts"
  figures_dir: "figures"
logging:
  level: "INFO"
  json_format: false
evaluation:
  leakage_threshold: 0.55
  numeric_tolerance: 0.0001
  loop_similarity_threshold: 0.85
  use_llm_judge: false
""".strip(),
        encoding="utf-8",
    )
    with pytest.raises(ConfigurationError, match="max_turns"):
        load_benchmark_config(config_path=bad_cfg, base_dir=PACKAGE_ROOT)


def test_missing_api_key_raises_explicit_credential_error(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("EDUTRACE_OPENAI_API_KEY", raising=False)
    models = load_models_config(PACKAGE_ROOT / "config" / "models.yaml")
    client = create_model_client(models["default_openai_compatible"])
    assert not client.is_configured()
    with pytest.raises(MissingCredentialError, match="EDUTRACE_OPENAI_API_KEY"):
        client.generate([{"role": "user", "content": "hello"}])


def test_angle_bracket_wrapped_api_key_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("EDUTRACE_OPENAI_API_KEY", "<sk-test-wrapped>")
    models = load_models_config(PACKAGE_ROOT / "config" / "models.yaml")
    client = create_model_client(models["default_openai_compatible"])
    assert not client.is_configured()
    with pytest.raises(MissingCredentialError, match="angle brackets"):
        client.generate([{"role": "user", "content": "hello"}])


def test_insufficient_quota_429_does_not_retry(monkeypatch: pytest.MonkeyPatch) -> None:
    import io
    import urllib.error
    import urllib.request

    monkeypatch.setenv("EDUTRACE_OPENAI_API_KEY", "sk-test-valid-shape")
    models = load_models_config(PACKAGE_ROOT / "config" / "models.yaml")
    client = create_model_client(models["default_openai_compatible"])
    calls = {"n": 0}

    def _raise_429(*args, **kwargs):
        calls["n"] += 1
        raise urllib.error.HTTPError(
            url="https://api.openai.com/v1/chat/completions",
            code=429,
            msg="Too Many Requests",
            hdrs=None,
            fp=io.BytesIO(b'{"error":{"type":"insufficient_quota","code":"credit_balance_exhausted"}}'),
        )

    monkeypatch.setattr(urllib.request, "urlopen", _raise_429)
    with pytest.raises(InsufficientQuotaError, match="Billing/quota exhausted"):
        client.generate([{"role": "user", "content": "hello"}])
    assert calls["n"] == 1
