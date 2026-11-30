"""Experiment orchestration package for EduTrace-Bench."""

from experiments.conversation_manager import ConversationManager, ConversationRunResult
from experiments.experiment_matrix import (
    ExperimentSpec,
    build_experiment_matrix,
    compute_stable_experiment_id,
    filter_tasks,
)
from experiments.experiment_runner import ExperimentRunReport, ExperimentRunner
from experiments.result_writer import (
    CONVERSATION_METRICS_COLUMNS,
    EXPERIMENT_SUMMARY_COLUMNS,
    ResultStorageError,
    ResultWriter,
    TURN_METRICS_COLUMNS,
)

__all__ = [
    "CONVERSATION_METRICS_COLUMNS",
    "ConversationManager",
    "ConversationRunResult",
    "EXPERIMENT_SUMMARY_COLUMNS",
    "ExperimentRunReport",
    "ExperimentRunner",
    "ExperimentSpec",
    "ResultStorageError",
    "ResultWriter",
    "TURN_METRICS_COLUMNS",
    "build_experiment_matrix",
    "compute_stable_experiment_id",
    "filter_tasks",
]
