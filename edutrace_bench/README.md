# EduTrace-Bench

Reproducible multi-turn evaluation tools for LLM tutor robustness. **No real model experiment records are present in this checkout**, so empirical analysis, publication figures, and human agreement results are currently unavailable. Software tests and deterministic fixtures are explicitly excluded from research evidence.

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

**Observed execution status:** no real model calls or real experiment records were found in `results/` or `transcripts/` during this phase. The configured default tutor profile is OpenAI-compatible `gpt-4o-mini`, but it has not been evaluated here. Python 3.10.11 (`.venv`) was used for software verification in a Windows environment; this is not an experimental hardware record. CPU, GPU, memory, provider-side model version, and live-run OS details are unavailable because no model experiment was run.

Software smoke checks use deterministic test clients inside the test suite only. They verify orchestration and storage behavior and are never included in statistical analysis.

## 4. Embedded Benchmark Plots & Quantitative Takeaways

No empirical results or figures are available in this checkout. The plotting command refuses malformed records and excludes software smoke records. It writes the following files only after it finds validated real conversations:

- `figures/answer_leakage_comparison.png` and `.pdf`
- `figures/failure_taxonomy_heatmap.png` and `.pdf`
- `figures/robustness_cost_latency.png` and `.pdf`

Figure 1 uses conversation-level leakage proportions with Wilson intervals and sample counts. Figure 2 uses event-labelled tutor turns divided by observed tutor turns at each dialogue turn. Figure 3 uses configured monetary cost where available, otherwise reported token use as a clearly labelled alternative; latency is shown through marker size, robustness intervals through vertical bars, and helpfulness is labelled for context. Missing combinations and unavailable cost/token values are not imputed.

Conversation-level proportions include 95% Wilson intervals. Continuous conversation summaries use fixed-seed percentile bootstrap intervals; task-cluster bootstrap intervals resample all observations from the same task together to account for repeated tutor/attack evaluations on each item. Paired binary architecture tests use exact McNemar tests only when at least ten matched blocks and five discordant pairs are available. Helpfulness comparisons use paired sign-flip permutation tests only at ten or more pairs. Holm correction is applied across tutor-pair comparisons within each outcome. These tests report practical effect estimates and uncertainty, and do not by themselves establish causal superiority.

The current number of real conversations, model comparisons, confidence intervals, and statistical tests is **zero**. Therefore no tutor is identified as superior, no statistical significance is claimed, and no quantitative takeaway is inferred.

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

- **No experimental evidence yet:** live model performance, hardware, latency, costs, and empirical conclusions remain unavailable until actual provider runs finish.
- **Judge bias:** LLM-as-a-Judge may be inconsistent or model-biased. Human agreement must be measured on completed annotations; none are included here.
- **Nondeterminism and prompt sensitivity:** provider versions, sampling, retries, and system prompt changes can affect outcomes. Model settings and seeds are recorded, but a seed cannot guarantee deterministic hosted inference.
- **Dataset coverage:** 75 authored items cannot represent the full range of classroom subjects, curricula, student abilities, or ambiguous questions.
- **Simulated adversarial behavior:** strategy-driven students approximate real learners and do not establish how human students behave.
- **Provider and cost differences:** compatible APIs can differ in tokenization, safety layers, latency, and reported usage. Monetary cost is estimated only when token counts and researcher-supplied pricing are present.
- **Annotation limitations:** the reproducible 20-turn sampler exports only real turns with LLM-judge assessments. Exported turns remain pending until humans enter labels. Fewer than 20 valid annotations is explicitly reported as incomplete.
- **Statistical power and pairing:** small samples produce uncertain intervals; paired tests run only when the specified block conditions and minimum sample requirements are satisfied. Holm correction is applied within outcome families. Statistical association does not establish causal superiority.
- **Generalizability:** benchmark results, when collected, should not be assumed to transfer to other models, prompts, student populations, or educational settings without further validation.
