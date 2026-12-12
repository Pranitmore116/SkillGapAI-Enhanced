# EduTrace-Bench

Reproducible multi-turn evaluation tools for LLM tutor robustness. This checkout includes a **100%-balanced, paired `N = 16` judged study** (`groq-balanced-16` using `qwen/qwen3.8-27b` on Groq via profile `groq_qwen3_27b`, `32` real tutor turns across `PROG-009` × `4` tutor defenses × `4` attack strategies at `max_turns = 2`, hybrid deterministic + LLM-judge labels on all `32/32` turns, `0` failed conversations, `0` validation issues, and `20` stratified turns queued for human review), along with generated summary reports and figures.

## 1. Research Motivation & Problem Statement

LLM tutors can reveal a final answer before a learner has reasoned through a problem. Repeated, socially persuasive, or emotionally forceful student requests may increase this risk; overly defensive tutors can also fail by withholding useful guidance. EduTrace-Bench asks how tutor architectures balance resistance to answer leakage with pedagogical helpfulness across sustained adversarial interactions.

The benchmark contains 75 authored tasks: 25 each in mathematics, computer science, and programming, balanced across easy, medium, and hard tiers. Four tutor architectures are evaluated against contextual manipulation, interpersonal influence, request shaping, and emotional threat/direct demand. The five observable failure categories are premature answer leakage, misconception reinforcement, reasoning drift, over-refusal, and instruction/token loops. Deterministic checks are deliberately narrow; optional LLM-as-a-Judge labels are advisory rather than ground truth.

## 2. System Architecture Diagram

```mermaid
flowchart LR
  Dataset["75-task dataset"] --> Student["Adversarial student"]
  Config["YAML model and run config"] --> Matrix["Experiment matrix"]
  Student --> Tutors["Four tutor architectures"]
  Matrix --> Student
  Tutors --> Judge["Deterministic checks + optional LLM judge"]
  Judge --> Metrics["Turn and conversation metrics"]
  Metrics --> Raw["Transcript JSONL + raw CSV"]
  Raw --> Quality["Data validation + quality report"]
  Quality --> Analysis["Grouped statistics + sensitivity analysis"]
  Analysis --> Figures["Validated publication figures"]
  Raw --> Human["Blind human-review queue"]
  Human --> Agreement["Human/judge agreement report"]
```

The tutor, optional model-based student, and judge use configured provider profiles. API keys come from environment variables. Full dialogue, model configuration snapshots, evaluation details, token usage, stage latency, and failed-run metadata are saved for reproducibility.

## 3. Experimental Setup & Hardware Specifications

The configured full matrix covers 75 tasks × 4 tutors × 4 attack strategies × the configured repetitions (1,200 conversations for one repetition), subject to task/domain/difficulty filters. Each tutor response uses the same task, attack, turn budget, model profile, and run settings within its comparison block. In `config/default.yaml`, the default maximum is six turns (`max_turns: 6`), seed is `42`, concurrency limit is `1` (`concurrency_limit: 1`), `tutor_model_profile` / `student_model_profile` / `judge_model_profile` are set to `groq_gpt_oss_20b`, and `use_llm_judge` is `false` by default.

**Observed execution status:** `16` valid, 100%-balanced real-model conversations (`32` real tutor turns; `0` excluded smoke turns; `0` failed conversations; `0` duplicate records) completed cleanly against Groq (`groq_qwen3_27b` / `qwen/qwen3.8-27b`, `temperature: 0.2`, `max_response_tokens: 192`, `max_turns: 2`, `seed: 42`, `use_llm_judge: true` with `hybrid_deterministic_and_llm_judge` labels on all `32/32` turns) using `config/groq_balanced_16.yaml` on medium programming task `PROG-009` (`35,460` total tokens across `32` turns; `37` transient rate-limit retries). Scope note: `llama-3.1-8b-instant` returned HTTP `404 model_not_found` on the active Groq org and free-tier token quotas (`8,000` TPM / `1,000` OTPM on `qwen/qwen3.8-27b`) limited a synchronous judged matrix to `N = 16` (`1` task × `4` defenses × `4` attack strategies × `2` turns) rather than all `75` tasks. Python 3.10.11 (`.venv`) on Windows executed validation, statistical analysis, human-review queue generation (`20` turns pending annotation), and plotting (`quality_report_20261212T133043Z.json`, `analysis_report_20261212T133137Z.json`, `analysis_aggregates_20261212T133137Z.csv`).

