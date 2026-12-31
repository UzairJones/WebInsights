# Builds the Windows app into dist\:
#   WebInsights\WebInsights.exe             the app, ready to run
#   WebInsights-<version>-windows.zip       the same folder, to share
#   WebInsights-<version>-setup.exe         an installer, if Inno Setup 6.5.2 or newer is found (https://jrsoftware.org/isinfo.php)
# Needs Python 3.14 or newer: the app gets its own copy of Python, and older ones for Windows come with an outdated OpenSSL.
# Another one than the "python" on this computer can be given with -Python, for instance from https://www.nuget.org/packages/python
param([string]$InnoSetup = "", [string]$Python = "python")
$ErrorActionPreference = "Stop"
$root = Split-Path $PSScriptRoot -Parent
$venv = Join-Path $root ".venv"
$own = Join-Path $venv "Scripts\python.exe"
$dist = Join-Path $root "dist"

function Invoke-Checked([string]$Program, [string[]]$Arguments) {
    & $Program @Arguments
    if ($LASTEXITCODE -ne 0) { throw "$Program failed with exit code $LASTEXITCODE" }
}

if (-not (Test-Path $own)) { Invoke-Checked $Python @("-m", "venv", $venv) }
& $own -c "import sys; sys.exit(sys.version_info < (3, 14))"
if ($LASTEXITCODE -ne 0) { throw "$venv was made with an older Python. Delete that folder and run this again with Python 3.14 or newer." }
# The lock file names every package with its fingerprint, so a changed one is refused
Invoke-Checked $own @("-m", "pip", "install", "--quiet", "--disable-pip-version-check", "--require-hashes",
    "-r", (Join-Path $PSScriptRoot "requirements.lock"))
Invoke-Checked $own @("-m", "PyInstaller", "--noconfirm", "--log-level", "WARN", "--distpath", $dist,
    "--workpath", (Join-Path $root "build"), (Join-Path $PSScriptRoot "webinsights.spec"))

$app = Join-Path $dist "WebInsights"
$version = (Get-Item (Join-Path $app "WebInsights.exe")).VersionInfo.ProductVersion.Trim()
$zip = Join-Path $dist "WebInsights-$version-windows"
# Python packs it because Windows PowerShell writes the paths with backslashes, which some unzip programs misread
Invoke-Checked $own @("-c", "import shutil, sys; shutil.make_archive(sys.argv[1], 'zip', sys.argv[2], 'WebInsights')", $zip, $dist)
Write-Host "Built $zip.zip"

if (-not $InnoSetup) {
    $InnoSetup = @("${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe", "$env:ProgramFiles\Inno Setup 6\ISCC.exe",
        "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe") | Where-Object { Test-Path $_ } | Select-Object -First 1
}
if ($InnoSetup) {
    Invoke-Checked $InnoSetup @("/Qp", "/DAppVersion=$version", (Join-Path $PSScriptRoot "installer.iss"))
    Write-Host "Built $(Join-Path $dist "WebInsights-$version-setup.exe")"
} else {
    Write-Host "Inno Setup 6 was not found, so no installer was made."
}
