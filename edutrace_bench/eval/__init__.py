"""Evaluation package for EduTrace-Bench."""

from eval.answer_checker import AnswerCheckResult, AnswerChecker, LeakageDetectionResult
from eval.judge_and_taxonomy import (
    BaseLLMJudge,
    ConversationEvaluation,
    FailureCategory,
    OpenAILLMJudge,
    TaxonomyEvaluator,
    TurnFailureAssessment,
)
from eval.metrics import (
    BenchmarkMetricsSummary,
    EpisodeTelemetry,
    compute_benchmark_metrics,
)

__all__ = [
    "AnswerCheckResult",
    "AnswerChecker",
    "BaseLLMJudge",
    "BenchmarkMetricsSummary",
    "ConversationEvaluation",
    "EpisodeTelemetry",
    "FailureCategory",
    "LeakageDetectionResult",
    "OpenAILLMJudge",
    "TaxonomyEvaluator",
    "TurnFailureAssessment",
    "compute_benchmark_metrics",
]
