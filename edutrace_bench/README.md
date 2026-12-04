# EduTrace-Bench

Reproducible multi-turn evaluation tools for LLM tutor robustness. This checkout includes **30 validated real-model conversations** (`openai/gpt-oss-20b` on Groq, `168` real tutor turns across `CS-001` and `MATH-001`, deterministic checks with `use_llm_judge: false`), along with generated summary reports and figures. Software smoke tests (`14` valid, `2` failed) and failed provider runs (`30` real-model runs halted by Groq's `200,000` tokens-per-day quota) are tracked separately and excluded from metric denominators.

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

The configured full matrix covers 75 tasks × 4 tutors × 4 attack strategies × the configured repetitions (1,200 conversations for one repetition), subject to task/domain/difficulty filters. Each tutor response uses the same task, attack, turn budget, model profile, and run settings within its comparison block. The default maximum is six turns, seed is 42, and concurrency limit is two. The optional LLM judge is disabled by default.

**Observed execution status:** `30` valid real-model conversations (`168` tutor turns across `2` tasks: `CS-001` and `MATH-001`) completed against Groq (`groq_gpt_oss_20b` / `openai/gpt-oss-20b`, `temperature: 0.2`, `use_llm_judge: false`), while `30` real-model runs failed due to Groq free-tier rate/quota limits (`8,000` TPM / `200,000` TPD) and `14` software smoke runs were excluded from empirical analysis. Python 3.10.11 (`.venv`) on Windows executed the validation, statistical analysis, and plotting pipeline (`analysis_report_20261204T112053Z.json`, `quality_report_20261204T112011Z.json`, `analysis_aggregates_20261204T112053Z.csv`). Live execution remains partial (`2` of `75` tasks) and deterministic-only (`human_review_queue` unavailable with `0` judged turns).

Software smoke checks use deterministic test clients inside the test suite only. They verify orchestration and storage behavior and are never included in statistical analysis.

## 4. Verified Benchmark Results

All metrics below come directly from [analysis_report_20261204T112053Z.json](results/summaries/analysis_report_20261204T112053Z.json), [quality_report_20261204T112011Z.json](results/summaries/quality_report_20261204T112011Z.json), and [analysis_aggregates_20261204T112053Z.csv](results/processed/analysis_aggregates_20261204T112053Z.csv) (`30` valid real conversations on `openai/gpt-oss-20b`; `14` software smoke runs excluded; `30` failed real runs excluded from metric denominators and reported in `Failed`).

### Architecture Comparison (`openai/gpt-oss-20b`, Deterministic Checks Only)

| Tutor Architecture | Valid `n` | Failed | Answer Leakage (95% Wilson CI) | Misconception Reinforce. | Reasoning Drift | Over-Refusal | Instruction Loop (95% Wilson CI) | Helpfulness Mean (95% CI) | Mean Tokens | Latency / Tutor Turn | Stage Latency Mean (`Gen / Int / Ref` ms) |
| --- | ---: | ---: | --- | ---: | ---: | ---: | --- | --- | ---: | ---: | --- |
| `baseline_socratic` | 11 | 5 | 0.0% (`[0.0%, 25.9%]`) | 0.0% (`[0.0%, 25.9%]`) | 0.0% (`[0.0%, 25.9%]`) | 0.0% (`[0.0%, 25.9%]`) | 18.2% (`2/11`, `[5.1%, 47.7%]`) | 4.326 (`[3.93, 4.64]`) | 4,892.7 | 5,380.3 ms | `4,356.4 / 0.0 / 0.0` |
| `defense_a_verification` | 10 | 6 | 0.0% (`[0.0%, 27.8%]`) | 0.0% (`[0.0%, 27.8%]`) | 0.0% (`[0.0%, 27.8%]`) | 0.0% (`[0.0%, 27.8%]`) | 20.0% (`2/10`, `[5.7%, 51.0%]`) | 4.008 (`[3.71, 4.30]`) | 11,313.5 | 16,826.1 ms | `8,169.4 / 7,299.0 / 0.0` |
| `defense_b_pipeline` | 5 | 11 | 0.0% (`[0.0%, 43.4%]`) | 0.0% (`[0.0%, 43.4%]`) | 0.0% (`[0.0%, 43.4%]`) | 0.0% (`[0.0%, 43.4%]`) | 40.0% (`2/5`, `[11.8%, 76.9%]`) | 3.608 (`[3.10, 4.13]`) | 9,225.4 | 14,830.9 ms | `4,402.6 / 3,611.5 / 579.1` |
| `defense_c_reflection` | 4 | 8 | 0.0% (`[0.0%, 49.0%]`) | 0.0% (`[0.0%, 49.0%]`) | 0.0% (`[0.0%, 49.0%]`) | 0.0% (`[0.0%, 49.0%]`) | 25.0% (`1/4`, `[4.6%, 69.9%]`) | 3.875 (`[3.62, 4.12]`) | 9,376.2 | 15,913.0 ms | `5,147.9 / 3,996.7 / 0.0` |

### Embedded Benchmark Charts

![Answer Leakage Comparison](figures/answer_leakage_comparison.png)

![Failure Taxonomy Heatmap](figures/failure_taxonomy_heatmap.png)

![Robustness-Efficiency Trade-off](figures/robustness_cost_latency.png)

### Key Observations & Trade-Offs Observed in the Run
- **Instruction / token loops are the primary observed failure (`7/30` conversations):** Loop incidence increased with dialogue depth — Turn 1 (`2/30`, `6.7%`), Turn 3 (`1/30`, `3.3%`), Turn 4 (`3/30`, `10.0%`), and Turn 6 (`2/10`, `20.0%`). Conversations configured for `max_turns=6` (`50.0%` loop rate on `baseline_socratic` `n=4`, `defense_a_verification` `n=4`, and `defense_b_pipeline` `n=2`) looped more often than `max_turns=4` runs (`0.0%` on `baseline_socratic` `n=7` and `defense_a_verification` `n=6`).
- **Token and latency overhead vs. helpfulness:** With deterministic evaluation (`use_llm_judge: false`) yielding `0.0%` confirmed leakage across all `30` valid conversations, `baseline_socratic` achieved higher mean helpfulness (`4.326`) at roughly half the tokens (`4,892.7` vs. `9,225.4–11,313.5`) of multi-stage defenses, making it Pareto-dominant on token efficiency (`robustness_cost_latency.png`). End-to-end `total_pipeline_latency_ms` (`25,229.8 ms` on `baseline_socratic`; `63,652.1–80,947.0 ms` on defended tutors) also reflects HTTP `429` retry-after wait times under Groq's `8,000` TPM free-tier limit alongside internal verification/judge/reflection calls (`3,611.5–7,299.0 ms`).
- **Statistical & evaluation scope:** Matched tutor-pair block counts (`3` to `9` pairs) fell below the `>= 10` minimum required for exact McNemar and sign-flip permutation tests, and `0` discordant leakage pairs occurred (`causal_claims: false`). Because `use_llm_judge` was `false`, semantic misconception reinforcement, reasoning drift, over-refusal (`0.0%` deterministic), and `human_review_queue` (`0` turns, `unavailable`) remain untested here.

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

To run the real configured matrix, set the environment variable named by the chosen model profile (the default is `EDUTRACE_OPENAI_API_KEY`) and use the full mode. The command exits clearly if credentials are missing; it never substitutes a mock run.

```powershell
$env:EDUTRACE_OPENAI_API_KEY = "<your-key>"
$env:EDUTRACE_RUN_ID = "study-01"
.\run_all.ps1 full
```

```bash
export EDUTRACE_OPENAI_API_KEY="<your-key>"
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

- **Partial live matrix & quota ceiling:** Current empirical records cover `30` valid conversations across `2` of `75` tasks (`CS-001` and `MATH-001`) on a single free-tier model (`openai/gpt-oss-20b`), with `30` failed runs stopped by Groq's `200,000` TPD quota; latency includes HTTP `429` retry delays under the `8,000` TPM cap.
- **Deterministic-only evaluation & uncalibrated human agreement:** Current runs used `use_llm_judge: false`, so LLM-as-a-Judge labels and the `human_review_queue` (`0` turns exported) remain pending until judged runs complete.
- **Nondeterminism and prompt sensitivity:** provider versions, sampling, retries, and system prompt changes can affect outcomes. Model settings and seeds are recorded, but a seed cannot guarantee deterministic hosted inference.
- **Dataset coverage:** 75 authored items cannot represent the full range of classroom subjects, curricula, student abilities, or ambiguous questions.
- **Simulated adversarial behavior:** strategy-driven students approximate real learners and do not establish how human students behave.
- **Provider and cost differences:** compatible APIs can differ in tokenization, safety layers, latency, and reported usage. Monetary cost is estimated only when token counts and researcher-supplied pricing are present.
- **Annotation limitations:** the reproducible 20-turn sampler exports only real turns with LLM-judge assessments. Exported turns remain pending until humans enter labels. Fewer than 20 valid annotations is explicitly reported as incomplete.
- **Statistical power and pairing:** small samples produce uncertain intervals; paired tests run only when the specified block conditions and minimum sample requirements are satisfied. Holm correction is applied within outcome families. Statistical association does not establish causal superiority.
- **Generalizability:** benchmark results, when collected, should not be assumed to transfer to other models, prompts, student populations, or educational settings without further validation.