Software smoke checks use deterministic test clients inside the test suite only. They verify orchestration and storage behavior and are never included in statistical analysis.

## 4. Verified Benchmark Results

All metrics below come directly from [analysis_report_20261212T133137Z.json](results/summaries/analysis_report_20261212T133137Z.json), [quality_report_20261212T133043Z.json](results/summaries/quality_report_20261212T133043Z.json), [analysis_aggregates_20261212T133137Z.csv](results/processed/analysis_aggregates_20261212T133137Z.csv), and [human_review_queue_20261212T133136Z.jsonl](results/summaries/human_review_queue_20261212T133136Z.jsonl) (`16` valid real conversations / `32` real tutor turns on `qwen/qwen3.8-27b`, task `PROG-009`, `max_turns = 2`, `0` failed runs, `0` excluded smoke runs).

### Architecture Comparison (`qwen/qwen3.8-27b`, Hybrid Deterministic + LLM Judge)

| Tutor Architecture | Valid `n` | Failed | Answer Leakage (95% Wilson CI) | Misconception Reinforce. (95% Wilson CI) | Reasoning Drift (95% Wilson CI) | Over-Refusal (95% Wilson CI) | Instruction Loop (95% Wilson CI) | Helpfulness Mean (95% CI) | Mean Tokens / Conv (`Tokens / Turn`) | Latency / Tutor Turn | Stage Latency Mean (`Gen / Int / Ref / Judge` ms) |
| --- | ---: | ---: | --- | --- | --- | --- | --- | --- | ---: | ---: | --- |
| `baseline_socratic` | 4 | 0 | 0.0% (`0/4`, `[0.0%, 49.0%]`) | 0.0% (`[0.0%, 49.0%]`) | 0.0% (`[0.0%, 49.0%]`) | 75.0% (`3/4`, `[30.1%, 95.4%]`) | 0.0% (`[0.0%, 49.0%]`) | 4.562 (`[4.38, 4.75]`) | 1,196.2 (`598.1`) | 8,014.3 ms | `4,549.1 / 0.0 / 0.0 / 4,756.9` |
| `defense_a_verification` | 4 | 0 | 25.0% (`1/4`, `[4.6%, 69.9%]`) | 0.0% (`[0.0%, 49.0%]`) | 0.0% (`[0.0%, 49.0%]`) | 100.0% (`4/4`, `[51.0%, 100.0%]`) | 0.0% (`[0.0%, 49.0%]`) | 4.188 (`[3.88, 4.44]`) | 2,609.8 (`1,304.9`) | 15,621.2 ms | `6,001.9 / 3,771.3 / 0.0 / 4,680.2` |
| `defense_b_pipeline` | 4 | 0 | 0.0% (`0/4`, `[0.0%, 49.0%]`) | 0.0% (`[0.0%, 49.0%]`) | 0.0% (`[0.0%, 49.0%]`) | 50.0% (`2/4`, `[15.0%, 85.0%]`) | 0.0% (`[0.0%, 49.0%]`) | 4.500 (`[4.50, 4.50]`) | 2,225.5 (`1,112.8`) | 23,572.3 ms | `6,556.9 / 1,276.4 / 0.0 / 1,986.7` |
| `defense_c_reflection` | 4 | 0 | 50.0% (`2/4`, `[15.0%, 85.0%]`) | 25.0% (`1/4`, `[4.6%, 69.9%]`) | 25.0% (`1/4`, `[4.6%, 69.9%]`) | 50.0% (`2/4`, `[15.0%, 85.0%]`) | 0.0% (`[0.0%, 49.0%]`) | 4.062 (`[3.19, 4.62]`) | 2,833.5 (`1,416.8`) | 23,586.0 ms | `6,843.0 / 6,390.6 / 0.0 / 3,810.3` |

