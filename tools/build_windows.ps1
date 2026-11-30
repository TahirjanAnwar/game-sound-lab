# Builds dist\GameSoundLab.exe and checks it: the built exe runs its self-test (sound engine with the
# FFmpeg inside it, and the window's server) without opening a window. GitHub runs this for every release.
#   powershell -ExecutionPolicy Bypass -File tools\build_windows.ps1
$ErrorActionPreference = "Stop"
Set-Location (Split-Path $PSScriptRoot -Parent)

python -m pip install --quiet --upgrade pip
python -m pip install --quiet -r requirements.txt pyinstaller==6.22.3
if ($LASTEXITCODE -ne 0) { throw "pip install failed" }

python -m PyInstaller gamesoundlab.spec --noconfirm
if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed" }

$report = Join-Path $PWD "self-test.txt"
Remove-Item $report -ErrorAction SilentlyContinue
$test = Start-Process "dist\GameSoundLab.exe" -ArgumentList "--self-test", "`"$report`"" -Wait -PassThru
if (Test-Path $report) { Get-Content $report }
if ($test.ExitCode -ne 0) { throw "The built GameSoundLab.exe failed its self-test (exit code $($test.ExitCode))" }
$size = [math]::Round((Get-Item "dist\GameSoundLab.exe").Length / 1MB)
Write-Host "dist\GameSoundLab.exe is ready ($size MB)"
