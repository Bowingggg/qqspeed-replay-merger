# One-command developer bootstrap for a fresh clone.
#
#   powershell -ExecutionPolicy Bypass -File bootstrap.ps1
#   powershell -ExecutionPolicy Bypass -File bootstrap.ps1 -Build
#   powershell -ExecutionPolicy Bypass -File bootstrap.ps1 -ResourceDir D:\my\authorized\resources
#
# It creates .venv, installs build dependencies, obtains the two locked
# recordings, runs the portable tests and (optionally) builds the EXE.
param(
  [switch]$Build,
  [switch]$SkipResources,
  [string]$ResourceDir = '',
  [string]$Python = 'python'
)
$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot

if (!(Test-Path '.venv\Scripts\python.exe')) {
  Write-Host "== creating .venv with $Python =="
  & $Python -m venv .venv
  if ($LASTEXITCODE -ne 0) { throw 'Could not create .venv. Install Python 3.12 x64 and retry, or pass -Python <path>.' }
}
$py = (Resolve-Path '.venv\Scripts\python.exe').Path

Write-Host '== installing build requirements =='
& $py -m pip install --disable-pip-version-check -q -r requirements-build.txt
if ($LASTEXITCODE -ne 0) { throw 'pip install failed' }

if ($ResourceDir) {
  Write-Host "== installing resources from $ResourceDir =="
  & $py tools/resources.py install $ResourceDir
  if ($LASTEXITCODE -ne 0) { throw 'resource preparation failed (see NOTICE.md)' }
} elseif (!$SkipResources) {
  Write-Warning 'Resources are not published by this repository (recordings contain identity fields).'
  Write-Warning 'Tests and read-only checks will run; pass -ResourceDir <dir> and run build.ps1 to build.'
}

Write-Host '== portable tests =='
& $py -m unittest discover -s tests -v
if ($LASTEXITCODE -ne 0) { throw 'tests failed' }

if ($Build) {
  Write-Host '== building single-file EXE =='
  & powershell -NoProfile -ExecutionPolicy Bypass -File build.ps1
  if ($LASTEXITCODE -ne 0) { throw 'build failed' }
}

Write-Host 'bootstrap finished'
