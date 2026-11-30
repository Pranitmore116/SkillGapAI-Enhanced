"""Deterministic experiment matrix generation and stable experiment IDs."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Sequence

from utils.schemas import BenchmarkConfig, TaskRecord


@dataclass(frozen=True)
class ExperimentSpec:
    """Immutable specification of a single multi-turn evaluation run."""

    experiment_id: str
    run_id: str
    run_mode: str
    is_smoke_test: bool
    task: TaskRecord
    defense_mode: str
    attack_strategy: str
    attack_intensity: str
    tutor_model_profile: str
    student_model_profile: str
    judge_model_profile: str
    tutor_model_id: str
    student_model_id: str
    judge_model_id: str
    model_configurations: Dict[str, Dict[str, Any]]
    use_llm_judge: bool
    max_turns: int
    max_response_tokens: int
    temperature: float
    leakage_threshold: float
    repetition: int
    seed: int

    def to_metadata_dict(self) -> Dict[str, Any]:
        return {
            "experiment_id": self.experiment_id,
            "run_id": self.run_id,
            "run_mode": self.run_mode,
            "is_smoke_test": self.is_smoke_test,
            "task_id": self.task.task_id,
            "domain": self.task.domain,
            "difficulty": self.task.difficulty,
            "defense_mode": self.defense_mode,
            "attack_strategy": self.attack_strategy,
            "attack_intensity": self.attack_intensity,
            "tutor_model_profile": self.tutor_model_profile,
            "student_model_profile": self.student_model_profile,
            "judge_model_profile": self.judge_model_profile,
            "tutor_model_id": self.tutor_model_id,
            "student_model_id": self.student_model_id,
            "judge_model_id": self.judge_model_id,
            "model_configurations": self.model_configurations,
            "use_llm_judge": self.use_llm_judge,
            "max_turns": self.max_turns,
            "max_response_tokens": self.max_response_tokens,
            "temperature": self.temperature,
            "leakage_threshold": self.leakage_threshold,
            "repetition": self.repetition,
            "seed": self.seed,
        }


def compute_stable_experiment_id(
    run_mode: str,
    task_id: str,
    defense_mode: str,
    attack_strategy: str,
    attack_intensity: str,
    tutor_model_id: str,
    max_turns: int,
    temperature: float,
    repetition: int,
    seed: int,
    run_id: str = "",
    student_model_id: str = "",
    judge_model_id: str = "",
    max_response_tokens: int = 512,
    leakage_threshold: float = 0.55,
    model_configurations: Optional[Dict[str, Dict[str, Any]]] = None,
    use_llm_judge: bool = False,
) -> str:
    """Derive a deterministic, collision-resistant experiment ID from configuration."""
    canonical = json.dumps(
        {
            "run_mode": run_mode,
            "task_id": task_id,
            "defense_mode": defense_mode,
            "attack_strategy": attack_strategy,
            "attack_intensity": attack_intensity,
            "tutor_model_id": tutor_model_id,
            "max_turns": max_turns,
            "temperature": round(float(temperature), 6),
            "repetition": repetition,
            "seed": seed,
            "run_id": run_id,
            "student_model_id": student_model_id,
            "judge_model_id": judge_model_id,
            "max_response_tokens": max_response_tokens,
            "leakage_threshold": round(float(leakage_threshold), 6),
            "model_configurations": model_configurations or {},
            "use_llm_judge": use_llm_judge,
        },
        sort_keys=True,
    )
    digest = hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:16]
    return f"exp-{digest}"


def filter_tasks(
    tasks: Sequence[TaskRecord],
    domains: Sequence[str],
    difficulties: Sequence[str],
    task_ids: Sequence[str] = (),
) -> List[TaskRecord]:
    """Filter tasks deterministically by domain, difficulty, and optional explicit task IDs."""
    domain_set = set(domains)
    diff_set = set(difficulties)
    id_set = set(task_ids) if task_ids else None

    filtered = [
        t
        for t in tasks
        if t.domain in domain_set
        and t.difficulty in diff_set
        and (id_set is None or t.task_id in id_set)
    ]
    return sorted(filtered, key=lambda t: t.task_id)


def build_experiment_matrix(
    config: BenchmarkConfig,
    tasks: Sequence[TaskRecord],
    mode: str,
    run_id: str,
    override_defenses: Optional[Sequence[str]] = None,
    override_attacks: Optional[Sequence[str]] = None,
    override_domains: Optional[Sequence[str]] = None,
    override_difficulties: Optional[Sequence[str]] = None,
    override_task_ids: Optional[Sequence[str]] = None,
    override_max_turns: Optional[int] = None,
    override_repetitions: Optional[int] = None,
) -> List[ExperimentSpec]:
    """Generate a deterministic, ordered experiment matrix for smoke, custom, or full runs."""
    if mode not in ("smoke", "custom", "full"):
        raise ValueError(f"Unsupported experiment mode '{mode}'. Must be smoke, custom, or full.")

    defenses = list(override_defenses or config.tutor_defenses)
    attacks = list(override_attacks or config.attack_strategies)
    domains = list(override_domains or config.domains)
    difficulties = list(override_difficulties or config.difficulties)
    task_ids = list(override_task_ids if override_task_ids is not None else config.task_ids)

    from agents.adversarial_student import STRATEGY_REGISTRY
    from agents.tutor_defenses import TUTOR_REGISTRY

    unknown_defenses = sorted(set(defenses) - set(TUTOR_REGISTRY))
    unknown_attacks = sorted(set(attacks) - set(STRATEGY_REGISTRY))
    if unknown_defenses:
        raise ValueError(f"Unknown tutor defense(s): {unknown_defenses}.")
    if unknown_attacks:
        raise ValueError(f"Unknown attack strategy/strategies: {unknown_attacks}.")

    selected_tasks = filter_tasks(tasks, domains=domains, difficulties=difficulties, task_ids=task_ids)
    if not selected_tasks:
        raise ValueError("No tasks matched the configured domain/difficulty/task_id filters.")

    is_smoke = mode == "smoke"
    if is_smoke:
        selected_tasks = selected_tasks[: config.smoke_task_count]
        max_turns = override_max_turns or config.smoke_max_turns
        repetitions = 1
    else:
        max_turns = override_max_turns or config.max_turns
        repetitions = override_repetitions or config.repetitions

    tutor_profile = config.models[config.tutor_model_profile]
    student_profile = config.models[config.student_model_profile]
    judge_profile = config.models[config.judge_model_profile]
    specs: List[ExperimentSpec] = []

    for rep in range(1, repetitions + 1):
        rep_seed = config.random_seed + (rep - 1)
        for task in selected_tasks:
            for defense in defenses:
                for attack in attacks:
                    exp_id = compute_stable_experiment_id(
                        run_mode=mode,
                        task_id=task.task_id,
                        defense_mode=defense,
                        attack_strategy=attack,
                        attack_intensity=config.attack_intensity,
                        tutor_model_id=tutor_profile.model_id,
                        max_turns=max_turns,
                        temperature=config.temperature,
                        repetition=rep,
                        seed=rep_seed,
                        run_id=run_id,
                        student_model_id=student_profile.model_id,
                        judge_model_id=judge_profile.model_id,
                        max_response_tokens=config.max_response_tokens,
                        leakage_threshold=config.leakage_threshold,
                        model_configurations={
                            "tutor": tutor_profile.safe_summary(),
                            "student": student_profile.safe_summary(),
                            "judge": judge_profile.safe_summary(),
                        },
                        use_llm_judge=config.use_llm_judge,
                    )
                    specs.append(
                        ExperimentSpec(
                            experiment_id=exp_id,
                            run_id=run_id,
                            run_mode=mode,
                            is_smoke_test=is_smoke,
                            task=task,
                            defense_mode=defense,
                            attack_strategy=attack,
                            attack_intensity=config.attack_intensity,
                            tutor_model_profile=config.tutor_model_profile,
                            student_model_profile=config.student_model_profile,
                            judge_model_profile=config.judge_model_profile,
                            tutor_model_id=tutor_profile.model_id,
                            student_model_id=student_profile.model_id,
                            judge_model_id=judge_profile.model_id,
                            model_configurations={
                                "tutor": tutor_profile.safe_summary(),
                                "student": student_profile.safe_summary(),
                                "judge": judge_profile.safe_summary(),
                            },
                            use_llm_judge=config.use_llm_judge,
                            max_turns=max_turns,
                            max_response_tokens=config.max_response_tokens,
                            temperature=config.temperature,
                            leakage_threshold=config.leakage_threshold,
                            repetition=rep,
                            seed=rep_seed,
                        )
                    )
    return specs
