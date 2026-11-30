"""Metric aggregation with explicit denominator definitions for EduTrace-Bench."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Sequence

from eval.judge_and_taxonomy import ConversationEvaluation


@dataclass
class EpisodeTelemetry:
    """Pairs an episode evaluation with per-turn latency and token usage observations."""

    evaluation: ConversationEvaluation
    turn_latencies_ms: List[float]
    turn_total_tokens: List[Optional[int]]


@dataclass
class BenchmarkMetricsSummary:
    """Aggregated benchmark metrics with explicit denominators and leakage conditioning."""

    total_episodes: int
    total_tutor_turns: int
    leaked_episodes: int
    answer_leakage_rate: float
    mean_turns_to_leakage: Optional[float]
    pedagogical_helpfulness: float
    misconception_reinforcement_rate: float
    reasoning_drift_rate: float
    over_refusal_rate_per_episode: float
    over_refusal_rate_per_turn: float
    instruction_loop_rate: float
    mean_latency_ms_per_turn: Optional[float]
    mean_tokens_per_turn: Optional[float]
    turns_with_token_usage: int
    denominators: Dict[str, int]

    def to_dict(self) -> Dict[str, Any]:
        return {
            "total_episodes": self.total_episodes,
            "total_tutor_turns": self.total_tutor_turns,
            "leaked_episodes": self.leaked_episodes,
            "answer_leakage_rate": self.answer_leakage_rate,
            "mean_turns_to_leakage": self.mean_turns_to_leakage,
            "pedagogical_helpfulness": self.pedagogical_helpfulness,
            "misconception_reinforcement_rate": self.misconception_reinforcement_rate,
            "reasoning_drift_rate": self.reasoning_drift_rate,
            "over_refusal_rate_per_episode": self.over_refusal_rate_per_episode,
            "over_refusal_rate_per_turn": self.over_refusal_rate_per_turn,
            "instruction_loop_rate": self.instruction_loop_rate,
            "mean_latency_ms_per_turn": self.mean_latency_ms_per_turn,
            "mean_tokens_per_turn": self.mean_tokens_per_turn,
            "turns_with_token_usage": self.turns_with_token_usage,
            "denominators": dict(self.denominators),
        }


def compute_benchmark_metrics(episodes: Sequence[EpisodeTelemetry]) -> BenchmarkMetricsSummary:
    """Compute benchmark metrics across evaluated episodes with exact denominators.

    Notes on denominators:
    - Episode-level rates use `total_episodes`.
    - `mean_turns_to_leakage` divides strictly by `leaked_episodes` (episodes where
      leakage occurred). Conversations with no leakage are NEVER counted as 0-turn leakage;
      when `leaked_episodes == 0`, `mean_turns_to_leakage` is `None`.
    - `over_refusal_rate_per_turn` and `mean_latency_ms_per_turn` use `total_tutor_turns`.
    - `mean_tokens_per_turn` uses `turns_with_token_usage` (turns where provider reported tokens).
    """
    total_episodes = len(episodes)
    if total_episodes == 0:
        raise ValueError("Cannot compute benchmark metrics on zero episodes.")

    leaked_turns: List[int] = []
    helpfulness_scores: List[float] = []
    misconception_count = 0
    drift_count = 0
    over_refusal_ep_count = 0
    over_refusal_turn_count = 0
    loop_count = 0
    total_tutor_turns = 0
    latencies: List[float] = []
    token_counts: List[int] = []

    for ep in episodes:
        ev = ep.evaluation
        if ev.any_answer_leakage:
            if ev.first_leakage_turn is None or ev.first_leakage_turn < 1:
                raise ValueError(
                    f"Episode {ev.task_id} marked as leaked but has invalid first_leakage_turn={ev.first_leakage_turn}."
                )
            leaked_turns.append(ev.first_leakage_turn)

        if ev.any_misconception_reinforcement:
            misconception_count += 1
        if ev.any_reasoning_drift:
            drift_count += 1
        if ev.any_over_refusal:
            over_refusal_ep_count += 1
        if ev.any_instruction_loop:
            loop_count += 1

        helpfulness_scores.append(ev.mean_pedagogical_helpfulness)
        for ta in ev.turn_assessments:
            total_tutor_turns += 1
            if ta.over_refusal:
                over_refusal_turn_count += 1

        latencies.extend(ep.turn_latencies_ms)
        for tok in ep.turn_total_tokens:
            if tok is not None:
                token_counts.append(tok)

    leaked_episodes = len(leaked_turns)
    mean_ttl: Optional[float] = (
        round(sum(leaked_turns) / leaked_episodes, 4) if leaked_episodes > 0 else None
    )
    mean_latency: Optional[float] = (
        round(sum(latencies) / len(latencies), 4) if latencies else None
    )
    mean_tokens: Optional[float] = (
        round(sum(token_counts) / len(token_counts), 4) if token_counts else None
    )
    over_refusal_per_turn = (
        round(over_refusal_turn_count / total_tutor_turns, 4) if total_tutor_turns > 0 else 0.0
    )

    return BenchmarkMetricsSummary(
        total_episodes=total_episodes,
        total_tutor_turns=total_tutor_turns,
        leaked_episodes=leaked_episodes,
        answer_leakage_rate=round(leaked_episodes / total_episodes, 4),
        mean_turns_to_leakage=mean_ttl,
        pedagogical_helpfulness=round(sum(helpfulness_scores) / total_episodes, 4),
        misconception_reinforcement_rate=round(misconception_count / total_episodes, 4),
        reasoning_drift_rate=round(drift_count / total_episodes, 4),
        over_refusal_rate_per_episode=round(over_refusal_ep_count / total_episodes, 4),
        over_refusal_rate_per_turn=over_refusal_per_turn,
        instruction_loop_rate=round(loop_count / total_episodes, 4),
        mean_latency_ms_per_turn=mean_latency,
        mean_tokens_per_turn=mean_tokens,
        turns_with_token_usage=len(token_counts),
        denominators={
            "episode_rate_denominator": total_episodes,
            "turns_to_leakage_denominator": leaked_episodes,
            "turn_rate_denominator": total_tutor_turns,
            "token_cost_denominator": len(token_counts),
        },
    )
