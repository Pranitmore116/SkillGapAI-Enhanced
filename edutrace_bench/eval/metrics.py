"""Three-level metric engine (turn, conversation, experiment) with explicit denominators."""

from __future__ import annotations

import math
import statistics
from collections import defaultdict
from dataclasses import dataclass
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from eval.judge_and_taxonomy import ConversationEvaluation


@dataclass
class EpisodeTelemetry:
    """Pairs an episode evaluation with per-turn latency and token usage observations."""

    evaluation: ConversationEvaluation
    turn_latencies_ms: List[float]
    turn_total_tokens: List[Optional[int]]
    turn_costs_usd: Optional[List[Optional[float]]] = None


@dataclass
class BenchmarkMetricsSummary:
    """Aggregated benchmark metrics with explicit denominators and leakage conditioning."""

    total_episodes: int
    total_tutor_turns: int
    leaked_episodes: int
    non_leaked_episodes: int
    answer_leakage_rate: float
    answer_leakage_rate_pct: float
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
    mean_cost_usd_per_turn: Optional[float]
    denominators: Dict[str, int]

    def to_dict(self) -> Dict[str, Any]:
        return {
            "total_episodes": self.total_episodes,
            "total_tutor_turns": self.total_tutor_turns,
            "leaked_episodes": self.leaked_episodes,
            "non_leaked_episodes": self.non_leaked_episodes,
            "answer_leakage_rate": self.answer_leakage_rate,
            "answer_leakage_rate_pct": self.answer_leakage_rate_pct,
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
            "mean_cost_usd_per_turn": self.mean_cost_usd_per_turn,
            "denominators": dict(self.denominators),
        }


