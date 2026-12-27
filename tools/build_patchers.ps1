# Builds the two patchers for release: a window, a command line program and a ZIP for each.
#   powershell -File tools\build_patchers.ps1 [-Only YoYo|Butterscotch]
# The Butterscotch patcher contains the finished apps, so run "sh tools/build_butterscotch_vita.sh" and
# "sh tools/build_butterscotch_vita.sh 12" and "python tools/build_butterscotch_android.py" first when the engine has changed.
param(
    [ValidateSet("YoYo", "Butterscotch", "Both")][string]$Only = "Both",
    # Needs Pillow and numpy. PyInstaller may also be in .tooling\pyinstaller.
    [string]$Python = "$env:USERPROFILE\.pyenv\pyenv-win\versions\3.14.2\python.exe"
)

$ErrorActionPreference = "Stop"
$repo = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
foreach ($file in @("THIRD-PARTY-NOTICES.txt", "APP-LICENSES.txt")) {
    if (-not (Test-Path "$repo\licenses\$file")) { throw "Run python tools\make_licenses.py first" }
}
$utmt = ".tooling\undertale-mod-cli-0.9.2.0"
$ffmpeg = ".tooling\ffmpeg\ffmpeg-9.0.2-essentials_build"
$env:PYTHONPATH = "$repo\.tooling\pyinstaller;$repo\.tooling\python"

& $Python -c "import PIL, numpy, capstone, PyInstaller"
if ($LASTEXITCODE -ne 0) { throw "Pillow, numpy, capstone and PyInstaller are needed for $Python" }

# Moves saves between PC, Vita and Android. In both patchers, and also works alone.
& "C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe" /nologo /target:winexe /optimize+ `
    /reference:System.dll /reference:System.Drawing.dll /reference:System.Windows.Forms.dll `
    "/out:$repo\build\WOH-Saves.exe" "$repo\patcher\gui\Saves.cs"
if ($LASTEXITCODE -ne 0) { throw "WOH-Saves.exe compilation failed" }

function Copy-Resources([string]$Resources, [object[]]$Pairs) {
    foreach ($pair in $Pairs) {
        $target = Join-Path $Resources $pair[1]
        New-Item -ItemType Directory -Force -Path (Split-Path $target) | Out-Null
        Copy-Item -LiteralPath (Join-Path $repo $pair[0]) -Destination $target -Recurse
    }
}

