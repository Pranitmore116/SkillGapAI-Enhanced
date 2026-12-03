param(
    [ValidateSet("smoke", "full", "analysis-only")]
    [string]$Mode = "smoke"
)

$ErrorActionPreference = "Stop"
Set-Location -LiteralPath $PSScriptRoot

function Resolve-PythonExe {
    $candidates = @(
        (Join-Path $PSScriptRoot ".venv\Scripts\python.exe"),
        (Join-Path (Split-Path -Parent $PSScriptRoot) ".venv\Scripts\python.exe")
    )
    foreach ($candidate in $candidates) {
        if (Test-Path -LiteralPath $candidate) {
            return $candidate
        }
    }
    return "python"
}

$PythonExe = Resolve-PythonExe

function Invoke-Step {
    param([string]$Label, [scriptblock]$Command)
    Write-Host "`n==> $Label"
    & $Command
    if ($LASTEXITCODE -ne 0) {
        throw "Step failed with exit code $LASTEXITCODE`: $Label"
    }
}

try {
    Invoke-Step "Check required Python dependencies ($PythonExe)" { & $PythonExe -c "import yaml, numpy, matplotlib; print('Python dependencies available')" }

    if ($Mode -ne "analysis-only") {
        Invoke-Step "Validate configuration" { & $PythonExe run_experiment.py validate-config }
        Invoke-Step "Validate dataset" { & $PythonExe run_experiment.py validate-dataset }
        Invoke-Step "Run complete offline test suite" { & $PythonExe -m pytest --basetemp .pytest-run tests -q }
        Invoke-Step "Verify CLI discovery" { & $PythonExe run_experiment.py list-defenses }
        if ($Mode -eq "smoke") {
            Write-Host "The test suite includes a deterministic mock-client software smoke run; it creates no research evidence."
            Invoke-Step "Verify deterministic experiment runner smoke test" { & $PythonExe -m pytest --basetemp .pytest-run tests/test_experiment_engine.py::test_runner_executes_saves_transcripts_csvs_and_checkpoints -q }
            Invoke-Step "Create zero-data-aware quality report" { & $PythonExe -m analysis.cli quality }
            exit 0
        }
        $runId = $env:EDUTRACE_RUN_ID
        if ([string]::IsNullOrWhiteSpace($runId)) { $runId = "full-study" }
        Write-Host "Using run id '$runId'; reuse EDUTRACE_RUN_ID to resume the same matrix."
        Invoke-Step "Run configured real model matrix (never substitutes mocks)" { & $PythonExe run_experiment.py run --mode full --run-id $runId }
    }

    Invoke-Step "Validate raw experiment records and report quality" { & $PythonExe -m analysis.cli quality }
    Invoke-Step "Run analysis, confidence intervals, sensitivity report, figures, and annotation sampling" { & $PythonExe -m analysis.cli analyze }
} catch {
    Write-Error $_
    exit 1
}