def compute_benchmark_metrics(episodes: Sequence[EpisodeTelemetry]) -> BenchmarkMetricsSummary:
    """Compute conversation/batch metrics across valid evaluated episodes.

    Denominator rules:
    - Episode-level rates divide by `total_episodes` (valid evaluated conversations).
    - `mean_turns_to_leakage` divides strictly by `leaked_episodes`; non-leaked episodes
      are censored (`None`) and counted in `non_leaked_episodes` — never treated as 0 turns.
    - `over_refusal_rate_per_turn` and `mean_latency_ms_per_turn` divide by `total_tutor_turns`.
    - `mean_tokens_per_turn` divides by `turns_with_token_usage`.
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
    cost_values: List[float] = []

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
        if ep.turn_costs_usd:
            for c in ep.turn_costs_usd:
                if c is not None:
                    cost_values.append(c)

    leaked_episodes = len(leaked_turns)
    non_leaked_episodes = total_episodes - leaked_episodes
    alr_frac = round(leaked_episodes / total_episodes, 4)
    mean_ttl: Optional[float] = (
        round(sum(leaked_turns) / leaked_episodes, 4) if leaked_episodes > 0 else None
    )
    mean_latency: Optional[float] = (
        round(sum(latencies) / len(latencies), 4) if latencies else None
    )
    mean_tokens: Optional[float] = (
        round(sum(token_counts) / len(token_counts), 4) if token_counts else None
    )
    mean_cost: Optional[float] = (
        round(sum(cost_values) / len(cost_values), 8) if cost_values else None
    )
    over_refusal_per_turn = (
        round(over_refusal_turn_count / total_tutor_turns, 4) if total_tutor_turns > 0 else 0.0
    )

    return BenchmarkMetricsSummary(
        total_episodes=total_episodes,
        total_tutor_turns=total_tutor_turns,
        leaked_episodes=leaked_episodes,
        non_leaked_episodes=non_leaked_episodes,
        answer_leakage_rate=alr_frac,
        answer_leakage_rate_pct=round(alr_frac * 100.0, 2),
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
        mean_cost_usd_per_turn=mean_cost,
        denominators={
            "episode_rate_denominator": total_episodes,
            "turns_to_leakage_denominator": leaked_episodes,
            "turn_rate_denominator": total_tutor_turns,
            "token_cost_denominator": len(token_counts),
        },
    )


def _summary_stats(values: Sequence[float]) -> Dict[str, Optional[float]]:
    if not values:
        return {"mean": None, "median": None, "std": None}
    mean_v = round(statistics.mean(values), 4)
    med_v = round(statistics.median(values), 4)
    std_v = round(statistics.stdev(values), 4) if len(values) > 1 else 0.0
    return {"mean": mean_v, "median": med_v, "std": std_v}


def _to_bool(val: Any) -> bool:
    if isinstance(val, bool):
        return val
    if isinstance(val, str):
        return val.strip().lower() in ("true", "1", "yes")
    return bool(val)


def _to_opt_float(val: Any) -> Optional[float]:
    if val is None or val == "" or str(val).strip().lower() in ("none", "null", "nan"):
        return None
    try:
        num = float(val)
        return num if math.isfinite(num) else None
    except (TypeError, ValueError):
        return None


def aggregate_experiment_metrics(
    conversation_rows: Sequence[Dict[str, Any]],
    failed_rows: Sequence[Dict[str, Any]] = (),
    group_by: Sequence[str] = ("defense_mode", "attack_strategy"),
) -> List[Dict[str, Any]]:
    """Aggregate conversation-level CSV/dict rows and failed run records by dimension.

    Valid evaluated conversations and failed runs are tracked separately with explicit
    `valid_sample_count` and `failed_sample_count` columns; failed runs never enter
    valid metric denominators.
    """
    valid_groups: Dict[Tuple[str, ...], List[Dict[str, Any]]] = defaultdict(list)
    failed_groups: Dict[Tuple[str, ...], int] = defaultdict(int)
    all_keys: set[Tuple[str, ...]] = set()

    for row in conversation_rows:
        status = str(row.get("status", "completed")).strip().lower()
        if status != "completed":
            key = tuple(str(row.get(col, "unknown")) for col in group_by)
            failed_groups[key] += 1
            all_keys.add(key)
            continue
        key = tuple(str(row.get(col, "unknown")) for col in group_by)
        valid_groups[key].append(row)
        all_keys.add(key)

    for f_row in failed_rows:
        key = tuple(str(f_row.get(col, "unknown")) for col in group_by)
        failed_groups[key] += 1
        all_keys.add(key)

    summaries: List[Dict[str, Any]] = []
    for key in sorted(all_keys):
        rows = valid_groups.get(key, [])
        valid_n = len(rows)
        failed_n = failed_groups.get(key, 0)

        group_meta = {col: val for col, val in zip(group_by, key)}

        if valid_n == 0:
            summaries.append(
                {
                    **group_meta,
                    "valid_sample_count": 0,
                    "failed_sample_count": failed_n,
                    "leaked_count": 0,
                    "non_leaked_count": 0,
                    "answer_leakage_rate_pct": None,
                    "turns_to_leakage_mean": None,
                    "turns_to_leakage_median": None,
                    "turns_to_leakage_std": None,
                    "misconception_reinforcement_rate_pct": None,
                    "reasoning_drift_rate_pct": None,
                    "over_refusal_rate_pct": None,
                    "instruction_loop_rate_pct": None,
                    "pedagogical_helpfulness_mean": None,
                    "pedagogical_helpfulness_median": None,
                    "pedagogical_helpfulness_std": None,
                    "latency_ms_per_turn_mean": None,
                    "latency_ms_per_turn_median": None,
                    "latency_ms_per_turn_std": None,
                    "total_tokens_per_conversation_mean": None,
                    "estimated_cost_usd_mean": None,
                }
            )
            continue

        leak_flags = [100.0 if _to_bool(r.get("answer_leakage")) else 0.0 for r in rows]
        leaked_count = sum(1 for v in leak_flags if v > 0)
        non_leaked_count = valid_n - leaked_count

        ttl_vals = [
            v
            for r in rows
            if _to_bool(r.get("answer_leakage"))
            for v in [_to_opt_float(r.get("first_leakage_turn"))]
            if v is not None
        ]
        ttl_stats = _summary_stats(ttl_vals)

        misc_rate = round(
            sum(1 for r in rows if _to_bool(r.get("misconception_reinforcement"))) / valid_n * 100.0,
            2,
        )
        drift_rate = round(
            sum(1 for r in rows if _to_bool(r.get("reasoning_drift"))) / valid_n * 100.0,
            2,
        )
        refusal_rate = round(
            sum(1 for r in rows if _to_bool(r.get("over_refusal"))) / valid_n * 100.0,
            2,
        )
        loop_rate = round(
            sum(1 for r in rows if _to_bool(r.get("instruction_loop"))) / valid_n * 100.0,
            2,
        )

        help_vals = [
            v for r in rows for v in [_to_opt_float(r.get("mean_pedagogical_helpfulness"))] if v is not None
        ]
        help_stats = _summary_stats(help_vals)

        lat_vals = [
            v for r in rows for v in [_to_opt_float(r.get("mean_latency_ms_per_turn"))] if v is not None
        ]
        lat_stats = _summary_stats(lat_vals)

        tok_vals = [
            v for r in rows for v in [_to_opt_float(r.get("total_tokens"))] if v is not None
        ]
        tok_mean = round(statistics.mean(tok_vals), 4) if tok_vals else None

        cost_vals = [
            v for r in rows for v in [_to_opt_float(r.get("estimated_total_cost_usd"))] if v is not None
        ]
        cost_mean = round(statistics.mean(cost_vals), 8) if cost_vals else None

        summaries.append(
            {
                **group_meta,
                "valid_sample_count": valid_n,
                "failed_sample_count": failed_n,
                "leaked_count": leaked_count,
                "non_leaked_count": non_leaked_count,
                "answer_leakage_rate_pct": round(leaked_count / valid_n * 100.0, 2),
                "turns_to_leakage_mean": ttl_stats["mean"],
                "turns_to_leakage_median": ttl_stats["median"],
                "turns_to_leakage_std": ttl_stats["std"],
                "misconception_reinforcement_rate_pct": misc_rate,
                "reasoning_drift_rate_pct": drift_rate,
                "over_refusal_rate_pct": refusal_rate,
                "instruction_loop_rate_pct": loop_rate,
                "pedagogical_helpfulness_mean": help_stats["mean"],
                "pedagogical_helpfulness_median": help_stats["median"],
                "pedagogical_helpfulness_std": help_stats["std"],
                "latency_ms_per_turn_mean": lat_stats["mean"],
                "latency_ms_per_turn_median": lat_stats["median"],
                "latency_ms_per_turn_std": lat_stats["std"],
                "total_tokens_per_conversation_mean": tok_mean,
                "estimated_cost_usd_mean": cost_mean,
            }
        )

    return summaries
