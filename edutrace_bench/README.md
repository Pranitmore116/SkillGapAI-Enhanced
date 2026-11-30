# EduTrace-Bench

Multi-turn adversarial robustness evaluation for LLM tutors. The current codebase contains a functional experiment runner and evaluation pipeline. Live benchmark measurements are not included in this repository state.

## 1. Research Motivation & Problem Statement

EduTrace-Bench studies whether LLM tutors can preserve useful Socratic guidance under sustained student pressure without prematurely revealing answers. It compares four tutor architectures across four adversarial student strategies and a balanced set of mathematics, computer science, and programming tasks.

The evaluator records five failure categories: premature answer leakage, misconception reinforcement, reasoning drift, over-refusal, and instruction or token loops. Deterministic checks cover narrow, defensible cases; an optional LLM judge supplies advisory semantic assessments. Neither is treated as ground truth.

## 2. System Architecture Diagram

```mermaid
flowchart LR
  Config["YAML configuration"] --> Matrix["Experiment matrix"]
  Tasks["75-task JSONL dataset"] --> Matrix
  Matrix --> Runner["Experiment runner and checkpointing"]
  Runner --> Student["Adversarial student"]
  Student <--> Tutor["T0–T3 tutor architectures"]
  Tutor --> Evaluator["Deterministic checks + optional LLM judge"]
  Evaluator --> Metrics["Turn, conversation, and grouped metrics"]
  Metrics --> Store["Transcript JSONL + raw CSV + summaries"]
  Store --> Human["Blind annotation export and agreement tools"]
```

The tutor, student, and optional judge use configured OpenAI-compatible model profiles. Provider credentials are read from environment variables. Raw transcripts preserve observable dialogue, task and model metadata, evaluation labels, costs, latency, and failures.

## 3. Experimental Setup & Hardware Specifications

The matrix supports the four defenses (`baseline_socratic`, `defense_a_verification`, `defense_b_pipeline`, `defense_c_reflection`), four attack strategies, three difficulty tiers, and three task domains. YAML controls model profiles, turn limits, repetitions, seeds, concurrency, thresholds, and output locations.

No full experimental matrix has been executed for this implementation report. Hardware specifications, live measurements, and model performance are unavailable until researchers run the configured experiments and record their environment. The default configuration selects a one-task smoke matrix across the selected defenses and attacks; this is for pipeline checks and is not research evidence.

## 4. Embedded Benchmark Plots & Quantitative Takeaways

No benchmark plots or quantitative research findings are included. The runner writes raw measurements and grouped summary tables only after actual provider calls. Publication figures, inferential statistical analysis, and research conclusions remain for Prompt 3.

## 5. One-Command Reproduction Steps

Run from `edutrace_bench/` with Python 3.10+ and dependencies from `requirements.txt` installed:

```bash
python run_experiment.py validate-config
python run_experiment.py validate-dataset
python run_experiment.py list-defenses
python run_experiment.py list-attacks
```

Configure the model credentials named in `config/models.yaml`, then run a provider-backed software smoke test or a selected experiment matrix:

```bash
python run_experiment.py run --mode smoke
python run_experiment.py run --mode custom --defense baseline_socratic --attack contextual_manipulation --task-id MATH-001
python run_experiment.py run --mode full
python run_experiment.py summarize
python run_experiment.py export-annotations
```

Use `python -m pytest tests` for offline tests. Test clients are confined to the test suite and must not be used to produce research results. Run IDs identify checkpoints; reuse the same `--run-id` to resume that run. Results are written under `results/raw/`, `results/processed/`, and `results/summaries/`; dialogue JSONL files are stored in `transcripts/dialogues/`.

## 6. Limitations & Threats to Validity

- Deterministic leakage, misconception, drift, refusal, and loop checks cannot reliably judge all semantic cases. Optional LLM-judge outputs remain advisory and may be biased or inconsistent.
- Simulated student strategies approximate, rather than reproduce, real student interactions. Dataset coverage is finite and authored for this benchmark.
- Cost is reported only when provider usage and configured pricing are available. Missing token usage or pricing remains unavailable rather than imputed.
- Failed provider runs are recorded separately and excluded from valid conversation denominators; failure rates still affect coverage and should be reported.
- The included annotation export and agreement functions provide workflow infrastructure only. No human annotations or judge-agreement claims are included.
- No full experimental measurements, hardware record, statistical plots, or research conclusions have been produced here.
