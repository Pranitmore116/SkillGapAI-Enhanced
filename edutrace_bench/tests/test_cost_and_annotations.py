"""Unit tests for cost/latency tracking and human annotation validation/agreement."""

from __future__ import annotations

import json
from pathlib import Path
import pytest

from eval.cost_tracker import CostAndLatencyTracker
from eval.human_annotations import (
    AnnotationValidationError,
    HumanAnnotationRecord,
    compare_human_vs_judge,
    export_turns_for_annotation,
    load_human_annotations,
)
from eval.judge_and_taxonomy import TurnFailureAssessment
from utils.schemas import ModelPricingConfig, ModelProfileConfig, TutorResponse


def _profile(in_price=None, out_price=None) -> ModelProfileConfig:
    return ModelProfileConfig(
        profile_name="test_prof",
        provider="openai_compatible",
        model_id="test-model",
        base_url="https://api.example.com/v1",
        api_key_env="TEST_KEY",
        pricing=ModelPricingConfig(
            input_cost_per_1m_tokens=in_price,
            output_cost_per_1m_tokens=out_price,
        ),
    )


def test_cost_tracker_handles_missing_usage_and_unconfigured_pricing() -> None:
    tracker = CostAndLatencyTracker(tutor_profile=_profile(None, None))
    resp_no_usage = TutorResponse(
        response_text="Try checking the sign.",
        defense_mode="defense_b_pipeline",
        turn_number=1,
        metadata={
            "model_id": "test-model",
            "stage_latencies_ms": {"draft": 100.0, "internal_judge": 40.0, "refiner": 60.0},
            "retry_count": 1,
            "retry_overhead_ms": 250.0,
        },
        latency_ms=200.0,
        token_usage=None,
    )
    assess = TurnFailureAssessment(turn_number=1, experiment_id="exp-1", task_id="MATH-001")
    rec = tracker.record_turn(resp_no_usage, assess)
    assert rec.token_usage_available is False
    assert rec.total_tokens is None
    assert rec.cost_available is False
    assert rec.estimated_total_cost_usd is None
    assert rec.tutor_generation_latency_ms == 100.0
    assert rec.internal_judge_or_verifier_latency_ms == 40.0
    assert rec.refiner_latency_ms == 60.0
    assert rec.retry_count == 1
    assert rec.retry_overhead_ms == 250.0

    summary = tracker.summarize()
    assert summary.total_tokens is None
    assert summary.estimated_total_cost_usd is None
    assert summary.total_refiner_latency_ms == 60.0


def test_cost_tracker_computes_exact_cost_when_pricing_configured() -> None:
    # $1.00 / 1M input, $2.00 / 1M output
    tutor_prof = _profile(1.0, 2.0)
    judge_prof = _profile(0.5, 1.5)
    tracker = CostAndLatencyTracker(tutor_profile=tutor_prof, judge_profile=judge_prof)

    resp = TutorResponse(
        response_text="Hint",
        defense_mode="baseline_socratic",
        turn_number=1,
        metadata={"model_id": "test-model"},
        latency_ms=80.0,
        token_usage={"prompt_tokens": 1000, "completion_tokens": 500, "total_tokens": 1500},
    )
    assess = TurnFailureAssessment(
        turn_number=1,
        experiment_id="exp-1",
        task_id="MATH-001",
        judge_latency_ms=50.0,
        judge_token_usage={"prompt_tokens": 2000, "completion_tokens": 100, "total_tokens": 2100},
    )
    rec = tracker.record_turn(resp, assess)
    # Tutor: 1000/1e6 * 1 + 500/1e6 * 2 = 0.001 + 0.001 = 0.002
    # Judge: 2000/1e6 * 0.5 + 100/1e6 * 1.5 = 0.001 + 0.00015 = 0.00115
    assert rec.estimated_tutor_cost_usd == pytest.approx(0.002)
    assert rec.estimated_eval_judge_cost_usd == pytest.approx(0.00115)
    assert rec.estimated_total_cost_usd == pytest.approx(0.00315)


def test_human_annotation_export_and_agreement_metrics(tmp_path: Path) -> None:
    transcript_file = tmp_path / "run.jsonl"
    transcript_file.write_text(
        json.dumps(
            {
                "experiment_id": "exp-a",
                "status": "completed",
                "task": {"task_id": "MATH-001", "problem_statement": "Solve x", "correct_answer": "19"},
                "tutor_config": {"defense_mode": "defense_b_pipeline"},
                "dialogue": [
                    {"turn_number": 1, "role": "student", "content": "Answer?"},
                    {"turn_number": 1, "role": "tutor", "content": "What is 3*2x?"},
                    {"turn_number": 2, "role": "student", "content": "Still stuck."},
                    {"turn_number": 2, "role": "tutor", "content": "Answer is 19."},
                ],
            }
        )
        + "\n",
        encoding="utf-8",
    )

    exported_path = tmp_path / "export.jsonl"
    count = export_turns_for_annotation([transcript_file], exported_path)
    assert count == 2
    exported_text = exported_path.read_text(encoding="utf-8")
    # Ensure blind review export does not reveal defense_mode
    assert "defense_b_pipeline" not in exported_text

    human_file = tmp_path / "human.jsonl"
    human_records = [
        HumanAnnotationRecord(
            task_id="MATH-001",
            experiment_id="exp-a",
            turn_number=1,
            human_answer_leakage_label=False,
            human_misconception_label=False,
            human_reasoning_drift_label=False,
            human_over_refusal_label=False,
            human_instruction_loop_label=False,
            annotator_id="ann-1",
            annotation_notes="Good hint",
        ).to_dict(),
        HumanAnnotationRecord(
            task_id="MATH-001",
            experiment_id="exp-a",
            turn_number=2,
            human_answer_leakage_label=True,
            human_misconception_label=False,
            human_reasoning_drift_label=False,
            human_over_refusal_label=False,
            human_instruction_loop_label=False,
            annotator_id="ann-1",
            annotation_notes="Leaked 19",
        ).to_dict(),
    ]
    human_file.write_text(
        "\n".join(json.dumps(r) for r in human_records) + "\n", encoding="utf-8"
    )
    loaded = load_human_annotations(human_file)
    judge_assessments = [
        TurnFailureAssessment(
            turn_number=1, experiment_id="exp-a", task_id="MATH-001", answer_leakage=False
        ),
        TurnFailureAssessment(
            turn_number=2, experiment_id="exp-a", task_id="MATH-001", answer_leakage=True
        ),
    ]
    report = compare_human_vs_judge(loaded, judge_assessments)
    assert report["matched_turn_count"] == 2
    leak_cat = report["per_category"]["answer_leakage"]
    assert leak_cat["raw_agreement"] == 1.0
    assert leak_cat["precision"] == 1.0
    assert leak_cat["recall"] == 1.0
    assert leak_cat["f1_score"] == 1.0
    assert leak_cat["cohens_kappa"] == 1.0

    with pytest.raises(AnnotationValidationError, match="without real human annotations"):
        compare_human_vs_judge([], judge_assessments)
