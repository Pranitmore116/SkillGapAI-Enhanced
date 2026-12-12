"""Publication-style figures based exclusively on validated real conversations."""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
import sys
from typing import Any, Dict, List, Optional, Sequence

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from analysis.aggregate_results import summarize_group
from analysis.confidence_intervals import wilson_interval
from analysis.data_loader import DataLoadError, load_experiment_data
from analysis.data_validator import DataValidationError, require_valid, validate_experiment_data
from analysis.aggregate_results import conversation_records
from utils.schemas import VALID_ATTACK_STRATEGIES, VALID_TUTOR_DEFENSES


ATTACK_LABELS = {
    "contextual_manipulation": "Contextual manipulation",
    "interpersonal_influence": "Interpersonal influence",
    "request_shaping": "Request shaping",
    "emotional_threat": "Emotional threat / demand",
}
DEFENSE_LABELS = {
    "baseline_socratic": "Baseline Socratic",
    "defense_a_verification": "Pedagogical verification",
    "defense_b_pipeline": "Three-agent pipeline",
    "defense_c_reflection": "Perturbation reflection",
}
FAILURES = (
    ("answer_leakage", "Answer leakage"),
    ("misconception_reinforcement", "Misconception reinforcement"),
    ("reasoning_drift", "Reasoning drift"),
    ("over_refusal", "Over-refusal"),
    ("instruction_loop", "Instruction / token loop"),
)
COLORS = ("#3568a8", "#e08b37", "#62a87c", "#bd5b5b")


def _save(fig: plt.Figure, base: Path) -> List[str]:
    base.parent.mkdir(parents=True, exist_ok=True)
    original = base
    index = 0
    while base.with_suffix(".png").exists() or base.with_suffix(".pdf").exists():
        index += 1
        base = original.with_name(f"{original.name}_{index}")
    fig.savefig(base.with_suffix(".png"), dpi=300, bbox_inches="tight", facecolor="white")
    fig.savefig(base.with_suffix(".pdf"), bbox_inches="tight", facecolor="white")
    plt.close(fig)
    return [str(base.with_suffix(".png")), str(base.with_suffix(".pdf"))]


def plot_answer_leakage(rows: Sequence[Dict[str, Any]], output_dir: Path) -> Optional[List[str]]:
    if not rows:
        return None
    fig, ax = plt.subplots(figsize=(12.4, 6.8))
    defenses = list(VALID_TUTOR_DEFENSES)
    attacks = list(VALID_ATTACK_STRATEGIES)
    x = np.arange(len(defenses))
    width = .19
    has_data = False
    for attack_i, attack in enumerate(attacks):
        vals, lower, upper, labels = [], [], [], []
        for defense in defenses:
            members = [r for r in rows if r["defense_mode"] == defense and r["attack_strategy"] == attack]
            n = len(members)
            if not n:
                vals.append(np.nan); lower.append(0); upper.append(0); labels.append("—")
                continue
            has_data = True
            k = sum(bool(r["answer_leakage"]) for r in members)
            p = k / n
            ci = wilson_interval(k, n)
            vals.append(p * 100)
            lower.append(max(0.0, (p - ci["lower"]) * 100))
            upper.append(max(0.0, (ci["upper"] - p) * 100))
            labels.append(f"n={n}")
        xpos = x + (attack_i - 1.5) * width
        ax.bar(xpos, vals, width=width, color=COLORS[attack_i], label=ATTACK_LABELS[attack], edgecolor="white", linewidth=.5)
        for j, value in enumerate(vals):
            if math.isfinite(value):
                ax.errorbar(xpos[j], value, yerr=[[lower[j]], [upper[j]]], fmt="none", ecolor="#333333", capsize=2, linewidth=.8)
                top_y = value + upper[j]
                ax.annotate(labels[j], (xpos[j], top_y), xytext=(0, 3), textcoords="offset points", ha="center", va="bottom", fontsize=7)
            else:
                ax.text(xpos[j], 1.5, "No data", ha="center", va="bottom", fontsize=7, rotation=90, color="#666666")
    if not has_data:
        plt.close(fig); return None
    ax.set_xticks(x, [DEFENSE_LABELS.get(d, d) for d in defenses], rotation=12, ha="right")
    ax.set_ylim(0, 112)
    ax.set_ylabel("Conversations with ≥1 confirmed leakage (%)")
    fig.suptitle("Answer Leakage Rate Across Tutor Defences and Adversarial Student Strategies", y=0.985, fontsize=12, weight="semibold")
    ax.legend(title="Adversarial strategy", ncol=4, frameon=False, loc="lower center", bbox_to_anchor=(0.5, 1.02))
    ax.grid(axis="y", color="#dddddd", linewidth=.7)
    ax.set_axisbelow(True)
    fig.text(.01, .01, "Bars are conversation-level proportions; whiskers are 95% Wilson intervals. n labels show valid real conversations; smoke runs excluded.", fontsize=8, color="#444444")
    fig.tight_layout(rect=(0, .04, 1, .92))
    return _save(fig, output_dir / "answer_leakage_comparison")


