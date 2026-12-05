# scripts/mutation-check-phase6.ps1
# FolioPilot Phase 6: Mutation Check for Rebalance, Risk, and Goals Tests
# Evaluates test sensitivity against deliberate mutations:
#   Mutation 1: DRIFT_DIVISOR changed from 2 to 1 in apps/api/app/core/constants.py
#   Mutation 2: Concentration band `>= threshold` changed to `> threshold` in apps/api/app/services/risk.py
#   Mutation 3: GOAL_SIP_AT_PERIOD_START flipped from True to False in apps/api/app/core/constants.py

$ErrorActionPreference = "Continue"

$DC = if (Get-Command "docker-compose" -ErrorAction SilentlyContinue) { "docker-compose" } else { "docker compose" }

Write-Host "========================================================" -ForegroundColor Cyan
Write-Host " FolioPilot Phase 6: Rebalance, Risk & Goals Mutation Check " -ForegroundColor Cyan
Write-Host "========================================================" -ForegroundColor Cyan

# ==============================================================================
# MUTATION 1: DRIFT_DIVISOR 2 -> 1 in app/core/constants.py
# ==============================================================================
Write-Host "`n>>> [MUTATION 1] DRIFT_DIVISOR: Decimal('2') -> Decimal('1') in apps/api/app/core/constants.py" -ForegroundColor Yellow
$constantsPath = "apps/api/app/core/constants.py"
$constantsBackup = "$constantsPath.bak"

Copy-Item -Path $constantsPath -Destination $constantsBackup -Force

try {
    $content = Get-Content -Path $constantsPath -Raw
    if ($content -notmatch "DRIFT_DIVISOR:\s*Decimal\s*=\s*Decimal\(\`"2\`"\)") {
        Write-Error "Could not find DRIFT_DIVISOR = Decimal('2') in $constantsPath"
    }
    $mutated = $content -replace "DRIFT_DIVISOR:\s*Decimal\s*=\s*Decimal\(\`"2\`"\)", "DRIFT_DIVISOR: Decimal = Decimal(`"1`")"
    Set-Content -Path $constantsPath -Value $mutated -NoNewline

    Write-Host "--- Git Diff for Mutation 1 ---" -ForegroundColor Gray
    git diff --stat $constantsPath
    git diff $constantsPath

    Write-Host "`n--- Running Tests with Mutation 1 (EXPECTED TO FAIL) ---" -ForegroundColor Yellow
    & $DC exec -T api pytest tests/unit/test_rebalance.py
    $mutation1ExitCode = $LASTEXITCODE

    Write-Host "`nMutation 1 Test Exit Code: Expected non-zero (failed) | Actual: $mutation1ExitCode" -ForegroundColor Gray
}
finally {
    Write-Host "`n--- Restoring $constantsPath ---" -ForegroundColor Cyan
    Copy-Item -Path $constantsBackup -Destination $constantsPath -Force
    Remove-Item -Path $constantsBackup -Force

    Write-Host "--- Git Diff after restore (should be empty) ---" -ForegroundColor Gray
    git diff --stat $constantsPath

    Write-Host "`n--- Rerunning Tests after Restore (EXPECTED TO PASS) ---" -ForegroundColor Green
    & $DC exec -T api pytest tests/unit/test_rebalance.py
    $restore1ExitCode = $LASTEXITCODE
    Write-Host "Restored Test Exit Code: Expected 0 (passed) | Actual: $restore1ExitCode" -ForegroundColor Gray
}

# ==============================================================================
# MUTATION 2: Concentration band `>= threshold` -> `> threshold` in app/services/risk.py
# ==============================================================================
Write-Host "`n>>> [MUTATION 2] Concentration band '>=' -> '>' in apps/api/app/services/risk.py" -ForegroundColor Yellow
$riskPath = "apps/api/app/services/risk.py"
$riskBackup = "$riskPath.bak"

Copy-Item -Path $riskPath -Destination $riskBackup -Force

