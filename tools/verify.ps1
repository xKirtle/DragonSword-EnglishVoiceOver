param($Pak, $Root)
Add-Type -Path (Join-Path $PSScriptRoot 'PakTool.cs')
$ok = 0
foreach ($e in [PakTool]::ListPak($Pak)) {
  $rel = $e.Path -replace '^DS/Content/', ''
  $want = [IO.File]::ReadAllBytes((Join-Path $Root $rel)); $got = [PakTool]::Read($e)
  $same = [Linq.Enumerable]::SequenceEqual([byte[]]$want, [byte[]]$got)
  "{0}  {1} bytes  match={2}" -f $e.Path, $got.Length, $same; if ($same) { $ok++ }
}
"$ok files verified"
