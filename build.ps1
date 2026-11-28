$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot

# Prefer the project venv; fall back to whatever python is on PATH so that a
# plain checkout can still run --diagnose / tests without a venv.
$py = if (Test-Path '.venv\Scripts\python.exe') { (Resolve-Path '.venv\Scripts\python.exe').Path } else { 'python' }

& $py tools/resources.py verify
if ($LASTEXITCODE -ne 0) {
  throw 'Missing or mismatched authorized resources. Run bootstrap.ps1, or see NOTICE.md (tools/resources.py fetch | install <dir>).'
}

& $py launch.py --diagnose
if ($LASTEXITCODE -ne 0) { throw 'ASSET_DIAGNOSE_FAILED' }

$version = (Get-Content VERSION -Raw).Trim()
$gui = Get-Content 'qqmerge/gui.py' -Raw
if ($gui -notmatch [regex]::Escape("v$version")) { throw "GUI title does not advertise v$version" }
$launch = Get-Content 'launch.py' -Raw
if ($launch -notmatch [regex]::Escape("v$version")) { throw "launch.py startup log does not advertise v$version" }

& $py -m nuitka --standalone --onefile --assume-yes-for-downloads --msvc=latest --windows-console-mode=disable --enable-plugin=tk-inter --follow-imports --include-package=qqmerge --include-package=savmerge --include-module=plain_6c7_r15 --include-module=r15_child_grammars --include-module=qqtea --include-package-data=qqmerge --include-data-dir='qqmerge/resources=qqmerge/resources' --include-data-files='QQSpeed_Merger.ico=QQSpeed_Merger.ico' --windows-icon-from-ico='QQSpeed_Merger.ico' --windows-file-version="$version.0" --windows-product-version="$version.0" --windows-product-name='QQSpeed Replay Merger' --windows-file-description='QQSpeed Replay Merger' --output-dir=dist --output-filename="QQSpeed_Merger_v$version.exe" launch.py
if ($LASTEXITCODE -ne 0) { throw 'BUILD_FAILED' }

$exe = "dist/QQSpeed_Merger_v$version.exe"
if ((Get-Item $exe).Length -ge 99000000) { throw 'EXE_TOO_LARGE' }
Get-FileHash -Algorithm SHA256 $exe
(Get-Item $exe).VersionInfo | Select-Object FileVersion, ProductVersion
