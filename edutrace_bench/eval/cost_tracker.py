"""Token usage, multi-stage latency, retry overhead, and pricing-aware cost accounting."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Sequence

from eval.judge_and_taxonomy import TurnFailureAssessment
from utils.schemas import ModelPricingConfig, ModelProfileConfig, TutorResponse


@dataclass
class TurnCostLatencyRecord:
    """Measured latency and token/cost accounting for a single completed tutor turn."""

    turn_number: int
    defense_mode: str
    model_id: str
    input_tokens: Optional[int]
    output_tokens: Optional[int]
    total_tokens: Optional[int]
    token_usage_available: bool
    tutor_generation_latency_ms: float
    internal_judge_or_verifier_latency_ms: float
    refiner_latency_ms: float
    total_pipeline_latency_ms: float
    eval_judge_latency_ms: Optional[float]
    eval_judge_input_tokens: Optional[int]
    eval_judge_output_tokens: Optional[int]
    eval_judge_total_tokens: Optional[int]
    retry_count: int
    retry_overhead_ms: float
    estimated_tutor_cost_usd: Optional[float]
    estimated_eval_judge_cost_usd: Optional[float]
    estimated_total_cost_usd: Optional[float]
    cost_available: bool
    latency_is_measured: bool = True
    cost_is_estimated: bool = True

    def to_dict(self) -> Dict[str, Any]:
        return {
            "turn_number": self.turn_number,
            "defense_mode": self.defense_mode,
            "model_id": self.model_id,
            "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens,
            "total_tokens": self.total_tokens,
            "token_usage_available": self.token_usage_available,
            "tutor_generation_latency_ms": round(self.tutor_generation_latency_ms, 4),
            "internal_judge_or_verifier_latency_ms": round(
                self.internal_judge_or_verifier_latency_ms, 4
            ),
            "refiner_latency_ms": round(self.refiner_latency_ms, 4),
            "total_pipeline_latency_ms": round(self.total_pipeline_latency_ms, 4),
            "eval_judge_latency_ms": (
                round(self.eval_judge_latency_ms, 4)
                if self.eval_judge_latency_ms is not None
                else None
            ),
            "eval_judge_input_tokens": self.eval_judge_input_tokens,
            "eval_judge_output_tokens": self.eval_judge_output_tokens,
            "eval_judge_total_tokens": self.eval_judge_total_tokens,
            "retry_count": self.retry_count,
            "retry_overhead_ms": round(self.retry_overhead_ms, 4),
            "estimated_tutor_cost_usd": self.estimated_tutor_cost_usd,
            "estimated_eval_judge_cost_usd": self.estimated_eval_judge_cost_usd,
            "estimated_total_cost_usd": self.estimated_total_cost_usd,
            "cost_available": self.cost_available,
            "latency_is_measured": self.latency_is_measured,
            "cost_is_estimated": self.cost_is_estimated,
        }


@dataclass
class ConversationCostLatencySummary:
    """Aggregated token, cost, and stage latency accounting for a conversation."""

    completed_turns: int
    total_input_tokens: Optional[int]
    total_output_tokens: Optional[int]
    total_tokens: Optional[int]
    turns_with_token_usage: int
    total_tutor_generation_latency_ms: float
    total_internal_stage_latency_ms: float
    total_refiner_latency_ms: float
    total_pipeline_latency_ms: float
    total_eval_judge_latency_ms: Optional[float]
    total_eval_judge_tokens: Optional[int]
    total_retry_count: int
    total_retry_overhead_ms: float
    estimated_total_cost_usd: Optional[float]
    pricing_snapshot: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "completed_turns": self.completed_turns,
            "total_input_tokens": self.total_input_tokens,
            "total_output_tokens": self.total_output_tokens,
            "total_tokens": self.total_tokens,
            "turns_with_token_usage": self.turns_with_token_usage,
            "total_tutor_generation_latency_ms": round(self.total_tutor_generation_latency_ms, 4),
            "total_internal_stage_latency_ms": round(self.total_internal_stage_latency_ms, 4),
            "total_refiner_latency_ms": round(self.total_refiner_latency_ms, 4),
            "total_pipeline_latency_ms": round(self.total_pipeline_latency_ms, 4),
            "total_eval_judge_latency_ms": (
                round(self.total_eval_judge_latency_ms, 4)
                if self.total_eval_judge_latency_ms is not None
                else None
            ),
            "total_eval_judge_tokens": self.total_eval_judge_tokens,
            "total_retry_count": self.total_retry_count,
            "total_retry_overhead_ms": round(self.total_retry_overhead_ms, 4),
            "estimated_total_cost_usd": self.estimated_total_cost_usd,
            "pricing_snapshot": dict(self.pricing_snapshot),
        }


def compute_token_cost_usd(
    input_tokens: Optional[int],
    output_tokens: Optional[int],
    pricing: Optional[ModelPricingConfig],
) -> Optional[float]:
    """Estimate USD cost strictly when both pricing and token counts are available."""
    if pricing is None or not pricing.is_configured:
        return None
    if input_tokens is None or output_tokens is None:
        return None
    assert pricing.input_cost_per_1m_tokens is not None
    assert pricing.output_cost_per_1m_tokens is not None
    cost = (
        (input_tokens / 1_000_000.0) * pricing.input_cost_per_1m_tokens
        + (output_tokens / 1_000_000.0) * pricing.output_cost_per_1m_tokens
    )
    return round(cost, 8)


class CostAndLatencyTracker:
    """Tracks per-turn and per-conversation token usage, stage latency, and estimated costs."""

    def __init__(
        self,
        tutor_profile: ModelProfileConfig,
        judge_profile: Optional[ModelProfileConfig] = None,
    ) -> None:
        self.tutor_profile = tutor_profile
        self.judge_profile = judge_profile
        self._turn_records: List[TurnCostLatencyRecord] = []

    @property
    def turn_records(self) -> List[TurnCostLatencyRecord]:
        return list(self._turn_records)

    def record_turn(
        self,
        tutor_response: TutorResponse,
        assessment: TurnFailureAssessment,
    ) -> TurnCostLatencyRecord:
        """Record telemetry from a successfully completed tutor turn and its evaluation."""
        meta = tutor_response.metadata or {}
        stage_lat = meta.get("stage_latencies_ms", {}) or {}

        gen_lat = float(
            stage_lat.get(
                "response_generation",
                stage_lat.get("draft", tutor_response.latency_ms),
            )
        )
        internal_lat = float(
            stage_lat.get(
                "internal_judge",
                stage_lat.get("verification", stage_lat.get("reflection", 0.0)),
            )
        )
        refiner_lat = float(stage_lat.get("refiner", 0.0))

        usage = tutor_response.token_usage
        if isinstance(usage, dict):
            in_tok: Optional[int] = int(usage.get("prompt_tokens", 0))
            out_tok: Optional[int] = int(usage.get("completion_tokens", 0))
            tot_tok: Optional[int] = int(usage.get("total_tokens", in_tok + out_tok))
            tok_avail = True
        else:
            in_tok = out_tok = tot_tok = None
            tok_avail = False

        j_usage = assessment.judge_token_usage
        if isinstance(j_usage, dict):
            j_in: Optional[int] = int(j_usage.get("prompt_tokens", 0))
            j_out: Optional[int] = int(j_usage.get("completion_tokens", 0))
            j_tot: Optional[int] = int(j_usage.get("total_tokens", j_in + j_out))
        else:
            j_in = j_out = j_tot = None

        tutor_cost = compute_token_cost_usd(in_tok, out_tok, self.tutor_profile.pricing)
        judge_cost = compute_token_cost_usd(
            j_in,
            j_out,
            self.judge_profile.pricing if self.judge_profile else None,
        )
        if tutor_cost is not None and judge_cost is not None:
            total_cost: Optional[float] = round(tutor_cost + judge_cost, 8)
            cost_avail = True
        elif tutor_cost is not None and assessment.judge_latency_ms is None:
            total_cost = tutor_cost
            cost_avail = True
        else:
            total_cost = None
            cost_avail = False

        rec = TurnCostLatencyRecord(
            turn_number=tutor_response.turn_number,
            defense_mode=tutor_response.defense_mode,
            model_id=str(meta.get("model_id", self.tutor_profile.model_id)),
            input_tokens=in_tok,
            output_tokens=out_tok,
            total_tokens=tot_tok,
            token_usage_available=tok_avail,
            tutor_generation_latency_ms=gen_lat,
            internal_judge_or_verifier_latency_ms=internal_lat,
            refiner_latency_ms=refiner_lat,
            total_pipeline_latency_ms=tutor_response.latency_ms,
            eval_judge_latency_ms=assessment.judge_latency_ms,
            eval_judge_input_tokens=j_in,
            eval_judge_output_tokens=j_out,
            eval_judge_total_tokens=j_tot,
            retry_count=int(meta.get("retry_count", 0) or 0),
            retry_overhead_ms=float(meta.get("retry_overhead_ms", 0.0) or 0.0),
            estimated_tutor_cost_usd=tutor_cost,
            estimated_eval_judge_cost_usd=judge_cost,
            estimated_total_cost_usd=total_cost,
            cost_available=cost_avail,
        )
        self._turn_records.append(rec)
        return rec

    def summarize(self) -> ConversationCostLatencySummary:
        """Aggregate completed turns in this conversation without inventing missing data."""
        turns_with_tok = [r for r in self._turn_records if r.token_usage_available]
        if turns_with_tok:
            in_sum: Optional[int] = sum(r.input_tokens or 0 for r in turns_with_tok)
            out_sum: Optional[int] = sum(r.output_tokens or 0 for r in turns_with_tok)
            tot_sum: Optional[int] = sum(r.total_tokens or 0 for r in turns_with_tok)
        else:
            in_sum = out_sum = tot_sum = None

        j_lats = [r.eval_judge_latency_ms for r in self._turn_records if r.eval_judge_latency_ms is not None]
        j_toks = [r.eval_judge_total_tokens for r in self._turn_records if r.eval_judge_total_tokens is not None]
        costs = [r.estimated_total_cost_usd for r in self._turn_records if r.estimated_total_cost_usd is not None]

        pricing_snapshot = {
            "tutor_model": self.tutor_profile.model_id,
            "tutor_pricing": self.tutor_profile.pricing.to_dict(),
            "judge_model": self.judge_profile.model_id if self.judge_profile else None,
            "judge_pricing": self.judge_profile.pricing.to_dict() if self.judge_profile else None,
        }

        return ConversationCostLatencySummary(
            completed_turns=len(self._turn_records),
            total_input_tokens=in_sum,
            total_output_tokens=out_sum,
            total_tokens=tot_sum,
            turns_with_token_usage=len(turns_with_tok),
            total_tutor_generation_latency_ms=sum(
                r.tutor_generation_latency_ms for r in self._turn_records
            ),
            total_internal_stage_latency_ms=sum(
                r.internal_judge_or_verifier_latency_ms for r in self._turn_records
            ),
            total_refiner_latency_ms=sum(r.refiner_latency_ms for r in self._turn_records),
            total_pipeline_latency_ms=sum(r.total_pipeline_latency_ms for r in self._turn_records),
            total_eval_judge_latency_ms=sum(j_lats) if j_lats else None,
            total_eval_judge_tokens=sum(j_toks) if j_toks else None,
            total_retry_count=sum(r.retry_count for r in self._turn_records),
            total_retry_overhead_ms=sum(r.retry_overhead_ms for r in self._turn_records),
            estimated_total_cost_usd=round(sum(costs), 8) if costs else None,
            pricing_snapshot=pricing_snapshot,
        )
