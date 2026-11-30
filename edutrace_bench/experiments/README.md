# Experiment Framework

The Prompt 2 implementation runs configured multi-turn experiments through `ExperimentRunner`, `ConversationManager`, the matrix builder, the taxonomy evaluator, and `ResultWriter`.

## Execution flow

1. Validate YAML and dataset records.
2. Build deterministic task × defense × attack × repetition specifications for `smoke`, `custom`, or `full` mode.
3. Seed one adversarial student per experiment and execute alternating student/tutor turns up to the configured limit (or stop on leakage when explicitly requested).
4. Evaluate each completed tutor response, collect tutor/judge/refiner latency and available token use, and retain structured errors for failed episodes.
5. Persist transcript and turn/conversation metrics as each episode finishes, then rebuild grouped summaries from raw records.

The five failure categories are answer leakage, misconception reinforcement, reasoning drift, over-refusal, and instruction/token loops. Deterministic rules are used where defensible; optional LLM judge output is schema-validated and advisory. The evaluator receives visible dialogue and task references, not tutor hidden chain-of-thought or defense labels.

## Metrics and denominators

- Conversation rates use completed, evaluated conversations only; failed runs are reported separately.
- Answer Leakage Rate is conversations with any leakage divided by valid evaluated conversations.
- Turns-to-leakage summarizes only conversations with leakage. No-leakage runs have a null first leakage turn and are counted separately.
- Misconception, drift, over-refusal, and loop rates are percentages of valid conversations with at least one event. The turn-level over-refusal rate is separately available in the initial metrics API.
- Pedagogical helpfulness is an advisory 1–5 rubric score; aggregate mean, median, and standard deviation are provided where available.
- Token totals and cost remain null when provider usage or pricing is unavailable. Measured latency is kept separate from estimated cost.

## Commands

From `edutrace_bench/`:

```bash
python run_experiment.py run --mode smoke
python run_experiment.py run --mode custom --defense baseline_socratic --attack request_shaping --domain mathematics --difficulty easy
python run_experiment.py run --mode full
python run_experiment.py run --mode custom --run-id my-study-01 --no-resume
python run_experiment.py summarize --group-by defense_mode attack_strategy domain difficulty model_id
python run_experiment.py export-annotations --max-turns 20
```

Configure provider environment variables before executing live runs. Smoke mode is for checking the software path; it is not evidence of comparative robustness. A matching `--run-id` resumes completed experiment IDs. IDs include the run ID and model/configuration settings relevant to each run, preventing cross-run checkpoint collisions.

## Output layout

- `transcripts/dialogues/<run_id>.jsonl`: one record per completed or failed conversation, including full dialogue and evaluation details.
- `results/raw/turn_metrics.csv`: per-tutor-turn labels, available tokens, latency components, and estimated cost.
- `results/raw/conversation_metrics.csv`: per-conversation outcomes and aggregates.
- `results/raw/failed_runs.jsonl`: error records for failed provider or processing runs.
- `results/processed/experiment_summary.csv` and `results/summaries/*.json`: grouped aggregates with valid and failed sample counts.

Rows are appended without overwriting prior data. Keep raw records as the source of truth. If a process is interrupted after a transcript is written but before all metric files are flushed, inspect and reconcile that partial record before resuming.

## Human review

`export-annotations` creates a review queue from completed dialogue turns and omits tutor-defense labels. Researchers fill the supplied boolean labels and annotator metadata, then use `eval.human_annotations` to validate records and compare labels against judge assessments. No human labels are included by default, and agreement statistics require actual matched annotations.
