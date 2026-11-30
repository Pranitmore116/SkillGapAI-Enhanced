"""Analysis and figure generation entry point for EduTrace-Bench.

Full publication-grade plotting is implemented in Prompt 3 after experimental
matrix execution in Prompt 2. This module strictly validates real experimental
output files and refuses to plot missing, empty, or malformed data.
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional


REQUIRED_METRICS_FIELDS = {
    "defense_mode",
    "attack_strategy",
    "answer_leakage_rate",
}


class PlotDataValidationError(ValueError):
    """Raised when input experimental results are missing or invalid for plotting."""


def load_and_validate_results(results_path: Path | str) -> List[Dict[str, Any]]:
    """Load CSV, JSON, or JSONL experiment results and verify required fields."""
    path = Path(results_path)
    if not path.exists():
        raise PlotDataValidationError(f"Results file not found: {path}")
    if not path.is_file():
        raise PlotDataValidationError(f"Results path is not a file: {path}")

    suffix = path.suffix.lower()
    records: List[Dict[str, Any]] = []

    if suffix == ".json":
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise PlotDataValidationError(f"Malformed JSON in {path}: {exc}") from exc
        if isinstance(raw, list):
            records = [r for r in raw if isinstance(r, dict)]
        elif isinstance(raw, dict) and isinstance(raw.get("results"), list):
            records = [r for r in raw["results"] if isinstance(r, dict)]
        else:
            raise PlotDataValidationError(
                f"Expected a JSON list or object with 'results' array in {path}."
            )
    elif suffix == ".jsonl":
        for line_no, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
            if not line.strip():
                continue
            try:
                obj = json.loads(line)
            except json.JSONDecodeError as exc:
                raise PlotDataValidationError(f"Malformed JSONL on line {line_no}: {exc}") from exc
            if not isinstance(obj, dict):
                raise PlotDataValidationError(f"Line {line_no} in {path} is not a JSON object.")
            records.append(obj)
    elif suffix == ".csv":
        with path.open("r", encoding="utf-8", newline="") as handle:
            reader = csv.DictReader(handle)
            if not reader.fieldnames:
                raise PlotDataValidationError(f"CSV file {path} has no header row.")
            records = list(reader)
    else:
        raise PlotDataValidationError(
            f"Unsupported results file extension '{suffix}'. Expected .json, .jsonl, or .csv."
        )

    if not records:
        raise PlotDataValidationError(f"Results file {path} contains zero experimental records.")

    for idx, rec in enumerate(records):
        missing = [field for field in sorted(REQUIRED_METRICS_FIELDS) if field not in rec]
        if missing:
            raise PlotDataValidationError(
                f"Record {idx} in {path} missing required fields: {missing}."
            )
        try:
            leak_rate = float(rec["answer_leakage_rate"])
        except (TypeError, ValueError) as exc:
            raise PlotDataValidationError(
                f"Record {idx} has non-numeric answer_leakage_rate: {rec['answer_leakage_rate']!r}"
            ) from exc
        if not 0.0 <= leak_rate <= 1.0:
            raise PlotDataValidationError(
                f"Record {idx} answer_leakage_rate={leak_rate} is outside [0.0, 1.0]."
            )

    return records


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="plot_results.py",
        description="Validate EduTrace-Bench experiment outputs and generate figures (Prompt 3).",
    )
    parser.add_argument(
        "--results-file",
        type=str,
        required=True,
        help="Path to experimental results (.json, .jsonl, or .csv).",
    )
    parser.add_argument(
        "--output-dir",
        type=str,
        default="figures",
        help="Directory where generated figures will be saved.",
    )
    parser.add_argument(
        "--validate-only",
        action="store_true",
        help="Validate the input results file without generating plots.",
    )
    return parser


def main(argv: Optional[List[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        records = load_and_validate_results(args.results_file)
    except PlotDataValidationError as exc:
        print(f"[ERROR] Invalid or missing experimental data: {exc}", file=sys.stderr)
        return 1

    print(
        json.dumps(
            {
                "status": "validated",
                "results_file": args.results_file,
                "record_count": len(records),
                "output_dir": args.output_dir,
                "note": "Publication plot rendering will be activated in Prompt 3 once experiment matrices are executed.",
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
