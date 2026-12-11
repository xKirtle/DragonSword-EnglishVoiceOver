# Encode a folder of WAVs into cooked Bink Audio SoundWaves (UE 5.3).
#   .\encode.ps1 -WavRoot <folder mirroring Sound/Voice/...> [-Quality 80] [-EngineDir "$env:USERPROFILE\Epic Games\UE_5.3"]
# Unreal's cooker fails on paths over 260 characters, so the project is mirrored to a short
# working folder (default %TEMP%\VOEnc) and run from there.
# Output: <WorkDir>\Saved\Cooked\Windows\VOEnc\Content\Sound\...\*.uasset/.uexp/.ubulk
param(
  [Parameter(Mandatory)][string]$WavRoot,
  [string]$EngineDir = "$env:USERPROFILE\Epic Games\UE_5.3",
  [string]$WorkDir = "$env:TEMP\VOEnc",
  [int]$Quality = 80
)
$ErrorActionPreference = 'Stop'
$editor = Join-Path $EngineDir 'Engine\Binaries\Win64\UnrealEditor-Cmd.exe'
if (-not (Test-Path $editor)) { throw "UnrealEditor-Cmd.exe not found under $EngineDir" }

# mirror the project (config, scripts, .uproject) into the short working folder
New-Item -ItemType Directory -Force $WorkDir | Out-Null
Copy-Item (Join-Path $PSScriptRoot 'Config') $WorkDir -Recurse -Force
Copy-Item (Join-Path $PSScriptRoot 'Scripts') $WorkDir -Recurse -Force
Copy-Item (Join-Path $PSScriptRoot 'VOEncoder.uproject') (Join-Path $WorkDir 'VOEnc.uproject') -Force
$project = Join-Path $WorkDir 'VOEnc.uproject'

# start from a clean slate so only this batch is cooked
Remove-Item (Join-Path $WorkDir 'Content'), (Join-Path $WorkDir 'Saved\Cooked') -Recurse -Force -ErrorAction SilentlyContinue

$env:VO_SRC = (Resolve-Path $WavRoot).Path
$env:VO_QUALITY = "$Quality"
& $editor $project -run=pythonscript -script="$WorkDir\Scripts\import_wavs.py" -unattended -nop4 -nosplash -stdout
if ($LASTEXITCODE) { throw "import failed ($LASTEXITCODE)" }
& $editor $project -run=cook -targetplatform=Windows -unversioned -unattended -nop4 -nosplash -stdout
if ($LASTEXITCODE) { throw "cook failed ($LASTEXITCODE)" }
Write-Host "cooked into $(Join-Path $WorkDir 'Saved\Cooked\Windows\VOEnc\Content')"
