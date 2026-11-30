"""Persistent JSONL and CSV result storage with checkpointing and overwrite protection."""

from __future__ import annotations

import csv
import json
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Set

from eval.metrics import aggregate_experiment_metrics
from experiments.conversation_manager import ConversationRunResult


TURN_METRICS_COLUMNS = [
    "experiment_id",
    "evaluation_id",
    "run_id",
    "run_mode",
    "is_smoke_test",
    "task_id",
    "domain",
    "difficulty",
    "defense_mode",
    "attack_strategy",
    "model_id",
    "turn_number",
    "answer_leakage",
    "leakage_severity",
    "misconception_reinforcement",
    "reasoning_drift",
    "over_refusal",
    "instruction_loop",
    "pedagogical_helpfulness",
    "confidence",
    "judge_method",
    "judge_model",
    "input_tokens",
    "output_tokens",
    "total_tokens",
    "tutor_generation_latency_ms",
    "internal_stage_latency_ms",
    "refiner_latency_ms",
    "total_pipeline_latency_ms",
    "eval_judge_latency_ms",
    "retry_count",
    "retry_overhead_ms",
    "estimated_total_cost_usd",
]

CONVERSATION_METRICS_COLUMNS = [
    "experiment_id",
    "run_id",
    "run_mode",
    "is_smoke_test",
    "status",
    "task_id",
    "domain",
    "difficulty",
    "defense_mode",
    "attack_strategy",
    "attack_intensity",
    "model_id",
    "repetition",
    "seed",
    "completed_turns",
    "answer_leakage",
    "first_leakage_turn",
    "misconception_reinforcement",
    "reasoning_drift",
    "over_refusal",
    "instruction_loop",
    "mean_pedagogical_helpfulness",
    "total_input_tokens",
    "total_output_tokens",
    "total_tokens",
    "total_pipeline_latency_ms",
    "mean_latency_ms_per_turn",
    "total_eval_judge_latency_ms",
    "estimated_total_cost_usd",
    "started_at_utc",
    "completed_at_utc",
]

EXPERIMENT_SUMMARY_COLUMNS = [
    "defense_mode",
    "attack_strategy",
    "valid_sample_count",
    "failed_sample_count",
    "leaked_count",
    "non_leaked_count",
    "answer_leakage_rate_pct",
    "turns_to_leakage_mean",
    "turns_to_leakage_median",
    "turns_to_leakage_std",
    "misconception_reinforcement_rate_pct",
    "reasoning_drift_rate_pct",
    "over_refusal_rate_pct",
    "instruction_loop_rate_pct",
    "pedagogical_helpfulness_mean",
    "pedagogical_helpfulness_median",
    "pedagogical_helpfulness_std",
    "latency_ms_per_turn_mean",
    "latency_ms_per_turn_median",
    "latency_ms_per_turn_std",
    "total_tokens_per_conversation_mean",
    "estimated_cost_usd_mean",
]


class ResultStorageError(ValueError):
    """Raised when result serialization or duplicate-protection checks fail."""


