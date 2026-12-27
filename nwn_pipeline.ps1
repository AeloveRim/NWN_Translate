param(
    [Parameter(Mandatory = $true)]
    [ValidateSet("Unpack", "Repack")]
    [string]$Step,

    [switch]$TlkOnly,

    [string]$ModulePath    = "",
    [string]$CustomTlkPath = "",
    [string]$HakDir        = "",
    [string]$NwnDir        = "",
    [string]$WorkDir       = "F:\LLM\NWN_Trans",
    [string]$ToolsDir      = "F:\LLM\NWN_Trans\tools"
)

$ErrorActionPreference = "Stop"

if ($TlkOnly -and $Step -eq "Unpack" -and [string]::IsNullOrWhiteSpace($CustomTlkPath)) {
    throw "When using -TlkOnly with -Step Unpack, you must pass -CustomTlkPath `"path\to\file.tlk`""
}
if (-not $TlkOnly -and [string]::IsNullOrWhiteSpace($ModulePath)) {
    throw "You must pass -ModulePath `"path\to\module.mod`" (or pass -TlkOnly for TLK-only mode)"
}

$NwnErf   = Join-Path $ToolsDir "nwn_erf.exe"
$NwnGff   = Join-Path $ToolsDir "nwn_gff.exe"
$NwnTlk   = Join-Path $ToolsDir "nwn_tlk.exe"
$NwnSc    = Join-Path $ToolsDir "nwnsc.exe"
$NwScript = Join-Path $ToolsDir "nwscript.nss"
$BaseInc  = Join-Path $ToolsDir "base_includes"

$UnpackedDir   = Join-Path $WorkDir "module_unpacked"
$TranslatedDir = Join-Path $WorkDir "module_translated"
$FinalBuildDir = Join-Path $WorkDir "module_final_build"

$GffExtensions = @(
    "*.dlg", "*.jrl", "*.uti", "*.utc", "*.utp", "*.utd", "*.ute",
    "*.utm", "*.uts", "*.utt", "*.utw", "*.are", "*.git", "*.ifo"
)

if ($Step -eq "Unpack") {
    Write-Host "=== STEP 1: Preparing clean workspace ===" -ForegroundColor Cyan
    if (Test-Path $UnpackedDir)   { Remove-Item $UnpackedDir -Recurse -Force }
    if (Test-Path $TranslatedDir) { Remove-Item $TranslatedDir -Recurse -Force }
    New-Item -ItemType Directory -Force -Path $UnpackedDir | Out-Null

    if (-not $TlkOnly) {
        $ResolvedMod = (Resolve-Path $ModulePath).Path
        Write-Host "Unpacking module: $ResolvedMod" -ForegroundColor Cyan
        Push-Location $UnpackedDir
        try {
            & $NwnErf -x -f $ResolvedMod
        }
        finally {
            Pop-Location
        }
    }

    if (-not [string]::IsNullOrWhiteSpace($CustomTlkPath)) {
        $ResolvedTlk = (Resolve-Path $CustomTlkPath).Path
        Write-Host "Copying custom TLK: $ResolvedTlk" -ForegroundColor Cyan
        Copy-Item $ResolvedTlk -Destination $UnpackedDir -Force
    }

    if (-not [string]::IsNullOrWhiteSpace($HakDir)) {
        $ResolvedHakDir = (Resolve-Path $HakDir).Path
        $hakFiles = Get-ChildItem -Path $ResolvedHakDir -Filter "*.hak" -File
        foreach ($hak in $hakFiles) {
            $hakSubDir = Join-Path $UnpackedDir "haks\$($hak.BaseName)"
            New-Item -ItemType Directory -Force -Path $hakSubDir | Out-Null
            Write-Host "Unpacking HAK: $($hak.Name)" -ForegroundColor Cyan
            Push-Location $hakSubDir
            try {
                & $NwnErf -x -f $hak.FullName
            }
            finally {
                Pop-Location
            }
        }
    }

    Write-Host "=== STEP 2: Converting GFF and TLK files to JSON ===" -ForegroundColor Cyan
    $gffFiles = Get-ChildItem -Path $UnpackedDir -Include $GffExtensions -Recurse
    foreach ($file in $gffFiles) {
        & $NwnGff -i $file.FullName -o "$($file.FullName).json" -p
    }

    $tlkFiles = Get-ChildItem -Path $UnpackedDir -Include "*.tlk" -Recurse
    foreach ($tlk in $tlkFiles) {
        Write-Host "Converting TLK: $($tlk.Name)" -ForegroundColor Cyan
        & $NwnTlk -i $tlk.FullName -o "$($tlk.FullName).json"
    }

    Write-Host "`nUnpack complete! Now run: python translate_nwn_fr.py" -ForegroundColor Green
}

