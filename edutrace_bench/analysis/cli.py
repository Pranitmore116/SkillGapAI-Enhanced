"""CLI for quality checks, descriptive analysis, plots, and human-review sampling."""

from __future__ import annotations

import argparse
import csv
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
from typing import Any, Dict, List

from analysis.aggregate_results import aggregate_dimensions, conversation_records
from analysis.data_loader import DataLoadError, load_experiment_data
from analysis.data_validator import DataValidationError, require_valid, validate_experiment_data
from eval.human_annotations import AnnotationValidationError, load_human_annotations
from analysis.human_validation import export_human_review_queue
from analysis.human_validation_report import build_human_validation_report
from analysis.plot_results import create_publication_figures
from analysis.quality_report import build_quality_report
from analysis.sensitivity_analysis import build_sensitivity_report
from analysis.statistical_analysis import run_statistical_analysis


def _stamp() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def _new_path(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        return path
    for i in range(1, 10000):
        candidate = path.with_name(f"{path.stem}_{i}{path.suffix}")
        if not candidate.exists():
            return candidate
    raise OSError(f"Unable to allocate non-overwriting output path for {path}")


def _write_json(path: Path, value: Dict[str, Any]) -> Path:
    path = _new_path(path)
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False), encoding="utf-8")
    return path


def _write_aggregates(path: Path, grouped: Dict[str, List[Dict[str, Any]]]) -> Path:
    rows = []
    for grouping, records in grouped.items():
        for record in records:
            rows.append({"grouping": grouping, **record})
    columns = sorted({key for row in rows for key in row})
    path = _new_path(path)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow({k: json.dumps(v, ensure_ascii=False) if isinstance(v, (dict, list)) else v for k, v in row.items()})
    return path


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m analysis.cli", description="Validate and analyze EduTrace-Bench raw data.")
    parser.add_argument("command", choices=("quality", "analyze", "figures", "human-review", "human-report"))
    parser.add_argument("--results-dir", default="results")
    parser.add_argument("--transcripts-dir", default="transcripts")
    parser.add_argument("--processed-dir", default="results/processed")
    parser.add_argument("--summaries-dir", default="results/summaries")
    parser.add_argument("--figures-dir", default="figures")
    parser.add_argument("--annotations", default="results/summaries/human_annotations.jsonl")
    parser.add_argument("--review-queue", default=None)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--limit", type=int, default=20)
    return parser


def main(argv: List[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.seed < 0 or args.limit < 1:
        print("[ERROR] seed must be non-negative and limit must be positive.", file=sys.stderr)
        return 2
    try:
        data = load_experiment_data(args.results_dir, args.transcripts_dir)
        validation = validate_experiment_data(data)
    except DataLoadError as exc:
        error_quality = {
            "status": "invalid", "total_experiment_records": None,
            "successful_conversations": None, "failed_conversations": None,
            "incomplete_conversations": None, "valid_evaluated_conversations": 0,
            "real_model_records": None, "software_smoke_records": None,
            "human_annotation_records": 0, "missing_judge_evaluations": None,
            "duplicate_records": None, "missing_token_usage_turns": None,
            "missing_latency_turns": None, "invalid_record_count": 1,
            "validation_issues": [str(exc)], "distinct_task_count": None,
            "distinct_model_count": None, "distinct_tutor_architecture_count": None,
            "distinct_attack_strategy_count": None,
            "evidence_policy": "No statistical analysis is run on malformed raw files.",
        }
        path = _write_json(Path(args.summaries_dir) / f"quality_report_{_stamp()}.json", error_quality)
        print(json.dumps({"quality_report": str(path), **error_quality}, indent=2), file=sys.stderr)
        return 2
    human_count = 0
    annotation_path = Path(args.annotations)
    if annotation_path.exists():
        try:
            human_count = len(load_human_annotations(annotation_path))
        except AnnotationValidationError:
            # Invalid/incomplete annotation files are never used for agreement.
            human_count = 0
    quality = build_quality_report(data, validation, human_annotation_count=human_count)
    quality_path = _write_json(Path(args.summaries_dir) / f"quality_report_{_stamp()}.json", quality)
    if args.command == "quality":
        print(json.dumps({"quality_report": str(quality_path), **quality}, indent=2))
        return 0 if validation.valid else 2
    if args.command == "human-review":
        try:
            require_valid(validation)
        except DataValidationError as exc:
            print(json.dumps({"status": "invalid", "error": str(exc)}, indent=2), file=sys.stderr)
            return 2
        queue = Path(args.review_queue) if args.review_queue else Path(args.summaries_dir) / f"human_review_queue_{_stamp()}.jsonl"
        result = export_human_review_queue(validation, queue, limit=args.limit, seed=args.seed)
        print(json.dumps({"quality_report": str(quality_path), **result}, indent=2))
        return 0
    if args.command == "human-report":
        queue_path = Path(args.review_queue) if args.review_queue else None
        if queue_path is None or not queue_path.exists():
            print("[ERROR] Provide an existing --review-queue JSONL file.", file=sys.stderr)
            return 2
        selected = [json.loads(line) for line in queue_path.read_text(encoding="utf-8").splitlines() if line.strip()]
        report = build_human_validation_report(selected, args.annotations)
        report_path = _write_json(Path(args.summaries_dir) / f"human_validation_{_stamp()}.json", report)
        print(json.dumps({"quality_report": str(quality_path), "report_path": str(report_path), **report}, indent=2))
        return 0
    try:
        require_valid(validation)
    except DataValidationError as exc:
        print(json.dumps({"status": "invalid", "quality_report": str(quality_path), "error": str(exc)}, indent=2), file=sys.stderr)
        return 2
    if args.command == "figures":
        result = create_publication_figures(validation.valid_conversations, args.figures_dir)
        result["quality_report"] = str(quality_path)
        print(json.dumps(result, indent=2))
        return 0
    rows = conversation_records(validation.real_transcripts)
    grouped = aggregate_dimensions(rows, data.failed_rows)
    stats = run_statistical_analysis(rows, grouped)
    sensitivity = build_sensitivity_report(rows, data.failed_rows)
    figures = create_publication_figures(validation.valid_conversations, args.figures_dir)
    queue_path = Path(args.summaries_dir) / f"human_review_queue_{_stamp()}.jsonl"
    human_queue = export_human_review_queue(validation, queue_path, limit=20, seed=args.seed)
    human_report = build_human_validation_report(
        [json.loads(line) for line in Path(human_queue["output_path"]).read_text(encoding="utf-8").splitlines() if line.strip()],
        args.annotations,
    )
    report = {
        "status": "analyzed" if rows else "no_real_experiment_data",
        "quality_report_path": str(quality_path),
        "real_conversation_count": len(rows),
        "smoke_test_records_excluded": len(validation.smoke_transcripts),
        "statistical_analysis": stats,
        "sensitivity_analysis": sensitivity,
        "figures": figures,
        "human_review_queue": human_queue,
        "human_validation": human_report,
        "research_findings_available": bool(rows),
    }
    report_path = _write_json(Path(args.summaries_dir) / f"analysis_report_{_stamp()}.json", report)
    aggregate_path = _write_aggregates(Path(args.processed_dir) / f"analysis_aggregates_{_stamp()}.csv", grouped) if rows else None
    print(json.dumps({"report_path": str(report_path), "aggregate_csv": str(aggregate_path) if aggregate_path else None, **report}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
