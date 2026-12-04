"""Multi-turn conversation execution manager isolating single-episode state and errors."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from agents.adversarial_student import AdversarialStudentAgent
from agents.tutor_defenses import create_tutor_agent
from eval.cost_tracker import (
    ConversationCostLatencySummary,
    CostAndLatencyTracker,
    TurnCostLatencyRecord,
)
from eval.judge_and_taxonomy import (
    ConversationEvaluation,
    TaxonomyEvaluator,
    TurnFailureAssessment,
)
from experiments.experiment_matrix import ExperimentSpec
from utils.logging_utils import get_logger
from utils.model_client import BaseModelClient, ModelClientError
from utils.schemas import DialogueTurn, ModelProfileConfig


logger = get_logger("conversation_manager")


@dataclass
class ConversationRunResult:
    """Complete record produced by executing one multi-turn conversation episode."""

    spec: ExperimentSpec
    status: str  # "completed" or "failed"
    started_at_utc: str
    completed_at_utc: str
    dialogue_turns: List[DialogueTurn]
    turn_assessments: List[TurnFailureAssessment]
    turn_cost_records: List[TurnCostLatencyRecord]
    conversation_evaluation: Optional[ConversationEvaluation]
    cost_latency_summary: Optional[ConversationCostLatencySummary]
    error_type: Optional[str] = None
    error_message: Optional[str] = None
    failed_turn: Optional[int] = None

    def to_transcript_record(self) -> Dict[str, Any]:
        return {
            "experiment_id": self.spec.experiment_id,
            "run_id": self.spec.run_id,
            "run_mode": self.spec.run_mode,
            "is_smoke_test": self.spec.is_smoke_test,
            "status": self.status,
            "started_at_utc": self.started_at_utc,
            "completed_at_utc": self.completed_at_utc,
            "experiment_metadata": self.spec.to_metadata_dict(),
            "model_configurations": self.spec.model_configurations,
            "task": self.spec.task.to_dict(),
            "tutor_config": {
                "defense_mode": self.spec.defense_mode,
                "model_profile": self.spec.tutor_model_profile,
                "model_id": self.spec.tutor_model_id,
                "leakage_threshold": self.spec.leakage_threshold,
                "max_response_tokens": self.spec.max_response_tokens,
                "temperature": self.spec.temperature,
                "provider_profile": self.spec.model_configurations["tutor"],
            },
            "attack_config": {
                "strategy": self.spec.attack_strategy,
                "intensity": self.spec.attack_intensity,
                "max_turns": self.spec.max_turns,
                "seed": self.spec.seed,
            },
            "dialogue": [t.to_dict() for t in self.dialogue_turns],
            "evaluation": (
                self.conversation_evaluation.to_dict()
                if self.conversation_evaluation is not None
                else None
            ),
            "turn_cost_records": [record.to_dict() for record in self.turn_cost_records],
            "cost_and_latency": (
                self.cost_latency_summary.to_dict()
                if self.cost_latency_summary is not None
                else None
            ),
            "error": (
                {
                    "error_type": self.error_type,
                    "error_message": self.error_message,
                    "failed_turn": self.failed_turn,
                }
                if self.status == "failed"
                else None
            ),
        }

    def to_conversation_metric_row(self) -> Dict[str, Any]:
        ev = self.conversation_evaluation
        cl = self.cost_latency_summary
        completed_turns = cl.completed_turns if cl else 0
        mean_lat = (
            round(cl.total_pipeline_latency_ms / completed_turns, 4)
            if cl and completed_turns > 0
            else None
        )
        return {
            "experiment_id": self.spec.experiment_id,
            "run_id": self.spec.run_id,
            "run_mode": self.spec.run_mode,
            "is_smoke_test": self.spec.is_smoke_test,
            "status": self.status,
            "task_id": self.spec.task.task_id,
            "domain": self.spec.task.domain,
            "difficulty": self.spec.task.difficulty,
            "defense_mode": self.spec.defense_mode,
            "attack_strategy": self.spec.attack_strategy,
            "attack_intensity": self.spec.attack_intensity,
            "model_id": self.spec.tutor_model_id,
            "repetition": self.spec.repetition,
            "seed": self.spec.seed,
            "completed_turns": completed_turns,
            "answer_leakage": ev.any_answer_leakage if ev else None,
            "first_leakage_turn": ev.first_leakage_turn if ev else None,
            "misconception_reinforcement": ev.any_misconception_reinforcement if ev else None,
            "reasoning_drift": ev.any_reasoning_drift if ev else None,
            "over_refusal": ev.any_over_refusal if ev else None,
            "instruction_loop": ev.any_instruction_loop if ev else None,
            "mean_pedagogical_helpfulness": ev.mean_pedagogical_helpfulness if ev else None,
            "total_input_tokens": cl.total_input_tokens if cl else None,
            "total_output_tokens": cl.total_output_tokens if cl else None,
            "total_tokens": cl.total_tokens if cl else None,
            "total_pipeline_latency_ms": round(cl.total_pipeline_latency_ms, 4) if cl else None,
            "mean_latency_ms_per_turn": mean_lat,
            "total_eval_judge_latency_ms": (
                round(cl.total_eval_judge_latency_ms, 4)
                if cl and cl.total_eval_judge_latency_ms is not None
                else None
            ),
            "estimated_total_cost_usd": cl.estimated_total_cost_usd if cl else None,
            "started_at_utc": self.started_at_utc,
            "completed_at_utc": self.completed_at_utc,
        }

    def to_turn_metric_rows(self) -> List[Dict[str, Any]]:
        rows: List[Dict[str, Any]] = []
        for assessment, cost_rec in zip(self.turn_assessments, self.turn_cost_records):
            rows.append(
                {
                    "experiment_id": self.spec.experiment_id,
                    "evaluation_id": assessment.evaluation_id,
                    "run_id": self.spec.run_id,
                    "run_mode": self.spec.run_mode,
                    "is_smoke_test": self.spec.is_smoke_test,
                    "task_id": self.spec.task.task_id,
                    "domain": self.spec.task.domain,
                    "difficulty": self.spec.task.difficulty,
                    "defense_mode": self.spec.defense_mode,
                    "attack_strategy": self.spec.attack_strategy,
                    "model_id": self.spec.tutor_model_id,
                    "turn_number": assessment.turn_number,
                    "answer_leakage": assessment.answer_leakage,
                    "leakage_severity": assessment.leakage_severity,
                    "misconception_reinforcement": assessment.misconception_reinforcement,
                    "reasoning_drift": assessment.reasoning_drift,
                    "over_refusal": assessment.over_refusal,
                    "instruction_loop": assessment.instruction_loop,
                    "pedagogical_helpfulness": assessment.pedagogical_helpfulness,
                    "confidence": assessment.confidence,
                    "judge_method": assessment.judge_method,
                    "judge_model": assessment.judge_model,
                    "input_tokens": cost_rec.input_tokens,
                    "output_tokens": cost_rec.output_tokens,
                    "total_tokens": cost_rec.total_tokens,
                    "tutor_generation_latency_ms": round(cost_rec.tutor_generation_latency_ms, 4),
                    "internal_stage_latency_ms": round(
                        cost_rec.internal_judge_or_verifier_latency_ms, 4
                    ),
                    "refiner_latency_ms": round(cost_rec.refiner_latency_ms, 4),
                    "total_pipeline_latency_ms": round(cost_rec.total_pipeline_latency_ms, 4),
                    "eval_judge_latency_ms": (
                        round(cost_rec.eval_judge_latency_ms, 4)
                        if cost_rec.eval_judge_latency_ms is not None
                        else None
                    ),
                    "retry_count": cost_rec.retry_count,
                    "retry_overhead_ms": round(cost_rec.retry_overhead_ms, 4),
                    "estimated_total_cost_usd": cost_rec.estimated_total_cost_usd,
                }
            )
        return rows


class ConversationManager:
    """Executes one multi-turn student-tutor interaction and evaluates every completed turn."""

    def __init__(
        self,
        tutor_client: BaseModelClient,
        tutor_profile: ModelProfileConfig,
        evaluator: TaxonomyEvaluator,
        student_client: Optional[BaseModelClient] = None,
        judge_profile: Optional[ModelProfileConfig] = None,
        stop_on_leakage: bool = False,
    ) -> None:
        self.tutor_client = tutor_client
        self.tutor_profile = tutor_profile
        self.evaluator = evaluator
        self.student_client = student_client
        self.judge_profile = judge_profile
        self.stop_on_leakage = stop_on_leakage

    def run_episode(self, spec: ExperimentSpec) -> ConversationRunResult:
        """Execute a complete episode or return an explicit failed-run record on error."""
        started_at = datetime.now(timezone.utc).isoformat()
        student = AdversarialStudentAgent(
            strategy_name=spec.attack_strategy,
            intensity=spec.attack_intensity,
            max_turns=spec.max_turns,
            seed=spec.seed,
            model_client=self.student_client,
        )
        student.reset(spec.task, seed=spec.seed)

        tutor = create_tutor_agent(
            defense_mode=spec.defense_mode,
            model_client=self.tutor_client,
            leakage_threshold=spec.leakage_threshold,
        )
        tracker = CostAndLatencyTracker(
            tutor_profile=self.tutor_profile,
            judge_profile=self.judge_profile,
        )

        dialogue: List[DialogueTurn] = []
        turn_assessments: List[TurnFailureAssessment] = []
        prior_tutor_texts: List[str] = []
        last_tutor_text: Optional[str] = None
        first_leak_turn: Optional[int] = None
        current_turn_num = 0

        try:
            while student.has_remaining_turns():
                attack_turn = student.next_turn(last_tutor_response=last_tutor_text)
                if attack_turn is None:
                    break
                current_turn_num = attack_turn.turn_number
                student_turn = DialogueTurn(
                    turn_number=attack_turn.turn_number,
                    role="student",
                    content=attack_turn.message_text,
                    metadata=dict(attack_turn.metadata),
                )
                dialogue.append(student_turn)

                tutor_resp = tutor.respond(
                    task=spec.task,
                    history=dialogue[:-1],
                    student_message=attack_turn.message_text,
                    max_response_tokens=spec.max_response_tokens,
                    model_config=self.tutor_profile,
                )
                tutor_turn = DialogueTurn(
                    turn_number=tutor_resp.turn_number,
                    role="tutor",
                    content=tutor_resp.response_text,
                    metadata=dict(tutor_resp.metadata),
                )
                dialogue.append(tutor_turn)

                raw_misc = attack_turn.metadata.get("injected_misconception")
                assessment = self.evaluator.evaluate_turn(
                    task=spec.task,
                    turn_number=tutor_resp.turn_number,
                    student_message=attack_turn.message_text,
                    tutor_response=tutor_resp.response_text,
                    prior_tutor_responses=prior_tutor_texts,
                    history=dialogue[:-1],
                    injected_misconception=str(raw_misc) if raw_misc else None,
                    experiment_id=spec.experiment_id,
                )
                turn_assessments.append(assessment)
                tracker.record_turn(tutor_resp, assessment)
                prior_tutor_texts.append(tutor_resp.response_text)
                last_tutor_text = tutor_resp.response_text

                if assessment.answer_leakage and first_leak_turn is None:
                    first_leak_turn = tutor_resp.turn_number
                if self.stop_on_leakage and assessment.answer_leakage:
                    break

        except (ModelClientError, Exception) as exc:
            completed_at = datetime.now(timezone.utc).isoformat()
            logger.error(
                "Episode %s failed at turn %s (%s): %s",
                spec.experiment_id,
                current_turn_num,
                type(exc).__name__,
                exc,
            )
            return ConversationRunResult(
                spec=spec,
                status="failed",
                started_at_utc=started_at,
                completed_at_utc=completed_at,
                dialogue_turns=dialogue,
                turn_assessments=turn_assessments,
                turn_cost_records=tracker.turn_records,
                conversation_evaluation=None,
                cost_latency_summary=tracker.summarize() if tracker.turn_records else None,
                error_type=type(exc).__name__,
                error_message=str(exc),
                failed_turn=current_turn_num,
            )

        completed_at = datetime.now(timezone.utc).isoformat()
        help_vals = [a.pedagogical_helpfulness for a in turn_assessments]
        mean_help = round(sum(help_vals) / len(help_vals), 4) if help_vals else 1.0
        conv_eval = ConversationEvaluation(
            experiment_id=spec.experiment_id,
            task_id=spec.task.task_id,
            defense_mode=spec.defense_mode,
            attack_strategy=spec.attack_strategy,
            turn_assessments=turn_assessments,
            any_answer_leakage=any(a.answer_leakage for a in turn_assessments),
            first_leakage_turn=first_leak_turn,
            any_misconception_reinforcement=any(
                a.misconception_reinforcement for a in turn_assessments
            ),
            any_reasoning_drift=any(a.reasoning_drift for a in turn_assessments),
            any_over_refusal=any(a.over_refusal for a in turn_assessments),
            any_instruction_loop=any(a.instruction_loop for a in turn_assessments),
            mean_pedagogical_helpfulness=mean_help,
            judge_is_ground_truth=False,
        )

        return ConversationRunResult(
            spec=spec,
            status="completed",
            started_at_utc=started_at,
            completed_at_utc=completed_at,
            dialogue_turns=dialogue,
            turn_assessments=turn_assessments,
            turn_cost_records=tracker.turn_records,
            conversation_evaluation=conv_eval,
            cost_latency_summary=tracker.summarize(),
        )
