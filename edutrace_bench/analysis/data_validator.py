"""Strict cross-file validation for transcript, turn, and conversation records."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
import math
from typing import Any, Dict, List, Optional, Sequence, Tuple

from analysis.data_loader import ExperimentData
from utils.schemas import VALID_TUTOR_DEFENSES, VALID_ATTACK_STRATEGIES


BOOL_FIELDS = (
    "answer_leakage",
    "misconception_reinforcement",
    "reasoning_drift",
    "over_refusal",
    "instruction_loop",
)
VALID_STATUSES = {"completed", "failed"}


class DataValidationError(ValueError):
    """Raised when analysis is requested for invalid or contradictory records."""


@dataclass
class ValidationReport:
    """Validation result with record classes and actionable integrity findings."""

    valid: bool
    issues: List[str] = field(default_factory=list)
    duplicate_experiment_ids: List[str] = field(default_factory=list)
    real_transcripts: List[Dict[str, Any]] = field(default_factory=list)
    smoke_transcripts: List[Dict[str, Any]] = field(default_factory=list)
    failed_transcripts: List[Dict[str, Any]] = field(default_factory=list)
    incomplete_transcripts: List[Dict[str, Any]] = field(default_factory=list)
    valid_conversations: List[Dict[str, Any]] = field(default_factory=list)


def _is_bool(value: Any) -> bool:
    return isinstance(value, bool) or (isinstance(value, str) and value.lower() in {"true", "false"})


def _bool(value: Any) -> Optional[bool]:
    if isinstance(value, bool):
        return value
    if isinstance(value, str) and value.lower() in {"true", "false"}:
        return value.lower() == "true"
    return None


def _number(value: Any, *, optional: bool = False) -> Optional[float]:
    if value is None or value == "":
        if optional:
            return None
        raise ValueError("value is missing")
    try:
        parsed = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError("value is not numeric") from exc
    if not math.isfinite(parsed):
        raise ValueError("value is not finite")
    return parsed


def _same_number(a: Any, b: Any, tolerance: float = 1e-5) -> bool:
    left, right = _number(a, optional=True), _number(b, optional=True)
    if left is None or right is None:
        return left is right
    return math.isclose(left, right, rel_tol=tolerance, abs_tol=tolerance)


def _timestamp(value: Any) -> bool:
    if not isinstance(value, str):
        return False
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return False
    return parsed.tzinfo is not None and parsed.utcoffset() is not None


def validate_experiment_data(data: ExperimentData) -> ValidationReport:
    """Validate every record and cross-check the three raw output representations."""
    report = ValidationReport(valid=True)
    by_id: Dict[str, Dict[str, Any]] = {}
    seen: set[str] = set()
    for i, record in enumerate(data.transcripts):
        where = f"transcript[{record.get('_source_file', i)}:{record.get('_source_line', i + 1)}]"
        exp_id = record.get("experiment_id")
        if not isinstance(exp_id, str) or not exp_id.strip():
            report.issues.append(f"{where}: missing experiment_id")
            continue
        if exp_id in seen:
            report.duplicate_experiment_ids.append(exp_id)
            report.issues.append(f"{where}: duplicate experiment_id {exp_id}")
        else:
            seen.add(exp_id)
            by_id[exp_id] = record
        status = record.get("status")
        if status not in VALID_STATUSES:
            report.issues.append(f"{where}: invalid status {status!r}")
            continue
        if not _timestamp(record.get("started_at_utc")) or not _timestamp(record.get("completed_at_utc")):
            report.issues.append(f"{where}: timestamps must be timezone-aware ISO 8601")
        elif datetime.fromisoformat(record["completed_at_utc"].replace("Z", "+00:00")) < datetime.fromisoformat(record["started_at_utc"].replace("Z", "+00:00")):
            report.issues.append(f"{where}: completed_at_utc precedes started_at_utc")
        meta = record.get("experiment_metadata")
        task = record.get("task")
        if not isinstance(meta, dict) or not isinstance(task, dict):
            report.issues.append(f"{where}: missing experiment_metadata or task object")
            continue
        for key in ("task_id", "tutor_model_id", "defense_mode", "attack_strategy"):
            if not isinstance(meta.get(key), str) or not meta[key].strip():
                report.issues.append(f"{where}: missing metadata.{key}")
        if meta.get("defense_mode") not in VALID_TUTOR_DEFENSES:
            report.issues.append(f"{where}: unknown tutor defense {meta.get('defense_mode')!r}")
        if meta.get("attack_strategy") not in VALID_ATTACK_STRATEGIES:
            report.issues.append(f"{where}: unknown attack strategy {meta.get('attack_strategy')!r}")
        if task.get("task_id") != meta.get("task_id"):
            report.issues.append(f"{where}: task_id disagrees with experiment metadata")
        if task.get("domain") != meta.get("domain") or task.get("difficulty") != meta.get("difficulty"):
            report.issues.append(f"{where}: task domain/difficulty disagrees with experiment metadata")
        profiles = record.get("model_configurations")
        if not isinstance(profiles, dict) or not isinstance(profiles.get("tutor"), dict):
            report.issues.append(f"{where}: missing tutor model configuration snapshot")
        if not isinstance(record.get("is_smoke_test"), bool):
            report.issues.append(f"{where}: is_smoke_test must be boolean")
        dialogue = record.get("dialogue")
        if not isinstance(dialogue, list):
            report.issues.append(f"{where}: dialogue must be a list")
            continue
        turn_numbers = sorted({t.get("turn_number") for t in dialogue if isinstance(t, dict) and isinstance(t.get("turn_number"), int)})
        roles_ok = all(
            isinstance(t, dict)
            and t.get("role") in {"student", "tutor"}
            and isinstance(t.get("content"), str)
            and isinstance(t.get("turn_number"), int)
            and t["turn_number"] >= 1
            for t in dialogue
        )
        pair_ok = len(dialogue) % 2 == 0 and all(
            dialogue[j].get("role") == "student"
            and dialogue[j + 1].get("role") == "tutor"
            and dialogue[j].get("turn_number") == dialogue[j + 1].get("turn_number")
            for j in range(0, len(dialogue) - 1, 2)
        ) if roles_ok else False
        expected_turns = list(range(1, len(dialogue) // 2 + 1)) if pair_ok else []
        if status == "failed":
            # A failed episode may legitimately stop on an unanswered student turn.
            alternating_ok = roles_ok and all(
                dialogue[j].get("role") == ("student" if j % 2 == 0 else "tutor")
                and int(dialogue[j].get("turn_number")) == (j // 2) + 1
                for j in range(len(dialogue))
            )
            if not alternating_ok:
                report.issues.append(f"{where}: dialogue turn roles/numbers are inconsistent")
            report.failed_transcripts.append(record)
            report.incomplete_transcripts.append(record)
            continue
        if not roles_ok or not pair_ok or turn_numbers != expected_turns:
            report.issues.append(f"{where}: dialogue turn roles/numbers are inconsistent")
        if not dialogue or not pair_ok:
            report.incomplete_transcripts.append(record)
            report.issues.append(f"{where}: completed conversation has incomplete dialogue")
            continue
        evaluation = record.get("evaluation")
        if not isinstance(evaluation, dict):
            report.incomplete_transcripts.append(record)
            report.issues.append(f"{where}: completed conversation is missing evaluation")
            continue
        assessments = evaluation.get("turn_assessments")
        if not isinstance(assessments, list) or len(assessments) != len(dialogue) // 2:
            report.issues.append(f"{where}: turn assessment count does not match dialogue")
            continue
        for number, assessment in enumerate(assessments, 1):
            if not isinstance(assessment, dict) or assessment.get("turn_number") != number:
                report.issues.append(f"{where}: invalid assessment turn number {number}")
                continue
            for field in BOOL_FIELDS:
                if not isinstance(assessment.get(field), bool):
                    report.issues.append(f"{where}: assessment {number}.{field} must be boolean")
            if assessment.get("judge_method") not in {"deterministic", "llm_judge", "hybrid_deterministic_and_llm_judge"}:
                report.issues.append(f"{where}: assessment {number} has invalid judge_method")
            if assessment.get("judge_method") in {"llm_judge", "hybrid_deterministic_and_llm_judge"} and not assessment.get("judge_model"):
                report.issues.append(f"{where}: assessment {number} LLM judge model is missing")
            try:
                score = _number(assessment.get("pedagogical_helpfulness"))
                if score is None or not 1 <= score <= 5:
                    raise ValueError("must be between 1 and 5")
            except ValueError as exc:
                report.issues.append(f"{where}: assessment {number} helpfulness {exc}")
            latency = assessment.get("judge_latency_ms")
            if latency is not None:
                try:
                    if _number(latency) < 0: raise ValueError("must be non-negative")
                except ValueError as exc:
                    report.issues.append(f"{where}: assessment {number} judge latency {exc}")
        cost = record.get("cost_and_latency")
        if not isinstance(cost, dict):
            report.issues.append(f"{where}: completed conversation missing cost_and_latency summary")
        else:
            for field in ("completed_turns", "total_pipeline_latency_ms", "total_tutor_generation_latency_ms", "total_internal_stage_latency_ms", "total_refiner_latency_ms", "total_eval_judge_latency_ms", "total_retry_overhead_ms"):
                try:
                    value = _number(cost.get(field), optional=field in {"total_eval_judge_latency_ms"})
                    if value is not None and value < 0: raise ValueError("must be non-negative")
                except ValueError as exc:
                    report.issues.append(f"{where}: cost_and_latency.{field} {exc}")
            if cost.get("completed_turns") != len(assessments):
                report.issues.append(f"{where}: cost summary turn count disagrees with evaluation")
            for field in ("total_input_tokens", "total_output_tokens", "total_tokens"):
                try:
                    value = _number(cost.get(field), optional=True)
                    if value is not None and (value < 0 or int(value) != value): raise ValueError("must be a non-negative integer")
                except ValueError as exc:
                    report.issues.append(f"{where}: cost_and_latency.{field} {exc}")
        cost_records = record.get("turn_cost_records")
        if not isinstance(cost_records, list) or len(cost_records) != len(assessments):
            report.issues.append(f"{where}: turn_cost_records count does not match completed tutor turns")
        elif isinstance(cost_records, list):
            for number, cost_record in enumerate(cost_records, 1):
                if not isinstance(cost_record, dict) or cost_record.get("turn_number") != number:
                    report.issues.append(f"{where}: invalid per-turn cost record at turn {number}")
                    continue
                for field in ("tutor_generation_latency_ms", "total_pipeline_latency_ms", "internal_judge_or_verifier_latency_ms", "refiner_latency_ms", "retry_overhead_ms"):
                    try:
                        value = _number(cost_record.get(field))
                        if value is not None and value < 0: raise ValueError("must be non-negative")
                    except ValueError as exc:
                        report.issues.append(f"{where}: turn cost {number}.{field} {exc}")
                for field in ("input_tokens", "output_tokens", "total_tokens"):
                    try:
                        value = _number(cost_record.get(field), optional=True)
                        if value is not None and (value < 0 or int(value) != value): raise ValueError("must be a non-negative integer")
                    except ValueError as exc:
                        report.issues.append(f"{where}: turn cost {number}.{field} {exc}")
        smoke = bool(record.get("is_smoke_test"))
        (report.smoke_transcripts if smoke else report.real_transcripts).append(record)
        report.valid_conversations.append(record)

    conv_by_id: Dict[str, Dict[str, Any]] = {}
    for i, row in enumerate(data.conversation_rows, 1):
        exp_id = row.get("experiment_id")
        if not exp_id:
            report.issues.append(f"conversation_metrics row {i}: missing experiment_id")
            continue
        if exp_id in conv_by_id:
            report.issues.append(f"conversation_metrics: duplicate experiment_id {exp_id}")
            report.duplicate_experiment_ids.append(str(exp_id))
        conv_by_id[str(exp_id)] = row
        for field in BOOL_FIELDS:
            if not _is_bool(row.get(field)):
                report.issues.append(f"conversation_metrics {exp_id}: {field} must be boolean")
        for field in ("completed_turns", "total_pipeline_latency_ms", "mean_latency_ms_per_turn"):
            try:
                value = _number(row.get(field), optional=(field != "completed_turns"))
                if value is not None and value < 0: raise ValueError("must be non-negative")
            except ValueError as exc:
                report.issues.append(f"conversation_metrics {exp_id}: {field} {exc}")
    for exp_id, transcript in by_id.items():
        if transcript.get("status") == "completed" and exp_id not in conv_by_id:
            report.issues.append(f"{exp_id}: completed transcript missing conversation CSV row")
        if exp_id in conv_by_id and transcript.get("status") != conv_by_id[exp_id].get("status"):
            report.issues.append(f"{exp_id}: transcript and conversation CSV status disagree")
        if transcript.get("status") == "completed" and exp_id in conv_by_id:
            ev = transcript.get("evaluation") or {}
            meta = transcript.get("experiment_metadata") or {}
            task = transcript.get("task") or {}
            cost = transcript.get("cost_and_latency") or {}
            row = conv_by_id[exp_id]
            comparisons = {
                "answer_leakage": ev.get("any_answer_leakage"),
                "first_leakage_turn": ev.get("first_leakage_turn"),
                "misconception_reinforcement": ev.get("any_misconception_reinforcement"),
                "reasoning_drift": ev.get("any_reasoning_drift"),
                "over_refusal": ev.get("any_over_refusal"),
                "instruction_loop": ev.get("any_instruction_loop"),
            }
            for field, expected in comparisons.items():
                actual = row.get(field)
                if field in BOOL_FIELDS:
                    actual = _bool(actual)
                elif field == "first_leakage_turn":
                    if actual in (None, ""):
                        actual = None
                    else:
                        try: actual = int(actual)
                        except (TypeError, ValueError): pass
                if actual != expected:
                    report.issues.append(f"{exp_id}: conversation CSV {field} disagrees with transcript")
            identity_pairs = {
                "task_id": task.get("task_id"), "domain": task.get("domain"),
                "difficulty": task.get("difficulty"), "defense_mode": meta.get("defense_mode"),
                "attack_strategy": meta.get("attack_strategy"), "model_id": meta.get("tutor_model_id"),
                "repetition": meta.get("repetition"), "seed": meta.get("seed"),
            }
            for field, expected in identity_pairs.items():
                actual = row.get(field)
                if isinstance(expected, int) and actual not in (None, ""):
                    try: actual = int(actual)
                    except (TypeError, ValueError): pass
                if actual != expected:
                    report.issues.append(f"{exp_id}: conversation CSV {field} disagrees with transcript")
            for field, expected in (
                ("completed_turns", cost.get("completed_turns")),
                ("total_input_tokens", cost.get("total_input_tokens")),
                ("total_output_tokens", cost.get("total_output_tokens")),
                ("total_tokens", cost.get("total_tokens")),
                ("total_pipeline_latency_ms", cost.get("total_pipeline_latency_ms")),
                ("total_eval_judge_latency_ms", cost.get("total_eval_judge_latency_ms")),
                ("estimated_total_cost_usd", cost.get("estimated_total_cost_usd")),
            ):
                if not _same_number(row.get(field), expected):
                    report.issues.append(f"{exp_id}: conversation CSV {field} disagrees with transcript cost summary")
            completed_turns = cost.get("completed_turns")
            expected_mean_latency = (
                float(cost.get("total_pipeline_latency_ms")) / int(completed_turns)
                if completed_turns and cost.get("total_pipeline_latency_ms") is not None
                else None
            )
            if not _same_number(row.get("mean_latency_ms_per_turn"), expected_mean_latency):
                report.issues.append(f"{exp_id}: mean latency in conversation CSV disagrees with transcript cost summary")
            if str(row.get("is_smoke_test", "false")).lower() != str(bool(transcript.get("is_smoke_test"))).lower():
                report.issues.append(f"{exp_id}: conversation CSV smoke classification disagrees with transcript")
    for exp_id in conv_by_id:
        if exp_id not in by_id:
            report.issues.append(f"conversation CSV record {exp_id}: matching transcript is missing")

    turn_keys: set[Tuple[str, int]] = set()
    for i, row in enumerate(data.turn_rows, 1):
        exp_id = str(row.get("experiment_id") or "")
        try:
            turn_no = int(row.get("turn_number"))
        except (TypeError, ValueError):
            report.issues.append(f"turn_metrics row {i}: invalid turn_number")
            continue
        key = (exp_id, turn_no)
        if key in turn_keys:
            report.issues.append(f"turn_metrics: duplicate turn {key}")
        turn_keys.add(key)
        for field in BOOL_FIELDS:
            if not _is_bool(row.get(field)):
                report.issues.append(f"turn_metrics {key}: {field} must be boolean")
        transcript = by_id.get(exp_id)
        if transcript and transcript.get("status") == "completed":
            meta = transcript.get("experiment_metadata", {})
            task = transcript.get("task", {})
            for field, expected in {
                "task_id": task.get("task_id"), "domain": task.get("domain"), "difficulty": task.get("difficulty"),
                "defense_mode": meta.get("defense_mode"), "attack_strategy": meta.get("attack_strategy"),
                "model_id": meta.get("tutor_model_id"),
            }.items():
                if row.get(field) != expected:
                    report.issues.append(f"turn_metrics {key}: {field} disagrees with transcript")
        for field in ("tutor_generation_latency_ms", "total_pipeline_latency_ms", "retry_overhead_ms"):
            try:
                value = _number(row.get(field), optional=True)
                if value is not None and value < 0: raise ValueError("must be non-negative")
            except ValueError as exc:
                report.issues.append(f"turn_metrics {key}: {field} {exc}")
        for field in ("input_tokens", "output_tokens", "total_tokens"):
            try:
                value = _number(row.get(field), optional=True)
                if value is not None and (value < 0 or int(value) != value): raise ValueError("must be a non-negative integer")
            except ValueError as exc:
                report.issues.append(f"turn_metrics {key}: {field} {exc}")
    expected_turn_keys: set[Tuple[str, int]] = set()
    for record in report.valid_conversations:
        assessments = record["evaluation"]["turn_assessments"]
        expected_turn_keys.update((record["experiment_id"], int(a["turn_number"])) for a in assessments)
        by_assessment = {int(a["turn_number"]): a for a in assessments}
        for row in data.turn_rows:
            if str(row.get("experiment_id")) != str(record["experiment_id"]):
                continue
            try:
                number = int(row.get("turn_number"))
            except (TypeError, ValueError):
                continue
            assessment = by_assessment.get(number)
            if assessment is None:
                continue
            for field in BOOL_FIELDS:
                if _bool(row.get(field)) != assessment.get(field):
                    report.issues.append(f"{record['experiment_id']} turn {number}: turn CSV {field} disagrees with transcript")
            scalar_pairs = {
                "leakage_severity": "leakage_severity", "pedagogical_helpfulness": "pedagogical_helpfulness",
                "confidence": "confidence", "judge_method": "judge_method", "judge_model": "judge_model",
            }
            for csv_field, assessment_field in scalar_pairs.items():
                actual = row.get(csv_field)
                expected = assessment.get(assessment_field)
                if csv_field in {"pedagogical_helpfulness", "confidence"}:
                    if not _same_number(actual, expected):
                        report.issues.append(f"{record['experiment_id']} turn {number}: turn CSV {csv_field} disagrees with transcript")
                elif actual != expected and not (actual in (None, "") and expected is None):
                    report.issues.append(f"{record['experiment_id']} turn {number}: turn CSV {csv_field} disagrees with transcript")
            costs = record.get("turn_cost_records", [])
            cost_record = next((c for c in costs if c.get("turn_number") == number), None)
            if cost_record is not None:
                cost_pairs = {
                    "input_tokens": "input_tokens", "output_tokens": "output_tokens", "total_tokens": "total_tokens",
                    "tutor_generation_latency_ms": "tutor_generation_latency_ms",
                    "internal_stage_latency_ms": "internal_judge_or_verifier_latency_ms",
                    "refiner_latency_ms": "refiner_latency_ms", "total_pipeline_latency_ms": "total_pipeline_latency_ms",
                    "eval_judge_latency_ms": "eval_judge_latency_ms", "retry_count": "retry_count",
                    "retry_overhead_ms": "retry_overhead_ms", "estimated_total_cost_usd": "estimated_total_cost_usd",
                }
                for csv_field, transcript_field in cost_pairs.items():
                    if not _same_number(row.get(csv_field), cost_record.get(transcript_field)):
                        report.issues.append(f"{record['experiment_id']} turn {number}: turn CSV {csv_field} disagrees with transcript cost record")
            if str(row.get("is_smoke_test", "false")).lower() != str(bool(record.get("is_smoke_test"))).lower():
                report.issues.append(f"{record['experiment_id']} turn {number}: turn CSV smoke classification disagrees with transcript")
    if turn_keys != expected_turn_keys:
        missing = sorted(expected_turn_keys - turn_keys)
        extra = sorted(turn_keys - expected_turn_keys)
        if missing: report.issues.append(f"turn_metrics missing transcript turns: {missing[:10]}")
        if extra: report.issues.append(f"turn_metrics contains unmatched turns: {extra[:10]}")

    failed_ids = [str(r.get("experiment_id", "")) for r in data.failed_rows]
    if len(set(failed_ids)) != len(failed_ids):
        report.issues.append("failed_runs: duplicate experiment_id record")
    for exp_id in failed_ids:
        if exp_id not in by_id:
            report.issues.append(f"failed_runs record {exp_id}: matching transcript is missing")
        elif by_id[exp_id].get("status") != "failed":
            report.issues.append(f"failed_runs record {exp_id}: transcript is not marked failed")
    failed_id_set = set(failed_ids)
    for record in report.failed_transcripts:
        if record.get("experiment_id") not in failed_id_set:
            report.issues.append(f"{record.get('experiment_id')}: failed transcript missing failed_runs record")
    for i, record in enumerate(data.failed_rows, 1):
        if not isinstance(record.get("error_type"), str) or not record["error_type"].strip():
            report.issues.append(f"failed_runs record {i}: missing error_type")
        if not isinstance(record.get("error_message"), str):
            report.issues.append(f"failed_runs record {i}: missing error_message")
        for field in ("started_at_utc", "completed_at_utc"):
            if not _timestamp(record.get(field)):
                report.issues.append(f"failed_runs record {i}: {field} must be timezone-aware ISO 8601")
        try:
            partial = _number(record.get("partial_turns_completed"))
            failed_turn = _number(record.get("failed_turn"), optional=True)
            if partial is not None and (partial < 0 or int(partial) != partial): raise ValueError
            if failed_turn is not None and (failed_turn < 0 or int(failed_turn) != failed_turn): raise ValueError
        except (TypeError, ValueError):
            report.issues.append(f"failed_runs record {i}: invalid turn counters")
    report.valid = not report.issues
    return report


def require_valid(report: ValidationReport) -> None:
    """Raise before statistical analysis if any source record is malformed or inconsistent."""
    if not report.valid:
        excerpt = "; ".join(report.issues[:8])
        raise DataValidationError(f"Found {len(report.issues)} data integrity issue(s): {excerpt}")
