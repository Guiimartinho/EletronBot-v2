<#
.SYNOPSIS
  Regenerates the KiCad projects in 1.Hardware/kicad from the Altium projects in legacy/1.Hardware.

.DESCRIPTION
  For each board: copies the Altium project files to a work folder (the originals are
  never opened in place), imports them with import_altium.ps1 (KiCad GUI, hands off),
  then cleans the result with postprocess_import.py into 1.Hardware/kicad/<folder>.

  Existing output folders are replaced only with -Force. Windows and KiCad 10 only.

.EXAMPLE
  .\convert_all.ps1 -KiCadBin 'C:\Program Files\KiCad\10.0\bin' -Force
  .\convert_all.ps1 -KiCadBin 'C:\Program Files\KiCad\10.0\bin' -Board ServoDrive -Force
#>
param(
  [string]$KiCadBin = "$env:ProgramFiles\KiCad\10.0\bin",
  [string[]]$Board = @('BaseConnector', 'ElectronBot', 'SensorBoard', 'ServoDrive', 'ServoDrive-DK'),
  [string]$WorkDir = (Join-Path $env:TEMP 'electronbot-kicad-conversion'),
  [switch]$Force
)
$ErrorActionPreference = 'Stop'
$repo = (Resolve-Path (Join-Path $PSScriptRoot '..\..\..')).Path
$python = Join-Path $KiCadBin 'python.exe'
$kicad = Join-Path $KiCadBin 'kicad.exe'
foreach ($exe in $python, $kicad) { if (-not (Test-Path $exe)) { throw "not found: $exe (pass -KiCadBin)" } }

foreach ($name in $Board) {
  $folder = $name.ToLowerInvariant()
  $source = Join-Path $repo "legacy\1.Hardware\$name"
  $target = Join-Path $repo "1.Hardware\kicad\$folder"
  if (-not (Test-Path $source)) { throw "Altium project not found: $source" }
  if ((Test-Path $target) -and -not $Force) { throw "$target exists; pass -Force to regenerate it" }

  $stage = Join-Path $WorkDir "altium\$name"
  $import = Join-Path $WorkDir "import\$name"
  foreach ($dir in $stage, $import) { if (Test-Path $dir) { Remove-Item -Recurse -Force $dir } }
  New-Item -ItemType Directory -Force $stage | Out-Null
  Get-ChildItem $source -File | Where-Object { $_.Extension -match '^\.(PrjPcb|PrjPcbStructure|SchDoc|PcbDoc)$' } |
    Copy-Item -Destination $stage

  Write-Host "== $name"
  $prj = Get-ChildItem $stage -Filter '*.PrjPcb' | Select-Object -First 1
  & (Join-Path $PSScriptRoot 'import_altium.ps1') -PrjPcb $prj.FullName -OutDir $import -KiCad $kicad

  if (Test-Path $target) { Remove-Item -Recurse -Force $target }
  & $python -I (Join-Path $PSScriptRoot 'postprocess_import.py') $import $target
  if ($LASTEXITCODE -ne 0) { throw "post-processing $name failed" }
}
