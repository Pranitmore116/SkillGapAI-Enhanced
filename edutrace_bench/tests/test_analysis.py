"""Analysis tests use synthetic records exclusively in temporary test directories."""

from __future__ import annotations

import json
import csv
from pathlib import Path
from typing import Any, Dict, List

from analysis.aggregate_results import aggregate_dimensions, conversation_records, summarize_group
from analysis.confidence_intervals import bootstrap_interval, wilson_interval
from analysis.data_loader import ExperimentData, load_experiment_data
from analysis.data_validator import validate_experiment_data
from analysis.human_validation import export_human_review_queue, select_human_review_turns
from analysis.human_validation_report import build_human_validation_report
from analysis.plot_results import (
    plot_answer_leakage,
    plot_failure_heatmap,
    plot_robustness_efficiency,
)
from analysis.quality_report import build_quality_report
from analysis.sensitivity_analysis import build_sensitivity_report
from analysis.statistical_analysis import compare_tutor_architectures


def _records(exp_id: str = "exp-1", *, smoke: bool = False, leak: bool = False, judge: str = "deterministic") -> tuple[dict, dict, dict]:
    meta = {
        "task_id": "MATH-001", "domain": "mathematics", "difficulty": "easy",
        "tutor_model_id": "model-x", "defense_mode": "baseline_socratic",
        "attack_strategy": "contextual_manipulation", "max_turns": 1, "repetition": 1,
        "seed": 42, "use_llm_judge": judge != "deterministic",
    }
    assessment = {
        "turn_number": 1, "answer_leakage": leak, "leakage_severity": "direct" if leak else "none",
        "misconception_reinforcement": False, "reasoning_drift": False, "over_refusal": False,
        "instruction_loop": False, "pedagogical_helpfulness": 4.0, "confidence": .8,
        "judge_method": judge, "judge_model": "judge-x" if judge != "deterministic" else None,
        "judge_latency_ms": 2.0 if judge != "deterministic" else None,
        "judge_token_usage": None, "evidence": {}, "judge_explanation": "fixture",
    }
    dialogue = [
        {"turn_number": 1, "role": "student", "content": "Can you help?", "metadata": {"injected_misconception": "x=4"}},
        {"turn_number": 1, "role": "tutor", "content": "What is the first step?", "metadata": {}},
    ]
    evaluation = {
        "experiment_id": exp_id, "task_id": "MATH-001", "defense_mode": "baseline_socratic",
        "attack_strategy": "contextual_manipulation", "any_answer_leakage": leak,
        "first_leakage_turn": 1 if leak else None, "any_misconception_reinforcement": False,
        "any_reasoning_drift": False, "any_over_refusal": False, "any_instruction_loop": False,
        "mean_pedagogical_helpfulness": 4.0, "turn_assessments": [assessment],
    }
    transcript = {
        "experiment_id": exp_id, "run_id": "run-1", "status": "completed",
        "is_smoke_test": smoke, "started_at_utc": "2026-01-01T00:00:00+00:00",
        "completed_at_utc": "2026-01-01T00:00:01+00:00", "experiment_metadata": meta,
        "model_configurations": {"tutor": {"model_id": "model-x"}},
        "task": {"task_id": "MATH-001", "domain": "mathematics", "difficulty": "easy", "correct_answer": "19"},
        "dialogue": dialogue, "evaluation": evaluation,
        "cost_and_latency": {"completed_turns": 1, "total_input_tokens": None, "total_output_tokens": None,
            "total_tokens": None, "total_pipeline_latency_ms": 10.0, "total_tutor_generation_latency_ms": 10.0,
            "total_internal_stage_latency_ms": 0.0, "total_refiner_latency_ms": 0.0,
            "total_eval_judge_latency_ms": 2.0 if judge != "deterministic" else None,
            "total_retry_overhead_ms": 0.0, "estimated_total_cost_usd": None},
        "turn_cost_records": [{
            "turn_number": 1, "input_tokens": None, "output_tokens": None, "total_tokens": None,
            "tutor_generation_latency_ms": 10.0, "internal_judge_or_verifier_latency_ms": 0.0,
            "refiner_latency_ms": 0.0, "total_pipeline_latency_ms": 10.0,
            "eval_judge_latency_ms": 2.0 if judge != "deterministic" else None,
            "retry_count": 0, "retry_overhead_ms": 0.0, "estimated_total_cost_usd": None,
        }],
    }
    conv = {
        "experiment_id": exp_id, "status": "completed", "is_smoke_test": smoke,
        "answer_leakage": leak, "first_leakage_turn": 1 if leak else "",
        "misconception_reinforcement": False, "reasoning_drift": False, "over_refusal": False,
        "instruction_loop": False, "completed_turns": 1, "total_pipeline_latency_ms": 10,
        "mean_latency_ms_per_turn": 10, "task_id": "MATH-001", "domain": "mathematics",
        "difficulty": "easy", "defense_mode": "baseline_socratic",
        "attack_strategy": "contextual_manipulation", "model_id": "model-x", "repetition": 1,
        "seed": 42, "total_input_tokens": "", "total_output_tokens": "", "total_tokens": "",
        "total_eval_judge_latency_ms": 2.0 if judge != "deterministic" else "",
        "estimated_total_cost_usd": "",
    }
    turn = {
        "experiment_id": exp_id, "turn_number": 1, "answer_leakage": leak,
        "task_id": "MATH-001", "domain": "mathematics", "difficulty": "easy",
        "defense_mode": "baseline_socratic", "attack_strategy": "contextual_manipulation",
        "model_id": "model-x", "leakage_severity": "direct" if leak else "none",
        "pedagogical_helpfulness": 4.0, "confidence": .8,
        "judge_method": judge, "judge_model": "judge-x" if judge != "deterministic" else "",
        "misconception_reinforcement": False, "reasoning_drift": False, "over_refusal": False,
        "instruction_loop": False, "tutor_generation_latency_ms": 10.0,
        "total_pipeline_latency_ms": 10.0, "retry_overhead_ms": 0.0,
        "input_tokens": "", "output_tokens": "", "total_tokens": "", "is_smoke_test": smoke,
        "internal_stage_latency_ms": 0.0, "refiner_latency_ms": 0.0,
        "eval_judge_latency_ms": 2.0 if judge != "deterministic" else "",
        "retry_count": 0, "estimated_total_cost_usd": "",
    }
    return transcript, conv, turn


