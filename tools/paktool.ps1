param(
  [Parameter(Mandatory)][ValidateSet('list','extract')][string]$Cmd,
  [string]$Pattern = '.',
  [string]$OutDir = '',
  [string]$PakFilter = '*.pak',
  [int]$Max = 0
)
$ErrorActionPreference = 'Stop'
$PakDir = 'C:\Program Files (x86)\Steam\steamapps\common\DragonSword  Awakening\DS\Content\Paks'
if (-not ('PakTool' -as [type])) { Add-Type -Path (Join-Path $PSScriptRoot 'PakTool.cs') }
[PakTool]::OodlePath = 'C:\Program Files (x86)\Steam\steamapps\common\Warhammer 40,000 DARKTIDE\binaries\oo2core_9_win64.dll'
$rx = [regex]::new($Pattern, 'IgnoreCase')
$n = 0
foreach ($pak in Get-ChildItem $PakDir -Filter $PakFilter) {
  foreach ($e in [PakTool]::ListPak($pak.FullName)) {
    if (-not $rx.IsMatch($e.Path)) { continue }
    if ($Cmd -eq 'list') {
      "{0}`t{1}`t{2}`t{3}`t{4}`t{5}" -f $pak.BaseName, $e.Path, $e.USize, $e.Methods[$e.Method], $e.Encrypted, $e.Blocks.Count
    } else {
      $dst = Join-Path $OutDir $e.Path
      New-Item -ItemType Directory -Force (Split-Path $dst) | Out-Null
      try { [IO.File]::WriteAllBytes($dst, [PakTool]::Read($e)) } catch { Write-Warning "$($e.Path): $($_.Exception.Message)" }
    }
    $n++; if ($Max -and $n -ge $Max) { return }
  }
}
Write-Host "$Cmd matched $n files"
