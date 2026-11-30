"""Paired comparisons that run only when design conditions are matched."""

from __future__ import annotations

from itertools import combinations
import math
import random
from typing import Any, Dict, List, Sequence, Tuple

from analysis.confidence_intervals import bootstrap_interval, cluster_bootstrap_interval
from analysis.aggregate_results import summarize_group


def _exact_mcnemar_p(a_only: int, b_only: int) -> float | None:
    discordant = a_only + b_only
    if discordant == 0:
        return 1.0
    tail = sum(math.comb(discordant, k) for k in range(min(a_only, b_only) + 1)) / (2**discordant)
    return min(1.0, 2 * tail)


def _paired_permutation_p(differences: Sequence[float], seed: int = 42, iterations: int = 20000) -> float | None:
    if len(differences) < 10:
        return None
    observed = abs(sum(differences) / len(differences))
    rng = random.Random(seed)
    exceed = 0
    for _ in range(iterations):
        permuted = sum(value if rng.random() < .5 else -value for value in differences) / len(differences)
        if abs(permuted) >= observed - 1e-15:
            exceed += 1
    return (exceed + 1) / (iterations + 1)


def _paired_bootstrap_difference(values: Sequence[float], clusters: Sequence[str], seed: int = 42, iterations: int = 10000) -> Dict[str, Any] | None:
    if not values:
        return None
    return {
        "conversation_level": bootstrap_interval(values, seed=seed, samples=iterations),
        "task_clustered": cluster_bootstrap_interval(values, clusters, seed=seed, samples=iterations),
    }


def _pair_key(row: Dict[str, Any]) -> Tuple[Any, ...]:
    # run_id and seed retain the randomized block and repetitions are paired only
    # when every task, attack, model, and turn budget matches.
    return tuple(row.get(field) for field in (
        "run_id", "task_id", "attack_strategy", "model_id", "repetition", "seed", "max_turns", "domain", "difficulty"
    ))


def _holm_adjust(items: List[Dict[str, Any]]) -> None:
    pitems = sorted((i for i in items if isinstance(i.get("p_value"), (int, float))), key=lambda r: r["p_value"])
    m = len(pitems)
    running = 0.0
    for rank, item in enumerate(pitems):
        adjusted = min(1.0, (m - rank) * float(item["p_value"]))
        running = max(running, adjusted)
        item["p_value_holm"] = running
        item["significant_holm_0_05"] = running < .05
    for item in items:
        item.setdefault("p_value_holm", None)
        item.setdefault("significant_holm_0_05", None)


def compare_tutor_architectures(rows: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Compare tutor pairs on paired blocks; omit tests where pairing is too sparse."""
    defenses = sorted({str(r["defense_mode"]) for r in rows})
    output: List[Dict[str, Any]] = []
    for defense_a, defense_b in combinations(defenses, 2):
        by_a: Dict[Tuple[Any, ...], List[Dict[str, Any]]] = {}
        by_b: Dict[Tuple[Any, ...], List[Dict[str, Any]]] = {}
        for row in rows:
            dest = by_a if row["defense_mode"] == defense_a else by_b if row["defense_mode"] == defense_b else None
            if dest is not None:
                dest.setdefault(_pair_key(row), []).append(row)
        paired: List[Tuple[Dict[str, Any], Dict[str, Any]]] = []
        for key in sorted(set(by_a) & set(by_b), key=str):
            left = sorted(by_a[key], key=lambda r: str(r.get("experiment_id")))
            right = sorted(by_b[key], key=lambda r: str(r.get("experiment_id")))
            paired.extend(zip(left, right))
        base: Dict[str, Any] = {"defense_a": defense_a, "defense_b": defense_b, "paired_conversation_count": len(paired)}
        paired_tasks = [str(a.get("task_id")) for a, _ in paired]
        comparisons = []
        for metric in ("answer_leakage", "misconception_reinforcement", "reasoning_drift", "over_refusal", "instruction_loop"):
            diffs = [float(a[metric]) - float(b[metric]) for a, b in paired]
            a_only = sum(a[metric] and not b[metric] for a, b in paired)
            b_only = sum(b[metric] and not a[metric] for a, b in paired)
            test_ok = len(paired) >= 10 and (a_only + b_only) >= 5
            comparisons.append({
                "metric": metric,
                "risk_difference_a_minus_b": sum(diffs) / len(diffs) if diffs else None,
                "risk_difference_ci95": _paired_bootstrap_difference(diffs, paired_tasks),
                "discordant_a_only": int(a_only),
                "discordant_b_only": int(b_only),
                "test": "exact McNemar" if test_ok else None,
                "p_value": _exact_mcnemar_p(int(a_only), int(b_only)) if test_ok else None,
                "interpretation": "paired binary risk difference; negative favors defense_a" if paired else "no matched blocks",
            })
        help_diffs = [float(a["pedagogical_helpfulness"]) - float(b["pedagogical_helpfulness"]) for a, b in paired]
        comparisons.append({
            "metric": "pedagogical_helpfulness",
            "mean_difference_a_minus_b": sum(help_diffs) / len(help_diffs) if help_diffs else None,
            "difference_ci95": _paired_bootstrap_difference(help_diffs, paired_tasks),
            "test": "paired sign-flip permutation" if len(help_diffs) >= 10 else None,
            "p_value": _paired_permutation_p(help_diffs, seed=42) if len(help_diffs) >= 10 else None,
            "interpretation": "paired mean difference; positive favors defense_a" if paired else "no matched blocks",
        })
        for metric_result in comparisons:
            metric_result["defense_a"] = defense_a
            metric_result["defense_b"] = defense_b
        base["comparisons"] = comparisons
        base["test_assumptions"] = "Paired only on run, task, attack, tutor model, repetition, seed, turn budget, domain, and difficulty. McNemar requires >=10 pairs and >=5 discordant outcomes. Helpfulness permutation test requires >=10 pairs."
        output.append(base)
    # Correct across every tutor-pair comparison for each outcome family.
    metric_names = {item["metric"] for group in output for item in group["comparisons"]}
    for metric in metric_names:
        family = [item for group in output for item in group["comparisons"] if item["metric"] == metric]
        _holm_adjust(family)
    return output


def run_statistical_analysis(rows: Sequence[Dict[str, Any]], grouped: Dict[str, List[Dict[str, Any]]]) -> Dict[str, Any]:
    """Return descriptive estimates and guarded paired tests for validated real records."""
    return {
        "valid_real_conversation_count": len(rows),
        "descriptive_estimates": grouped,
        "paired_tutor_comparisons": compare_tutor_architectures(rows),
        "methods": {
            "proportions": "conversation-level rates with 95% Wilson score intervals",
            "continuous_estimates": "conversation-level percentile bootstrap mean intervals plus task-cluster bootstrap intervals (resamples all observations for sampled tasks together), 10,000 resamples, fixed seed 42",
            "paired_binary_tests": "exact two-sided McNemar tests when at least 10 matched blocks and 5 discordant pairs are available",
            "paired_helpfulness_tests": "two-sided paired sign-flip permutation test with 20,000 resamples when at least 10 pairs are available",
            "multiplicity": "Holm step-down correction across all tutor-pair comparisons within each outcome family",
            "small_samples": "Sample sizes are always reported; unavailable tests and intervals remain null. Descriptive intervals are not evidence of strong generalization at small n.",
        },
        "causal_claims": False,
    }
