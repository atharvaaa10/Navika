# scripts/mutation-check-phase7.ps1
# FolioPilot Phase 7: Mutation Check for Assistant Invariants, Grounding, and Loop Limits
# Evaluates test sensitivity against deliberate mutations:
#   Mutation 1: self.read_only: bool = True -> False in apps/api/app/ai/tools/registry.py
#   Mutation 2: CRORE_MULTIPLIER = Decimal("10000000") -> Decimal("1000000") in apps/api/app/ai/grounding.py
#   Mutation 3: ASSISTANT_MAX_TOOL_ITERATIONS: int = 6 -> 1 in apps/api/app/core/constants.py

$ErrorActionPreference = "Continue"

$DC = if (Get-Command "docker-compose" -ErrorAction SilentlyContinue) { "docker-compose" } else { "docker compose" }

Write-Host "================================================================" -ForegroundColor Cyan
Write-Host " FolioPilot Phase 7: Assistant Tools & Invariants Mutation Check" -ForegroundColor Cyan
Write-Host "================================================================" -ForegroundColor Cyan

# ==============================================================================
# MUTATION 1: Tool.read_only True -> False in app/ai/tools/registry.py
# ==============================================================================
Write-Host "`n>>> [MUTATION 1] Tool.read_only: True -> False in apps/api/app/ai/tools/registry.py" -ForegroundColor Yellow
$registryPath = "apps/api/app/ai/tools/registry.py"
$registryBackup = "$registryPath.bak"

Copy-Item -Path $registryPath -Destination $registryBackup -Force

try {
    $content = Get-Content -Path $registryPath -Raw
    if ($content -notmatch "self\.read_only:\s*bool\s*=\s*True") {
        Write-Error "Could not find self.read_only: bool = True in $registryPath"
    }
    $mutated = $content -replace "self\.read_only:\s*bool\s*=\s*True", "self.read_only: bool = False"
    Set-Content -Path $registryPath -Value $mutated -NoNewline

    Write-Host "--- Git Diff for Mutation 1 ---" -ForegroundColor Gray
    git diff --stat $registryPath
    git diff $registryPath

    Write-Host "`n--- Running Tests with Mutation 1 (EXPECTED TO FAIL) ---" -ForegroundColor Yellow
    & $DC exec -T api pytest tests/unit/test_tool_registry.py
    $mutation1ExitCode = $LASTEXITCODE

    Write-Host "`nMutation 1 Test Exit Code: Expected non-zero (failed) | Actual: $mutation1ExitCode" -ForegroundColor Gray
}
finally {
    Write-Host "`n--- Restoring $registryPath ---" -ForegroundColor Cyan
    Copy-Item -Path $registryBackup -Destination $registryPath -Force
    Remove-Item -Path $registryBackup -Force

    Write-Host "--- Git Diff after restore (should be empty) ---" -ForegroundColor Gray
    git diff --stat $registryPath

    Write-Host "`n--- Rerunning Tests after Restore (EXPECTED TO PASS) ---" -ForegroundColor Green
    & $DC exec -T api pytest tests/unit/test_tool_registry.py
    $restore1ExitCode = $LASTEXITCODE
    Write-Host "Restored Test Exit Code: Expected 0 (passed) | Actual: $restore1ExitCode" -ForegroundColor Gray
}

# ==============================================================================
# MUTATION 2: CRORE_MULTIPLIER 10000000 -> 1000000 in app/ai/grounding.py
# ==============================================================================
Write-Host "`n>>> [MUTATION 2] CRORE_MULTIPLIER: 10000000 -> 1000000 in apps/api/app/ai/grounding.py" -ForegroundColor Yellow
$groundingPath = "apps/api/app/ai/grounding.py"
$groundingBackup = "$groundingPath.bak"

Copy-Item -Path $groundingPath -Destination $groundingBackup -Force

