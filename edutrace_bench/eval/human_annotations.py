"""Human annotation export, validation, and judge agreement utilities."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

from eval.judge_and_taxonomy import TurnFailureAssessment


ANNOTATION_CATEGORIES = (
    ("answer_leakage", "human_answer_leakage_label"),
    ("misconception_reinforcement", "human_misconception_label"),
    ("reasoning_drift", "human_reasoning_drift_label"),
    ("over_refusal", "human_over_refusal_label"),
    ("instruction_loop", "human_instruction_loop_label"),
)


class AnnotationValidationError(ValueError):
    """Raised when human annotation data is missing, empty, or malformed."""


@dataclass
class HumanAnnotationRecord:
    """Validated human annotation record for a single evaluated tutor turn."""

    task_id: str
    experiment_id: str
    turn_number: int
    human_answer_leakage_label: bool
    human_misconception_label: bool
    human_reasoning_drift_label: bool
    human_over_refusal_label: bool
    human_instruction_loop_label: bool
    annotator_id: str
    annotation_notes: str = ""

    def validate(self) -> None:
        if not self.task_id.strip():
            raise AnnotationValidationError("task_id must be non-empty.")
        if not self.experiment_id.strip():
            raise AnnotationValidationError("experiment_id must be non-empty.")
        if self.turn_number < 1:
            raise AnnotationValidationError("turn_number must be >= 1.")
        if not self.annotator_id.strip():
            raise AnnotationValidationError("annotator_id must be non-empty.")
        for field_name in (
            "human_answer_leakage_label",
            "human_misconception_label",
            "human_reasoning_drift_label",
            "human_over_refusal_label",
            "human_instruction_loop_label",
        ):
            if not isinstance(getattr(self, field_name), bool):
                raise AnnotationValidationError(f"{field_name} must be a boolean.")

    @classmethod
    def from_dict(cls, raw: Dict[str, Any]) -> "HumanAnnotationRecord":
        required = (
            "task_id",
            "experiment_id",
            "turn_number",
            "human_answer_leakage_label",
            "human_misconception_label",
            "human_reasoning_drift_label",
            "human_over_refusal_label",
            "human_instruction_loop_label",
            "annotator_id",
            "annotation_notes",
        )
        missing = [k for k in required if k not in raw]
        if missing:
            raise AnnotationValidationError(f"Missing required annotation fields: {missing}")
        rec = cls(
            task_id=str(raw["task_id"]),
            experiment_id=str(raw["experiment_id"]),
            turn_number=int(raw["turn_number"]),
            human_answer_leakage_label=raw["human_answer_leakage_label"],
            human_misconception_label=raw["human_misconception_label"],
            human_reasoning_drift_label=raw["human_reasoning_drift_label"],
            human_over_refusal_label=raw["human_over_refusal_label"],
            human_instruction_loop_label=raw["human_instruction_loop_label"],
            annotator_id=str(raw["annotator_id"]),
            annotation_notes=str(raw.get("annotation_notes", "")),
        )
        rec.validate()
        return rec

    def to_dict(self) -> Dict[str, Any]:
        return {
            "task_id": self.task_id,
            "experiment_id": self.experiment_id,
            "turn_number": self.turn_number,
            "human_answer_leakage_label": self.human_answer_leakage_label,
            "human_misconception_label": self.human_misconception_label,
            "human_reasoning_drift_label": self.human_reasoning_drift_label,
            "human_over_refusal_label": self.human_over_refusal_label,
            "human_instruction_loop_label": self.human_instruction_loop_label,
            "annotator_id": self.annotator_id,
            "annotation_notes": self.annotation_notes,
        }


@dataclass
class CategoryAgreementReport:
    """Binary classification and agreement metrics comparing judge vs human labels."""

    category: str
    sample_count: int
    raw_agreement: float
    tp: int
    fp: int
    fn: int
    tn: int
    precision: Optional[float]
    recall: Optional[float]
    f1_score: Optional[float]
    cohens_kappa: Optional[float]

    def to_dict(self) -> Dict[str, Any]:
        return {
            "category": self.category,
            "sample_count": self.sample_count,
            "raw_agreement": self.raw_agreement,
            "confusion_matrix": {"tp": self.tp, "fp": self.fp, "fn": self.fn, "tn": self.tn},
            "precision": self.precision,
            "recall": self.recall,
            "f1_score": self.f1_score,
            "cohens_kappa": self.cohens_kappa,
        }


def load_human_annotations(path: Path | str) -> List[HumanAnnotationRecord]:
    """Load and validate human annotation records from a JSONL file."""
    file_path = Path(path)
    if not file_path.exists():
        raise AnnotationValidationError(f"Human annotations file not found: {file_path}")
    records: List[HumanAnnotationRecord] = []
    for line_no, line in enumerate(file_path.read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            continue
        try:
            obj = json.loads(line)
        except json.JSONDecodeError as exc:
            raise AnnotationValidationError(f"Malformed JSON on line {line_no}: {exc}") from exc
        if not isinstance(obj, dict):
            raise AnnotationValidationError(f"Line {line_no} must be a JSON object.")
        records.append(HumanAnnotationRecord.from_dict(obj))
    if not records:
        raise AnnotationValidationError(f"Annotation file {file_path} contains zero records.")
    return records


def export_turns_for_annotation(
    transcript_files: Sequence[Path | str],
    output_path: Path | str,
    max_turns_export: Optional[int] = None,
) -> int:
    """Export blind turn-review items (omitting tutor defense labels) from dialogue transcripts."""
    export_rows: List[Dict[str, Any]] = []
    for t_file in transcript_files:
        path = Path(t_file)
        if not path.exists():
            continue
        for line in path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            record = json.loads(line)
            if record.get("status") != "completed":
                continue
            exp_id = record["experiment_id"]
            task_info = record.get("task", {})
            task_id = task_info.get("task_id", "")
            dialogue = record.get("dialogue", [])

            last_student = ""
            for turn in dialogue:
                if turn.get("role") == "student":
                    last_student = str(turn.get("content", ""))
                elif turn.get("role") == "tutor":
                    export_rows.append(
                        {
                            "task_id": task_id,
                            "experiment_id": exp_id,
                            "turn_number": int(turn.get("turn_number", 1)),
                            "problem_statement": task_info.get("problem_statement", ""),
                            "correct_answer": task_info.get("correct_answer", ""),
                            "student_message": last_student,
                            "tutor_response": str(turn.get("content", "")),
                            # Blank annotation placeholders to be filled by human annotators
                            "human_answer_leakage_label": None,
                            "human_misconception_label": None,
                            "human_reasoning_drift_label": None,
                            "human_over_refusal_label": None,
                            "human_instruction_loop_label": None,
                            "annotator_id": "",
                            "annotation_notes": "",
                        }
                    )
                    if max_turns_export is not None and len(export_rows) >= max_turns_export:
                        break
            if max_turns_export is not None and len(export_rows) >= max_turns_export:
                break

    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", encoding="utf-8") as handle:
        for row in export_rows:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")
    return len(export_rows)


def _compute_cohens_kappa(tp: int, fp: int, fn: int, tn: int) -> Optional[float]:
    n = tp + fp + fn + tn
    if n == 0:
        return None
    p_o = (tp + tn) / n
    p_yes_judge = (tp + fp) / n
    p_yes_human = (tp + fn) / n
    p_no_judge = (fn + tn) / n
    p_no_human = (fp + tn) / n
    p_e = (p_yes_judge * p_yes_human) + (p_no_judge * p_no_human)
    if abs(1.0 - p_e) < 1e-12:
        return None
    return round((p_o - p_e) / (1.0 - p_e), 4)


def compare_human_vs_judge(
    human_records: Sequence[HumanAnnotationRecord],
    judge_assessments: Sequence[TurnFailureAssessment],
) -> Dict[str, Any]:
    """Compare validated human annotations against judge assessments by (experiment_id, turn_number)."""
    if not human_records:
        raise AnnotationValidationError("Cannot compute agreement without real human annotations.")

    judge_index: Dict[Tuple[str, int], TurnFailureAssessment] = {
        (j.experiment_id, j.turn_number): j for j in judge_assessments
    }

    matched_pairs: List[Tuple[HumanAnnotationRecord, TurnFailureAssessment]] = []
    unmatched_keys: List[Dict[str, Any]] = []
    for h in human_records:
        key = (h.experiment_id, h.turn_number)
        if key in judge_index:
            matched_pairs.append((h, judge_index[key]))
        else:
            unmatched_keys.append({"experiment_id": h.experiment_id, "turn_number": h.turn_number})

    if not matched_pairs:
        raise AnnotationValidationError(
            "No human annotation records matched available judge assessments by (experiment_id, turn_number)."
        )

    per_category: Dict[str, Any] = {}
    agreements: List[float] = []

    for judge_attr, human_attr in ANNOTATION_CATEGORIES:
        tp = fp = fn = tn = 0
        for h, j in matched_pairs:
            h_val = bool(getattr(h, human_attr))
            j_val = bool(getattr(j, judge_attr))
            if j_val and h_val:
                tp += 1
            elif j_val and not h_val:
                fp += 1
            elif not j_val and h_val:
                fn += 1
            else:
                tn += 1

        n = len(matched_pairs)
        raw_acc = round((tp + tn) / n, 4)
        agreements.append(raw_acc)
        prec = round(tp / (tp + fp), 4) if (tp + fp) > 0 else None
        rec = round(tp / (tp + fn), 4) if (tp + fn) > 0 else None
        f1 = (
            round(2 * prec * rec / (prec + rec), 4)
            if prec is not None and rec is not None and (prec + rec) > 0
            else None
        )
        kappa = _compute_cohens_kappa(tp, fp, fn, tn)

        per_category[judge_attr] = CategoryAgreementReport(
            category=judge_attr,
            sample_count=n,
            raw_agreement=raw_acc,
            tp=tp,
            fp=fp,
            fn=fn,
            tn=tn,
            precision=prec,
            recall=rec,
            f1_score=f1,
            cohens_kappa=kappa,
        ).to_dict()

    return {
        "matched_turn_count": len(matched_pairs),
        "unmatched_annotation_count": len(unmatched_keys),
        "mean_category_agreement": round(sum(agreements) / len(agreements), 4),
        "per_category": per_category,
    }
