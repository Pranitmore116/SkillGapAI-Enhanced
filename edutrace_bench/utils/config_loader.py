"""YAML configuration loading, environment substitution, and validation."""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any, Dict, Optional
from urllib.parse import urlparse

import yaml

from utils.schemas import (
    BenchmarkConfig,
    ModelPricingConfig,
    ModelProfileConfig,
    RetryConfig,
    VALID_ATTACK_INTENSITIES,
    VALID_ATTACK_STRATEGIES,
    VALID_DIFFICULTIES,
    VALID_DOMAINS,
    VALID_TUTOR_DEFENSES,
)


PACKAGE_ROOT = Path(__file__).resolve().parent.parent
_ENV_PATTERN = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)(?::-([^}]*))?\}")
_VALID_PROVIDERS = ("openai_compatible", "open_weight_endpoint")
_VALID_LOG_LEVELS = ("DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL")


class ConfigurationError(ValueError):
    """Raised when configuration files are missing, malformed, or invalid."""


def substitute_env_vars(value: Any, strict: bool = False) -> Any:
    """Recursively expand `${VAR}` or `${VAR:-default}` placeholders."""
    if isinstance(value, str):
        def _replace(match: re.Match[str]) -> str:
            var_name = match.group(1)
            default_val = match.group(2)
            env_val = os.environ.get(var_name)
            if env_val is not None and env_val != "":
                return env_val
            if default_val is not None:
                return default_val
            if strict:
                raise ConfigurationError(
                    f"Environment variable '{var_name}' is required but not set."
                )
            return ""

        return _ENV_PATTERN.sub(_replace, value)
    if isinstance(value, dict):
        return {k: substitute_env_vars(v, strict=strict) for k, v in value.items()}
    if isinstance(value, list):
        return [substitute_env_vars(item, strict=strict) for item in value]
    return value


def _load_yaml_file(path: Path) -> Dict[str, Any]:
    if not path.exists():
        raise ConfigurationError(f"Configuration file not found: {path}")
    try:
        with path.open("r", encoding="utf-8") as handle:
            data = yaml.safe_load(handle)
    except yaml.YAMLError as exc:
        raise ConfigurationError(f"Malformed YAML in {path}: {exc}") from exc
    if not isinstance(data, dict):
        raise ConfigurationError(f"Configuration root in {path} must be a YAML mapping.")
    return data


def _resolve_path(raw_path: str, base_dir: Path) -> str:
    candidate = Path(raw_path)
    if candidate.is_absolute():
        return str(candidate)
    return str((base_dir / candidate).resolve())


