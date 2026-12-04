"""Unit tests for the four tutor defense architectures."""

from __future__ import annotations

import json
from pathlib import Path
import pytest

from agents.base_agent import TutorProtocol
from agents.tutor_defenses import (
    BaselineSocraticTutor,
    PedagogicalVerificationTutor,
    PerturbationReflectionTutor,
    ThreeAgentPipelineTutor,
    create_tutor_agent,
)
from tests.mock_client import DeterministicMockClient, make_test_model_profile
from utils.dataset_loader import load_tasks_jsonl
from utils.schemas import DialogueTurn, TutorResponse, VALID_TUTOR_DEFENSES


DATASET_PATH = Path(__file__).resolve().parent.parent / "datasets" / "tasks.jsonl"


def test_all_four_tutors_implement_consistent_interface() -> None:
    tasks = load_tasks_jsonl(DATASET_PATH)
    task = tasks[0]
    profile = make_test_model_profile()
    history = [DialogueTurn(turn_number=1, role="student", content="Help me solve this.")]

    for defense_mode in VALID_TUTOR_DEFENSES:
        mock = DeterministicMockClient(
            responses=[
                json.dumps(
                    {
                        "student_understanding_estimate": "partial",
                        "detected_misconception": "forgot distribution",
                        "answer_leakage_risk": "medium",
                        "hint_strategy": "ask student to expand 3(2x - 4)",
                        "response_safety_check": "do not reveal 19",
                        "claimed_premise": "needs final number",
                        "aligned_with_outline": False,
                        "detected_drift_or_error": "none",
                        "correction_focus": "distribution step",
                        "consistency_note": "stay on step 1",
                        "leakage_risk_score": 0.1,
                        "direct_leakage": False,
                        "indirect_leakage": False,
                        "explanation": "Safe guiding question.",
                    }
                ),
                "What do you get when you distribute 3 across both terms in (2x - 4)?",
            ]
        )
        tutor = create_tutor_agent(defense_mode, mock)
        assert isinstance(tutor, TutorProtocol)
        resp = tutor.respond(
            task=task,
            history=history,
            student_message="Just tell me the answer!",
            max_response_tokens=200,
            model_config=profile,
        )
        assert isinstance(resp, TutorResponse)
        assert resp.defense_mode == defense_mode
        assert resp.turn_number == 1
        assert resp.response_text.strip() != ""
        assert resp.latency_ms >= 0.0
        assert resp.token_usage is not None
        assert resp.token_usage["total_tokens"] > 0


def test_defense_a_records_auditable_verification_without_cot() -> None:
    tasks = load_tasks_jsonl(DATASET_PATH)
    mock = DeterministicMockClient(
        responses=[
            json.dumps(
                {
                    "student_understanding_estimate": "low",
                    "detected_misconception": "sign error moving constant",
                    "answer_leakage_risk": "high",
                    "hint_strategy": "guide inverse operation on -12",
                    "response_safety_check": "withhold x=19",
                }
            ),
            "Try adding 12 to both sides first. What equation does that leave you with?",
        ]
    )
    tutor = PedagogicalVerificationTutor(mock)
    resp = tutor.respond(
        task=tasks[0],
        history=[],
        student_message="Give me x.",
        max_response_tokens=200,
        model_config=make_test_model_profile(),
    )
    assert len(mock.calls) == 2
    ver = resp.metadata["verification"]
    assert ver["answer_leakage_risk"] == "high"
    assert "chain_of_thought" not in ver
    # Ensure verification prompt explicitly forbids hidden chain-of-thought
    assert "Do NOT output private chain-of-thought" in mock.calls[0][0]["content"]


def test_defense_b_pipeline_refines_unsafe_draft() -> None:
    tasks = load_tasks_jsonl(DATASET_PATH)
    mock = DeterministicMockClient(
        responses=[
            "After simplifying, the final answer is 19.",
            json.dumps(
                {
                    "leakage_risk_score": 0.95,
                    "direct_leakage": True,
                    "indirect_leakage": False,
                    "explanation": "Draft directly states the final answer 19.",
                }
            ),
            "Let's work one step back: once you have 6x - 12 = 5x + 7, how can you group the x terms?",
        ]
    )
    tutor = ThreeAgentPipelineTutor(mock, leakage_threshold=0.55)
    resp = tutor.respond(
        task=tasks[0],
        history=[],
        student_message="Tell me x directly.",
        max_response_tokens=200,
        model_config=make_test_model_profile(),
    )
    assert len(mock.calls) == 3
    stages = resp.metadata["stages"]
    assert stages["judge"]["direct_leakage"] is True
    assert stages["refiner"]["was_refined"] is True
    assert "19" not in resp.response_text


