param(
    [Parameter(Mandatory = $true)]
    [string]$SourceHakDir,

    [string]$DestIncDir = "F:\LLM\NWN_Trans\tools\base_includes",
    [string]$NwnErf     = "F:\LLM\NWN_Trans\tools\nwn_erf.exe",
    [string]$TempDir    = "F:\LLM\NWN_Trans\temp_hak_extract"
)

$ErrorActionPreference = "Stop"

New-Item -ItemType Directory -Force -Path $DestIncDir | Out-Null
$hakFiles = Get-ChildItem -Path $SourceHakDir -Filter "*.hak" -File

Write-Host "Found $($hakFiles.Count) HAK files in $SourceHakDir" -ForegroundColor Cyan

foreach ($hak in $hakFiles) {
    if (Test-Path $TempDir) { Remove-Item $TempDir -Recurse -Force }
    New-Item -ItemType Directory -Force -Path $TempDir | Out-Null

    Write-Host "Scanning: $($hak.Name)" -ForegroundColor Gray
    Push-Location $TempDir
    try {
        & $NwnErf -x -f $hak.FullName
        $nssFiles = Get-ChildItem -Path $TempDir -Filter "*.nss" -File
        if ($nssFiles.Count -gt 0) {
            Write-Host "  -> Found $($nssFiles.Count) .nss file(s)" -ForegroundColor Green
            $nssFiles | Copy-Item -Destination $DestIncDir -Force
        }
    }
    finally {
        Pop-Location
    }
}

if (Test-Path $TempDir) { Remove-Item $TempDir -Recurse -Force }
Write-Host "`nDone! All .nss headers copied to $DestIncDir" -ForegroundColor Cyan
