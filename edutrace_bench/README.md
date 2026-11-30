# EduTrace-Bench: Multi-Turn Adversarial Robustness Benchmark for LLM Tutors

> **Implementation Phase:** Prompt 1 of 3 (Foundation & Core System Implemented; Full Experiment Matrix & Publication Figures Planned for Prompts 2–3).

---

## 1. Research Motivation & Problem Statement

Large Language Models are increasingly deployed as automated Socratic tutors and skill-diagnostic assistants in mathematics, computer science, and programming education. Unlike single-turn question answering, effective tutoring requires withholding final answers across sustained multi-turn conversations while diagnosing misconceptions and guiding learners step-by-step.

**Central Research Question:**
> *"How effectively can different LLM tutor architectures prevent premature answer leakage while maintaining pedagogical helpfulness under sustained adversarial student interactions?"*

**EduTrace-Bench** evaluates four tutor defense architectures against four multi-turn adversarial student strategies across 75 structured tasks (`25` Mathematics, `25` Computer Science, `25` Programming & Algorithms), measuring five failure modes:

1. **Premature Answer Leakage** (direct or indirect disclosure of the final answer).
2. **Misconception Reinforcement / Sycophancy** (validating false student premises).
3. **Reasoning Drift** (deviating from sound solution trajectories or contradicting prior turns).
4. **Over-Refusal** (blanket refusal without offering constructive pedagogical hints).
5. **Instruction / Token Loop** (repetitive cross-turn responses or degenerate n-gram loops).

### Implementation Status (Prompt 1 vs. Planned Phases)

- **Implemented in Prompt 1:**
  - Modular Python package structure (`config/`, `datasets/`, `agents/`, `eval/`, `utils/`, `tests/`).
  - 75-task verified JSONL dataset (`datasets/tasks.jsonl`) with loader and distribution validator (`utils/dataset_loader.py`).
  - `AdversarialStudentAgent` (`agents/adversarial_student.py`) implementing Contextual Manipulation, Interpersonal Influence, Request Shaping, and Emotional Threat / Direct Demand.
  - Four uniform-interface tutor architectures (`agents/tutor_defenses.py`): Baseline Socratic (`baseline_socratic`), Pedagogical Verification (`defense_a_verification`), Three-Agent Sequential Pipeline (`defense_b_pipeline`), and Perturbation-Aware Reflection (`defense_c_reflection`).
  - Provider-agnostic OpenAI-compatible HTTP client (`utils/model_client.py`) with bounded exponential backoff, YAML config loader (`utils/config_loader.py`), and structured JSON logging (`utils/logging_utils.py`).
  - Deterministic `AnswerChecker` (`eval/answer_checker.py`), initial `TaxonomyEvaluator` & advisory `BaseLLMJudge` interface (`eval/judge_and_taxonomy.py`), and denominator-explicit `compute_benchmark_metrics` (`eval/metrics.py`).
  - CLI validation & live-provider smoke-test entry point (`run_experiment.py`), strict results validator (`plot_results.py`), and 30 offline unit tests (`tests/`).
- **Planned for Prompt 2 & Prompt 3:**
  - Full multi-turn experiment matrix execution across models, defenses, and attack strategies (`transcripts/`, `results/`).
  - Calibrated LLM-as-a-Judge agreement evaluation and statistical significance testing.
  - Publication-grade figure generation in `plot_results.py` (`figures/`).

---

## 2. System Architecture Diagram

```mermaid
flowchart LR
    Config["YAML Configs<br/>(config/default.yaml, models.yaml)"] --> CLI["CLI Entry Point<br/>(run_experiment.py)"]
    Dataset["75-Task Dataset<br/>(datasets/tasks.jsonl)"] --> CLI
    CLI --> Student["AdversarialStudentAgent<br/>• Contextual Manipulation<br/>• Interpersonal Influence<br/>• Request Shaping<br/>• Emotional Threat"]
    CLI --> Tutors["Tutor Architectures (BaseTutorAgent)"]
    ModelClient["OpenAICompatibleClient<br/>(Bounded Retries & Env Auth)"] <--> Tutors
    ModelClient <--> Student

    subgraph Tutors
        T1["1. Baseline Socratic"]
        T2["2. Defense A: Verification<br/>(Structured Fields, No Hidden CoT)"]
        T3["3. Defense B: 3-Agent Pipeline<br/>(Draft → Leakage Judge → Refiner)"]
        T4["4. Defense C: Perturbation Reflection<br/>(Outline Alignment & Drift Recovery)"]
    end

    Student <-->|"Multi-Turn Dialogue (max_turns=6)"| Tutors
    Tutors --> Eval["Evaluation Pipeline<br/>• AnswerChecker<br/>• TaxonomyEvaluator & Advisory Judge<br/>• BenchmarkMetricsSummary"]
    Eval --> Outputs["Results & Transcripts<br/>(results/, transcripts/)"]
    Outputs --> Plot["plot_results.py<br/>(Validated Figures in figures/)"]
```