function Copy-SigningTools([string]$resources) {
    Copy-Resources $resources @(, @("patcher\signing", "signing"))
    $buildTools = Join-Path $env:USERPROFILE "AppData\Local\Android\Sdk\build-tools\37.0.0"
    New-Item -ItemType Directory -Path "$resources\android" | Out-Null
    foreach ($file in @("zipalign.exe", "lib\apksigner.jar", "NOTICE.txt")) {
        Copy-Item -LiteralPath (Join-Path $buildTools $file) -Destination "$resources\android"
    }
    & "$repo\.tooling\jdk\jdk-25.0.4.1+1\bin\jlink.exe" --add-modules java.base,java.logging `
        --strip-debug --no-header-files --no-man-pages --output "$resources\java"
    if ($LASTEXITCODE -ne 0) { throw "jlink failed" }
    & "$resources\java\bin\java.exe" -jar "$resources\android\apksigner.jar" version
    if ($LASTEXITCODE -ne 0) { throw "Packaged apksigner smoke test failed" }
}

function Build-Patcher([string]$Name, [string]$Script, [string]$Folder, [string]$Zip, [string[]]$Options, [scriptblock]$AddResources) {
    $dist = Join-Path $repo "build\$Folder"
    $stage = "$dist-stage"
    $work = Join-Path $repo ".tmp\pyinstaller-$Folder"
    $zipPath = Join-Path $repo "build\$Zip"
    foreach ($old in @($stage, $dist, $work, $zipPath)) {
        if (Test-Path -LiteralPath $old) { Remove-Item -LiteralPath $old -Recurse -Force }
    }
    & $Python -m PyInstaller --noconfirm --clean --onedir --log-level WARN --name "$Name-CLI" `
        --paths (Join-Path $repo "tools") @Options `
        --distpath $stage --workpath $work --specpath $work (Join-Path $repo "tools\$Script")
    if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed for $Name" }
    Move-Item -LiteralPath (Join-Path $stage "$Name-CLI") -Destination $dist
    Remove-Item -LiteralPath $stage

    $resources = Join-Path $dist "_internal\resources"
    Copy-Resources $resources @(, @($utmt, "utmt"))
    & $AddResources $resources

    $flavor = $Name -replace "^WOH-(.*)-Patcher$", '$1'
    Copy-Item -LiteralPath (Join-Path $repo "patcher\$flavor\README.md") -Destination $dist
    Copy-Item -LiteralPath (Join-Path $repo "licenses\THIRD-PARTY-NOTICES.txt") -Destination $dist
    Copy-Item -LiteralPath (Join-Path $repo ".tooling\butterscotch\LICENSE") -Destination "$dist\LICENSE.txt"
    & "C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe" /nologo /target:winexe /optimize+ `
        /reference:System.dll /reference:System.Drawing.dll /reference:System.Windows.Forms.dll `
        "/out:$dist\$Name.exe" (Join-Path $repo "patcher\gui\Program.cs") (Join-Path $repo "patcher\gui\$flavor.cs")
    if ($LASTEXITCODE -ne 0) { throw "GUI compilation failed for $Name" }

    Copy-Item -LiteralPath (Join-Path $repo "build\WOH-Saves.exe") -Destination $dist

    Compress-Archive -Path "$dist\*" -DestinationPath $zipPath -CompressionLevel Optimal
    $file = Get-Item -LiteralPath $zipPath
    Write-Host "$Name -> $dist"
    Write-Host "  $($file.FullName) ($([math]::Round($file.Length / 1MB)) MB) SHA-256 $((Get-FileHash -LiteralPath $zipPath).Hash)"
}

if ($Only -ne "Butterscotch") {
    Build-Patcher "WOH-YoYo-Patcher" "woh_yoyo_patcher.py" "woh-yoyo-patcher" "WOH-YoYo-Patcher-0.9.84.zip" @() {
        param($resources)
        Copy-Resources $resources @(
            @("tools\utmt_prepare_loopcat_vita.csx", "utmt\woh_loopcat_vita.csx"),
            @("tools\utmt_vita_audio.csx", "utmt\woh_external_audio.csx"),
            @("tools\utmt_vita_fonts.csx", "utmt\woh_fonts.csx"),
            @("tools\utmt_externalize_vita_textures.csx", "utmt\woh_external_textures.csx"),
            @(".tooling\downloads\yoyoloader-builder-nightly.zip", "vita\yoyoloader-builder.zip"),
            @(".tooling\downloads\YoYoLoader-Nightly.vpk", "vita\yoyoloader.vpk"),
            @(".tooling\yoyoloader_vita\LICENSE", "vita\YOYOLOADER-LICENSE"),
            @("$ffmpeg\bin\ffmpeg.exe", "vita\ffmpeg.exe"),
            @("$ffmpeg\LICENSE", "vita\FFMPEG-LICENSE"),
            @("vita\keys.ini", "vita\keys.ini"),
            @("build\trophies\0.9.84", "vita\trophies"),
            @("vita\livearea", "vita\livearea")
        )
    }
}

if ($Only -ne "YoYo") {
    $options = @("--paths", "$repo\tools\yyc", "--collect-binaries", "capstone")
    Build-Patcher "WOH-Butterscotch-Patcher" "woh_butterscotch_patcher.py" "woh-butterscotch-patcher" "WOH-Butterscotch-Patcher.zip" $options {
        param($resources)
        $pairs = @(
            @("$ffmpeg\bin\ffmpeg.exe", "ffmpeg\ffmpeg.exe"),
            @("$ffmpeg\LICENSE", "ffmpeg\FFMPEG-LICENSE"),
            @("build\butterscotch-vita\WOH-Butterscotch.vpk", "apps\WOH-Butterscotch.vpk"),
            @("build\butterscotch-vita12\WOH-Butterscotch-1.2.vpk", "apps\WOH-Butterscotch-1.2.vpk"),
            @("build\butterscotch-android\WOH-0.9.84-Android.apk", "apps\WOH-0.9.84-Android.apk"),
            @("build\butterscotch-android\WOH-1.2-Android.apk", "apps\WOH-1.2-Android.apk"),
            # The engine is AGPL-3.0: its licence and our changes go with the finished apps.
            @(".tooling\butterscotch\LICENSE", "apps\BUTTERSCOTCH-LICENSE"),
            @("tools\butterscotch-woh.patch", "apps\butterscotch-woh.patch"),
            @("tools\openal-soft-woh.patch", "apps\openal-soft-woh.patch")
        )
        foreach ($script in @(
            "utmt_vita_audio.csx", "utmt_butterscotch_vita.csx", "utmt_prepare_loopcat_vita.csx",
            "yyc\import12.csx", "yyc\vita12.csx", "yyc\tiny_pages.csx", "yyc\export_pages.csx"
        )) { $pairs += , @("tools\$script", "scripts\$script") }
        Copy-Resources $resources $pairs
        Copy-SigningTools $resources
        $commit = git -C "$repo\.tooling\butterscotch" rev-parse HEAD
        "The apps are Butterscotch (https://github.com/ButterscotchRunner/Butterscotch) at commit $commit`r`nwith butterscotch-woh.patch applied. Licence: AGPL-3.0, see BUTTERSCOTCH-LICENSE.`r`nThe Vita apps also contain OpenAL Soft (LGPL) with openal-soft-woh.patch applied. All libraries: THIRD-PARTY-NOTICES.txt." |
            Set-Content -LiteralPath "$resources\apps\SOURCE.txt" -Encoding utf8
    }
}