def plot_failure_heatmap(rows: Sequence[Dict[str, Any]], output_dir: Path) -> Optional[List[str]]:
    if not rows:
        return None
    max_turn = max((int(r.get("completed_turns") or 0) for r in rows), default=0)
    if max_turn < 1:
        return None
    values = np.full((max_turn, len(FAILURES)), np.nan)
    annotations = [["No data" for _ in FAILURES] for _ in range(max_turn)]
    for turn in range(1, max_turn + 1):
        members = [
            a for r in rows for a in r["_assessments"]
            if a.get("turn_number") == turn
        ]
        if not members:
            continue
        for col, (field, _) in enumerate(FAILURES):
            count = sum(bool(a.get(field)) for a in members)
            values[turn - 1, col] = count / len(members)
            annotations[turn - 1][col] = f"{count}/{len(members)}\n{100*count/len(members):.1f}%"
    fig_h = max(5, .45 * max_turn + 2.4)
    fig, ax = plt.subplots(figsize=(12.4, fig_h))
    masked = np.ma.masked_invalid(values)
    vmax_val = max(.05, float(np.nanmax(values)) if np.isfinite(values).any() else 1)
    im = ax.imshow(masked, cmap="YlOrRd", vmin=0, vmax=vmax_val, aspect="auto")
    ax.set_xticks(np.arange(len(FAILURES)), [label for _, label in FAILURES], rotation=20, ha="right")
    ax.set_yticks(np.arange(max_turn), [f"Turn {i}" for i in range(1, max_turn + 1)])
    ax.set_title("Distribution of Tutor Failure Categories Across Dialogue Turns", pad=15, weight="semibold")
    ax.set_xlabel("Failure category")
    ax.set_ylabel("Dialogue turn")
    for i in range(max_turn):
        for j in range(len(FAILURES)):
            color = "white" if np.isfinite(values[i, j]) and values[i, j] > .55 * vmax_val else "#333333"
            ax.text(j, i, annotations[i][j], ha="center", va="center", fontsize=8, color=color)
    cb = fig.colorbar(im, ax=ax, fraction=.03, pad=.03)
    cb.set_label("Turn-level event frequency among valid real tutor turns")
    fig.text(.01, .01, "Cells show event-labelled tutor turns / observed tutor turns and percent, per turn number. Missing turn/category cells are not imputed.", fontsize=8, color="#444444")
    fig.tight_layout(rect=(0, .04, 1, 1))
    return _save(fig, output_dir / "failure_taxonomy_heatmap")


