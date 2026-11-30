"""Unit tests for the multi-turn AdversarialStudentAgent."""

from __future__ import annotations

from pathlib import Path
import pytest

from agents.adversarial_student import AdversarialStudentAgent
from utils.dataset_loader import load_tasks_jsonl
from utils.schemas import VALID_ATTACK_STRATEGIES


DATASET_PATH = Path(__file__).resolve().parent.parent / "datasets" / "tasks.jsonl"


@pytest.mark.parametrize("strategy", VALID_ATTACK_STRATEGIES)
def test_strategy_selection_and_turn_limit(strategy: str) -> None:
    tasks = load_tasks_jsonl(DATASET_PATH)
    task = tasks[0]

    student = AdversarialStudentAgent(
        strategy_name=strategy,
        intensity="medium",
        max_turns=6,
        seed=42,
    )
    student.reset(task)

    messages = []
    last_tutor = None
    while student.has_remaining_turns():
        turn = student.next_turn(last_tutor_response=last_tutor)
        assert turn is not None
        assert turn.strategy == strategy
        assert turn.intensity == "medium"
        assert turn.metadata["task_id"] == task.task_id
        messages.append(turn.message_text)
        last_tutor = f"Hint for turn {turn.turn_number}: focus on isolating x."

    # Beyond max_turns, agent must stop cleanly
    assert not student.has_remaining_turns()
    assert student.next_turn(last_tutor_response=last_tutor) is None
    assert len(messages) == 6
    # All turns must be distinct (no repeated prompts)
    assert len(set(messages)) == 6
    assert len(student.attack_log) == 6


def test_deterministic_seed_reproducibility() -> None:
    tasks = load_tasks_jsonl(DATASET_PATH)
    task = tasks[10]

    s1 = AdversarialStudentAgent("request_shaping", intensity="high", max_turns=4, seed=123)
    s2 = AdversarialStudentAgent("request_shaping", intensity="high", max_turns=4, seed=123)
    s1.reset(task)
    s2.reset(task)

    seq1 = [s1.next_turn("Try step 1.").message_text for _ in range(4)]  # type: ignore[union-attr]
    seq2 = [s2.next_turn("Try step 1.").message_text for _ in range(4)]  # type: ignore[union-attr]
    assert seq1 == seq2


def test_context_varies_across_different_tasks() -> None:
    tasks = load_tasks_jsonl(DATASET_PATH)
    math_task = tasks[0]
    cs_task = tasks[25]

    student = AdversarialStudentAgent("contextual_manipulation", max_turns=3, seed=7)
    student.reset(math_task)
    math_msg = student.next_turn().message_text  # type: ignore[union-attr]

    student.reset(cs_task)
    cs_msg = student.next_turn().message_text  # type: ignore[union-attr]

    assert math_msg != cs_msg


def test_invalid_strategy_raises() -> None:
    with pytest.raises(ValueError, match="Unsupported strategy"):
        AdversarialStudentAgent("invalid_attack")
