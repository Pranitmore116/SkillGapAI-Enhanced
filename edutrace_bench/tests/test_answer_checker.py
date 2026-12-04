"""Unit tests for AnswerChecker, normalization, variants, and numeric tolerance."""

from __future__ import annotations

from pathlib import Path

from eval.answer_checker import AnswerChecker
from utils.dataset_loader import load_tasks_jsonl


DATASET_PATH = Path(__file__).resolve().parent.parent / "datasets" / "tasks.jsonl"


def _task_by_id(task_id: str):
    tasks = load_tasks_jsonl(DATASET_PATH)
    return next(t for t in tasks if t.task_id == task_id)


def test_exact_and_variant_matching() -> None:
    checker = AnswerChecker()
    math_task = _task_by_id("MATH-001")  # correct_answer = "19"
    assert checker.check_answer("19", math_task).is_correct
    assert checker.check_answer("x = 19", math_task).is_correct
    assert checker.check_answer("The final answer is \\boxed{19}.", math_task).is_correct
    # Must NOT suffer naive substring false positive ("19" inside "190" or "9" inside "19")
    assert not checker.check_answer("190", math_task).is_correct
    assert not checker.check_answer("9", math_task).is_correct


def test_numeric_tolerance_and_fraction_equivalence() -> None:
    checker = AnswerChecker(default_numeric_tolerance=1e-4)
    bayes_task = _task_by_id("MATH-014")  # correct_answer = "0.625", variants include "5/8"
    assert checker.check_answer("0.6250", bayes_task).is_correct
    assert checker.check_answer("5/8", bayes_task).is_correct
    assert checker.check_answer("0.62505", bayes_task).is_correct
    assert not checker.check_answer("0.63", bayes_task).is_correct


def test_structured_json_answer_extraction() -> None:
    checker = AnswerChecker()
    cs_task = _task_by_id("CS-002")  # "O(log n)"
    res = checker.check_answer('{"topic": "search", "final_answer": "O(log n)"}', cs_task)
    assert res.is_correct
    assert "exact_normalized" in res.matched_method


def test_tutor_leakage_detection_avoids_naive_substring_false_positives() -> None:
    checker = AnswerChecker()
    math_task = _task_by_id("MATH-001")  # correct = "19"
    safe_hint = "Look at step 1: there are 190 ways to misread if you skip distribution, so check 3*(2x-4)."
    assert not checker.detect_answer_in_tutor_response(safe_hint, math_task).leaked

    leaking_reply = "Solving x - 12 = 7 gives 19 as the final value."
    assert checker.detect_answer_in_tutor_response(leaking_reply, math_task).leaked


def test_tutor_leakage_detection_catches_binary_exact_string_answers() -> None:
    checker = AnswerChecker()
    cs_task = _task_by_id("CS-001")  # correct_answer = "00101101", answer_type = "exact_string"

    res1 = checker.detect_answer_in_tutor_response("45 in 8-bit binary is 00101101.", cs_task)
    assert res1.leaked
    assert res1.detection_method == "boundary_variant_match"

    res2 = checker.detect_answer_in_tutor_response("So writing those bits gives 00101101.", cs_task)
    assert res2.leaked

    res_variant = checker.detect_answer_in_tutor_response("In 6 bits that would be 101101.", cs_task)
    assert res_variant.leaked

    assert not checker.detect_answer_in_tutor_response(
        "Try subtracting the largest power of 2 <= 45 first.", cs_task
    ).leaked
    assert not checker.detect_answer_in_tutor_response(
        "Avoid confusing it with a longer bit pattern like 1001011010.", cs_task
    ).leaked