try {
    $content = Get-Content -Path $groundingPath -Raw
    if ($content -notmatch "CRORE_MULTIPLIER\s*:\s*Decimal\s*=\s*Decimal\(\`"10000000\`"\)") {
        Write-Error "Could not find CRORE_MULTIPLIER in $groundingPath"
    }
    $mutated = $content -replace "CRORE_MULTIPLIER\s*:\s*Decimal\s*=\s*Decimal\(\`"10000000\`"\)", "CRORE_MULTIPLIER: Decimal = Decimal(`"1000000`")"
    Set-Content -Path $groundingPath -Value $mutated -NoNewline

    Write-Host "--- Git Diff for Mutation 2 ---" -ForegroundColor Gray
    git diff --stat $groundingPath
    git diff $groundingPath

    Write-Host "`n--- Running Tests with Mutation 2 (EXPECTED TO FAIL) ---" -ForegroundColor Yellow
    & $DC exec -T api pytest tests/unit/test_grounding.py
    $mutation2ExitCode = $LASTEXITCODE

    Write-Host "`nMutation 2 Test Exit Code: Expected non-zero (failed) | Actual: $mutation2ExitCode" -ForegroundColor Gray
}
finally {
    Write-Host "`n--- Restoring $groundingPath ---" -ForegroundColor Cyan
    Copy-Item -Path $groundingBackup -Destination $groundingPath -Force
    Remove-Item -Path $groundingBackup -Force

    Write-Host "--- Git Diff after restore (should be empty) ---" -ForegroundColor Gray
    git diff --stat $groundingPath

    Write-Host "`n--- Rerunning Tests after Restore (EXPECTED TO PASS) ---" -ForegroundColor Green
    & $DC exec -T api pytest tests/unit/test_grounding.py
    $restore2ExitCode = $LASTEXITCODE
    Write-Host "Restored Test Exit Code: Expected 0 (passed) | Actual: $restore2ExitCode" -ForegroundColor Gray
}

# ==============================================================================
# MUTATION 3: ASSISTANT_MAX_TOOL_ITERATIONS 6 -> 1 in app/core/constants.py
# ==============================================================================
Write-Host "`n>>> [MUTATION 3] ASSISTANT_MAX_TOOL_ITERATIONS: 6 -> 1 in apps/api/app/core/constants.py" -ForegroundColor Yellow
$constantsPath = "apps/api/app/core/constants.py"
$constantsBackup = "$constantsPath.bak"

Copy-Item -Path $constantsPath -Destination $constantsBackup -Force

try {
    $content = Get-Content -Path $constantsPath -Raw
    if ($content -notmatch "ASSISTANT_MAX_TOOL_ITERATIONS:\s*int\s*=\s*6") {
        Write-Error "Could not find ASSISTANT_MAX_TOOL_ITERATIONS in $constantsPath"
    }
    $mutated = $content -replace "ASSISTANT_MAX_TOOL_ITERATIONS:\s*int\s*=\s*6", "ASSISTANT_MAX_TOOL_ITERATIONS: int = 1"
    Set-Content -Path $constantsPath -Value $mutated -NoNewline

    Write-Host "--- Git Diff for Mutation 3 ---" -ForegroundColor Gray
    git diff --stat $constantsPath
    git diff $constantsPath

    Write-Host "`n--- Running Tests with Mutation 3 (EXPECTED TO FAIL) ---" -ForegroundColor Yellow
    & $DC exec -T api pytest tests/unit/test_assistant_loop.py -k test_assistant_loop_max_iterations_ceiling
    $mutation3ExitCode = $LASTEXITCODE

    Write-Host "`nMutation 3 Test Exit Code: Expected non-zero (failed) | Actual: $mutation3ExitCode" -ForegroundColor Gray
}
finally {
    Write-Host "`n--- Restoring $constantsPath ---" -ForegroundColor Cyan
    Copy-Item -Path $constantsBackup -Destination $constantsPath -Force
    Remove-Item -Path $constantsBackup -Force

    Write-Host "--- Git Diff after restore (should be empty) ---" -ForegroundColor Gray
    git diff --stat $constantsPath

    Write-Host "`n--- Rerunning Tests after Restore (EXPECTED TO PASS) ---" -ForegroundColor Green
    & $DC exec -T api pytest tests/unit/test_assistant_loop.py -k test_assistant_loop_max_iterations_ceiling
    $restore3ExitCode = $LASTEXITCODE
    Write-Host "Restored Test Exit Code: Expected 0 (passed) | Actual: $restore3ExitCode" -ForegroundColor Gray
}

$dirty = git status --short -- $registryPath $groundingPath $constantsPath
if ($mutation1ExitCode -eq 0 -or $mutation2ExitCode -eq 0 -or $mutation3ExitCode -eq 0 -or $restore1ExitCode -ne 0 -or $restore2ExitCode -ne 0 -or $restore3ExitCode -ne 0 -or -not [string]::IsNullOrWhiteSpace(($dirty | Out-String))) {
    Write-Host "MUTATION CHECK FAILED: mut=($mutation1ExitCode,$mutation2ExitCode,$mutation3ExitCode) res=($restore1ExitCode,$restore2ExitCode,$restore3ExitCode)" -ForegroundColor Red
    exit 1
}

Write-Host "`n================================================================" -ForegroundColor Cyan
Write-Host " Phase 7 Mutation Checks Completed Successfully                 " -ForegroundColor Cyan
Write-Host "================================================================" -ForegroundColor Cyan
exit 0
