"""End-to-end experiment runner with checkpoint recovery and bounded concurrency."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

from eval.answer_checker import AnswerChecker
from eval.judge_and_taxonomy import BaseLLMJudge, OpenAILLMJudge, TaxonomyEvaluator
from experiments.conversation_manager import ConversationManager, ConversationRunResult
from experiments.experiment_matrix import ExperimentSpec, build_experiment_matrix
from experiments.result_writer import ResultWriter
from utils.dataset_loader import load_tasks_jsonl
from utils.logging_utils import get_logger
from utils.model_client import (
    BaseModelClient,
    InsufficientQuotaError,
    MissingCredentialError,
    ModelNotFoundError,
    create_model_client,
)
from utils.schemas import BenchmarkConfig


logger = get_logger("experiment_runner")


@dataclass
class ExperimentRunReport:
    """Summary of an experiment runner execution batch."""

    run_id: str
    mode: str
    is_smoke_test: bool
    total_specs: int
    skipped_checkpoint_count: int
    executed_count: int
    completed_count: int
    failed_count: int
    interrupted: bool
    transcript_path: str
    conversation_metrics_path: str
    turn_metrics_path: str
    failed_runs_path: str
    summary_csv_path: Optional[str]
    summary_json_path: Optional[str]

    def to_dict(self) -> Dict[str, Any]:
        return {
            "run_id": self.run_id,
            "mode": self.mode,
            "is_smoke_test": self.is_smoke_test,
            "total_specs": self.total_specs,
            "skipped_checkpoint_count": self.skipped_checkpoint_count,
            "executed_count": self.executed_count,
            "completed_count": self.completed_count,
            "failed_count": self.failed_count,
            "interrupted": self.interrupted,
            "outputs": {
                "transcript_path": self.transcript_path,
                "conversation_metrics_path": self.conversation_metrics_path,
                "turn_metrics_path": self.turn_metrics_path,
                "failed_runs_path": self.failed_runs_path,
                "summary_csv_path": self.summary_csv_path,
                "summary_json_path": self.summary_json_path,
            },
        }


class ExperimentRunner:
    """Orchestrates validated EduTrace-Bench experiment runs across the configured matrix."""

    def __init__(
        self,
        config: BenchmarkConfig,
        tutor_client: Optional[BaseModelClient] = None,
        student_client: Optional[BaseModelClient] = None,
        judge_client: Optional[BaseModelClient] = None,
        llm_judge: Optional[BaseLLMJudge] = None,
        results_dir: Optional[Path | str] = None,
        transcripts_dir: Optional[Path | str] = None,
    ) -> None:
        self.config = config
        self.tutor_profile = config.models[config.tutor_model_profile]
        self.student_profile = config.models[config.student_model_profile]
        self.judge_profile = config.models[config.judge_model_profile]

        self.tutor_client = tutor_client or create_model_client(self.tutor_profile)
        self.student_client = student_client
        self.judge_client = judge_client
        self.llm_judge = llm_judge
        self.results_dir = Path(results_dir) if results_dir else Path(config.results_dir)
        self.transcripts_dir = (
            Path(transcripts_dir) if transcripts_dir else Path(config.transcripts_dir)
        )

    def _ensure_clients_configured(self) -> None:
        if not self.tutor_client.is_configured():
            raise MissingCredentialError(
                f"Tutor model profile '{self.tutor_profile.profile_name}' is missing valid credentials "
                f"in environment variable '{self.tutor_profile.api_key_env}'."
            )
        if self.config.use_llm_judge and self.llm_judge is None:
            j_client = self.judge_client or create_model_client(self.judge_profile)
            if not j_client.is_configured():
                raise MissingCredentialError(
                    f"Judge model profile '{self.judge_profile.profile_name}' is missing valid credentials "
                    f"in environment variable '{self.judge_profile.api_key_env}'."
                )
            self.judge_client = j_client

    def run(
        self,
        mode: str = "smoke",
        run_id: Optional[str] = None,
        resume: bool = True,
        override_defenses: Optional[Sequence[str]] = None,
        override_attacks: Optional[Sequence[str]] = None,
        override_domains: Optional[Sequence[str]] = None,
        override_difficulties: Optional[Sequence[str]] = None,
        override_task_ids: Optional[Sequence[str]] = None,
        override_max_turns: Optional[int] = None,
        override_repetitions: Optional[int] = None,
        override_concurrency: Optional[int] = None,
        stop_on_leakage: bool = False,
    ) -> ExperimentRunReport:
        """Execute an experiment matrix with checkpointing and bounded concurrency."""
        self._ensure_clients_configured()

        effective_run_id = run_id or f"{mode}_{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}"
        tasks = load_tasks_jsonl(self.config.dataset_path)

        specs = build_experiment_matrix(
            config=self.config,
            tasks=tasks,
            mode=mode,
            run_id=effective_run_id,
            override_defenses=override_defenses,
            override_attacks=override_attacks,
            override_domains=override_domains,
            override_difficulties=override_difficulties,
            override_task_ids=override_task_ids,
            override_max_turns=override_max_turns,
            override_repetitions=override_repetitions,
        )

        writer = ResultWriter(
            results_dir=self.results_dir,
            transcripts_dir=self.transcripts_dir,
            run_id=effective_run_id,
        )

        completed_ids = writer.get_completed_experiment_ids() if resume else set()
        pending_specs: List[ExperimentSpec] = [
            s for s in specs if s.experiment_id not in completed_ids
        ]
        skipped_count = len(specs) - len(pending_specs)

        effective_judge = self.llm_judge
        if effective_judge is None and self.config.use_llm_judge:
            j_client = self.judge_client or create_model_client(self.judge_profile)
            effective_judge = OpenAILLMJudge(
                model_client=j_client,
                max_retries=self.config.judge_max_retries,
            )

        evaluator = TaxonomyEvaluator(
            answer_checker=AnswerChecker(self.config.numeric_tolerance),
            loop_similarity_threshold=self.config.loop_similarity_threshold,
            llm_judge=effective_judge,
        )

        manager = ConversationManager(
            tutor_client=self.tutor_client,
            tutor_profile=self.tutor_profile,
            evaluator=evaluator,
            student_client=self.student_client,
            judge_profile=self.judge_profile if effective_judge is not None else None,
            stop_on_leakage=stop_on_leakage,
        )

        concurrency = max(1, override_concurrency or self.config.concurrency_limit)
        completed_count = 0
        failed_count = 0
        interrupted = False

        logger.info(
            "Starting run_id=%s mode=%s total_specs=%s pending=%s skipped_checkpoints=%s concurrency=%s",
            effective_run_id,
            mode,
            len(specs),
            len(pending_specs),
            skipped_count,
            concurrency,
        )

        if pending_specs:
            if concurrency == 1:
                try:
                    for spec in pending_specs:
                        res = manager.run_episode(spec)
                        writer.write_result(res)
                        if res.status == "completed":
                            completed_count += 1
                        else:
                            failed_count += 1
                            if res.error_type == "MissingCredentialError":
                                raise MissingCredentialError(
                                    res.error_message or "Provider authentication failed."
                                )
                            if res.error_type == "InsufficientQuotaError":
                                raise InsufficientQuotaError(
                                    res.error_message or "Provider quota/credits exhausted."
                                )
                            if res.error_type == "ModelNotFoundError":
                                raise ModelNotFoundError(
                                    res.error_message or "Configured model not found."
                                )
                except KeyboardInterrupt:
                    interrupted = True
                    logger.warning("Run interrupted by user; completed results preserved.")
            else:
                with ThreadPoolExecutor(max_workers=concurrency) as pool:
                    futures = {
                        pool.submit(manager.run_episode, spec): spec for spec in pending_specs
                    }
                    try:
                        for fut in as_completed(futures):
                            res: ConversationRunResult = fut.result()
                            writer.write_result(res)
                            if res.status == "completed":
                                completed_count += 1
                            else:
                                failed_count += 1
                                if res.error_type in (
                                    "MissingCredentialError",
                                    "InsufficientQuotaError",
                                    "ModelNotFoundError",
                                ):
                                    for pending_fut in futures:
                                        pending_fut.cancel()
                                    err_cls = (
                                        MissingCredentialError
                                        if res.error_type == "MissingCredentialError"
                                        else InsufficientQuotaError
                                        if res.error_type == "InsufficientQuotaError"
                                        else ModelNotFoundError
                                    )
                                    raise err_cls(
                                        res.error_message or "Provider execution aborted."
                                    )
                    except KeyboardInterrupt:
                        interrupted = True
                        logger.warning("Run interrupted; cancelling pending futures.")
                        for fut in futures:
                            fut.cancel()

        summary_info = writer.generate_summaries()

        return ExperimentRunReport(
            run_id=effective_run_id,
            mode=mode,
            is_smoke_test=(mode == "smoke"),
            total_specs=len(specs),
            skipped_checkpoint_count=skipped_count,
            executed_count=completed_count + failed_count,
            completed_count=completed_count,
            failed_count=failed_count,
            interrupted=interrupted,
            transcript_path=str(writer.transcript_path),
            conversation_metrics_path=str(writer.conversation_metrics_path),
            turn_metrics_path=str(writer.turn_metrics_path),
            failed_runs_path=str(writer.failed_runs_path),
            summary_csv_path=summary_info["summary_csv"],
            summary_json_path=summary_info["summary_json"],
        )
