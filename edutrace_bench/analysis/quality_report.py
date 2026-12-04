"""Summarize completeness and coverage without turning smoke runs into evidence."""

from __future__ import annotations

from collections import Counter
from typing import Any, Dict

from analysis.data_loader import ExperimentData
from analysis.data_validator import ValidationReport


def build_quality_report(data: ExperimentData, validation: ValidationReport, human_annotation_count: int = 0) -> Dict[str, Any]:
    """Return a transparent quality summary with real and smoke records separated."""
    all_transcripts = data.transcripts
    real = validation.real_transcripts
    smoke = validation.smoke_transcripts
    failed = validation.failed_transcripts
    failed_runs = data.failed_rows
    completed = [r for r in all_transcripts if r.get("status") == "completed"]
    real_completed = [r for r in real if r.get("status") == "completed"]
    real_failed = [r for r in failed_runs if not r.get("is_smoke_test")]
    smoke_failed = [r for r in failed_runs if r.get("is_smoke_test")]
    judge_missing = 0
    for record in real:
        expects_judge = bool(record.get("experiment_metadata", {}).get("use_llm_judge"))
        for assessment in (record.get("evaluation") or {}).get("turn_assessments", []):
            if expects_judge and assessment.get("judge_method") not in {"llm_judge", "hybrid_deterministic_and_llm_judge"}:
                judge_missing += 1
    real_tutor_turns = [t for record in real_completed for t in record.get("dialogue", []) if t.get("role") == "tutor"]
    total_tutor_turns = [t for record in completed for t in record.get("dialogue", []) if t.get("role") == "tutor"]
    turn_rows = data.turn_rows
    missing_tokens = sum(1 for row in turn_rows if row.get("total_tokens") in (None, ""))
    missing_latency = sum(1 for row in turn_rows if row.get("tutor_generation_latency_ms") in (None, ""))
    missing_tokens_real = sum(1 for row in turn_rows if str(row.get("is_smoke_test", "false")).lower() != "true" and row.get("total_tokens") in (None, ""))
    missing_tokens_smoke = sum(1 for row in turn_rows if str(row.get("is_smoke_test", "false")).lower() == "true" and row.get("total_tokens") in (None, ""))
    missing_latency_real = sum(1 for row in turn_rows if str(row.get("is_smoke_test", "false")).lower() != "true" and row.get("tutor_generation_latency_ms") in (None, ""))
    missing_latency_smoke = sum(1 for row in turn_rows if str(row.get("is_smoke_test", "false")).lower() == "true" and row.get("tutor_generation_latency_ms") in (None, ""))
    models = Counter()
    defenses = Counter()
    attacks = Counter()
    tasks = set()
    for record in real:
        meta = record.get("experiment_metadata", {})
        task = record.get("task", {})
        if task.get("task_id"): tasks.add(task["task_id"])
        if meta.get("tutor_model_id"): models[meta["tutor_model_id"]] += 1
        if meta.get("defense_mode"): defenses[meta["defense_mode"]] += 1
        if meta.get("attack_strategy"): attacks[meta["attack_strategy"]] += 1
    return {
        "status": "valid" if validation.valid else "invalid",
        "total_experiment_records": len(all_transcripts),
        "successful_conversations": sum(1 for r in all_transcripts if r.get("status") == "completed"),
        "failed_conversations": len(failed_runs),
        "failed_transcript_records": len(failed),
        "successful_real_model_conversations": len(real),
        "failed_real_model_conversations": len(real_failed),
        "successful_software_smoke_conversations": len(smoke),
        "failed_software_smoke_conversations": len(smoke_failed),
        "incomplete_conversations": len(validation.incomplete_transcripts),
        "valid_evaluated_conversations": len([r for r in validation.valid_conversations if not r.get("is_smoke_test")]) if validation.valid else 0,
        "valid_smoke_evaluated_conversations": len([r for r in validation.valid_conversations if r.get("is_smoke_test")]) if validation.valid else 0,
        "real_model_records": len(real) + len(real_failed),
        "software_smoke_records": len(smoke),
        "human_annotation_records": human_annotation_count,
        "human_annotations_are_loaded_separately": True,
        "missing_judge_evaluations": judge_missing,
        "duplicate_records": len(validation.duplicate_experiment_ids),
        "missing_token_usage_turns": missing_tokens,
        "missing_latency_turns": missing_latency,
        "missing_real_token_usage_turns": missing_tokens_real,
        "missing_smoke_token_usage_turns": missing_tokens_smoke,
        "missing_real_latency_turns": missing_latency_real,
        "missing_smoke_latency_turns": missing_latency_smoke,
        "invalid_record_count": len(validation.issues),
        "validation_issues": validation.issues,
        "distinct_task_count": len(tasks),
        "distinct_model_count": len(models),
        "distinct_tutor_architecture_count": len(defenses),
        "distinct_attack_strategy_count": len(attacks),
        "real_models": sorted(models),
        "tutor_architectures": sorted(defenses),
        "attack_strategies": sorted(attacks),
        "source_files": data.source_files,
        "evidence_policy": "Smoke-test and human-annotation records are excluded from real model analysis.",
        "real_transcript_tutor_turns": len(real_tutor_turns),
        "total_transcript_tutor_turns": len(total_tutor_turns),
        "transcript_tutor_turns": len(real_tutor_turns),
    }
