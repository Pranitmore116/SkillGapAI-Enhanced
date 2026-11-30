#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"

MODE="${1:-smoke}"
case "$MODE" in
  smoke|full|analysis-only) ;;
  *) echo "Usage: ./run_all.sh [smoke|full|analysis-only]" >&2; exit 2 ;;
esac

step() {
  local label="$1"
  shift
  printf '\n==> %s\n' "$label"
  "$@"
}

step "Check required Python dependencies" python -c 'import yaml, numpy, matplotlib; print("Python dependencies available")'

if [[ "$MODE" != "analysis-only" ]]; then
  step "Validate configuration" python run_experiment.py validate-config
  step "Validate dataset" python run_experiment.py validate-dataset
  step "Run complete offline test suite" python -m pytest --basetemp .pytest-run tests -q
  step "Verify CLI discovery" python run_experiment.py list-defenses
  if [[ "$MODE" == "smoke" ]]; then
    echo "The test suite includes a deterministic mock-client software smoke run; it creates no research evidence."
    step "Verify deterministic experiment runner smoke test" python -m pytest --basetemp .pytest-run tests/test_experiment_engine.py::test_runner_executes_saves_transcripts_csvs_and_checkpoints -q
    step "Create zero-data-aware quality report" python -m analysis.cli quality
    exit 0
  fi
  RUN_ID="${EDUTRACE_RUN_ID:-full-study}"
  echo "Using run id '$RUN_ID'; reuse EDUTRACE_RUN_ID to resume the same matrix."
  step "Run configured real model matrix (never substitutes mocks)" python run_experiment.py run --mode full --run-id "$RUN_ID"
fi

step "Validate raw experiment records and report quality" python -m analysis.cli quality
step "Run analysis, confidence intervals, sensitivity report, figures, and annotation sampling" python -m analysis.cli analyze