try {
    $content = Get-Content -Path $riskPath -Raw
    if ($content -notmatch "if largest_share_pct >= threshold:") {
        Write-Error "Could not find 'if largest_share_pct >= threshold:' in $riskPath"
    }
    $mutated = $content -replace "if largest_share_pct >= threshold:", "if largest_share_pct > threshold:"
    Set-Content -Path $riskPath -Value $mutated -NoNewline

    Write-Host "--- Git Diff for Mutation 2 ---" -ForegroundColor Gray
    git diff --stat $riskPath
    git diff $riskPath

    Write-Host "`n--- Running Tests with Mutation 2 (EXPECTED TO FAIL) ---" -ForegroundColor Yellow
    & $DC exec -T api pytest tests/unit/test_risk.py
    $mutation2ExitCode = $LASTEXITCODE

    Write-Host "`nMutation 2 Test Exit Code: Expected non-zero (failed) | Actual: $mutation2ExitCode" -ForegroundColor Gray
}
finally {
    Write-Host "`n--- Restoring $riskPath ---" -ForegroundColor Cyan
    Copy-Item -Path $riskBackup -Destination $riskPath -Force
    Remove-Item -Path $riskBackup -Force

    Write-Host "--- Git Diff after restore (should be empty) ---" -ForegroundColor Gray
    git diff --stat $riskPath

    Write-Host "`n--- Rerunning Tests after Restore (EXPECTED TO PASS) ---" -ForegroundColor Green
    & $DC exec -T api pytest tests/unit/test_risk.py
    $restore2ExitCode = $LASTEXITCODE
    Write-Host "Restored Test Exit Code: Expected 0 (passed) | Actual: $restore2ExitCode" -ForegroundColor Gray
}

# ==============================================================================
# MUTATION 3: GOAL_SIP_AT_PERIOD_START True -> False in app/core/constants.py
# ==============================================================================
Write-Host "`n>>> [MUTATION 3] GOAL_SIP_AT_PERIOD_START: True -> False in apps/api/app/core/constants.py" -ForegroundColor Yellow
Copy-Item -Path $constantsPath -Destination $constantsBackup -Force

try {
    $content = Get-Content -Path $constantsPath -Raw
    if ($content -notmatch "GOAL_SIP_AT_PERIOD_START:\s*bool\s*=\s*True") {
        Write-Error "Could not find GOAL_SIP_AT_PERIOD_START = True in $constantsPath"
    }
    $mutated = $content -replace "GOAL_SIP_AT_PERIOD_START:\s*bool\s*=\s*True", "GOAL_SIP_AT_PERIOD_START: bool = False"
    Set-Content -Path $constantsPath -Value $mutated -NoNewline

    Write-Host "--- Git Diff for Mutation 3 ---" -ForegroundColor Gray
    git diff --stat $constantsPath
    git diff $constantsPath

    Write-Host "`n--- Running Tests with Mutation 3 (EXPECTED TO FAIL) ---" -ForegroundColor Yellow
    & $DC exec -T api pytest tests/unit/test_goal_projection.py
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
    & $DC exec -T api pytest tests/unit/test_goal_projection.py
    $restore3ExitCode = $LASTEXITCODE
    Write-Host "Restored Test Exit Code: Expected 0 (passed) | Actual: $restore3ExitCode" -ForegroundColor Gray
}

$dirty = git status --short -- $constantsPath $riskPath
if ($mutation1ExitCode -eq 0 -or $mutation2ExitCode -eq 0 -or $mutation3ExitCode -eq 0 -or $restore1ExitCode -ne 0 -or $restore2ExitCode -ne 0 -or $restore3ExitCode -ne 0 -or -not [string]::IsNullOrWhiteSpace(($dirty | Out-String))) {
    Write-Host "MUTATION CHECK FAILED: mut=($mutation1ExitCode,$mutation2ExitCode,$mutation3ExitCode) res=($restore1ExitCode,$restore2ExitCode,$restore3ExitCode)" -ForegroundColor Red
    exit 1
}

Write-Host "`n========================================================" -ForegroundColor Cyan
Write-Host " Phase 6 Mutation Checks Completed Successfully         " -ForegroundColor Cyan
Write-Host "========================================================" -ForegroundColor Cyan
exit 0
