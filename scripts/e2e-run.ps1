# e2e-run.ps1 - runs scripts/e2e-run.sh from PowerShell (task 9.58).
# All logic is in e2e-run.sh (single source): checking .env.e2e, stopping the dev stack without -v,
# bringing up the e2e stack, FLUSHALL, e2e_seed, Playwright with your arguments, then e2e-cleanup and the
# dev stack back. Exit code = Playwright exit code. Needs Git Bash (bash.exe from Git for Windows).
# Examples: scripts\e2e-run.ps1 e2e/lead.spec.ts --project=chromium    scripts\e2e-run.ps1 --grep @smoke
$root = Resolve-Path (Join-Path $PSScriptRoot '..')
$bash = $null
foreach ($candidate in @("$env:ProgramFiles\Git\bin\bash.exe", "${env:ProgramFiles(x86)}\Git\bin\bash.exe", "$env:LOCALAPPDATA\Programs\Git\bin\bash.exe")) {
    if ($candidate -and (Test-Path $candidate)) { $bash = $candidate; break }
}
if (-not $bash) {
    $found = Get-Command bash.exe -ErrorAction SilentlyContinue
    if ($found -and $found.Source -notmatch 'System32') { $bash = $found.Source }
}
if (-not $bash) {
    Write-Error 'Git Bash (bash.exe) not found. Install Git for Windows or run ./scripts/e2e-run.sh from Git Bash.'
    exit 1
}
Push-Location $root
try {
    & $bash 'scripts/e2e-run.sh' @args
    exit $LASTEXITCODE
} finally {
    Pop-Location
}
