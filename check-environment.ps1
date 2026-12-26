# Read-only current-PC prerequisites and optional model content verification.
# It never installs packages or opens the medical workspace database.
param([switch]$VerifyModels)
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
if (-not (Test-Path -LiteralPath '.venv\Scripts\python.exe')) {
    throw 'Python environment missing. Run setup.ps1 first.'
}
$diagnosticArguments = @('-m', 'backend.diagnostics')
if ($VerifyModels) { $diagnosticArguments += '--verify-models' }
& .\.venv\Scripts\python.exe @diagnosticArguments
exit $LASTEXITCODE
