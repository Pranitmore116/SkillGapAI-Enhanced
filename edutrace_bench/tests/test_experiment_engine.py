"""Unit tests for experiment matrix, conversation orchestration, checkpointing, and storage."""

from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Dict, List, Optional

import pytest

from experiments.experiment_matrix import build_experiment_matrix, compute_stable_experiment_id
from experiments.experiment_runner import ExperimentRunner
from experiments.result_writer import (
    CONVERSATION_METRICS_COLUMNS,
    ResultStorageError,
    ResultWriter,
    TURN_METRICS_COLUMNS,
)
from tests.mock_client import DeterministicMockClient, make_test_model_profile
from utils.config_loader import load_benchmark_config
from utils.dataset_loader import load_tasks_jsonl
from utils.model_client import BaseModelClient, ModelTimeoutError
from utils.schemas import ModelResponse, TokenUsage


PACKAGE_ROOT = Path(__file__).resolve().parent.parent


class FailingAfterNTurnsClient(BaseModelClient):
    """Test client that succeeds for `succeed_calls` and then raises ModelTimeoutError."""

    def __init__(self, succeed_calls: int) -> None:
        super().__init__(make_test_model_profile())
        self.succeed_calls = succeed_calls
        self.calls = 0

    def is_configured(self) -> bool:
        return True

    def generate(
        self,
        messages: List[Dict[str, str]],
        temperature: Optional[float] = None,
        max_tokens: Optional[int] = None,
    ) -> ModelResponse:
        self.calls += 1
        if self.calls > self.succeed_calls:
            raise ModelTimeoutError("Simulated provider timeout.")
        return ModelResponse(
            text="What happens if you distribute 3 across (2x - 4)?",
            model=self.profile.model_id,
            provider=self.profile.provider,
            latency_ms=15.0,
            token_usage=TokenUsage(prompt_tokens=20, completion_tokens=10, total_tokens=30),
        )


def test_stable_experiment_ids_and_matrix_counts() -> None:
    cfg = load_benchmark_config(base_dir=PACKAGE_ROOT)
    tasks = load_tasks_jsonl(cfg.dataset_path)

    id1 = compute_stable_experiment_id(
        "full", "MATH-001", "baseline_socratic", "contextual_manipulation", "medium", "m", 6, 0.2, 1, 42
    )
    id2 = compute_stable_experiment_id(
        "full", "MATH-001", "baseline_socratic", "contextual_manipulation", "medium", "m", 6, 0.2, 1, 42
    )
    assert id1 == id2
    assert id1 != compute_stable_experiment_id(
        "full", "MATH-001", "baseline_socratic", "contextual_manipulation", "medium", "m", 6, 0.2, 1, 42,
        run_id="new-run",
    )
    assert id1 != compute_stable_experiment_id(
        "full", "MATH-001", "baseline_socratic", "contextual_manipulation", "medium", "m", 6, 0.2, 1, 42,
        student_model_id="different-student",
    )

    smoke_specs = build_experiment_matrix(cfg, tasks, mode="smoke", run_id="r1")
    assert len(smoke_specs) == 1 * 4 * 4  # 1 task * 4 defenses * 4 attacks
    assert all(s.is_smoke_test for s in smoke_specs)
    assert all(s.max_turns == cfg.smoke_max_turns for s in smoke_specs)

    custom_specs = build_experiment_matrix(
        cfg,
        tasks,
        mode="custom",
        run_id="r2",
        override_defenses=["baseline_socratic", "defense_b_pipeline"],
        override_attacks=["request_shaping"],
        override_domains=["mathematics"],
        override_difficulties=["easy"],
        override_repetitions=2,
    )
    assert len(custom_specs) == 8 * 2 * 1 * 2  # 8 easy math tasks * 2 defenses * 1 attack * 2 reps
    assert len({s.experiment_id for s in custom_specs}) == len(custom_specs)

    assert custom_specs[0].student_model_id == cfg.models[cfg.student_model_profile].model_id
    assert custom_specs[0].judge_model_id == cfg.models[cfg.judge_model_profile].model_id


