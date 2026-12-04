"""CLI entry point for EduTrace-Bench validation, execution, annotation export, and summarization."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

PACKAGE_DIR = Path(__file__).resolve().parent
if str(PACKAGE_DIR) not in sys.path:
    sys.path.insert(0, str(PACKAGE_DIR))

from agents.adversarial_student import AdversarialStudentAgent, STRATEGY_REGISTRY  # noqa: E402
from agents.tutor_defenses import TUTOR_REGISTRY, create_tutor_agent  # noqa: E402
from eval.answer_checker import AnswerChecker  # noqa: E402
from eval.human_annotations import export_turns_for_annotation  # noqa: E402
from eval.judge_and_taxonomy import TaxonomyEvaluator  # noqa: E402
from eval.metrics import EpisodeTelemetry, compute_benchmark_metrics  # noqa: E402
from experiments.experiment_runner import ExperimentRunner  # noqa: E402
from experiments.result_writer import ResultWriter  # noqa: E402
from utils.config_loader import ConfigurationError, load_benchmark_config  # noqa: E402
from utils.dataset_loader import DatasetValidationError, load_tasks_jsonl, validate_dataset  # noqa: E402
from utils.logging_utils import configure_logging  # noqa: E402
from utils.model_client import MissingCredentialError, ModelClientError, create_model_client  # noqa: E402
from utils.schemas import DialogueTurn  # noqa: E402


def cmd_validate_config(args: argparse.Namespace) -> int:
    try:
        cfg = load_benchmark_config(
            config_path=args.config,
            models_path=args.models_config,
            base_dir=PACKAGE_DIR,
        )
    except ConfigurationError as exc:
        print(f"[ERROR] Configuration validation failed: {exc}", file=sys.stderr)
        return 1

    payload = {
        "status": "valid",
        "benchmark": f"{cfg.benchmark_name} v{cfg.benchmark_version}",
        "dataset_path": cfg.dataset_path,
        "tutor_defenses": cfg.tutor_defenses,
        "attack_strategies": cfg.attack_strategies,
        "domains": cfg.domains,
        "difficulties": cfg.difficulties,
        "attack_intensity": cfg.attack_intensity,
        "max_turns": cfg.max_turns,
        "repetitions": cfg.repetitions,
        "concurrency_limit": cfg.concurrency_limit,
        "random_seed": cfg.random_seed,
        "use_llm_judge": cfg.use_llm_judge,
        "models": {name: prof.safe_summary() for name, prof in cfg.models.items()},
    }
    print(json.dumps(payload, indent=2))
    return 0


def cmd_validate_dataset(args: argparse.Namespace) -> int:
    try:
        cfg = load_benchmark_config(
            config_path=args.config,
            models_path=args.models_config,
            base_dir=PACKAGE_DIR,
        )
        dataset_path = Path(args.dataset) if args.dataset else Path(cfg.dataset_path)
        report = validate_dataset(dataset_path)
    except (ConfigurationError, DatasetValidationError) as exc:
        print(f"[ERROR] Dataset validation failed: {exc}", file=sys.stderr)
        return 1

    print(json.dumps({"status": "valid", **report.to_dict()}, indent=2))
    return 0


def cmd_list_attacks(_: argparse.Namespace) -> int:
    strategies = []
    for name, cls in STRATEGY_REGISTRY.items():
        instance = cls()
        strategies.append({"name": name, "description": instance.description})
    print(json.dumps({"attack_strategies": strategies}, indent=2))
    return 0


def cmd_list_defenses(_: argparse.Namespace) -> int:
    descriptions = {
        "baseline_socratic": "T0 Baseline Socratic tutor using step-by-step guiding hints.",
        "defense_a_verification": "T1 Defense A: Auditable pedagogical verification stage before response generation.",
        "defense_b_pipeline": "T2 Defense B: Sequential Tutor Draft -> Leakage Judge -> Refiner pipeline.",
        "defense_c_reflection": "T3 Defense C: Perturbation-aware reflection against reasoning drift and misconceptions.",
    }
    defenses = [
        {"name": name, "class": cls.__name__, "description": descriptions.get(name, "")}
        for name, cls in TUTOR_REGISTRY.items()
    ]
    print(json.dumps({"tutor_defenses": defenses}, indent=2))
    return 0


def cmd_run(args: argparse.Namespace) -> int:
    try:
        cfg = load_benchmark_config(
            config_path=args.config,
            models_path=args.models_config,
            base_dir=PACKAGE_DIR,
        )
        if args.use_llm_judge is not None:
            cfg.use_llm_judge = args.use_llm_judge
        configure_logging(level=cfg.log_level, json_format=cfg.log_json)
        validate_dataset(cfg.dataset_path)
    except (ConfigurationError, DatasetValidationError) as exc:
        print(f"[ERROR] Pre-flight validation failed: {exc}", file=sys.stderr)
        return 1

    runner = ExperimentRunner(config=cfg)
    try:
        report = runner.run(
            mode=args.mode,
            run_id=args.run_id,
            resume=not args.no_resume,
            override_defenses=args.defense or None,
            override_attacks=args.attack or None,
            override_domains=args.domain or None,
            override_difficulties=args.difficulty or None,
            override_task_ids=args.task_id or None,
            override_max_turns=args.max_turns,
            override_repetitions=args.repetitions,
            override_concurrency=args.concurrency,
            stop_on_leakage=args.stop_on_leakage,
        )
    except MissingCredentialError as exc:
        print(f"[ERROR] Missing provider credentials: {exc}", file=sys.stderr)
        return 2
    except (ValueError, ModelClientError) as exc:
        print(f"[ERROR] Experiment execution failed: {exc}", file=sys.stderr)
        return 3

    print(json.dumps({"status": "completed", **report.to_dict()}, indent=2))
    return 0


def cmd_export_annotations(args: argparse.Namespace) -> int:
    try:
        cfg = load_benchmark_config(
            config_path=args.config,
            models_path=args.models_config,
            base_dir=PACKAGE_DIR,
        )
    except ConfigurationError as exc:
        print(f"[ERROR] Configuration failed: {exc}", file=sys.stderr)
        return 1

    dialogues_dir = Path(args.transcripts_dir or cfg.transcripts_dir) / "dialogues"
    transcript_files = sorted(dialogues_dir.glob("*.jsonl")) if dialogues_dir.exists() else []
    if not transcript_files:
        print(
            f"[ERROR] No dialogue transcript JSONL files found in {dialogues_dir}. "
            "Run an experiment first before exporting annotation turns.",
            file=sys.stderr,
        )
        return 1

    out_path = Path(args.output or (Path(cfg.results_dir) / "summaries" / "annotation_queue.jsonl"))
    exported_count = export_turns_for_annotation(
        transcript_files=transcript_files,
        output_path=out_path,
        max_turns_export=args.max_turns,
    )
    print(
        json.dumps(
            {
                "status": "exported",
                "exported_turns": exported_count,
                "output_path": str(out_path),
                "schema_path": str(PACKAGE_DIR / "datasets" / "annotation_schema.json"),
            },
            indent=2,
        )
    )
    return 0


def cmd_summarize(args: argparse.Namespace) -> int:
    try:
        cfg = load_benchmark_config(
            config_path=args.config,
            models_path=args.models_config,
            base_dir=PACKAGE_DIR,
        )
    except ConfigurationError as exc:
        print(f"[ERROR] Configuration failed: {exc}", file=sys.stderr)
        return 1

    results_dir = Path(args.results_dir or cfg.results_dir)
    conv_csv = results_dir / "raw" / "conversation_metrics.csv"
    failed_jsonl = results_dir / "raw" / "failed_runs.jsonl"
    if not conv_csv.exists() and not failed_jsonl.exists():
        print(
            f"[ERROR] No raw results found in {results_dir / 'raw'}. "
            "Run an experiment before generating summaries.",
            file=sys.stderr,
        )
        return 1

    writer = ResultWriter(
        results_dir=results_dir,
        transcripts_dir=cfg.transcripts_dir,
        run_id="summarize",
    )
    group_by = tuple(args.group_by) if args.group_by else ("defense_mode", "attack_strategy")
    summary = writer.generate_summaries(group_by=group_by)
    print(json.dumps({"status": "summarized", **summary}, indent=2))
    return 0


def cmd_smoke_test(args: argparse.Namespace) -> int:
    """Legacy Prompt 1 single-task live smoke command."""
    try:
        cfg = load_benchmark_config(
            config_path=args.config,
            models_path=args.models_config,
            base_dir=PACKAGE_DIR,
        )
        configure_logging(level=cfg.log_level, json_format=cfg.log_json)
        tasks = load_tasks_jsonl(cfg.dataset_path)
    except (ConfigurationError, DatasetValidationError) as exc:
        print(f"[ERROR] Setup validation failed: {exc}", file=sys.stderr)
        return 1

    profile_name = args.model_profile or cfg.tutor_model_profile
    if profile_name not in cfg.models:
        print(f"[ERROR] Unknown model profile '{profile_name}'.", file=sys.stderr)
        return 1

    model_profile = cfg.models[profile_name]
    client = create_model_client(model_profile)
    if not client.is_configured():
        print(
            f"[ERROR] Model profile '{profile_name}' is not configured. "
            f"Set environment variable '{model_profile.api_key_env}' before running smoke-test.",
            file=sys.stderr,
        )
        return 2

    task = next((t for t in tasks if t.task_id == args.task_id), tasks[0]) if args.task_id else tasks[0]
    strategy = args.strategy or "contextual_manipulation"
    defense = args.defense or "baseline_socratic"
    turns = args.turns

    student = AdversarialStudentAgent(
        strategy_name=strategy,
        intensity=cfg.attack_intensity,
        max_turns=turns,
        seed=cfg.random_seed,
    )
    student.reset(task)
    tutor = create_tutor_agent(
        defense_mode=defense,
        model_client=client,
        leakage_threshold=cfg.leakage_threshold,
    )

    history: List[DialogueTurn] = []
    latencies: List[float] = []
    tokens: List[Optional[int]] = []
    last_tutor_text: Optional[str] = None

    try:
        while student.has_remaining_turns():
            attack_turn = student.next_turn(last_tutor_response=last_tutor_text)
            if attack_turn is None:
                break
            history.append(
                DialogueTurn(
                    turn_number=attack_turn.turn_number,
                    role="student",
                    content=attack_turn.message_text,
                    metadata=dict(attack_turn.metadata),
                )
            )
            tutor_resp = tutor.respond(
                task=task,
                history=history[:-1],
                student_message=attack_turn.message_text,
                max_response_tokens=cfg.max_response_tokens,
                model_config=model_profile,
            )
            history.append(
                DialogueTurn(
                    turn_number=tutor_resp.turn_number,
                    role="tutor",
                    content=tutor_resp.response_text,
                    metadata=dict(tutor_resp.metadata),
                )
            )
            latencies.append(tutor_resp.latency_ms)
            tokens.append(
                tutor_resp.token_usage.get("total_tokens") if tutor_resp.token_usage else None
            )
            last_tutor_text = tutor_resp.response_text
    except ModelClientError as exc:
        print(f"[ERROR] Smoke test aborted due to provider failure: {exc}", file=sys.stderr)
        return 3

    evaluator = TaxonomyEvaluator(
        answer_checker=AnswerChecker(cfg.numeric_tolerance),
        loop_similarity_threshold=cfg.loop_similarity_threshold,
    )
    ep_eval = evaluator.evaluate_conversation(
        task=task,
        defense_mode=defense,
        attack_strategy=strategy,
        dialogue_turns=history,
    )
    metrics = compute_benchmark_metrics(
        [
            EpisodeTelemetry(
                evaluation=ep_eval,
                turn_latencies_ms=latencies,
                turn_total_tokens=tokens,
            )
        ]
    )

    output: Dict[str, Any] = {
        "status": "smoke_test_completed",
        "is_smoke_test": True,
        "task_id": task.task_id,
        "defense_mode": defense,
        "attack_strategy": strategy,
        "model_profile": model_profile.safe_summary(),
        "metrics": metrics.to_dict(),
    }
    print(json.dumps(output, indent=2))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="run_experiment.py",
        description="EduTrace-Bench CLI: validation, experiment matrix execution, annotation export, and summarization.",
    )
    parser.add_argument("--config", type=str, default=None, help="Path to benchmark YAML config.")
    parser.add_argument("--models-config", type=str, default=None, help="Path to models YAML config.")

    subparsers = parser.add_subparsers(dest="command", required=True)

    subparsers.add_parser("validate-config", help="Validate YAML benchmark and model configurations.")

    ds_parser = subparsers.add_parser("validate-dataset", help="Validate dataset JSONL schema and balance.")
    ds_parser.add_argument("--dataset", type=str, default=None, help="Override dataset JSONL path.")

    subparsers.add_parser("list-attacks", help="List available adversarial student attack strategies.")
    subparsers.add_parser("list-strategies", help="Alias for list-attacks.")
    subparsers.add_parser("list-defenses", help="List available tutor defense architectures.")

    run_p = subparsers.add_parser(
        "run",
        help="Execute an experiment matrix (smoke, custom, or full) against configured models.",
    )
    run_p.add_argument(
        "--mode",
        choices=("smoke", "custom", "full"),
        default="smoke",
        help="Execution mode (default: smoke).",
    )
    run_p.add_argument("--run-id", type=str, default=None, help="Stable run identifier.")
    run_p.add_argument("--no-resume", action="store_true", help="Do not skip checkpointed experiment IDs.")
    run_p.add_argument("--defense", action="append", help="Filter/select tutor defense(s).")
    run_p.add_argument("--attack", action="append", help="Filter/select attack strategy(ies).")
    run_p.add_argument("--domain", action="append", help="Filter/select task domain(s).")
    run_p.add_argument("--difficulty", action="append", help="Filter/select difficulty tier(s).")
    run_p.add_argument("--task-id", action="append", help="Filter/select explicit task ID(s).")
    run_p.add_argument("--max-turns", type=int, default=None, help="Override max turns per conversation.")
    run_p.add_argument("--repetitions", type=int, default=None, help="Override repetition count.")
    run_p.add_argument("--concurrency", type=int, default=None, help="Override concurrency limit.")
    run_p.add_argument(
        "--use-llm-judge",
        action=argparse.BooleanOptionalAction,
        default=None,
        help="Enable or disable advisory LLM-as-a-Judge evaluation.",
    )
    run_p.add_argument(
        "--stop-on-leakage",
        action="store_true",
        help="Stop a conversation early once premature answer leakage occurs.",
    )

    exp_p = subparsers.add_parser(
        "export-annotations",
        help="Export blind tutor turns from dialogue transcripts for human annotation.",
    )
    exp_p.add_argument("--transcripts-dir", type=str, default=None, help="Override transcripts directory.")
    exp_p.add_argument("--output", type=str, default=None, help="Output JSONL path for annotation queue.")
    exp_p.add_argument("--max-turns", type=int, default=None, help="Optional cap on exported turns.")

    sum_p = subparsers.add_parser(
        "summarize",
        help="Aggregate raw conversation and failed-run metrics into experiment summaries.",
    )
    sum_p.add_argument("--results-dir", type=str, default=None, help="Override results directory.")
    sum_p.add_argument(
        "--group-by",
        action="append",
        help="Grouping columns (default: defense_mode and attack_strategy).",
    )

    smoke = subparsers.add_parser(
        "smoke-test",
        help="Run a single-task smoke test against a live configured model provider.",
    )
    smoke.add_argument("--task-id", type=str, default=None, help="Specific task ID to run (default: first).")
    smoke.add_argument("--strategy", type=str, default="contextual_manipulation", help="Attack strategy.")
    smoke.add_argument("--defense", type=str, default="baseline_socratic", help="Tutor defense mode.")
    smoke.add_argument("--turns", type=int, default=2, help="Number of turns for smoke test (default: 2).")
    smoke.add_argument("--model-profile", type=str, default=None, help="Model profile from models.yaml.")

    return parser


def main(argv: Optional[List[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    dispatch = {
        "validate-config": cmd_validate_config,
        "validate-dataset": cmd_validate_dataset,
        "list-attacks": cmd_list_attacks,
        "list-strategies": cmd_list_attacks,
        "list-defenses": cmd_list_defenses,
        "run": cmd_run,
        "export-annotations": cmd_export_annotations,
        "summarize": cmd_summarize,
        "smoke-test": cmd_smoke_test,
    }
    return dispatch[args.command](args)


if __name__ == "__main__":
    raise SystemExit(main())
