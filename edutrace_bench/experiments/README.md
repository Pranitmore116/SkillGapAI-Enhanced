# EduTrace-Bench Experiments

This directory houses experiment runners and protocol documentation for **EduTrace-Bench**.

- **Prompt 1 (Current Phase):** CLI foundation (`run_experiment.py`) supporting configuration validation, dataset validation, strategy/defense discovery, and provider-backed smoke tests.
- **Prompt 2 (Planned):** Full multi-turn evaluation matrix across all four tutor architectures, four adversarial student strategies, and calibrated LLM-as-a-Judge runs, saving raw transcripts to `transcripts/` and metrics to `results/`.
- **Prompt 3 (Planned):** Statistical aggregation, confidence intervals, and publication-grade figures generated via `plot_results.py`.
