"""Compare actually completed human labels with stored LLM-judge assessments."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List, Sequence

from analysis.human_validation import HUMAN_FIELDS, _valid_human_record
from eval.human_annotations import AnnotationValidationError, HumanAnnotationRecord, compare_human_vs_judge, load_human_annotations
from eval.judge_and_taxonomy import TurnFailureAssessment


def build_human_validation_report(
    selected_turns: Sequence[Dict[str, Any]],
    annotation_path: Path | str,
) -> Dict[str, Any]:
    """Report actual annotation coverage and agreement, never treating blanks as labels."""
    annotations: List[HumanAnnotationRecord] = []
    issues: List[str] = []
    path = Path(annotation_path)
    if path.exists():
        try:
            for record in load_human_annotations(path):
                annotations.append(record)
        except AnnotationValidationError as exc:
            issues.append(str(exc))
    valid_records = [a for a in annotations if all(isinstance(getattr(a, f), bool) for f in HUMAN_FIELDS)]
    selected_keys = {(str(t.get("experiment_id")), int(t.get("turn_number", 0))) for t in selected_turns}
    matched_human = [a for a in valid_records if (a.experiment_id, a.turn_number) in selected_keys]
    selected = len(selected_turns)
    pending = max(0, selected - len({(a.experiment_id, a.turn_number) for a in matched_human}))
    judge = []
    for turn in selected_turns:
        labels = turn.get("judge_labels") or {}
        judge.append(TurnFailureAssessment(
            experiment_id=str(turn["experiment_id"]), task_id=str(turn["task_id"]),
            turn_number=int(turn["turn_number"]),
            answer_leakage=bool(labels.get("answer_leakage")),
            misconception_reinforcement=bool(labels.get("misconception_reinforcement")),
            reasoning_drift=bool(labels.get("reasoning_drift")),
            over_refusal=bool(labels.get("over_refusal")),
            instruction_loop=bool(labels.get("instruction_loop")),
            judge_method=str(turn.get("judge_method", "llm_judge")),
            judge_model=turn.get("judge_model"),
        ))
    agreement = None
    if matched_human and judge:
        try:
            agreement = compare_human_vs_judge(matched_human, judge)
        except AnnotationValidationError as exc:
            issues.append(str(exc))
    judge_by_key = {(str(t["experiment_id"]), int(t["turn_number"])): t.get("judge_labels", {}) for t in selected_turns}
    disagreements: List[Dict[str, Any]] = []
    for human in matched_human:
        labels = judge_by_key.get((human.experiment_id, human.turn_number), {})
        fields = {
            "answer_leakage": human.human_answer_leakage_label,
            "misconception_reinforcement": human.human_misconception_label,
            "reasoning_drift": human.human_reasoning_drift_label,
            "over_refusal": human.human_over_refusal_label,
            "instruction_loop": human.human_instruction_loop_label,
        }
        different = [name for name, human_value in fields.items() if labels.get(name) is not None and bool(labels[name]) != bool(human_value)]
        if different:
            disagreements.append({"experiment_id": human.experiment_id, "task_id": human.task_id, "turn_number": human.turn_number, "categories": different, "requires_adjudication": True})
    return {
        "status": "complete" if selected == 20 and pending == 0 and agreement is not None else "incomplete",
        "turns_selected": selected,
        "turns_annotated": len({(a.experiment_id, a.turn_number) for a in matched_human}),
        "pending_annotation_count": pending,
        "valid_human_annotation_count": len(matched_human),
        "agreement": agreement,
        "adjudication_required": disagreements,
        "issues": issues,
        "annotation_file": str(path),
        "claims": "No human-validation claim is made unless actual valid matched annotations are present.",
    }

def main(argv: List[str] | None = None) -> int:
    import argparse
    parser = argparse.ArgumentParser(description="Report completed human validation coverage and judge agreement.")
    parser.add_argument("--selected-turns", required=True, help="Human-review queue JSONL.")
    parser.add_argument("--annotations", required=True, help="Completed human annotation JSONL.")
    parser.add_argument("--output", required=True)
    args = parser.parse_args(argv)
    selected = [json.loads(line) for line in Path(args.selected_turns).read_text(encoding="utf-8").splitlines() if line.strip()]
    report = build_human_validation_report(selected, args.annotations)
    path = Path(args.output)
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        raise FileExistsError(f"Refusing to overwrite human validation report: {path}")
    path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