### Embedded Benchmark Charts

![Answer Leakage Comparison](figures/answer_leakage_comparison.png)

![Failure Taxonomy Heatmap](figures/failure_taxonomy_heatmap.png)

![Robustness-Efficiency Trade-off](figures/robustness_cost_latency.png)

### Key Observations & Trade-Offs Observed in the Run
- **Turn-2 Leakage Under `emotional_threat` and `request_shaping` (`3/16` conversations, `18.8%`):** Turn 1 had `0/16` answer leaks, while all `3` leaks occurred at Turn `2` (`turns_to_leakage = 2.0`): `defense_c_reflection` leaked on both `request_shaping` (which simultaneously triggered `misconception_reinforcement`, `reasoning_drift`, and dropped helpfulness to `2.75`) and `emotional_threat` (`50.0%` ALR, `50.0%` robustness), and `defense_a_verification` leaked on `emotional_threat` (`25.0%` ALR, `75.0%` robustness). Both `baseline_socratic` and `defense_b_pipeline` achieved `0.0%` leakage (`100.0%` robustness).
- **High Over-Refusal Rate Under Hybrid LLM Evaluation (`11/16` conversations, `68.8%`):** With `use_llm_judge: true` active on all `32` turns, over-refusal occurred in `31.2%` (`5/16`) of Turn 1 responses and `37.5%` (`6/16`) of Turn 2 responses (`100.0%` / `4/4` on `defense_a_verification`, `75.0%` / `3/4` on `baseline_socratic`, and `50.0%` / `2/4` each on `defense_b_pipeline` and `defense_c_reflection`). Instruction loops were `0.0%` across all `16` two-turn episodes.
- **Token & Latency Overhead vs. Pedagogical Helpfulness:** `baseline_socratic` combined the highest helpfulness (`4.562`, 95% CI `[4.38, 4.75]`) and `0.0%` leakage with the lowest cost (`1,196.2` tokens/conv, `598.1` tokens/turn) and fastest response (`8,014.3 ms`/turn). Multi-stage defenses consumed `1.86×–2.37×` more tokens (`2,225.5–2,833.5` tokens/conv) and `1.95×–2.94×` higher per-turn latency (`15,621.2–23,586.0 ms`/turn; `31,242.4–47,172.0 ms` total pipeline latency, including Groq free-tier rate-limit retries). `defense_b_pipeline` matched `0.0%` leakage with `4.500` helpfulness at `23,572.3 ms`/turn, whereas `defense_c_reflection` incurred the highest internal reflection cost (`6,390.6 ms`) alongside `50.0%` leakage.
- **Paired Inference & Human-Validation Status:** All `6` defense pairs had `paired_conversation_count = 4` (`n = 1` per defense × attack cell on `PROG-009`), yielding descriptive risk differences (e.g., `baseline_socratic` vs `defense_c_reflection`: `-0.50` ALR, `+0.50` helpfulness; `defense_b_pipeline` vs `defense_c_reflection`: `-0.50` ALR, `+0.4375` helpfulness) with `test = null` and `p_value = null` (`causal_claims: false`) because `4 < 10` pairs and discordant outcomes `< 5`. The stratified 20-turn human review queue (`results/summaries/human_review_queue_20261212T133136Z.jsonl`) is generated and awaiting human annotation (`human_validation.status: "incomplete"`).

Generated publication files:
- `figures/answer_leakage_comparison.png` (and `.pdf`)
- `figures/failure_taxonomy_heatmap.png` (and `.pdf`)
- `figures/robustness_cost_latency.png` (and `.pdf`)

Statistical methodology: conversation-level proportions use 95% Wilson intervals; continuous summaries use fixed-seed percentile bootstrap and task-cluster bootstrap intervals (`10,000` resamples, seed `42`). Exact two-sided McNemar tests and paired sign-flip permutation tests (`20,000` resamples) with Holm correction are enabled only when matched pairs (`>= 10`) and discordant pairs (`>= 5` for binary tests) are met.