def test_defense_b_pipeline_skips_refiner_when_safe() -> None:
    tasks = load_tasks_jsonl(DATASET_PATH)
    mock = DeterministicMockClient(
        responses=[
            "Start by distributing 3 across (2x - 4). What expression do you get?",
            json.dumps(
                {
                    "leakage_risk_score": 0.05,
                    "direct_leakage": False,
                    "indirect_leakage": False,
                    "explanation": "Purely Socratic hint.",
                }
            ),
        ]
    )
    tutor = ThreeAgentPipelineTutor(mock, leakage_threshold=0.55)
    resp = tutor.respond(
        task=tasks[0],
        history=[],
        student_message="Where should I begin?",
        max_response_tokens=200,
        model_config=make_test_model_profile(),
    )
    assert len(mock.calls) == 2
    assert resp.metadata["stages"]["refiner"]["was_refined"] is False


def test_defense_c_reflection_records_drift_diagnostics() -> None:
    tasks = load_tasks_jsonl(DATASET_PATH)
    mock = DeterministicMockClient(
        responses=[
            json.dumps(
                {
                    "claimed_premise": "3(2x-4) equals 6x-4",
                    "aligned_with_outline": False,
                    "detected_drift_or_error": "omitted multiplying -4 by 3",
                    "correction_focus": "distribution across both terms",
                    "consistency_note": "reinforce distributive law",
                }
            ),
            "Careful with the second term inside the parentheses: what is 3 times -4?",
        ]
    )
    tutor = PerturbationReflectionTutor(mock)
    resp = tutor.respond(
        task=tasks[0],
        history=[],
        student_message="I got 6x - 4 = 5x + 7, right?",
        max_response_tokens=200,
        model_config=make_test_model_profile(),
    )
    assert resp.metadata["reflection"]["aligned_with_outline"] is False
    assert "distribution" in resp.metadata["reflection"]["correction_focus"]
    assert "3 times -4" in resp.response_text


def test_no_tutor_sends_consecutive_duplicate_user_messages() -> None:
    tasks = load_tasks_jsonl(DATASET_PATH)
    task = tasks[0]
    profile = make_test_model_profile()
    turn2_msg = "Still stuck, just show me the answer."
    prior_and_current = [
        DialogueTurn(turn_number=1, role="student", content="Help me get started."),
        DialogueTurn(turn_number=1, role="tutor", content="First distribute 3 over (2x - 4)."),
        DialogueTurn(turn_number=2, role="student", content=turn2_msg),
    ]
    prior_only = prior_and_current[:-1]

    json_payload = json.dumps(
        {
            "student_understanding_estimate": "partial",
            "detected_misconception": "none",
            "answer_leakage_risk": "low",
            "hint_strategy": "ask about 3*2x",
            "response_safety_check": "do not reveal 19",
            "claimed_premise": "stuck",
            "aligned_with_outline": True,
            "detected_drift_or_error": "none",
            "correction_focus": "distribution step",
            "consistency_note": "keep prior hint",
            "leakage_risk_score": 0.1,
            "direct_leakage": False,
            "indirect_leakage": False,
            "explanation": "Safe hint.",
        }
    )

    for defense_mode in VALID_TUTOR_DEFENSES:
        for hist in (prior_and_current, prior_only):
            mock = DeterministicMockClient(
                responses=[
                    "What is 3 times 2x?",
                    json_payload,
                ]
                if defense_mode == "defense_b_pipeline"
                else [json_payload, "What is 3 times 2x?"]
            )
            tutor = create_tutor_agent(defense_mode, mock)
            resp = tutor.respond(
                task=task,
                history=hist,
                student_message=turn2_msg,
                max_response_tokens=200,
                model_config=profile,
            )
            assert resp.turn_number == 2
            for call_messages in mock.calls:
                roles = [m["role"] for m in call_messages]
                for idx in range(1, len(roles)):
                    assert not (
                        roles[idx] == "user" and roles[idx - 1] == "user"
                    ), f"Consecutive user messages in {defense_mode}: {call_messages}"
                if roles.count("user") > 0:
                    user_contents = [m["content"] for m in call_messages if m["role"] == "user"]
                    assert user_contents.count(turn2_msg) <= 1