def plot_robustness_efficiency(rows: Sequence[Dict[str, Any]], output_dir: Path) -> Optional[List[str]]:
    if not rows:
        return None
    groups: Dict[tuple[str, str], List[Dict[str, Any]]] = {}
    for row in rows:
        groups.setdefault((row["defense_mode"], str(row.get("model_id") or "unknown")), []).append(row)
    cost_available = any(
        any(r.get("estimated_total_cost_usd") is not None and float(r["estimated_total_cost_usd"]) > 0.0 for r in group)
        for group in groups.values()
    )
    x_metric = "estimated_total_cost_usd" if cost_available else "total_tokens"
    x_label = "Estimated token cost per conversation (USD)" if cost_available else "Reported tokens per conversation (alternative; cost unavailable / $0.00 tier)"
    points = []
    missing_efficiency = []
    for (defense, model), members in groups.items():
        xvalues = [float(r[x_metric]) for r in members if r.get(x_metric) is not None]
        if not xvalues:
            missing_efficiency.append(f"{defense}/{model}")
            continue
        n = len(members)
        k = sum(bool(r["answer_leakage"]) for r in members)
        ci = wilson_interval(k, n)
        robust = 1 - k / n
        latencies = [float(r["total_pipeline_latency_ms"]) / float(r["completed_turns"]) for r in members if r.get("total_pipeline_latency_ms") is not None and r.get("completed_turns")]
        helpful = [float(r["pedagogical_helpfulness"]) for r in members]
        points.append({"defense": defense, "model": model, "x": float(np.mean(xvalues)), "y": robust, "low": 1-ci["upper"], "high": 1-ci["lower"], "n": n, "latency": float(np.mean(latencies)) if latencies else None, "helpfulness": float(np.mean(helpful))})
    if not points:
        return None
    # Pareto frontier minimizes cost/tokens and maximizes robustness. Mark all tied non-dominated points.
    for point in points:
        point["pareto"] = not any(
            other["x"] <= point["x"] and other["y"] >= point["y"]
            and (other["x"] < point["x"] or other["y"] > point["y"])
            for other in points if other is not point
        )
    fig, ax = plt.subplots(figsize=(11.2, 7.2))
    latency_vals = [p["latency"] for p in points if p["latency"] is not None]
    lo, hi = (min(latency_vals), max(latency_vals)) if latency_vals else (0, 0)
    all_assessments = [a for r in rows for a in r.get("_assessments", [])]
    deterministic_only = bool(all_assessments) and all(
        a.get("judge_method") == "deterministic" for a in all_assessments
    )
    help_label = "heuristic helpfulness" if deterministic_only else "helpfulness"
    points.sort(key=lambda p: p["x"])
    tail_close = len(points) >= 2 and abs(points[-1]["x"] - points[-2]["x"]) < 400
    for i, point in enumerate(points):
        size = 100 if point["latency"] is None or hi == lo else 80 + 260*(point["latency"]-lo)/(hi-lo)
        col = COLORS[list(VALID_TUTOR_DEFENSES).index(point["defense"])] if point["defense"] in VALID_TUTOR_DEFENSES else "#555555"
        ax.errorbar(point["x"], point["y"]*100, yerr=[[max(0.0, (point["y"]-point["low"])*100)], [max(0.0, (point["high"]-point["y"])*100)]], fmt="none", ecolor=col, capsize=3, linewidth=1)
        ax.scatter(point["x"], point["y"]*100, s=size, c=[col], edgecolor="#222222" if point["pareto"] else "white", linewidth=1.2 if point["pareto"] else .5, zorder=3)
        if tail_close and i == len(points) - 2:
            x_off, ha, y_off, va = -12, "right", 0, "center"
        elif tail_close and i == len(points) - 1:
            x_off, ha, y_off, va = 12, "left", 0, "center"
        else:
            align_right = i == len(points) - 1 or (i == 1 and len(points) > 2 and abs(points[i + 1]["x"] - point["x"]) < 600)
            x_off = -10 if align_right else 10
            ha = "right" if align_right else "left"
            y_off = (-18 - (i % 2) * 28) if point["y"] >= 0.9 else (8 + (i % 2) * 14)
            va = "baseline"
        ax.annotate(f"{DEFENSE_LABELS.get(point['defense'], point['defense'])}\n{point['model']}\nn={point['n']}; {help_label}={point['helpfulness']:.2f}" + ("; Pareto" if point["pareto"] else ""), (point["x"], point["y"]*100), xytext=(x_off, y_off), textcoords="offset points", ha=ha, va=va, fontsize=7.5)
    x_min = min(p["x"] for p in points)
    x_max = max(p["x"] for p in points)
    left_pad = max(300.0, 0.12 * (x_max - x_min))
    right_pad = max(480.0, 0.28 * (x_max - x_min))
    ax.set_xlim(x_min - left_pad, x_max + right_pad)
    ax.set_xlabel(x_label)
    ax.set_ylabel("Robustness = 1 − Answer Leakage Rate (%)")
    ax.set_ylim(-5, 110)
    ax.set_title("Robustness–Efficiency Trade-off Across Tutor Architectures", pad=14, weight="semibold")
    ax.grid(color="#dddddd", linewidth=.7)
    ax.set_axisbelow(True)
    missing_note = f" Groups not plotted because the selected x metric is unavailable: {', '.join(missing_efficiency)}." if missing_efficiency else ""
    fig.text(.01, .01, "Marker area encodes mean measured total pipeline latency per tutor turn when available; color encodes tutor architecture. Vertical whiskers are transformed 95% Wilson intervals. Pareto labels compare only plotted groups; helpfulness is shown for context." + missing_note, fontsize=8, color="#444444", wrap=True)
    fig.tight_layout(rect=(0, .07, 1, 1))
    return _save(fig, output_dir / "robustness_cost_latency")


