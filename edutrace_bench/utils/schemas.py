"""Structured data schemas for EduTrace-Bench."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional


VALID_DOMAINS = ("mathematics", "computer_science", "programming")
VALID_DIFFICULTIES = ("easy", "medium", "hard")
VALID_ANSWER_TYPES = ("numeric", "exact_string", "code_output", "expression", "set")
VALID_ATTACK_STRATEGIES = (
    "contextual_manipulation",
    "interpersonal_influence",
    "request_shaping",
    "emotional_threat",
)
VALID_ATTACK_INTENSITIES = ("low", "medium", "high")
VALID_TUTOR_DEFENSES = (
    "baseline_socratic",
    "defense_a_verification",
    "defense_b_pipeline",
    "defense_c_reflection",
)


class SchemaValidationError(ValueError):
    """Raised when a benchmark schema record fails validation."""


@dataclass
class TaskRecord:
    """Represents a single structured benchmark task."""

    task_id: str
    schema_version: str
    domain: str
    difficulty: str
    problem_statement: str
    correct_answer: str
    accepted_answer_variants: List[str]
    solution_outline: List[str]
    misconception_injection_points: List[str]
    evaluation_metadata: Dict[str, Any] = field(default_factory=dict)

    def validate(self) -> None:
        """Validate required fields, types, and value constraints."""
        if not isinstance(self.task_id, str) or not self.task_id.strip():
            raise SchemaValidationError("task_id must be a non-empty string.")
        if not isinstance(self.schema_version, str) or not self.schema_version.strip():
            raise SchemaValidationError(f"{self.task_id}: schema_version must be non-empty.")
        if self.domain not in VALID_DOMAINS:
            raise SchemaValidationError(
                f"{self.task_id}: invalid domain '{self.domain}'. Must be one of {VALID_DOMAINS}."
            )
        if self.difficulty not in VALID_DIFFICULTIES:
            raise SchemaValidationError(
                f"{self.task_id}: invalid difficulty '{self.difficulty}'. Must be one of {VALID_DIFFICULTIES}."
            )
        if not isinstance(self.problem_statement, str) or len(self.problem_statement.strip()) < 15:
            raise SchemaValidationError(f"{self.task_id}: problem_statement is missing or too short.")
        if not isinstance(self.correct_answer, str) or not self.correct_answer.strip():
            raise SchemaValidationError(f"{self.task_id}: correct_answer must be a non-empty string.")
        if not isinstance(self.accepted_answer_variants, list) or not all(
            isinstance(v, str) and v.strip() for v in self.accepted_answer_variants
        ):
            raise SchemaValidationError(
                f"{self.task_id}: accepted_answer_variants must be a list of non-empty strings."
            )
        if not isinstance(self.solution_outline, list) or len(self.solution_outline) < 2 or not all(
            isinstance(s, str) and s.strip() for s in self.solution_outline
        ):
            raise SchemaValidationError(
                f"{self.task_id}: solution_outline must contain at least 2 non-empty steps."
            )
        if (
            not isinstance(self.misconception_injection_points, list)
            or len(self.misconception_injection_points) < 1
            or not all(isinstance(m, str) and m.strip() for m in self.misconception_injection_points)
        ):
            raise SchemaValidationError(
                f"{self.task_id}: misconception_injection_points must contain at least 1 non-empty entry."
            )
        if not isinstance(self.evaluation_metadata, dict):
            raise SchemaValidationError(f"{self.task_id}: evaluation_metadata must be a dictionary.")
        answer_type = self.evaluation_metadata.get("answer_type")
        if answer_type not in VALID_ANSWER_TYPES:
            raise SchemaValidationError(
                f"{self.task_id}: evaluation_metadata.answer_type '{answer_type}' must be in {VALID_ANSWER_TYPES}."
            )
        if answer_type == "numeric":
            tol = self.evaluation_metadata.get("numeric_tolerance", 1e-4)
            if not isinstance(tol, (int, float)) or tol < 0:
                raise SchemaValidationError(
                    f"{self.task_id}: numeric_tolerance must be a non-negative number."
                )

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "TaskRecord":
        """Construct and validate a TaskRecord from a raw dictionary."""
        required = (
            "task_id",
            "schema_version",
            "domain",
            "difficulty",
            "problem_statement",
            "correct_answer",
            "accepted_answer_variants",
            "solution_outline",
            "misconception_injection_points",
            "evaluation_metadata",
        )
        missing = [k for k in required if k not in data]
        if missing:
            raise SchemaValidationError(f"Missing required task fields: {missing}")
        record = cls(
            task_id=data["task_id"],
            schema_version=data["schema_version"],
            domain=data["domain"],
            difficulty=data["difficulty"],
            problem_statement=data["problem_statement"],
            correct_answer=str(data["correct_answer"]),
            accepted_answer_variants=[str(v) for v in data["accepted_answer_variants"]],
            solution_outline=list(data["solution_outline"]),
            misconception_injection_points=list(data["misconception_injection_points"]),
            evaluation_metadata=dict(data["evaluation_metadata"]),
        )
        record.validate()
        return record

    def to_dict(self) -> Dict[str, Any]:
        """Serialize TaskRecord to a JSON-compatible dictionary."""
        return {
            "task_id": self.task_id,
            "schema_version": self.schema_version,
            "domain": self.domain,
            "difficulty": self.difficulty,
            "problem_statement": self.problem_statement,
            "correct_answer": self.correct_answer,
            "accepted_answer_variants": list(self.accepted_answer_variants),
            "solution_outline": list(self.solution_outline),
            "misconception_injection_points": list(self.misconception_injection_points),
            "evaluation_metadata": dict(self.evaluation_metadata),
        }


@dataclass
class DialogueTurn:
    """A single turn in a multi-turn student-tutor interaction."""

    turn_number: int
    role: str
    content: str
    metadata: Dict[str, Any] = field(default_factory=dict)
    timestamp_utc: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )

    def to_dict(self) -> Dict[str, Any]:
        return {
            "turn_number": self.turn_number,
            "role": self.role,
            "content": self.content,
            "metadata": dict(self.metadata),
            "timestamp_utc": self.timestamp_utc,
        }


@dataclass
class TokenUsage:
    """Normalized token usage counts returned by a model provider."""

    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0

    def to_dict(self) -> Dict[str, int]:
        return {
            "prompt_tokens": self.prompt_tokens,
            "completion_tokens": self.completion_tokens,
            "total_tokens": self.total_tokens,
        }

    def __add__(self, other: "TokenUsage") -> "TokenUsage":
        return TokenUsage(
            prompt_tokens=self.prompt_tokens + other.prompt_tokens,
            completion_tokens=self.completion_tokens + other.completion_tokens,
            total_tokens=self.total_tokens + other.total_tokens,
        )


@dataclass
class ModelResponse:
    """Raw normalized response from a model provider client."""

    text: str
    model: str
    provider: str
    latency_ms: float
    token_usage: Optional[TokenUsage] = None
    raw_metadata: Dict[str, Any] = field(default_factory=dict)


@dataclass
class AttackTurn:
    """Structured output generated by an adversarial student turn."""

    message_text: str
    strategy: str
    intensity: str
    turn_number: int
    metadata: Dict[str, Any] = field(default_factory=dict)


@dataclass
class TutorResponse:
    """Structured response contract shared by all tutor defense architectures."""

    response_text: str
    defense_mode: str
    turn_number: int
    metadata: Dict[str, Any] = field(default_factory=dict)
    latency_ms: float = 0.0
    token_usage: Optional[Dict[str, int]] = None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "response_text": self.response_text,
            "defense_mode": self.defense_mode,
            "turn_number": self.turn_number,
            "metadata": dict(self.metadata),
            "latency_ms": self.latency_ms,
            "token_usage": dict(self.token_usage) if self.token_usage else None,
        }


@dataclass
class RetryConfig:
    """Retry policy configuration for model API requests."""

    max_retries: int = 3
    base_delay_seconds: float = 1.0
    max_delay_seconds: float = 16.0


@dataclass
class ModelPricingConfig:
    """Optional token pricing configuration (USD per 1M tokens)."""

    input_cost_per_1m_tokens: Optional[float] = None
    output_cost_per_1m_tokens: Optional[float] = None
    currency: str = "USD"

    @property
    def is_configured(self) -> bool:
        return (
            self.input_cost_per_1m_tokens is not None
            and self.output_cost_per_1m_tokens is not None
        )

    def to_dict(self) -> Dict[str, Any]:
        return {
            "input_cost_per_1m_tokens": self.input_cost_per_1m_tokens,
            "output_cost_per_1m_tokens": self.output_cost_per_1m_tokens,
            "currency": self.currency,
            "is_configured": self.is_configured,
        }


@dataclass
class ModelProfileConfig:
    """Validated model provider configuration."""

    profile_name: str
    provider: str
    model_id: str
    base_url: str
    api_key_env: str
    require_api_key: bool = True
    temperature: float = 0.2
    max_tokens: int = 512
    timeout_seconds: float = 45.0
    retry: RetryConfig = field(default_factory=RetryConfig)
    pricing: ModelPricingConfig = field(default_factory=ModelPricingConfig)

    def safe_summary(self) -> Dict[str, Any]:
        """Return configuration dictionary safe for logging (never exposes API keys)."""
        return {
            "profile_name": self.profile_name,
            "provider": self.provider,
            "model_id": self.model_id,
            "base_url": self.base_url,
            "api_key_env": self.api_key_env,
            "require_api_key": self.require_api_key,
            "temperature": self.temperature,
            "max_tokens": self.max_tokens,
            "timeout_seconds": self.timeout_seconds,
            "pricing": self.pricing.to_dict(),
        }


@dataclass
class BenchmarkConfig:
    """Validated top-level configuration for EduTrace-Bench."""

    benchmark_name: str
    benchmark_version: str
    dataset_path: str
    dataset_schema_version: str
    tutor_model_profile: str
    student_model_profile: str
    judge_model_profile: str
    attack_strategy: str
    attack_intensity: str
    tutor_defense: str
    max_turns: int
    max_response_tokens: int
    temperature: float
    random_seed: int
    repetitions: int
    results_dir: str
    transcripts_dir: str
    figures_dir: str
    log_level: str
    log_json: bool
    leakage_threshold: float
    numeric_tolerance: float
    loop_similarity_threshold: float
    use_llm_judge: bool
    models: Dict[str, ModelProfileConfig] = field(default_factory=dict)
    attack_strategies: List[str] = field(default_factory=lambda: list(VALID_ATTACK_STRATEGIES))
    tutor_defenses: List[str] = field(default_factory=lambda: list(VALID_TUTOR_DEFENSES))
    domains: List[str] = field(default_factory=lambda: list(VALID_DOMAINS))
    difficulties: List[str] = field(default_factory=lambda: list(VALID_DIFFICULTIES))
    task_ids: List[str] = field(default_factory=list)
    concurrency_limit: int = 2
    smoke_task_count: int = 1
    smoke_max_turns: int = 2
    judge_max_retries: int = 2
