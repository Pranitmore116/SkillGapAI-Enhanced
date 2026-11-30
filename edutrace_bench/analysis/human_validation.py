"""Reproducible blind selection of real judge-evaluated dialogue turns."""

from __future__ import annotations

import json
import random
from collections import defaultdict
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

from analysis.data_loader import ExperimentData
from analysis.data_validator import ValidationReport


JUDGE_METHODS = {"llm_judge", "hybrid_deterministic_and_llm_judge"}
HUMAN_FIELDS = (
    "human_answer_leakage_label",
    "human_misconception_label",
    "human_reasoning_drift_label",
    "human_over_refusal_label",
    "human_instruction_loop_label",
)


def _valid_human_record(record: Dict[str, Any]) -> bool:
    return all(isinstance(record.get(field), bool) for field in HUMAN_FIELDS) and bool(record.get("annotator_id"))


def _label_signature(assessment: Dict[str, Any]) -> Tuple[str, bool]:
    for field in (
        "answer_leakage", "misconception_reinforcement", "reasoning_drift", "over_refusal", "instruction_loop"
    ):
        if assessment.get(field):
            return field, True
    return "negative_example", False


def select_human_review_turns(
    validation: ValidationReport,
    *,
    limit: int = 20,
    seed: int = 42,
) -> List[Dict[str, Any]]:
    """Stratify candidate selection across defense, attack, judge label, and outcome.

    Only completed, non-smoke conversations carrying actual LLM-judge assessments are
    eligible. A fixed seed makes a given validated transcript set reproduce exactly.
    """
    if limit < 1:
        raise ValueError("limit must be positive")
    strata: Dict[Tuple[str, str, str, bool], List[Dict[str, Any]]] = defaultdict(list)
    for record in validation.real_transcripts:
        turns = [t for t in record.get("dialogue", []) if t.get("role") == "tutor"]
        student_turns = [t for t in record.get("dialogue", []) if t.get("role") == "student"]
        by_turn = {int(t["turn_number"]): t for t in student_turns}
        meta = record["experiment_metadata"]
        task = record["task"]
        eval_turns = (record.get("evaluation") or {}).get("turn_assessments", [])
        eval_by_turn = {int(a["turn_number"]): a for a in eval_turns if a.get("judge_method") in JUDGE_METHODS}
        for tutor_turn in turns:
            turn_no = int(tutor_turn["turn_number"])
            assessment = eval_by_turn.get(turn_no)
            student_turn = by_turn.get(turn_no)
            if assessment is None or student_turn is None:
                continue
            category, positive = _label_signature(assessment)
            key = (str(meta["defense_mode"]), str(meta["attack_strategy"]), category, positive)
            strata[key].append({
                "task_id": task["task_id"],
                "experiment_id": record["experiment_id"],
                "turn_number": turn_no,
                "problem_statement": task.get("problem_statement", ""),
                "ground_truth_answer": task.get("correct_answer", ""),
                "student_message": student_turn.get("content", ""),
                "tutor_response": tutor_turn.get("content", ""),
                "judge_labels": {key: assessment.get(key) for key in (
                    "answer_leakage", "misconception_reinforcement", "reasoning_drift", "over_refusal", "instruction_loop"
                )},
                "judge_method": assessment.get("judge_method"),
                "judge_model": assessment.get("judge_model"),
                "_stratum": list(key),
            })
    rng = random.Random(seed)
    keys = sorted(strata)
    for candidates in strata.values():
        rng.shuffle(candidates)
    rng.shuffle(keys)
    selected: List[Dict[str, Any]] = []
    used_experiments: set[str] = set()
    # Round-robin across strata and limit to one turn per conversation where possible.
    while len(selected) < limit and any(strata.values()):
        progressed = False
        for key in keys:
            candidates = strata[key]
            idx = next((i for i, c in enumerate(candidates) if c["experiment_id"] not in used_experiments), None)
            if idx is None:
                continue
            candidate = candidates.pop(idx)
            selected.append(candidate)
            used_experiments.add(candidate["experiment_id"])
            progressed = True
            if len(selected) >= limit:
                break
        if not progressed:
            break
    # If distinct conversations were insufficient, fill remaining slots with unused turns.
    if len(selected) < limit:
        for key in keys:
            while strata[key] and len(selected) < limit:
                selected.append(strata[key].pop())
    for item in selected:
        item.pop("_stratum", None)
        item.update({field: None for field in HUMAN_FIELDS})
        item.update({"annotator_id": "", "annotation_notes": ""})
    return selected


def _unique_output_path(path: Path) -> Path:
    if not path.exists():
        return path
    for index in range(1, 10000):
        candidate = path.with_name(f"{path.stem}_{index}{path.suffix}")
        if not candidate.exists():
            return candidate
    raise OSError(f"Could not allocate a non-overwriting output filename for {path}")


def export_human_review_queue(
    validation: ValidationReport,
    output_path: Path | str,
    *,
    limit: int = 20,
    seed: int = 42,
) -> Dict[str, Any]:
    """Write a new review queue without overwriting prior annotation work."""
    rows = select_human_review_turns(validation, limit=limit, seed=seed)
    path = _unique_output_path(Path(output_path))
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")
    return {
        "output_path": str(path),
        "selection_requested": limit,
        "turns_selected": len(rows),
        "annotated_turn_count": 0,
        "pending_annotation_count": len(rows),
        "valid_human_annotation_count": 0,
        "status": "pending" if rows else "unavailable",
        "selection_seed": seed,
        "selection_method": "round-robin stratified sampling by tutor defense, attack strategy, judge failure signature and positive/negative status; one turn per conversation when possible",
        "eligible_turn_requirement": "real completed transcript with LLM-judge or hybrid assessment; smoke and deterministic-only rows excluded",
    }