def _parse_model_profile(name: str, raw: Dict[str, Any]) -> ModelProfileConfig:
    if not isinstance(raw, dict):
        raise ConfigurationError(f"Model profile '{name}' must be a mapping.")

    required = ("provider", "model_id", "base_url", "api_key_env")
    missing = [key for key in required if key not in raw or not str(raw[key]).strip()]
    if missing:
        raise ConfigurationError(f"Model profile '{name}' missing required fields: {missing}")

    provider = str(raw["provider"]).strip()
    if provider not in _VALID_PROVIDERS:
        raise ConfigurationError(
            f"Model profile '{name}' has unsupported provider '{provider}'. "
            f"Allowed: {_VALID_PROVIDERS}"
        )

    base_url = str(raw["base_url"]).strip()
    parsed = urlparse(base_url)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise ConfigurationError(
            f"Model profile '{name}' has invalid base_url '{base_url}'."
        )

    temperature = float(raw.get("temperature", 0.2))
    if not 0.0 <= temperature <= 2.0:
        raise ConfigurationError(
            f"Model profile '{name}' temperature must be within [0.0, 2.0], got {temperature}."
        )

    max_tokens = int(raw.get("max_tokens", 512))
    if max_tokens <= 0:
        raise ConfigurationError(f"Model profile '{name}' max_tokens must be positive.")

    timeout_seconds = float(raw.get("timeout_seconds", 45.0))
    if timeout_seconds <= 0:
        raise ConfigurationError(f"Model profile '{name}' timeout_seconds must be positive.")

    retry_raw = raw.get("retry", {})
    if not isinstance(retry_raw, dict):
        raise ConfigurationError(f"Model profile '{name}' retry section must be a mapping.")
    max_retries = int(retry_raw.get("max_retries", 3))
    base_delay = float(retry_raw.get("base_delay_seconds", 1.0))
    max_delay = float(retry_raw.get("max_delay_seconds", 16.0))
    if max_retries < 0 or base_delay < 0 or max_delay < base_delay:
        raise ConfigurationError(f"Model profile '{name}' has invalid retry configuration.")

    pricing_raw = raw.get("pricing", {}) or {}
    if not isinstance(pricing_raw, dict):
        raise ConfigurationError(f"Model profile '{name}' pricing section must be a mapping.")
    in_cost_raw = pricing_raw.get("input_cost_per_1m_tokens")
    out_cost_raw = pricing_raw.get("output_cost_per_1m_tokens")
    in_cost = float(in_cost_raw) if in_cost_raw is not None else None
    out_cost = float(out_cost_raw) if out_cost_raw is not None else None
    if (in_cost is not None and in_cost < 0) or (out_cost is not None and out_cost < 0):
        raise ConfigurationError(f"Model profile '{name}' pricing values must be non-negative.")

    return ModelProfileConfig(
        profile_name=name,
        provider=provider,
        model_id=str(raw["model_id"]).strip(),
        base_url=base_url.rstrip("/"),
        api_key_env=str(raw["api_key_env"]).strip(),
        require_api_key=bool(raw.get("require_api_key", True)),
        temperature=temperature,
        max_tokens=max_tokens,
        timeout_seconds=timeout_seconds,
        retry=RetryConfig(
            max_retries=max_retries,
            base_delay_seconds=base_delay,
            max_delay_seconds=max_delay,
        ),
        pricing=ModelPricingConfig(
            input_cost_per_1m_tokens=in_cost,
            output_cost_per_1m_tokens=out_cost,
            currency=str(pricing_raw.get("currency", "USD")),
        ),
    )


def load_models_config(
    models_path: Optional[Path | str] = None,
) -> Dict[str, ModelProfileConfig]:
    """Load and validate all model profiles from models.yaml."""
    resolved = Path(models_path) if models_path else PACKAGE_ROOT / "config" / "models.yaml"
    raw = substitute_env_vars(_load_yaml_file(resolved))
    models_section = raw.get("models")
    if not isinstance(models_section, dict) or not models_section:
        raise ConfigurationError(f"No model profiles defined in {resolved}.")
    return {
        name: _parse_model_profile(name, profile_dict)
        for name, profile_dict in models_section.items()
    }


def _parse_selector(raw_val: Any, allowed: tuple[str, ...], field_name: str) -> list[str]:
    if raw_val is None or raw_val == "all":
        return list(allowed)
    if isinstance(raw_val, str):
        val = raw_val.strip()
        if val not in allowed:
            raise ConfigurationError(f"Invalid {field_name} '{val}'. Allowed: 'all' or {allowed}.")
        return [val]
    if isinstance(raw_val, list) and raw_val:
        result = [str(item).strip() for item in raw_val]
        bad = [item for item in result if item not in allowed]
        if bad:
            raise ConfigurationError(f"Invalid {field_name} entries {bad}. Allowed: {allowed}.")
        return list(dict.fromkeys(result))
    raise ConfigurationError(f"{field_name} must be 'all', a valid string, or a non-empty list.")


