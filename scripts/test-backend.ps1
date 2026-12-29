# Backend tests via .venv. DATABASE_URL/REDIS_URL must be EMPTY, not absent:
# the local .env is a docker template with hosts db/redis, and core/settings.py loads it via
# load_dotenv(override=False) and substitutes values if the variable is not in the environment.
# `$env:X = ''` in PowerShell removes the variable, so we run through ProcessStartInfo,
# where an empty value stays in the environment of the child process.
$root = Resolve-Path (Join-Path $PSScriptRoot '..')
$python = Join-Path $root '.venv\Scripts\python.exe'
if (-not (Test-Path $python)) {
    Write-Error ".venv not found ($python). Create it: python -m venv .venv; .venv\Scripts\pip install -r requirements.txt"
    exit 1
}

$psi = New-Object System.Diagnostics.ProcessStartInfo
$psi.FileName = $python
$psi.WorkingDirectory = $root.Path
$psi.UseShellExecute = $false
$psi.EnvironmentVariables['DATABASE_URL'] = ''
$psi.EnvironmentVariables['REDIS_URL'] = ''
$parts = @('manage.py', 'test') + $args
$psi.Arguments = ($parts | ForEach-Object { if ($_ -match '[\s"]') { '"' + ($_ -replace '"', '\"') + '"' } else { $_ } }) -join ' '

$proc = [System.Diagnostics.Process]::Start($psi)
$proc.WaitForExit()
exit $proc.ExitCode
