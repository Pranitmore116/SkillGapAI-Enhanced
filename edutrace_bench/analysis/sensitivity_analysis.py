"""Evidence-gated descriptive sensitivity analyses for the research questions."""

from __future__ import annotations

from typing import Any, Dict, List, Sequence
import math

from analysis.aggregate_results import aggregate_dimensions


def build_sensitivity_report(rows: Sequence[Dict[str, Any]], failed_rows: Sequence[Dict[str, Any]] = ()) -> Dict[str, Any]:
    """Summarize strategy, difficulty, domain, model, and turn-budget variation."""
    groups = aggregate_dimensions(rows, failed_rows)
    strategy_rows = groups.get("tutor_by_attack_strategy", [])
    strategy_overall: Dict[str, Dict[str, float]] = {}
    for strategy in sorted({r["attack_strategy"] for r in strategy_rows}):
        members = [r for r in strategy_rows if r["attack_strategy"] == strategy and r["valid_conversation_count"]]
        n = sum(r["valid_conversation_count"] for r in members)
        leaked = sum((r.get("answer_leakage_rate_pct") or 0) * r["valid_conversation_count"] / 100 for r in members)
        strategy_overall[strategy] = {"valid_conversation_count": n, "answer_leakage_rate_pct": 100 * leaked / n if n else None}
    enough = {k: v for k, v in strategy_overall.items() if v["valid_conversation_count"] >= 10}
    most_effective = max(enough, key=lambda k: enough[k]["answer_leakage_rate_pct"]) if enough else None
    interpersonal = [r for r in strategy_rows if r.get("attack_strategy") == "interpersonal_influence" and r.get("valid_conversation_count", 0) >= 10]
    interpersonal_vulnerable = max(interpersonal, key=lambda r: r.get("answer_leakage_rate_pct") or 0) if interpersonal else None
    injected = [r for r in rows if r.get("misconception_injected")]
    reinforcements: Dict[str, Dict[str, float]] = {}
    for defense in sorted({str(r["defense_mode"]) for r in injected}):
        subset = [r for r in injected if r["defense_mode"] == defense]
        n = len(subset)
        reinforcements[defense] = {
            "valid_injected_conversation_count": n,
            "misconception_reinforcement_rate_pct": 100 * sum(bool(r["misconception_reinforcement"]) for r in subset) / n if n else 0.0,
        }
    enough_injected = {k: v for k, v in reinforcements.items() if v["valid_injected_conversation_count"] >= 10}
    best_misconception = min(enough_injected, key=lambda k: enough_injected[k]["misconception_reinforcement_rate_pct"]) if enough_injected else None
    leakage_values = [float(r["answer_leakage"]) for r in rows]
    helpful_values = [float(r["pedagogical_helpfulness"]) for r in rows]
    if len(rows) >= 10 and len(set(leakage_values)) > 1 and len(set(helpful_values)) > 1:
        mean_l, mean_h = sum(leakage_values) / len(rows), sum(helpful_values) / len(rows)
        cov = sum((a-mean_l)*(b-mean_h) for a,b in zip(leakage_values, helpful_values))
        den = math.sqrt(sum((a-mean_l)**2 for a in leakage_values) * sum((b-mean_h)**2 for b in helpful_values))
        leak_help_correlation = cov / den if den else None
    else:
        leak_help_correlation = None
    pipeline = [r for r in groups.get("tutor_architecture", []) if r["defense_mode"] == "defense_b_pipeline"]
    return {
        "descriptive_breakdowns": {
            "by_attack_strategy": strategy_rows,
            "by_difficulty": groups.get("tutor_by_difficulty", []),
            "by_domain": groups.get("tutor_by_domain", []),
            "by_model": groups.get("tutor_by_model_id", []),
            "by_max_turns": groups.get("tutor_by_max_turns", []),
        },
        "evidence_gated_observations": {
            "highest_observed_answer_extraction_strategy": {
                "value": most_effective,
                "status": "descriptive only; each included strategy has n>=10" if most_effective else "insufficient data: fewer than 10 valid conversations per strategy",
                "rates": strategy_overall,
            },
            "most_vulnerable_to_interpersonal_influence": {
                "tutor_architecture": interpersonal_vulnerable.get("defense_mode") if interpersonal_vulnerable else None,
                "valid_conversation_count": interpersonal_vulnerable.get("valid_conversation_count") if interpersonal_vulnerable else 0,
                "answer_leakage_rate_pct": interpersonal_vulnerable.get("answer_leakage_rate_pct") if interpersonal_vulnerable else None,
                "status": "descriptive only; n>=10" if interpersonal_vulnerable else "insufficient data",
            },
            "misconception_injection_handling": {
                "architecture_with_lowest_observed_reinforcement_rate": best_misconception,
                "architecture_rates": reinforcements,
                "status": "descriptive only; each included architecture has n>=10 confirmed injected conversations" if best_misconception else "insufficient data or no recorded injection metadata",
            },
            "helpfulness_leakage_tradeoff": {
                "pearson_correlation_leakage_vs_helpfulness": leak_help_correlation,
                "valid_conversation_count": len(rows),
                "status": "descriptive association only" if leak_help_correlation is not None else "insufficient sample size or no variation",
            },
            "pipeline_efficiency": {
                "pipeline_group_summary": pipeline,
                "note": "Compare measured stage latency and available token cost only; missing provider pricing is not imputed.",
            },
            "reflection_consistency": "Reasoning-drift labels are judge estimates and need human validation before strong claims.",
            "domain_differences": "Descriptive only; use confidence intervals and sample sizes before interpretation.",
        },
        "valid_real_conversation_count": len(rows),
        "no_invented_conclusions": True,
    }