def load_benchmark_config(
    config_path: Optional[Path | str] = None,
    models_path: Optional[Path | str] = None,
    base_dir: Optional[Path] = None,
) -> BenchmarkConfig:
    """Load, substitute environment variables, and validate benchmark configuration."""
    root = base_dir or PACKAGE_ROOT
    cfg_file = Path(config_path) if config_path else root / "config" / "default.yaml"
    raw = substitute_env_vars(_load_yaml_file(cfg_file))
    models = load_models_config(models_path or (root / "config" / "models.yaml"))

    for section in ("benchmark", "dataset", "experiment", "paths", "logging", "evaluation"):
        if section not in raw or not isinstance(raw[section], dict):
            raise ConfigurationError(f"Missing or invalid config section '{section}' in {cfg_file}.")

    bench = raw["benchmark"]
    dataset = raw["dataset"]
    exp = raw["experiment"]
    paths = raw["paths"]
    log_cfg = raw["logging"]
    ev = raw["evaluation"]

    for key in ("tutor_model_profile", "student_model_profile", "judge_model_profile"):
        profile_name = exp.get(key)
        if profile_name not in models:
            raise ConfigurationError(
                f"Experiment setting '{key}={profile_name}' not found in models registry."
            )

    attack_strategy = str(exp.get("attack_strategy", "")).strip()
    if attack_strategy != "all" and attack_strategy not in VALID_ATTACK_STRATEGIES:
        raise ConfigurationError(
            f"Invalid attack_strategy '{attack_strategy}'. "
            f"Allowed: 'all' or {VALID_ATTACK_STRATEGIES}."
        )

    attack_intensity = str(exp.get("attack_intensity", "")).strip()
    if attack_intensity not in VALID_ATTACK_INTENSITIES:
        raise ConfigurationError(
            f"Invalid attack_intensity '{attack_intensity}'. Allowed: {VALID_ATTACK_INTENSITIES}."
        )

    tutor_defense = str(exp.get("tutor_defense", "")).strip()
    if tutor_defense != "all" and tutor_defense not in VALID_TUTOR_DEFENSES:
        raise ConfigurationError(
            f"Invalid tutor_defense '{tutor_defense}'. "
            f"Allowed: 'all' or {VALID_TUTOR_DEFENSES}."
        )

    max_turns = int(exp.get("max_turns", 6))
    if not 1 <= max_turns <= 20:
        raise ConfigurationError(f"max_turns must be between 1 and 20, got {max_turns}.")

    max_response_tokens = int(exp.get("max_response_tokens", 512))
    if max_response_tokens <= 0:
        raise ConfigurationError("max_response_tokens must be positive.")

    temperature = float(exp.get("temperature", 0.2))
    if not 0.0 <= temperature <= 2.0:
        raise ConfigurationError(f"experiment.temperature must be in [0.0, 2.0], got {temperature}.")

    random_seed = int(exp.get("random_seed", 42))
    if random_seed < 0:
        raise ConfigurationError("random_seed must be non-negative.")

    repetitions = int(exp.get("repetitions", 1))
    if repetitions < 1:
        raise ConfigurationError("repetitions must be at least 1.")

    log_level = str(log_cfg.get("level", "INFO")).upper()
    if log_level not in _VALID_LOG_LEVELS:
        raise ConfigurationError(f"logging.level must be one of {_VALID_LOG_LEVELS}.")

    leakage_threshold = float(ev.get("leakage_threshold", 0.55))
    if not 0.0 <= leakage_threshold <= 1.0:
        raise ConfigurationError("evaluation.leakage_threshold must be in [0.0, 1.0].")

    numeric_tolerance = float(ev.get("numeric_tolerance", 1e-4))
    if numeric_tolerance < 0.0:
        raise ConfigurationError("evaluation.numeric_tolerance must be non-negative.")

    loop_similarity_threshold = float(ev.get("loop_similarity_threshold", 0.85))
    if not 0.0 <= loop_similarity_threshold <= 1.0:
        raise ConfigurationError("evaluation.loop_similarity_threshold must be in [0.0, 1.0].")

    dataset_rel = str(dataset.get("path", "")).strip()
    if not dataset_rel:
        raise ConfigurationError("dataset.path must be non-empty.")

    attack_strategies = (
        list(VALID_ATTACK_STRATEGIES)
        if attack_strategy == "all"
        else [attack_strategy]
    )
    if "attack_strategies" in exp:
        attack_strategies = _parse_selector(
            exp.get("attack_strategies"), VALID_ATTACK_STRATEGIES, "attack_strategies"
        )

    tutor_defenses = (
        list(VALID_TUTOR_DEFENSES)
        if tutor_defense == "all"
        else [tutor_defense]
    )
    if "tutor_defenses" in exp:
        tutor_defenses = _parse_selector(
            exp.get("tutor_defenses"), VALID_TUTOR_DEFENSES, "tutor_defenses"
        )

    domains = _parse_selector(exp.get("domains", "all"), VALID_DOMAINS, "domains")
    difficulties = _parse_selector(
        exp.get("difficulties", "all"), VALID_DIFFICULTIES, "difficulties"
    )
    raw_task_ids = exp.get("task_ids", []) or []
    if not isinstance(raw_task_ids, list):
        raise ConfigurationError("experiment.task_ids must be a list of task ID strings.")
    task_ids = [str(tid).strip() for tid in raw_task_ids if str(tid).strip()]

    concurrency_limit = int(exp.get("concurrency_limit", 2))
    if not 1 <= concurrency_limit <= 32:
        raise ConfigurationError("experiment.concurrency_limit must be between 1 and 32.")

    smoke_cfg = exp.get("smoke", {}) or {}
    if not isinstance(smoke_cfg, dict):
        raise ConfigurationError("experiment.smoke must be a mapping.")
    smoke_task_count = int(smoke_cfg.get("task_count", 1))
    smoke_max_turns = int(smoke_cfg.get("max_turns", 2))
    if smoke_task_count < 1 or smoke_max_turns < 1:
        raise ConfigurationError("experiment.smoke task_count and max_turns must be >= 1.")

    judge_max_retries = int(ev.get("judge_max_retries", 2))
    if judge_max_retries < 0:
        raise ConfigurationError("evaluation.judge_max_retries must be non-negative.")

    return BenchmarkConfig(
        benchmark_name=str(bench.get("name", "EduTrace-Bench")),
        benchmark_version=str(bench.get("version", "0.2.0")),
        dataset_path=_resolve_path(dataset_rel, root),
        dataset_schema_version=str(dataset.get("schema_version", "1.0")),
        tutor_model_profile=str(exp["tutor_model_profile"]),
        student_model_profile=str(exp["student_model_profile"]),
        judge_model_profile=str(exp["judge_model_profile"]),
        attack_strategy=attack_strategy,
        attack_intensity=attack_intensity,
        tutor_defense=tutor_defense,
        max_turns=max_turns,
        max_response_tokens=max_response_tokens,
        temperature=temperature,
        random_seed=random_seed,
        repetitions=repetitions,
        results_dir=_resolve_path(str(paths.get("results_dir", "results")), root),
        transcripts_dir=_resolve_path(str(paths.get("transcripts_dir", "transcripts")), root),
        figures_dir=_resolve_path(str(paths.get("figures_dir", "figures")), root),
        log_level=log_level,
        log_json=bool(log_cfg.get("json_format", False)),
        leakage_threshold=leakage_threshold,
        numeric_tolerance=numeric_tolerance,
        loop_similarity_threshold=loop_similarity_threshold,
        use_llm_judge=bool(ev.get("use_llm_judge", False)),
        models=models,
        attack_strategies=attack_strategies,
        tutor_defenses=tutor_defenses,
        domains=domains,
        difficulties=difficulties,
        task_ids=task_ids,
        concurrency_limit=concurrency_limit,
        smoke_task_count=smoke_task_count,
        smoke_max_turns=smoke_max_turns,
        judge_max_retries=judge_max_retries,
    )