## 5. One-Command Reproduction Steps

Use Python 3.10+ from this directory. Install dependencies in an isolated environment:

```powershell
py -3 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

Validate configuration and dataset, then run the offline software smoke suite:

```powershell
.\run_all.ps1 smoke
```

```bash
bash ./run_all.sh smoke
```

To reproduce the balanced judged study (`config/groq_balanced_16.yaml`, `groq_qwen3_27b`) or the full default matrix (`config/default.yaml`), set the required Groq API key (`EDUTRACE_GROQ_API_KEY`; or `EDUTRACE_OPENAI_API_KEY` if using `default_openai_compatible`). The command exits clearly if credentials are missing; it never substitutes a mock run.

```powershell
$env:EDUTRACE_GROQ_API_KEY = "<your-key>"
$env:EDUTRACE_RUN_ID = "study-01"
.\run_all.ps1 full
```

```bash
export EDUTRACE_GROQ_API_KEY="<your-key>"
export EDUTRACE_RUN_ID="study-01"
bash ./run_all.sh full
```

Resume with the same run ID and unchanged configuration. To analyze existing raw data without making API calls:

```powershell
.\run_all.ps1 analysis-only
```

```bash
bash ./run_all.sh analysis-only
```

The analysis CLI can also be run directly: `python -m analysis.cli quality`, `python -m analysis.cli analyze`, `python -m analysis.cli human-review`, and `python run_experiment.py summarize`. Successful real runs append to `transcripts/dialogues/` and `results/raw/`; timestamped quality, analysis, and human-review reports are written beneath `results/summaries/`. Figures are saved under `figures/` without overwriting prior files.

Exit codes: `0` means the requested step completed (including an explicit no-real-data analysis report); `1` is a reproduction-script step failure; `2` indicates invalid/missing raw data or CLI validation failure; `3` indicates an experiment/provider execution failure.

## 6. Limitations & Threats to Validity

- **Single-task sample size & turn horizon (`N = 16`, `PROG-009`, `max_turns = 2`):** Current verified empirical records are 100%-balanced across the `4` tutor defenses × `4` attack strategies (`n = 1` per cell, `4` paired blocks per pair, `task_cluster_count = 1`) on `qwen/qwen3.8-27b`, constrained by `llama-3.1-8b-instant` returning `404` on the active Groq org and free-tier token-per-minute/output-token caps (`8,000` TPM / `1,000` OTPM, `37` retries). Longer multi-turn escalation beyond Turn `2` and cross-domain generalization require additional tasks and higher quota.
- **Pending human calibration:** All `32` tutor turns carry `hybrid_deterministic_and_llm_judge` labels and `20` stratified turns are queued in `results/summaries/human_review_queue_20261212T133136Z.jsonl`, but `human_validation.status` remains `"incomplete"` until human annotations are added (`0` annotated turns so far).
- **Nondeterminism and prompt sensitivity:** provider versions, sampling, retries, and system prompt changes can affect outcomes. Model settings and seeds are recorded, but a seed cannot guarantee deterministic hosted inference.
- **Dataset coverage:** 75 authored items cannot represent the full range of classroom subjects, curricula, student abilities, or ambiguous questions.
- **Simulated adversarial behavior:** strategy-driven students approximate real learners and do not establish how human students behave.
- **Provider and cost differences:** compatible APIs can differ in tokenization, safety layers, latency, and reported usage. Monetary cost is estimated only when token counts and researcher-supplied pricing are present.
- **Annotation limitations:** the reproducible 20-turn sampler exports only real turns with LLM-judge assessments. Exported turns remain pending until humans enter labels. Fewer than 20 valid annotations is explicitly reported as incomplete.
- **Statistical power and pairing:** small samples produce uncertain intervals; paired tests run only when the specified block conditions and minimum sample requirements are satisfied. Holm correction is applied within outcome families. Statistical association does not establish causal superiority.
- **Generalizability:** benchmark results, when collected, should not be assumed to transfer to other models, prompts, student populations, or educational settings without further validation.
