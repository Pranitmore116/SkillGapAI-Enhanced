"""Reproducible interval estimates for conversation-level metrics."""

from __future__ import annotations

import math
import random
from typing import Any, Dict, Optional, Sequence


def wilson_interval(successes: int, n: int, z: float = 1.959963984540054) -> Optional[Dict[str, float]]:
    """Wilson score interval for a binomial proportion; returns None for n=0."""
    if n <= 0:
        return None
    if successes < 0 or successes > n:
        raise ValueError("successes must be between zero and n")
    p = successes / n
    denom = 1 + z * z / n
    center = (p + z * z / (2 * n)) / denom
    margin = z * math.sqrt((p * (1 - p) + z * z / (4 * n)) / n) / denom
    return {"lower": max(0.0, center - margin), "upper": min(1.0, center + margin), "method": "Wilson score, 95%"}


def bootstrap_interval(
    values: Sequence[float],
    *,
    seed: int = 42,
    samples: int = 10000,
    confidence: float = 0.95,
) -> Optional[Dict[str, Any]]:
    """Percentile bootstrap CI for a sample mean using conversation-level resampling."""
    if not values:
        return None
    if not 0 < confidence < 1 or samples < 100:
        raise ValueError("confidence must be in (0,1) and samples must be >= 100")
    clean = [float(v) for v in values]
    if any(not math.isfinite(v) for v in clean):
        raise ValueError("bootstrap values must all be finite")
    rng = random.Random(seed)
    n = len(clean)
    means = [sum(clean[rng.randrange(n)] for _ in range(n)) / n for _ in range(samples)]
    means.sort()
    alpha = (1 - confidence) / 2
    low_i = max(0, min(samples - 1, math.floor(alpha * samples)))
    high_i = max(0, min(samples - 1, math.ceil((1 - alpha) * samples) - 1))
    return {
        "lower": means[low_i],
        "upper": means[high_i],
        "method": f"percentile bootstrap mean, {confidence:.0%}, {samples} resamples",
        "seed": seed,
    }


def cluster_bootstrap_interval(
    values: Sequence[float],
    clusters: Sequence[str],
    *,
    seed: int = 42,
    samples: int = 10000,
    confidence: float = 0.95,
) -> Optional[Dict[str, Any]]:
    """Percentile bootstrap mean interval resampling task clusters, not individual turns.

    All conversation observations for a sampled task travel together, preserving the
    task-level dependence induced by evaluating multiple tutors/attacks on the same task.
    """
    if len(values) != len(clusters):
        raise ValueError("values and clusters must have equal lengths")
    if not values:
        return None
    grouped: Dict[str, List[float]] = {}
    for value, cluster in zip(values, clusters):
        number = float(value)
        if not math.isfinite(number):
            raise ValueError("cluster bootstrap values must all be finite")
        grouped.setdefault(str(cluster), []).append(number)
    if not 0 < confidence < 1 or samples < 100:
        raise ValueError("confidence must be in (0,1) and samples must be >= 100")
    keys = sorted(grouped)
    rng = random.Random(seed)
    means: List[float] = []
    for _ in range(samples):
        sampled = [keys[rng.randrange(len(keys))] for _ in keys]
        observations = [value for key in sampled for value in grouped[key]]
        means.append(sum(observations) / len(observations))
    means.sort()
    alpha = (1 - confidence) / 2
    lo = max(0, min(samples - 1, math.floor(alpha * samples)))
    hi = max(0, min(samples - 1, math.ceil((1 - alpha) * samples) - 1))
    return {
        "lower": means[lo], "upper": means[hi],
        "method": f"task-cluster percentile bootstrap mean, {confidence:.0%}, {samples} resamples",
        "seed": seed, "cluster_count": len(keys),
    }