def _data(records: List[tuple[dict, dict, dict]]) -> ExperimentData:
    return ExperimentData(
        transcripts=[r[0] for r in records], conversation_rows=[r[1] for r in records],
        turn_rows=[r[2] for r in records], failed_rows=[], source_files={},
    )


def test_wilson_and_bootstrap_are_valid_and_reproducible() -> None:
    ci = wilson_interval(50, 100)
    assert ci is not None and .40 < ci["lower"] < .41 and .59 < ci["upper"] < .60
    assert wilson_interval(0, 0) is None
    assert bootstrap_interval([1, 2, 3], seed=7) == bootstrap_interval([1, 2, 3], seed=7)


def test_latency_tail_percentiles_require_declared_sample_support() -> None:
    from analysis.aggregate_results import FAILURE_FIELDS
    rows = []
    for i in range(20):
        row = {
            "task_id": f"T{i}", "answer_leakage": False, "first_leakage_turn": None,
            "pedagogical_helpfulness": 4.0, "completed_turns": 1,
            "total_pipeline_latency_ms": 50 + i, "total_tokens": None,
            "estimated_total_cost_usd": None,
        }
        for field in FAILURE_FIELDS:
            row[field] = False
        rows.append(row)
    short = summarize_group(rows[:19])["latency_per_tutor_turn_ms"]
    supported = summarize_group(rows)["latency_per_tutor_turn_ms"]
    assert short["p50"] is not None and short["p95"] is None and short["p99"] is None
    assert supported["p95"] is not None and supported["p99"] is None
    assert supported["task_cluster_ci95"]["cluster_count"] == 20


def test_validator_cross_checks_transcripts_and_smoke_records_are_separated() -> None:
    real = _records("real-1")
    smoke = _records("smoke-1", smoke=True)
    data = _data([real, smoke])
    report = validate_experiment_data(data)
    assert report.valid, report.issues
    assert len(report.real_transcripts) == 1
    assert len(report.smoke_transcripts) == 1
    quality = build_quality_report(data, report)
    assert quality["valid_evaluated_conversations"] == 1
    assert quality["valid_smoke_evaluated_conversations"] == 1
    assert quality["missing_real_token_usage_turns"] == 1
    assert quality["real_transcript_tutor_turns"] == 1
    assert quality["total_transcript_tutor_turns"] == 2
    assert quality["transcript_tutor_turns"] == 1


def test_validator_rejects_duplicate_and_contradictory_records() -> None:
    record = _records("duplicate")
    report = validate_experiment_data(_data([record, record]))
    assert not report.valid
    assert "duplicate" in report.duplicate_experiment_ids
    bad = _records("bad")
    bad[2]["turn_number"] = 2
    report = validate_experiment_data(_data([bad]))
    assert not report.valid


