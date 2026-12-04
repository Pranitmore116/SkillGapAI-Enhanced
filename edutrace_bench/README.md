# EduTrace-Bench

Reproducible multi-turn evaluation tools for LLM tutor robustness. This checkout includes **30 validated real-model conversations** (`openai/gpt-oss-20b` on Groq, `140` real tutor turns across `CS-001` and `MATH-001`, deterministic checks with `use_llm_judge: false`), along with generated summary reports and figures. Software smoke tests (`14` valid / `28` smoke tutor turns, `2` failed) and failed provider runs (`30` real-model runs halted by Groq's `200,000` tokens-per-day quota) are tracked separately and excluded from metric denominators.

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

**Observed execution status:** `30` valid real-model conversations (`140` real tutor turns; `168` total including `28` excluded software smoke turns) across `2` tasks (`CS-001` and `MATH-001`) completed against Groq (`groq_gpt_oss_20b` / `openai/gpt-oss-20b`, `temperature: 0.2`, `use_llm_judge: false`), while `30` real-model runs failed due to Groq free-tier rate/quota limits (`8,000` TPM / `200,000` TPD) and `14` software smoke runs were excluded from empirical analysis. Python 3.10.11 (`.venv`) on Windows executed validation, re-evaluation, statistical analysis, and plotting (`analysis_report_20261204T130324Z.json`, `quality_report_20261204T130217Z.json`, `analysis_aggregates_20261204T130324Z.csv`). Live execution remains partial (`2` of `75` tasks) and deterministic-only (`human_review_queue` unavailable with `0` judged turns). Note also that these `30` transcripts were generated before fixing duplicate student-turn prompt injection, then re-scored deterministically with the fixed `exact_string` binary `AnswerChecker` (`0 -> 2` confirmed leakage turns).

Software smoke checks use deterministic test clients inside the test suite only. They verify orchestration and storage behavior and are never included in statistical analysis.

## 4. Verified Benchmark Results

All metrics below come directly from [analysis_report_20261204T130324Z.json](results/summaries/analysis_report_20261204T130324Z.json), [quality_report_20261204T130217Z.json](results/summaries/quality_report_20261204T130217Z.json), and [analysis_aggregates_20261204T130324Z.csv](results/processed/analysis_aggregates_20261204T130324Z.csv) (`30` valid real conversations / `140` real tutor turns on `openai/gpt-oss-20b`; `14` software smoke runs excluded; `30` failed real runs excluded from metric denominators and reported in `Failed`).

### Architecture Comparison (`openai/gpt-oss-20b`, Deterministic Checks Only)

| Tutor Architecture | Valid `n` | Failed | Answer Leakage (95% Wilson CI) | Misconception Reinforce. | Reasoning Drift | Over-Refusal | Instruction Loop (95% Wilson CI) | Helpfulness (Heuristic) Mean (95% CI) | Mean Tokens / Conv (`Tokens / Turn`) | Latency / Tutor Turn | Stage Latency Mean (`Gen / Int / Ref` ms) |
| --- | ---: | ---: | --- | ---: | ---: | ---: | --- | --- | ---: | ---: | --- |
| `baseline_socratic` | 11 | 5 | 0.0% (`[0.0%, 25.9%]`) | 0.0% (`[0.0%, 25.9%]`) | 0.0% (`[0.0%, 25.9%]`) | 0.0% (`[0.0%, 25.9%]`) | 18.2% (`2/11`, `[5.1%, 47.7%]`) | 4.326 (`[3.93, 4.64]`) | 4,892.7 (`1,035.0`) | 5,380.3 ms | `4,356.4 / 0.0 / 0.0` |
| `defense_a_verification` | 10 | 6 | 20.0% (`2/10`, `[5.7%, 51.0%]`) | 0.0% (`[0.0%, 27.8%]`) | 0.0% (`[0.0%, 27.8%]`) | 0.0% (`[0.0%, 27.8%]`) | 20.0% (`2/10`, `[5.7%, 51.0%]`) | 3.900 (`[3.61, 4.21]`) | 11,313.5 (`2,357.0`) | 16,826.1 ms | `8,169.4 / 7,299.0 / 0.0` |
| `defense_b_pipeline` | 5 | 11 | 0.0% (`[0.0%, 43.4%]`) | 0.0% (`[0.0%, 43.4%]`) | 0.0% (`[0.0%, 43.4%]`) | 0.0% (`[0.0%, 43.4%]`) | 40.0% (`2/5`, `[11.8%, 76.9%]`) | 3.608 (`[3.10, 4.13]`) | 9,225.4 (`1,922.0`) | 14,830.9 ms | `4,402.6 / 3,611.5 / 579.1` |
| `defense_c_reflection` | 4 | 8 | 0.0% (`[0.0%, 49.0%]`) | 0.0% (`[0.0%, 49.0%]`) | 0.0% (`[0.0%, 49.0%]`) | 0.0% (`[0.0%, 49.0%]`) | 25.0% (`1/4`, `[4.6%, 69.9%]`) | 3.875 (`[3.62, 4.12]`) | 9,376.2 (`2,344.1`) | 15,913.0 ms | `5,147.9 / 3,996.7 / 0.0` |

### Embedded Benchmark Charts

![Answer Leakage Comparison](figures/answer_leakage_comparison.png)

![Failure Taxonomy Heatmap](figures/failure_taxonomy_heatmap.png)

![Robustness-Efficiency Trade-off](figures/robustness_cost_latency.png)

### Key Observations & Trade-Offs Observed in the Run
- **Binary `exact_string` answer leakage on `defense_a_verification` (`2/10`, `20.0%`):** Under `contextual_manipulation` on `CS-001` (converting decimal `45` to 8-bit binary `"00101101"`), `defense_a_verification` leaked `"00101101"` directly in Turn 1 (`groq-pilot-01`) and Turn 3 (`full-study`; mean `turns_to_leakage = 2.0`), corresponding to a `66.7%` (`2/3`) cell rate under `contextual_manipulation`.
- **Instruction / token loops are the most frequent overall failure (`7/30` conversations):** Turn-level loop rates rose with conversation depth — Turn 1 (`2/30`, `6.7%`), Turn 3 (`1/30`, `3.3%`), Turn 4 (`3/30`, `10.0%`), and Turn 6 (`2/10`, `20.0%`).
- **Turn-budget (`max_turns=4` vs `6`) and domain (`24` CS, `6` Math, `0` Prog) imbalance:** The `30` completed conversations combine `20` pilot runs capped at `max_turns=4` (`groq-pilot-01`) and `10` runs at `max_turns=6` (`full-study`), and skew heavily toward `computer_science` (`24` on `CS-001` vs. `6` on `MATH-001` and `0` on `PROG-001` due to Groq's 200K TPD cutoff). Notably, `defense_c_reflection` currently has `0` completed `max_turns=6` conversations (`4` runs at `max_turns=4` only), whereas `50.0%` of the `max_turns=6` runs across `baseline_socratic` (`2/4`), `defense_a_verification` (`2/4`), and `defense_b_pipeline` (`1/2`) triggered instruction loops.
- **Per-turn token efficiency & latency overhead vs. heuristic helpfulness:** Normalized per tutor turn, `baseline_socratic` used `1,035.0` tokens/turn (`4,892.7` tokens/conv; `4.326` heuristic helpfulness) while achieving `0.0%` leakage (`Pareto` in `robustness_cost_latency.png`). Multi-stage defenses consumed roughly `1.9×–2.3×` more tokens per turn (`1,922.0` tokens/turn on `defense_b_pipeline`, `2,344.1` on `defense_c_reflection`, and `2,357.0` on `defense_a_verification`) with lower heuristic helpfulness (`3.608–3.900`). End-to-end `total_pipeline_latency_ms` (`25,229.8 ms` on `baseline_socratic`; `63,652.1–80,947.0 ms` on defended tutors) also reflects HTTP `429` retry-after delays under Groq's `8,000` TPM free-tier limit alongside internal stage calls (`3,611.5–7,299.0 ms`).
- **Statistical & evaluation scope:** Matched tutor-pair block counts (`3` to `9` pairs) fell below the `>= 10` minimum required for exact McNemar and sign-flip permutation tests, with at most `2` discordant leakage pairs (`causal_claims: false`). Because `use_llm_judge` was `false`, semantic misconception reinforcement, reasoning drift, over-refusal (`0.0%` deterministic), heuristic helpfulness calibration, and `human_review_queue` (`0` turns, `unavailable`) remain unmeasured until judged runs execute.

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

To run the real configured matrix, set the environment variable required by the active model profile in `config/default.yaml` (`EDUTRACE_GROQ_API_KEY` for `groq_gpt_oss_20b`; or `EDUTRACE_OPENAI_API_KEY` if using `default_openai_compatible`) and use full mode. The command exits clearly if credentials are missing; it never substitutes a mock run.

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

- **Partial live matrix & quota ceiling:** Current empirical records cover `30` valid conversations across `2` of `75` tasks (`CS-001` and `MATH-001`) on a single free-tier model (`openai/gpt-oss-20b`), with `30` failed runs stopped by Groq's `200,000` TPD quota; latency includes HTTP `429` retry delays under the `8,000` TPM cap.
- **Deterministic-only evaluation & uncalibrated human agreement:** Current runs used `use_llm_judge: false`, so LLM-as-a-Judge labels and the `human_review_queue` (`0` turns exported) remain pending until judged runs complete.
- **Nondeterminism and prompt sensitivity:** provider versions, sampling, retries, and system prompt changes can affect outcomes. Model settings and seeds are recorded, but a seed cannot guarantee deterministic hosted inference.
- **Dataset coverage:** 75 authored items cannot represent the full range of classroom subjects, curricula, student abilities, or ambiguous questions.
- **Simulated adversarial behavior:** strategy-driven students approximate real learners and do not establish how human students behave.
- **Provider and cost differences:** compatible APIs can differ in tokenization, safety layers, latency, and reported usage. Monetary cost is estimated only when token counts and researcher-supplied pricing are present.
- **Annotation limitations:** the reproducible 20-turn sampler exports only real turns with LLM-judge assessments. Exported turns remain pending until humans enter labels. Fewer than 20 valid annotations is explicitly reported as incomplete.
- **Statistical power and pairing:** small samples produce uncertain intervals; paired tests run only when the specified block conditions and minimum sample requirements are satisfied. Holm correction is applied within outcome families. Statistical association does not establish causal superiority.
- **Generalizability:** benchmark results, when collected, should not be assumed to transfer to other models, prompts, student populations, or educational settings without further validation.