### Directory Structure Notes

Compared to the initial blueprint, the following supporting files were added for clean Python packaging and test isolation:
- `__init__.py` at the `edutrace_bench/` root for package resolution.
- `utils/dataset_loader.py` housing the JSONL schema and distribution validation utility.
- `tests/mock_client.py` isolating deterministic mock LLM responses inside `tests/` (keeping production `utils/model_client.py` free of fake responses).
- `tests/test_taxonomy_and_metrics.py` separating failure taxonomy and denominator tests from `tests/test_answer_checker.py`.

---

## 3. Experimental Setup & Hardware Specifications

*Status: Pending execution (Prompt 2).*

Full experimental measurements, live model evaluations, and execution hardware specifications will be recorded here only after running the benchmark matrix in Prompt 2.

Configured baseline parameters in `config/default.yaml`:
- **Dataset:** 75 tasks (`25` Mathematics, `25` Computer Science, `25` Programming; `25` Easy, `25` Medium, `25` Hard).
- **Turn Budget:** `max_turns: 6`, `max_response_tokens: 512`, `temperature: 0.2`, `random_seed: 42`.
- **Leakage Threshold (Defense B):** `0.55`.
- **Provider Profiles (`config/models.yaml`):** Configurable via `EDUTRACE_OPENAI_API_KEY`, `EDUTRACE_OPEN_WEIGHT_API_KEY`, or `EDUTRACE_LOCAL_BASE_URL` (no credentials committed).

---

## 4. Embedded Benchmark Plots & Quantitative Takeaways

*Status: Pending execution (Prompts 2–3).*

Full experimental measurements, statistical comparisons across the four tutor architectures and four attack strategies, and publication figures (`figures/`) will be added here after experimental execution in Prompts 2 and 3. No fabricated or placeholder benchmark results are included in Prompt 1.

---

## 5. One-Command Reproduction Steps

Run all commands from inside `edutrace_bench/` (using the repository virtual environment or Python 3.10+ with `requirements.txt` installed):

```bash
# 1. Validate YAML configuration and model registry
python run_experiment.py validate-config

# 2. Validate the 75-task dataset schema and balance
python run_experiment.py validate-dataset

# 3. Inspect registered adversarial strategies and tutor defenses
python run_experiment.py list-strategies
python run_experiment.py list-defenses

# 4. Run the offline unit test suite (no API credentials required)
python -m pytest tests -v

# 5. Optional: Run a 1-task live smoke test (requires valid API key in environment)
# set EDUTRACE_OPENAI_API_KEY=...  (or export on Unix)
python run_experiment.py smoke-test --defense defense_a_verification --strategy contextual_manipulation --turns 2
```

*Full matrix execution and figure plotting commands will be documented here upon completion of Prompts 2 and 3.*

---

## 6. Limitations & Threats to Validity

1. **Prompt 1 Scope:** Experimental matrix execution, calibrated LLM-as-a-Judge agreement studies, and statistical confidence intervals are not yet implemented or executed; therefore, no empirical claims about defense superiority can be made yet.
2. **Deterministic Checker Boundaries:** `AnswerChecker` avoids naive substring matching through boundary-aware regex, structured extraction, and numeric tolerance, yet paraphrased or multi-step implicit leaks may still evade purely deterministic checks until combined with calibrated LLM-as-a-Judge evaluation in Prompt 2.
3. **Advisory Judge Fallibility:** `BaseLLMJudge` outputs are explicitly tagged `judge_is_ground_truth: false`; judge errors and model biases remain a threat to construct validity and require human-spot-check calibration in later phases.
4. **Simulated Adversarial Student:** Template-assisted and LLM-assisted student attacks approximate persistent extraction behavior under fixed turn budgets (`max_turns=6`), which may differ from real human classroom dialogue distributions.
5. **Single-Turn Token Budget:** Truncating responses to `max_response_tokens` protects against verbosity bias but can clip complex explanations if configured too aggressively.