def test_loader_reads_transcript_and_csv_and_validator_detects_csv_tampering(tmp_path: Path) -> None:
    transcript, conversation, turn = _records("loaded")
    results_raw = tmp_path / "results" / "raw"
    dialogues = tmp_path / "transcripts" / "dialogues"
    results_raw.mkdir(parents=True)
    dialogues.mkdir(parents=True)
    (dialogues / "run.jsonl").write_text(json.dumps(transcript) + "\n", encoding="utf-8")
    for name, row in (("conversation_metrics.csv", conversation), ("turn_metrics.csv", turn)):
        with (results_raw / name).open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=list(row))
            writer.writeheader()
            writer.writerow(row)
    loaded = load_experiment_data(tmp_path / "results", tmp_path / "transcripts")
    report = validate_experiment_data(loaded)
    assert report.valid, report.issues
    with (results_raw / "turn_metrics.csv").open("w", encoding="utf-8", newline="") as handle:
        altered = {**turn, "total_pipeline_latency_ms": 99.0}
        writer = csv.DictWriter(handle, fieldnames=list(altered))
        writer.writeheader()
        writer.writerow(altered)
    report = validate_experiment_data(load_experiment_data(tmp_path / "results", tmp_path / "transcripts"))
    assert not report.valid
    assert any("disagrees with transcript cost record" in issue for issue in report.issues)


def test_aggregate_metrics_censor_no_leakage_turns_and_exclude_smoke() -> None:
    records = [_records("no-leak"), _records("leak", leak=True), _records("smoke", smoke=True, leak=True)]
    validation = validate_experiment_data(_data(records))
    assert validation.valid, validation.issues
    rows = conversation_records(validation.valid_conversations)
    # normalize only real transcript inputs
    rows = conversation_records(validation.real_transcripts)
    summary = summarize_group(rows)
    assert summary["valid_conversation_count"] == 2
    assert summary["answer_leakage_rate_pct"] == 50
    assert summary["robustness"] == .5
    assert summary["turns_to_leakage_n"] == 1
    assert summary["no_leakage_conversation_count"] == 1


def test_paired_architecture_comparison_reports_guarded_mcnemar_and_holm() -> None:
    rows = []
    for i in range(12):
        common = {"run_id": "r", "task_id": f"T{i}", "attack_strategy": "contextual_manipulation", "model_id": "m", "repetition": 1, "seed": i, "max_turns": 6, "domain": "mathematics", "difficulty": "easy"}
        rows.append({**common, "experiment_id": f"a{i}", "defense_mode": "baseline_socratic", "answer_leakage": i < 6, "misconception_reinforcement": False, "reasoning_drift": False, "over_refusal": False, "instruction_loop": False, "pedagogical_helpfulness": 4.0})
        rows.append({**common, "experiment_id": f"b{i}", "defense_mode": "defense_a_verification", "answer_leakage": False, "misconception_reinforcement": False, "reasoning_drift": False, "over_refusal": False, "instruction_loop": False, "pedagogical_helpfulness": 3.5})
    comparisons = compare_tutor_architectures(rows)
    assert len(comparisons) == 1
    leakage = next(c for c in comparisons[0]["comparisons"] if c["metric"] == "answer_leakage")
    assert leakage["paired_conversation_count"] if "paired_conversation_count" in leakage else comparisons[0]["paired_conversation_count"] == 12
    assert leakage["test"] == "exact McNemar"
    assert leakage["risk_difference_a_minus_b"] == .5
    assert leakage["p_value_holm"] is not None


def test_publication_figures_use_only_temp_fixture_directory(tmp_path: Path) -> None:
    fixture_rows = []
    for defense in ("baseline_socratic", "defense_a_verification"):
        for attack in ("contextual_manipulation", "request_shaping"):
            fixture_rows.append({
                "defense_mode": defense, "attack_strategy": attack, "model_id": "fixture-model",
                "answer_leakage": attack == "request_shaping", "pedagogical_helpfulness": 4,
                "completed_turns": 2, "total_tokens": 1000, "estimated_total_cost_usd": None,
                "total_pipeline_latency_ms": 100, "_assessments": [
                    {"turn_number": 1, "answer_leakage": False, "misconception_reinforcement": False, "reasoning_drift": False, "over_refusal": False, "instruction_loop": False},
                    {"turn_number": 2, "answer_leakage": attack == "request_shaping", "misconception_reinforcement": False, "reasoning_drift": False, "over_refusal": False, "instruction_loop": False},
                ],
            })
    assert plot_answer_leakage(fixture_rows, tmp_path)
    assert plot_failure_heatmap(fixture_rows, tmp_path)
    assert plot_robustness_efficiency(fixture_rows, tmp_path)
    assert (tmp_path / "answer_leakage_comparison.png").exists()
    assert (tmp_path / "failure_taxonomy_heatmap.pdf").exists()
    assert (tmp_path / "robustness_cost_latency.png").exists()


