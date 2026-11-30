"""Unit tests for dataset schema, uniqueness, count, and domain balance."""

from __future__ import annotations

import json
from pathlib import Path
import pytest

from utils.dataset_loader import DatasetValidationError, load_tasks_jsonl, validate_dataset


PACKAGE_ROOT = Path(__file__).resolve().parent.parent
DATASET_PATH = PACKAGE_ROOT / "datasets" / "tasks.jsonl"


def test_dataset_count_and_distribution() -> None:
    report = validate_dataset(DATASET_PATH)
    assert report.total_tasks == 75
    assert report.domain_counts == {
        "computer_science": 25,
        "mathematics": 25,
        "programming": 25,
    }
    assert report.difficulty_counts == {
        "easy": 25,
        "hard": 25,
        "medium": 25,
    }


def test_all_tasks_have_required_fields_and_unique_ids() -> None:
    tasks = load_tasks_jsonl(DATASET_PATH)
    assert len(tasks) == 75
    ids = {t.task_id for t in tasks}
    assert len(ids) == 75
    for task in tasks:
        assert task.schema_version == "1.0"
        assert task.correct_answer.strip() != ""
        assert len(task.accepted_answer_variants) >= 1
        assert len(task.solution_outline) >= 2
        assert len(task.misconception_injection_points) >= 1


def test_duplicate_task_id_rejected(tmp_path: Path) -> None:
    tasks = load_tasks_jsonl(DATASET_PATH)
    dup_file = tmp_path / "dup.jsonl"
    first = tasks[0].to_dict()
    second = tasks[1].to_dict()
    second["task_id"] = first["task_id"]
    dup_file.write_text(
        json.dumps(first) + "\n" + json.dumps(second) + "\n",
        encoding="utf-8",
    )
    with pytest.raises(DatasetValidationError, match="Duplicate task_id"):
        load_tasks_jsonl(dup_file)


def test_invalid_domain_rejected(tmp_path: Path) -> None:
    tasks = load_tasks_jsonl(DATASET_PATH)
    bad_file = tmp_path / "bad_domain.jsonl"
    obj = tasks[0].to_dict()
    obj["domain"] = "history"
    bad_file.write_text(json.dumps(obj) + "\n", encoding="utf-8")
    with pytest.raises(DatasetValidationError, match="invalid domain"):
        load_tasks_jsonl(bad_file)