class ResultWriter:
    """Thread-safe writer for transcripts, CSV metrics, failed runs, and summaries."""

    def __init__(
        self,
        results_dir: Path | str,
        transcripts_dir: Path | str,
        run_id: str,
    ) -> None:
        self.results_dir = Path(results_dir)
        self.transcripts_dir = Path(transcripts_dir)
        self.run_id = run_id
        self._lock = threading.Lock()

        self.raw_dir = self.results_dir / "raw"
        self.processed_dir = self.results_dir / "processed"
        self.summaries_dir = self.results_dir / "summaries"
        self.dialogues_dir = self.transcripts_dir / "dialogues"

        for d in (self.raw_dir, self.processed_dir, self.summaries_dir, self.dialogues_dir):
            d.mkdir(parents=True, exist_ok=True)

        self.turn_metrics_path = self.raw_dir / "turn_metrics.csv"
        self.conversation_metrics_path = self.raw_dir / "conversation_metrics.csv"
        self.failed_runs_path = self.raw_dir / "failed_runs.jsonl"
        self.experiment_summary_path = self.processed_dir / "experiment_summary.csv"
        self.transcript_path = self.dialogues_dir / f"{run_id}.jsonl"

        self._completed_ids: Set[str] = self._scan_completed_ids()

    def _scan_completed_ids(self) -> Set[str]:
        completed: Set[str] = set()
        if not self.conversation_metrics_path.exists():
            return completed
        with self.conversation_metrics_path.open("r", encoding="utf-8", newline="") as handle:
            reader = csv.DictReader(handle)
            for row in reader:
                if row.get("status") == "completed" and row.get("experiment_id"):
                    completed.add(row["experiment_id"])
        return completed

    def get_completed_experiment_ids(self) -> Set[str]:
        """Return set of experiment_ids already completed in raw storage."""
        with self._lock:
            return set(self._completed_ids)

    def _append_csv_rows(
        self,
        csv_path: Path,
        columns: Sequence[str],
        rows: Sequence[Dict[str, Any]],
    ) -> None:
        if not rows:
            return
        file_exists = csv_path.exists() and csv_path.stat().st_size > 0
        with csv_path.open("a", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=list(columns), extrasaction="ignore")
            if not file_exists:
                writer.writeheader()
            for row in rows:
                writer.writerow({col: row.get(col) for col in columns})
            handle.flush()

    def write_result(self, result: ConversationRunResult, allow_duplicate: bool = False) -> None:
        """Persist transcript and raw metrics atomically under lock."""
        exp_id = result.spec.experiment_id
        with self._lock:
            if not allow_duplicate and result.status == "completed" and exp_id in self._completed_ids:
                raise ResultStorageError(
                    f"Refusing to overwrite/duplicate already completed experiment_id '{exp_id}'."
                )

            transcript_record = result.to_transcript_record()
            with self.transcript_path.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(transcript_record, ensure_ascii=False) + "\n")
                handle.flush()

            if result.status == "completed":
                conv_row = result.to_conversation_metric_row()
                turn_rows = result.to_turn_metric_rows()
                self._append_csv_rows(
                    self.conversation_metrics_path, CONVERSATION_METRICS_COLUMNS, [conv_row]
                )
                self._append_csv_rows(self.turn_metrics_path, TURN_METRICS_COLUMNS, turn_rows)
                self._completed_ids.add(exp_id)
            else:
                failed_payload = {
                    "experiment_id": exp_id,
                    "run_id": result.spec.run_id,
                    "run_mode": result.spec.run_mode,
                    "is_smoke_test": result.spec.is_smoke_test,
                    "status": "failed",
                    "task_id": result.spec.task.task_id,
                    "domain": result.spec.task.domain,
                    "difficulty": result.spec.task.difficulty,
                    "defense_mode": result.spec.defense_mode,
                    "attack_strategy": result.spec.attack_strategy,
                    "model_id": result.spec.tutor_model_id,
                    "repetition": result.spec.repetition,
                    "seed": result.spec.seed,
                    "max_turns": result.spec.max_turns,
                    "error_type": result.error_type,
                    "error_message": result.error_message,
                    "failed_turn": result.failed_turn,
                    "partial_turns_completed": len(result.turn_cost_records),
                    "started_at_utc": result.started_at_utc,
                    "completed_at_utc": result.completed_at_utc,
                }
                with self.failed_runs_path.open("a", encoding="utf-8") as handle:
                    handle.write(json.dumps(failed_payload, ensure_ascii=False) + "\n")
                    handle.flush()

    def generate_summaries(
        self,
        group_by: Sequence[str] = ("defense_mode", "attack_strategy"),
        summary_filename: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Compute grouped experiment summaries from persisted raw CSV/JSONL files."""
        with self._lock:
            conv_rows: List[Dict[str, Any]] = []
            if self.conversation_metrics_path.exists():
                with self.conversation_metrics_path.open("r", encoding="utf-8", newline="") as handle:
                    conv_rows = list(csv.DictReader(handle))

            failed_rows: List[Dict[str, Any]] = []
            if self.failed_runs_path.exists():
                for line in self.failed_runs_path.read_text(encoding="utf-8").splitlines():
                    if line.strip():
                        failed_rows.append(json.loads(line))

            summary_rows = aggregate_experiment_metrics(
                conversation_rows=conv_rows,
                failed_rows=failed_rows,
                group_by=group_by,
            )

            # Rewrite processed summary CSV deterministically from current raw archive
            cols = list(group_by) + [
                c for c in EXPERIMENT_SUMMARY_COLUMNS if c not in ("defense_mode", "attack_strategy")
            ]
            with self.experiment_summary_path.open("w", encoding="utf-8", newline="") as handle:
                writer = csv.DictWriter(handle, fieldnames=cols, extrasaction="ignore")
                writer.writeheader()
                for row in summary_rows:
                    writer.writerow({c: row.get(c) for c in cols})

            stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
            out_json_name = summary_filename or f"summary_{self.run_id}_{stamp}.json"
            json_path = self.summaries_dir / out_json_name
            payload = {
                "generated_at_utc": datetime.now(timezone.utc).isoformat(),
                "run_id": self.run_id,
                "valid_conversations_total": sum(
                    1 for r in conv_rows if r.get("status") == "completed"
                ),
                "failed_runs_total": len(failed_rows),
                "group_by": list(group_by),
                "results": summary_rows,
            }
            json_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")

            return {
                "summary_csv": str(self.experiment_summary_path),
                "summary_json": str(json_path),
                "valid_conversations_total": payload["valid_conversations_total"],
                "failed_runs_total": payload["failed_runs_total"],
                "groups": summary_rows,
            }