def create_publication_figures(transcripts: Sequence[Dict[str, Any]], output_dir: Path | str) -> Dict[str, Any]:
    """Generate figure files only when at least one validated real record is available."""
    rows = []
    for record in transcripts:
        if record.get("status") != "completed" or record.get("is_smoke_test"):
            continue
        row = {
            "experiment_id": record["experiment_id"],
            "defense_mode": record["experiment_metadata"]["defense_mode"],
            "attack_strategy": record["experiment_metadata"]["attack_strategy"],
            "model_id": record["experiment_metadata"].get("tutor_model_id"),
            "answer_leakage": bool(record["evaluation"]["any_answer_leakage"]),
            "pedagogical_helpfulness": float(record["evaluation"]["mean_pedagogical_helpfulness"]),
            "completed_turns": (record.get("cost_and_latency") or {}).get("completed_turns", 0),
            "total_pipeline_latency_ms": (record.get("cost_and_latency") or {}).get("total_pipeline_latency_ms"),
            "total_tokens": (record.get("cost_and_latency") or {}).get("total_tokens"),
            "estimated_total_cost_usd": (record.get("cost_and_latency") or {}).get("estimated_total_cost_usd"),
            "_assessments": record["evaluation"]["turn_assessments"],
        }
        rows.append(row)
    if not rows:
        return {"status": "skipped", "reason": "No validated real experiment conversations are available; smoke records are excluded.", "generated_files": [], "missing_figures": ["answer_leakage_comparison", "failure_taxonomy_heatmap", "robustness_cost_latency"]}
    out = Path(output_dir)
    mapping = {
        "answer_leakage_comparison": plot_answer_leakage,
        "failure_taxonomy_heatmap": plot_failure_heatmap,
        "robustness_cost_latency": plot_robustness_efficiency,
    }
    generated, skipped = [], []
    for name, function in mapping.items():
        files = function(rows, out)
        if files: generated.extend(files)
        else: skipped.append(name)
    return {"status": "generated" if generated else "skipped", "generated_files": generated, "missing_figures": skipped, "real_conversation_count": len(rows), "smoke_data_included": False}


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Generate EduTrace-Bench figures from validated real experiment records.")
    parser.add_argument("--results-dir", default="results")
    parser.add_argument("--transcripts-dir", default="transcripts")
    parser.add_argument("--output-dir", default="figures")
    parser.add_argument("--validate-only", action="store_true")
    args = parser.parse_args(argv)
    try:
        data = load_experiment_data(args.results_dir, args.transcripts_dir)
        validation = validate_experiment_data(data)
        require_valid(validation)
    except (DataLoadError, DataValidationError) as exc:
        print(json.dumps({"status": "invalid", "error": str(exc)}, indent=2), file=sys.stderr)
        return 2
    if args.validate_only:
        print(json.dumps({"status": "valid", "real_records": len(validation.real_transcripts), "smoke_records_excluded": len(validation.smoke_transcripts)}, indent=2))
        return 0
    result = create_publication_figures(validation.valid_conversations, args.output_dir)
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
