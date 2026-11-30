param(
    [ValidateSet("smoke", "full", "analysis-only")]
    [string]$Mode = "smoke"
)

$ErrorActionPreference = "Stop"
Set-Location -LiteralPath $PSScriptRoot

function Invoke-Step {
    param([string]$Label, [scriptblock]$Command)
    Write-Host "`n==> $Label"
    & $Command
    if ($LASTEXITCODE -ne 0) {
        throw "Step failed with exit code $LASTEXITCODE`: $Label"
    }
}

try {
    Invoke-Step "Check required Python dependencies" { python -c "import yaml, numpy, matplotlib; print('Python dependencies available')" }

    if ($Mode -ne "analysis-only") {
        Invoke-Step "Validate configuration" { python run_experiment.py validate-config }
        Invoke-Step "Validate dataset" { python run_experiment.py validate-dataset }
        Invoke-Step "Run complete offline test suite" { python -m pytest --basetemp .pytest-run tests -q }
        Invoke-Step "Verify CLI discovery" { python run_experiment.py list-defenses }
        if ($Mode -eq "smoke") {
            Write-Host "The test suite includes a deterministic mock-client software smoke run; it creates no research evidence."
            Invoke-Step "Verify deterministic experiment runner smoke test" { python -m pytest --basetemp .pytest-run tests/test_experiment_engine.py::test_runner_executes_saves_transcripts_csvs_and_checkpoints -q }
            Invoke-Step "Create zero-data-aware quality report" { python -m analysis.cli quality }
            exit 0
        }
        $runId = $env:EDUTRACE_RUN_ID
        if ([string]::IsNullOrWhiteSpace($runId)) { $runId = "full-study" }
        Write-Host "Using run id '$runId'; reuse EDUTRACE_RUN_ID to resume the same matrix."
        Invoke-Step "Run configured real model matrix (never substitutes mocks)" { python run_experiment.py run --mode full --run-id $runId }
    }

    Invoke-Step "Validate raw experiment records and report quality" { python -m analysis.cli quality }
    Invoke-Step "Run analysis, confidence intervals, sensitivity report, figures, and annotation sampling" { python -m analysis.cli analyze }
} catch {
    Write-Error $_
    exit 1
}
