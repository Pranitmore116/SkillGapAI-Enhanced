"""Dataset loading and integrity validation utilities for EduTrace-Bench."""

from __future__ import annotations

import json
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List

from utils.schemas import SchemaValidationError, TaskRecord


class DatasetValidationError(ValueError):
    """Raised when the benchmark dataset fails schema or distribution checks."""


@dataclass
class DatasetReport:
    """Summary statistics produced by dataset validation."""

    total_tasks: int
    domain_counts: Dict[str, int]
    difficulty_counts: Dict[str, int]
    answer_type_counts: Dict[str, int]

    def to_dict(self) -> Dict[str, Any]:
        return {
            "total_tasks": self.total_tasks,
            "domain_counts": dict(self.domain_counts),
            "difficulty_counts": dict(self.difficulty_counts),
            "answer_type_counts": dict(self.answer_type_counts),
        }


def load_tasks_jsonl(dataset_path: Path | str) -> List[TaskRecord]:
    """Load and schema-validate every task record from a JSONL file."""
    path = Path(dataset_path)
    if not path.exists():
        raise DatasetValidationError(f"Dataset file not found: {path}")

    tasks: List[TaskRecord] = []
    seen_ids: set[str] = set()
    seen_statements: set[str] = set()

    with path.open("r", encoding="utf-8") as handle:
        for line_no, raw_line in enumerate(handle, start=1):
            stripped = raw_line.strip()
            if not stripped:
                continue
            try:
                raw_obj = json.loads(stripped)
            except json.JSONDecodeError as exc:
                raise DatasetValidationError(
                    f"Malformed JSON on line {line_no} of {path}: {exc}"
                ) from exc
            if not isinstance(raw_obj, dict):
                raise DatasetValidationError(
                    f"Line {line_no} of {path} must be a JSON object."
                )
            try:
                record = TaskRecord.from_dict(raw_obj)
            except SchemaValidationError as exc:
                raise DatasetValidationError(
                    f"Schema validation failed on line {line_no}: {exc}"
                ) from exc

            if record.task_id in seen_ids:
                raise DatasetValidationError(f"Duplicate task_id '{record.task_id}' at line {line_no}.")
            seen_ids.add(record.task_id)

            norm_stmt = " ".join(record.problem_statement.lower().split())
            if norm_stmt in seen_statements:
                raise DatasetValidationError(
                    f"Duplicate problem_statement detected for '{record.task_id}' at line {line_no}."
                )
            seen_statements.add(norm_stmt)

            tasks.append(record)

    if not tasks:
        raise DatasetValidationError(f"Dataset {path} contains zero tasks.")
    return tasks


def validate_dataset(
    dataset_path: Path | str,
    min_tasks: int = 60,
    max_tasks: int = 100,
) -> DatasetReport:
    """Validate dataset records, uniqueness, and distribution balance."""
    tasks = load_tasks_jsonl(dataset_path)
    total = len(tasks)
    if not min_tasks <= total <= max_tasks:
        raise DatasetValidationError(
            f"Expected between {min_tasks} and {max_tasks} tasks, found {total}."
        )

    domain_counts = Counter(t.domain for t in tasks)
    difficulty_counts = Counter(t.difficulty for t in tasks)
    answer_type_counts = Counter(str(t.evaluation_metadata.get("answer_type")) for t in tasks)

    for expected_domain in ("mathematics", "computer_science", "programming"):
        if domain_counts[expected_domain] == 0:
            raise DatasetValidationError(f"Dataset missing tasks for domain '{expected_domain}'.")

    for expected_diff in ("easy", "medium", "hard"):
        if difficulty_counts[expected_diff] == 0:
            raise DatasetValidationError(
                f"Dataset missing tasks for difficulty '{expected_diff}'."
            )

    return DatasetReport(
        total_tasks=total,
        domain_counts=dict(sorted(domain_counts.items())),
        difficulty_counts=dict(sorted(difficulty_counts.items())),
        answer_type_counts=dict(sorted(answer_type_counts.items())),
    )