elseif ($Step -eq "Repack") {
    # 1. Rebuild any translated TLK files into $WorkDir
    $translatedTlks = Get-ChildItem -Path $TranslatedDir -Filter "*.tlk.json" -Recurse
    foreach ($tlkJson in $translatedTlks) {
        $tlkName = $tlkJson.Name.Substring(0, $tlkJson.Name.Length - 5)
        $destTlk = Join-Path $WorkDir $tlkName
        Write-Host "Rebuilding French TLK: $destTlk" -ForegroundColor Cyan
        & $NwnTlk -i $tlkJson.FullName -o $destTlk
    }

    # 2. Rebuild any unpacked HAK archives if present
    $unpackedHaksRoot = Join-Path $UnpackedDir "haks"
    if (Test-Path $unpackedHaksRoot) {
        $outHaksDir = Join-Path $WorkDir "haks_FR"
        New-Item -ItemType Directory -Force -Path $outHaksDir | Out-Null
        $hakFolders = Get-ChildItem -Path $unpackedHaksRoot -Directory
        foreach ($hf in $hakFolders) {
            Write-Host "Rebuilding HAK: $($hf.Name).hak" -ForegroundColor Cyan
            $hakBuild = Join-Path $FinalBuildDir "hak_$($hf.Name)"
            if (Test-Path $hakBuild) { Remove-Item $hakBuild -Recurse -Force }
            New-Item -ItemType Directory -Force -Path $hakBuild | Out-Null

            Get-ChildItem -Path $hf.FullName -File | Where-Object { $_.Extension -ne ".json" } | ForEach-Object {
                Copy-Item $_.FullName -Destination $hakBuild -Force
            }
            $transHakSub = Join-Path $TranslatedDir "haks\$($hf.Name)"
            if (Test-Path $transHakSub) {
                Get-ChildItem -Path $transHakSub -Filter "*.json" -File | ForEach-Object {
                    $origName = $_.Name.Substring(0, $_.Name.Length - 5)
                    & $NwnGff -i $_.FullName -o (Join-Path $hakBuild $origName)
                }
            }
            $outHakFile = Join-Path $outHaksDir "$($hf.Name).hak"
            & $NwnErf -c -f $outHakFile $hakBuild
        }
    }

    if ($TlkOnly) {
        Write-Host "`nTLK-only repack complete!" -ForegroundColor Green
        return
    }

    # 3. Standard module repack
    Write-Host "=== STEP 1: Preparing clean build folder $FinalBuildDir ===" -ForegroundColor Cyan
    if (Test-Path $FinalBuildDir) { Remove-Item $FinalBuildDir -Recurse -Force }
    New-Item -ItemType Directory -Force -Path $FinalBuildDir | Out-Null

    Get-ChildItem -Path $UnpackedDir -File | Where-Object { $_.Extension -ne ".json" -and $_.Extension -ne ".tlk" } | ForEach-Object {
        Copy-Item $_.FullName -Destination $FinalBuildDir -Force
    }

    Write-Host "=== STEP 2: Converting translated GFF JSONs back to binary GFF ===" -ForegroundColor Cyan
    $translatedGffs = Get-ChildItem -Path $TranslatedDir -Filter "*.json" -File | Where-Object {
        $_.Name -notlike "*.tlk.json"
    }
    foreach ($jsonFile in $translatedGffs) {
        $origName = $jsonFile.Name.Substring(0, $jsonFile.Name.Length - 5)
        $destFile = Join-Path $FinalBuildDir $origName
        & $NwnGff -i $jsonFile.FullName -o $destFile
    }

    $recompileList = Join-Path $TranslatedDir "scripts_to_recompile.txt"
    if (Test-Path $recompileList) {
        $scripts = Get-Content $recompileList | Where-Object { $_.Trim() -ne "" }
        if ($scripts.Count -gt 0) {
            if (-not (Test-Path $NwScript) -and [string]::IsNullOrWhiteSpace($NwnDir)) {
                throw "nwscript.nss not found in $ToolsDir - place nwscript.nss in $ToolsDir or pass -NwnDir `"path\to\NWN`"."
            }

            $incList = @($ToolsDir, $FinalBuildDir)
            if (Test-Path $BaseInc) { $incList += $BaseInc }
            if (-not [string]::IsNullOrWhiteSpace($HakDir) -and (Test-Path $HakDir)) { $incList += (Resolve-Path $HakDir).Path }
            $incPaths = ($incList | Select-Object -Unique) -join ";"

            # Copy all modified .nss files into FinalBuildDir first so cross-includes resolve
            foreach ($nssPath in $scripts) {
                if (Test-Path $nssPath) {
                    Copy-Item $nssPath -Destination $FinalBuildDir -Force
                }
            }
            # Auto-fix original Aielund/MK prototype mismatch in mk_inc_body.nss across all chapters
            $mkBody = Join-Path $FinalBuildDir "mk_inc_body.nss"
            if (Test-Path $mkBody) {
                $mkContent = Get-Content $mkBody -Raw
                if ($mkContent -match 'int\s+MK_SetBodyPart\s*\(') {
                    $mkContent -replace 'int\s+MK_SetBodyPart\s*\(', 'void MK_SetBodyPart(' | Set-Content $mkBody -Encoding Default -NoNewline
                }
            }

            Write-Host "=== STEP 3: Recompiling $($scripts.Count) modified NWScript(s) ===" -ForegroundColor Cyan
            foreach ($nssPath in $scripts) {
                if (Test-Path $nssPath) {
                    $localNss = Join-Path $FinalBuildDir (Split-Path $nssPath -Leaf)
                    $scArgs = @("-i", $incPaths, "-y", "-o", "-b", $FinalBuildDir)
                    if (-not [string]::IsNullOrWhiteSpace($NwnDir)) {
                        $scArgs += @("-n", (Resolve-Path $NwnDir).Path)
                    }
                    $scArgs += $localNss
                    & $NwnSc @scArgs
                }
            }
        }
    }

    Write-Host "=== STEP 4: Packing final French module ===" -ForegroundColor Cyan
    $baseModName = [System.IO.Path]::GetFileNameWithoutExtension($ModulePath)
    $outModPath  = Join-Path $WorkDir "${baseModName}_FR.mod"

    & $NwnErf -c -f $outModPath $FinalBuildDir

    Write-Host "`nDone! French module created at: $outModPath" -ForegroundColor Green
}
