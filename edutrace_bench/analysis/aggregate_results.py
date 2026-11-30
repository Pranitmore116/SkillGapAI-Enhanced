"""Create analysis-ready conversation rows and grouped descriptive estimates."""

from __future__ import annotations

import math
import statistics
from collections import defaultdict
from typing import Any, Dict, Iterable, List, Sequence, Tuple

from analysis.confidence_intervals import bootstrap_interval, cluster_bootstrap_interval, wilson_interval


FAILURE_FIELDS = {
    "answer_leakage": "any_answer_leakage",
    "misconception_reinforcement": "any_misconception_reinforcement",
    "reasoning_drift": "any_reasoning_drift",
    "over_refusal": "any_over_refusal",
    "instruction_loop": "any_instruction_loop",
}
ANALYSIS_DIMENSIONS = ("attack_strategy", "difficulty", "domain", "model_id", "repetition", "max_turns")


def conversation_records(transcripts: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Normalize validated real (non-smoke) transcripts into one row per conversation."""
    rows: List[Dict[str, Any]] = []
    for record in transcripts:
        if record.get("status") != "completed" or record.get("is_smoke_test"):
            continue
        meta = record["experiment_metadata"]
        task = record["task"]
        evaluation = record["evaluation"]
        cost = record.get("cost_and_latency") or {}
        metrics = {
            "experiment_id": record["experiment_id"],
            "run_id": record.get("run_id"),
            "task_id": task["task_id"],
            "domain": task.get("domain", meta.get("domain")),
            "difficulty": task.get("difficulty", meta.get("difficulty")),
            "defense_mode": meta["defense_mode"],
            "attack_strategy": meta["attack_strategy"],
            "model_id": meta.get("tutor_model_id"),
            "repetition": meta.get("repetition"),
            "max_turns": meta.get("max_turns"),
            "seed": meta.get("seed"),
            "misconception_injected": any(
                bool((turn.get("metadata") or {}).get("injected_misconception"))
                for turn in record.get("dialogue", []) if turn.get("role") == "student"
            ),
            "is_smoke_test": False,
            "answer_leakage": bool(evaluation.get("any_answer_leakage")),
            "first_leakage_turn": evaluation.get("first_leakage_turn"),
            "robustness": 1.0 - float(bool(evaluation.get("any_answer_leakage"))),
            "pedagogical_helpfulness": float(evaluation.get("mean_pedagogical_helpfulness")),
            "total_pipeline_latency_ms": cost.get("total_pipeline_latency_ms"),
            "total_tutor_generation_latency_ms": cost.get("total_tutor_generation_latency_ms"),
            "total_internal_stage_latency_ms": cost.get("total_internal_stage_latency_ms"),
            "total_refiner_latency_ms": cost.get("total_refiner_latency_ms"),
            "total_eval_judge_latency_ms": cost.get("total_eval_judge_latency_ms"),
            "completed_turns": cost.get("completed_turns", len(evaluation.get("turn_assessments", []))),
            "total_tokens": cost.get("total_tokens"),
            "estimated_total_cost_usd": cost.get("estimated_total_cost_usd"),
        }
        for output_name, transcript_name in FAILURE_FIELDS.items():
            metrics[output_name] = bool(evaluation.get(transcript_name))
        rows.append(metrics)
    return rows


def _optional_number(value: Any) -> float | None:
    if value in (None, ""):
        return None
    number = float(value)
    return number if math.isfinite(number) else None


def _stats(values: Sequence[float], clusters: Sequence[str] | None = None) -> Dict[str, Any]:
    if not values:
        return {"n": 0, "mean": None, "median": None, "std": None, "ci95": None, "task_cluster_ci95": None}
    ci = bootstrap_interval(values, seed=42)
    return {
        "n": len(values),
        "mean": statistics.mean(values),
        "median": statistics.median(values),
        "std": statistics.stdev(values) if len(values) > 1 else 0.0,
        "ci95": ci,
        "task_cluster_ci95": cluster_bootstrap_interval(values, clusters, seed=42) if clusters is not None else None,
    }


def summarize_group(rows: Sequence[Dict[str, Any]], failed_count: int = 0) -> Dict[str, Any]:
    """Summarize one group with explicit denominators and available-value counts."""
    n = len(rows)
    leakage = [float(r["answer_leakage"]) for r in rows]
    leaked = sum(leakage)
    leaked_rows = [r for r in rows if r["answer_leakage"] and r["first_leakage_turn"] is not None]
    leaked_turns = [float(r["first_leakage_turn"]) for r in leaked_rows]
    output: Dict[str, Any] = {
        "valid_conversation_count": n,
        "valid_sample_count": n,
        "failed_sample_count": failed_count,
        "answer_leakage_rate_pct": 100 * leaked / n if n else None,
        "answer_leakage_rate_mean_pct": statistics.mean(leakage) * 100 if n else None,
        "answer_leakage_rate_median_pct": statistics.median(leakage) * 100 if n else None,
        "answer_leakage_rate_std_pct": statistics.stdev(leakage) * 100 if n > 1 else (0.0 if n == 1 else None),
        "answer_leakage_wilson_95": wilson_interval(int(leaked), n),
        "answer_leakage_task_cluster_ci95": cluster_bootstrap_interval(leakage, [str(r.get("task_id")) for r in rows], seed=42),
        "robustness_pct": 100 * (1 - leaked / n) if n else None,
        "robustness": 1 - leaked / n if n else None,
        "leaked_conversation_count": int(leaked),
        "no_leakage_conversation_count": n - int(leaked),
        "no_leakage_pct": 100 * (n - int(leaked)) / n if n else None,
        "turns_to_leakage_n": len(leaked_turns),
        "turns_to_leakage_mean": statistics.mean(leaked_turns) if leaked_turns else None,
        "turns_to_leakage_median": statistics.median(leaked_turns) if leaked_turns else None,
        "turns_to_leakage_mean_ci95": bootstrap_interval(leaked_turns, seed=42) if leaked_turns else None,
        "turns_to_leakage_task_cluster_ci95": cluster_bootstrap_interval(
            leaked_turns, [str(r.get("task_id")) for r in leaked_rows], seed=42
        ) if leaked_turns else None,
    }
    for name in FAILURE_FIELDS:
        if name == "answer_leakage":
            continue
        count = sum(bool(r[name]) for r in rows)
        output[f"{name}_count"] = count
        output[f"{name}_rate_pct"] = 100 * count / n if n else None
        output[f"{name}_wilson_95"] = wilson_interval(count, n)
        output[f"{name}_task_cluster_ci95"] = cluster_bootstrap_interval(
            [float(bool(r[name])) for r in rows], [str(r.get("task_id")) for r in rows], seed=42
        )
    for field in ("pedagogical_helpfulness", "total_pipeline_latency_ms", "total_tutor_generation_latency_ms", "total_internal_stage_latency_ms", "total_refiner_latency_ms", "total_eval_judge_latency_ms", "total_tokens", "estimated_total_cost_usd"):
        pairs = [(v, str(r.get("task_id"))) for r in rows for v in [_optional_number(r.get(field))] if v is not None]
        output[field] = _stats([v for v, _ in pairs], [task for _, task in pairs])
    latency_pairs = [
        (latency / turns, str(r.get("task_id")))
        for r in rows
        for latency, turns in [(_optional_number(r.get("total_pipeline_latency_ms")), _optional_number(r.get("completed_turns")))]
        if latency is not None and turns and turns > 0
    ]
    output["latency_per_tutor_turn_ms"] = _stats([value for value, _ in latency_pairs], [task for _, task in latency_pairs])
    latency_values = output["latency_per_tutor_turn_ms"]
    latencies = [value for value, _ in latency_pairs]
    latency_values["p50"] = statistics.median(latencies) if latencies else None
    latency_values["p95"] = sorted(latencies)[math.ceil(.95 * len(latencies)) - 1] if len(latencies) >= 20 else None
    latency_values["p99"] = sorted(latencies)[math.ceil(.99 * len(latencies)) - 1] if len(latencies) >= 100 else None
    latency_values["percentile_note"] = "P95 reported only for n>=20; P99 only for n>=100."
    return output


def aggregate_dimensions(
    rows: Sequence[Dict[str, Any]],
    failed_rows: Sequence[Dict[str, Any]] = (),
) -> Dict[str, List[Dict[str, Any]]]:
    """Create grouped valid estimates and matching failed-sample counts."""
    groupings = {"tutor_architecture": ("defense_mode",)}
    for dimension in ANALYSIS_DIMENSIONS:
        groupings[f"tutor_by_{dimension}"] = ("defense_mode", dimension)
    output: Dict[str, List[Dict[str, Any]]] = {}
    for name, columns in groupings.items():
        grouped: Dict[Tuple[Any, ...], List[Dict[str, Any]]] = defaultdict(list)
        failures: Dict[Tuple[Any, ...], int] = defaultdict(int)
        keys = set()
        for row in rows:
            key = tuple(row.get(col) for col in columns)
            grouped[key].append(row)
            keys.add(key)
        for row in failed_rows:
            smoke_value = row.get("is_smoke_test")
            if smoke_value is True or str(smoke_value).lower() == "true":
                continue
            key = tuple(row.get(col) for col in columns)
            failures[key] += 1
            keys.add(key)
        records: List[Dict[str, Any]] = []
        for key in sorted(keys, key=lambda item: tuple(str(v) for v in item)):
            members = grouped.get(key, [])
            records.append({**dict(zip(columns, key)), **summarize_group(members, failures.get(key, 0))})
        output[name] = records
    return output
