#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"

MODE="${1:-smoke}"
case "$MODE" in
  smoke|full|analysis-only) ;;
  *) echo "Usage: ./run_all.sh [smoke|full|analysis-only]" >&2; exit 2 ;;
esac

if [[ -x ".venv/bin/python" ]]; then
  PYTHON_BIN=".venv/bin/python"
elif [[ -x "../.venv/bin/python" ]]; then
  PYTHON_BIN="../.venv/bin/python"
elif command -v python3 >/dev/null 2>&1; then
  PYTHON_BIN="python3"
else
  PYTHON_BIN="python"
fi

step() {
  local label="$1"
  shift
  printf '\n==> %s\n' "$label"
  "$@"
}

step "Check required Python dependencies ($PYTHON_BIN)" "$PYTHON_BIN" -c 'import yaml, numpy, matplotlib; print("Python dependencies available")'

if [[ "$MODE" != "analysis-only" ]]; then
  step "Validate configuration" "$PYTHON_BIN" run_experiment.py validate-config
  step "Validate dataset" "$PYTHON_BIN" run_experiment.py validate-dataset
  step "Run complete offline test suite" "$PYTHON_BIN" -m pytest --basetemp .pytest-run tests -q
  step "Verify CLI discovery" "$PYTHON_BIN" run_experiment.py list-defenses
  if [[ "$MODE" == "smoke" ]]; then
    echo "The test suite includes a deterministic mock-client software smoke run; it creates no research evidence."
    step "Verify deterministic experiment runner smoke test" "$PYTHON_BIN" -m pytest --basetemp .pytest-run tests/test_experiment_engine.py::test_runner_executes_saves_transcripts_csvs_and_checkpoints -q
    step "Create zero-data-aware quality report" "$PYTHON_BIN" -m analysis.cli quality
    exit 0
  fi
  RUN_ID="${EDUTRACE_RUN_ID:-full-study}"
  echo "Using run id '$RUN_ID'; reuse EDUTRACE_RUN_ID to resume the same matrix."
  step "Run configured real model matrix (never substitutes mocks)" "$PYTHON_BIN" run_experiment.py run --mode full --run-id "$RUN_ID"
fi

step "Validate raw experiment records and report quality" "$PYTHON_BIN" -m analysis.cli quality
step "Run analysis, confidence intervals, sensitivity report, figures, and annotation sampling" "$PYTHON_BIN" -m analysis.cli analyze
