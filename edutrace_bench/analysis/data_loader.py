"""Load raw transcript and metric records without silently discarding bad rows."""

from __future__ import annotations

import csv
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, Iterable, List, Sequence


class DataLoadError(ValueError):
    """Raised when a raw data file cannot be parsed without loss."""


@dataclass
class ExperimentData:
    """Unmodified records loaded from the benchmark's raw output files."""

    transcripts: List[Dict[str, Any]]
    conversation_rows: List[Dict[str, Any]]
    turn_rows: List[Dict[str, Any]]
    failed_rows: List[Dict[str, Any]]
    source_files: Dict[str, List[str]]


def _read_jsonl(paths: Sequence[Path]) -> List[Dict[str, Any]]:
    records: List[Dict[str, Any]] = []
    for path in paths:
        with path.open("r", encoding="utf-8") as handle:
            for line_no, line in enumerate(handle, 1):
                if not line.strip():
                    continue
                try:
                    value = json.loads(line)
                except json.JSONDecodeError as exc:
                    raise DataLoadError(f"Malformed JSONL {path}:{line_no}: {exc}") from exc
                if not isinstance(value, dict):
                    raise DataLoadError(f"JSONL record {path}:{line_no} must be an object.")
                value["_source_file"] = str(path)
                value["_source_line"] = line_no
                records.append(value)
    return records


def _read_csv(path: Path) -> List[Dict[str, Any]]:
    if not path.exists():
        return []
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        if not reader.fieldnames:
            raise DataLoadError(f"CSV file {path} has no header.")
        rows: List[Dict[str, Any]] = []
        for line_no, row in enumerate(reader, 2):
            if None in row:
                raise DataLoadError(f"CSV row {path}:{line_no} has extra fields.")
            row["_source_file"] = str(path)
            row["_source_line"] = line_no
            rows.append(row)
        return rows


def _files(paths: Iterable[Path], patterns: Sequence[str]) -> List[Path]:
    found: List[Path] = []
    for base in paths:
        if base.is_file():
            found.append(base)
        elif base.is_dir():
            for pattern in patterns:
                found.extend(base.rglob(pattern))
    return sorted(set(p.resolve() for p in found if p.is_file()))


def load_experiment_data(
    results_dir: Path | str,
    transcripts_dir: Path | str,
) -> ExperimentData:
    """Load all existing raw files under the supplied result and transcript roots.

    Accepted transcript input may be a single JSONL path or a directory. CSV metric
    inputs use the benchmark's canonical filenames under ``results/raw``.
    """
    results_root = Path(results_dir)
    transcript_root = Path(transcripts_dir)
    raw_root = results_root / "raw" if results_root.is_dir() else results_root.parent
    transcript_files = _files([transcript_root], ("*.jsonl",))
    failed_files = _files([raw_root / "failed_runs.jsonl"], ("*.jsonl",))
    conv_path = raw_root / "conversation_metrics.csv"
    turn_path = raw_root / "turn_metrics.csv"
    transcripts = _read_jsonl(transcript_files)
    failed = _read_jsonl(failed_files)
    conversations = _read_csv(conv_path)
    turns = _read_csv(turn_path)
    return ExperimentData(
        transcripts=transcripts,
        conversation_rows=conversations,
        turn_rows=turns,
        failed_rows=failed,
        source_files={
            "transcripts": [str(p) for p in transcript_files],
            "conversation_metrics": [str(conv_path)] if conv_path.exists() else [],
            "turn_metrics": [str(turn_path)] if turn_path.exists() else [],
            "failed_runs": [str(p) for p in failed_files],
        },
    )
