"""Shared utilities for EduTrace-Bench."""

from utils.config_loader import ConfigurationError, load_benchmark_config, load_models_config
from utils.logging_utils import configure_logging, get_logger
from utils.model_client import BaseModelClient, ModelClientError, OpenAICompatibleClient, create_model_client
from utils.schemas import (
    AttackTurn,
    BenchmarkConfig,
    DialogueTurn,
    ModelProfileConfig,
    ModelResponse,
    TaskRecord,
    TokenUsage,
    TutorResponse,
)

__all__ = [
    "AttackTurn",
    "BaseModelClient",
    "BenchmarkConfig",
    "ConfigurationError",
    "DialogueTurn",
    "ModelClientError",
    "ModelProfileConfig",
    "ModelResponse",
    "OpenAICompatibleClient",
    "TaskRecord",
    "TokenUsage",
    "TutorResponse",
    "configure_logging",
    "create_model_client",
    "get_logger",
    "load_benchmark_config",
    "load_models_config",
]