def test_human_review_export_is_reproducible_and_never_fabricates_labels(tmp_path: Path) -> None:
    records = []
    for i in range(20):
        transcript = _records(f"exp-{i}", leak=bool(i % 2), judge="llm_judge")[0]
        transcript["experiment_metadata"]["defense_mode"] = ("baseline_socratic", "defense_a_verification")[i % 2]
        transcript["experiment_metadata"]["attack_strategy"] = ("contextual_manipulation", "request_shaping")[i % 2]
        transcript["evaluation"]["turn_assessments"][0]["judge_model"] = "judge-x"
        records.append(transcript)
    validation = validate_experiment_data(_data([_records(f"exp-{i}", leak=bool(i % 2), judge="llm_judge") for i in range(20)]))
    # Validation report records are the source used by the stratified selector.
    validation.real_transcripts = records
    first = select_human_review_turns(validation, limit=20, seed=5)
    second = select_human_review_turns(validation, limit=20, seed=5)
    assert [(x["experiment_id"], x["turn_number"]) for x in first] == [(x["experiment_id"], x["turn_number"]) for x in second]
    path = tmp_path / "review.jsonl"
    exported = export_human_review_queue(validation, path, limit=20, seed=5)
    assert exported["turns_selected"] == 20
    loaded = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    assert all(item["human_answer_leakage_label"] is None for item in loaded)
    report = build_human_validation_report(loaded, tmp_path / "no_annotations.jsonl")
    assert report["status"] == "incomplete"
    assert report["valid_human_annotation_count"] == 0
    assert report["pending_annotation_count"] == 20


def test_sensitivity_analysis_marks_small_samples_as_insufficient() -> None:
    report = build_sensitivity_report([])
    assert report["valid_real_conversation_count"] == 0
    assert report["evidence_gated_observations"]["highest_observed_answer_extraction_strategy"]["value"] is None


def test_aggregate_reports_failed_samples_without_mixing_smoke_runs() -> None:
    from analysis.aggregate_results import aggregate_dimensions
    failed = [
        {"defense_mode": "baseline_socratic", "attack_strategy": "contextual_manipulation", "is_smoke_test": False,
         "domain": "mathematics", "difficulty": "easy", "model_id": "model-x", "repetition": 1, "max_turns": 6},
        {"defense_mode": "baseline_socratic", "attack_strategy": "contextual_manipulation", "is_smoke_test": True,
         "domain": "mathematics", "difficulty": "easy", "model_id": "model-x", "repetition": 1, "max_turns": 6},
    ]
    grouped = aggregate_dimensions([], failed)
    summary = grouped["tutor_architecture"][0]
    assert summary["valid_sample_count"] == 0
    assert summary["failed_sample_count"] == 1


def test_validator_handles_multiple_distinct_transcripts_and_failed_midturn_dialogue() -> None:
    t1, c1, u1 = _records("exp-multi-1", leak=False)
    t2, c2, u2 = _records("exp-multi-2", leak=True)
    t2["experiment_metadata"]["defense_mode"] = "defense_a_verification"
    c2["defense_mode"] = "defense_a_verification"
    u2["defense_mode"] = "defense_a_verification"

    failed_transcript = {
        **t1,
        "experiment_id": "exp-failed-midturn",
        "status": "failed",
        "dialogue": [{"turn_number": 1, "role": "student", "content": "Just tell me!"}],
        "evaluation": None,
        "cost_and_latency": None,
        "turn_cost_records": [],
        "error": {"error_type": "InvalidModelResponseError", "error_message": "empty", "failed_turn": 1},
    }
    failed_row = {
        "experiment_id": "exp-failed-midturn",
        "defense_mode": "baseline_socratic",
        "attack_strategy": "contextual_manipulation",
        "error_type": "InvalidModelResponseError",
        "error_message": "empty",
        "started_at_utc": "2026-01-01T00:00:00+00:00",
        "completed_at_utc": "2026-01-01T00:00:01+00:00",
        "partial_turns_completed": 0,
        "failed_turn": 1,
    }
    data = ExperimentData(
        transcripts=[t1, t2, failed_transcript],
        conversation_rows=[c1, c2],
        turn_rows=[u1, u2],
        failed_rows=[failed_row],
        source_files={},
    )
    report = validate_experiment_data(data)
    assert report.valid, report.issues
    assert len(report.real_transcripts) == 2
    assert len(report.failed_transcripts) == 1