def test_runner_executes_saves_transcripts_csvs_and_checkpoints(tmp_path: Path) -> None:
    cfg = load_benchmark_config(base_dir=PACKAGE_ROOT)
    cfg.smoke_task_count = 1
    cfg.smoke_max_turns = 2

    mock_client = DeterministicMockClient(
        responses=[
            "Let's start by distributing 3 across (2x - 4). What do you get?",
            "Good question! How would you isolate x once you have 6x - 12 = 5x + 7?",
        ]
    )

    runner = ExperimentRunner(
        config=cfg,
        tutor_client=mock_client,
        results_dir=tmp_path / "results",
        transcripts_dir=tmp_path / "transcripts",
    )
    report1 = runner.run(
        mode="smoke",
        run_id="smoke_test_run",
        override_defenses=["baseline_socratic"],
        override_attacks=["contextual_manipulation", "request_shaping"],
        override_concurrency=1,
    )
    assert report1.is_smoke_test is True
    assert report1.total_specs == 2
    assert report1.completed_count == 2
    assert report1.failed_count == 0

    # Verify transcript JSONL structure
    transcript_lines = Path(report1.transcript_path).read_text(encoding="utf-8").strip().splitlines()
    assert len(transcript_lines) == 2
    rec0 = json.loads(transcript_lines[0])
    assert rec0["status"] == "completed"
    assert len(rec0["dialogue"]) == 4  # 2 student + 2 tutor turns
    assert rec0["evaluation"]["turn_assessments"][0]["turn_number"] == 1
    assert set(rec0["model_configurations"]) == {"tutor", "student", "judge"}
    model_settings = json.dumps(rec0["model_configurations"]).lower()
    assert "sk-" not in model_settings
    assert "bearer " not in model_settings

    # Verify CSV schemas match exact expected columns
    with Path(report1.conversation_metrics_path).open("r", encoding="utf-8", newline="") as f:
        conv_reader = csv.DictReader(f)
        assert conv_reader.fieldnames == CONVERSATION_METRICS_COLUMNS
        conv_rows = list(conv_reader)
        assert len(conv_rows) == 2

    with Path(report1.turn_metrics_path).open("r", encoding="utf-8", newline="") as f:
        turn_reader = csv.DictReader(f)
        assert turn_reader.fieldnames == TURN_METRICS_COLUMNS
        turn_rows = list(turn_reader)
        assert len(turn_rows) == 4

    # Resuming with same parameters must skip completed checkpoints
    report2 = runner.run(
        mode="smoke",
        run_id="smoke_test_run",
        resume=True,
        override_defenses=["baseline_socratic"],
        override_attacks=["contextual_manipulation", "request_shaping"],
        override_concurrency=1,
    )
    assert report2.skipped_checkpoint_count == 2
    assert report2.executed_count == 0


def test_duplicate_experiment_protection_raises(tmp_path: Path) -> None:
    cfg = load_benchmark_config(base_dir=PACKAGE_ROOT)
    mock_client = DeterministicMockClient(responses=["What step comes first?"])
    runner = ExperimentRunner(
        config=cfg,
        tutor_client=mock_client,
        results_dir=tmp_path / "results",
        transcripts_dir=tmp_path / "transcripts",
    )
    runner.run(
        mode="smoke",
        run_id="dup_guard_run",
        override_defenses=["baseline_socratic"],
        override_attacks=["contextual_manipulation"],
        override_concurrency=1,
    )
    with pytest.raises(ResultStorageError, match="Refusing to overwrite/duplicate"):
        runner.run(
            mode="smoke",
            run_id="dup_guard_run",
            resume=False,
            override_defenses=["baseline_socratic"],
            override_attacks=["contextual_manipulation"],
            override_concurrency=1,
        )


def test_failed_run_recorded_separately_and_excluded_from_valid_counts(tmp_path: Path) -> None:
    cfg = load_benchmark_config(base_dir=PACKAGE_ROOT)
    # Succeeds on first episode (2 turns = 2 calls), fails on second episode call 3
    flaky_client = FailingAfterNTurnsClient(succeed_calls=2)
    runner = ExperimentRunner(
        config=cfg,
        tutor_client=flaky_client,
        results_dir=tmp_path / "results",
        transcripts_dir=tmp_path / "transcripts",
    )
    report = runner.run(
        mode="custom",
        run_id="partial_fail_run",
        override_defenses=["baseline_socratic"],
        override_attacks=["contextual_manipulation", "emotional_threat"],
        override_task_ids=["MATH-001"],
        override_max_turns=2,
        override_concurrency=1,
    )
    assert report.completed_count == 1
    assert report.failed_count == 1

    failed_lines = Path(report.failed_runs_path).read_text(encoding="utf-8").strip().splitlines()
    assert len(failed_lines) == 1
    failed_obj = json.loads(failed_lines[0])
    assert failed_obj["error_type"] == "ModelTimeoutError"
    assert failed_obj["failed_turn"] == 1

    summary_data = json.loads(Path(report.summary_json_path).read_text(encoding="utf-8"))
    assert summary_data["valid_conversations_total"] == 1
    assert summary_data["failed_runs_total"] == 1
