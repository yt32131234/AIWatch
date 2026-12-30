<#
.SYNOPSIS
    打包 AIWatch 2.0 Quiet Orbit：绿色版 ZIP +（可选）Inno Setup 安装包。

.EXAMPLE
    .\build.ps1 -Python .\.venv\Scripts\python.exe
    .\build.ps1 -Mode Setup -SkipBuild
#>
param(
    [ValidateSet("Zip", "Setup", "All")]
    [string]$Mode = "All",
    [string]$Python = "",
    [string]$Iscc = "",
    [switch]$SkipBuild
)

$ErrorActionPreference = "Stop"
$root = (Get-Location).Path
Push-Location $root
try {
    if (-not (Test-Path "$root\aiwatch\core\constants.py") -or -not (Test-Path "$root\wechat_bridge\bridge.mjs")) {
        throw "请在 aiwatch-v2 仓库根目录执行本脚本（当前: $root）"
    }
    $version = (Select-String -Path "$root\aiwatch\core\constants.py" -Pattern '^VERSION = "(.+)"').Matches[0].Groups[1].Value
    Write-Host "== AIWatch $version Quiet Orbit ==" -ForegroundColor Cyan

    if ([string]::IsNullOrWhiteSpace($Python)) {
        $Python = (Get-Command python -ErrorAction Stop).Source
    }
    if (-not (Test-Path $Python)) { throw "找不到 python: $Python" }

    $release = Join-Path $root "release"
    $dist = Join-Path $root "build\dist\AIWatch"
    New-Item -ItemType Directory -Force -Path $release | Out-Null

    if (($Mode -eq "Zip" -or $Mode -eq "All") -and (-not $SkipBuild)) {
        & $Python -c "import PyInstaller, pystray, PIL, psutil, win32api, qrcode, requests" 2>$null
        if ($LASTEXITCODE -ne 0) {
            throw "依赖不全：$Python -m pip install -r requirements.txt pyinstaller"
        }
        if (-not (Test-Path "$root\wechat_bridge\node_modules\@tencent-weixin\openclaw-weixin\dist\src\api\api.js")) {
            throw "缺少 wechat_bridge\node_modules：请先 cd wechat_bridge; npm install"
        }
        Remove-Item -Recurse -Force "$root\build\dist", "$root\build\work", "$root\build\AIWatch.spec" -ErrorAction SilentlyContinue
        Write-Host "== PyInstaller onedir ==" -ForegroundColor Cyan
        $ErrorActionPreference = "Continue"
        & $Python -m PyInstaller --noconfirm --clean --windowed --onedir --name AIWatch `
            --icon "$root\assets\aiwatch.ico" `
            --distpath "$root\build\dist" --workpath "$root\build\work" --specpath "$root\build" `
            --hidden-import win32timezone --hidden-import pystray._win32 --hidden-import qrcode `
            --collect-submodules win32com `
            --add-data "$root\aiwatch\web;web" `
            --add-data "$root\assets;assets" `
            --add-data "$root\hooks;hooks" `
            --add-data "$root\wechat_bridge;wechat_bridge" `
            "$root\run.pyw" 2>&1 | ForEach-Object { Write-Host $_ }
        $pyiRc = $LASTEXITCODE
        $ErrorActionPreference = "Stop"
        if ($pyiRc -ne 0) { throw "PyInstaller 失败（exit $pyiRc）" }
        foreach ($need in @("$dist\AIWatch.exe", "$dist\_internal\web\index.html", "$dist\_internal\web\app.js",
                            "$dist\_internal\web\styles.css", "$dist\_internal\hooks\aiwatch-stop.js",
                            "$dist\_internal\wechat_bridge\bridge.mjs")) {
            if (-not (Test-Path $need)) { throw "打包产物缺少: $need" }
        }
        Copy-Item "$root\README.md" "$dist\README.md" -Force -ErrorAction SilentlyContinue
    }

    if ($Mode -eq "Zip" -or $Mode -eq "All") {
        if (-not (Test-Path "$dist\AIWatch.exe")) { throw "没有 $dist\AIWatch.exe，先去掉 -SkipBuild 重跑" }
        Copy-Item "$root\README.md" "$dist\README.md" -Force -ErrorAction SilentlyContinue
        $stage = Join-Path $root "build\portable"
        Remove-Item -Recurse -Force $stage -ErrorAction SilentlyContinue
        New-Item -ItemType Directory -Force -Path "$stage\AIWatch" | Out-Null
        Copy-Item "$dist\*" "$stage\AIWatch" -Recurse -Force
        $zip = Join-Path $release "AIWatch-$version-portable.zip"
        Remove-Item -Force $zip -ErrorAction SilentlyContinue
        Write-Host "== zip $zip ==" -ForegroundColor Cyan
        $tar = (Get-Command tar.exe -ErrorAction SilentlyContinue).Source
        if ($tar) {
            # bsdtar 的 zip 实现比 .NET CreateFromDirectory 快一个数量级。
            & $tar -a -cf $zip -C $stage AIWatch
            if ($LASTEXITCODE -ne 0) { throw "tar zip 失败（exit $LASTEXITCODE）" }
        } else {
            Add-Type -AssemblyName System.IO.Compression.FileSystem
            [System.IO.Compression.ZipFile]::CreateFromDirectory($stage, $zip, [System.IO.Compression.CompressionLevel]::Fastest, $true)
        }
        Write-Host "OK  $zip" -ForegroundColor Green
    }

    if ($Mode -eq "Setup" -or $Mode -eq "All") {
        if ([string]::IsNullOrWhiteSpace($Iscc)) {
            $candidates = @(
                "C:\Program Files\Inno Setup 7\ISCC.exe",
                "C:\Program Files (x86)\Inno Setup 6\ISCC.exe",
                "C:\Program Files\Inno Setup 6\ISCC.exe"
            )
            $Iscc = $candidates | Where-Object { Test-Path $_ } | Select-Object -First 1
        }
        if ([string]::IsNullOrWhiteSpace($Iscc) -or -not (Test-Path $Iscc)) {
            Write-Host "WARN 没找到 ISCC.exe，跳过安装包（绿色版已生成）" -ForegroundColor Yellow
        } else {
            if (-not (Test-Path "$dist\AIWatch.exe")) { throw "没有 $dist\AIWatch.exe，无法打安装包" }
            Write-Host "== Inno Setup ==" -ForegroundColor Cyan
            $ErrorActionPreference = "Continue"
            & $Iscc "/DMyAppVersion=$version" "$root\installer\AIWatch.iss" 2>&1 | ForEach-Object { Write-Host $_ }
            $isccRc = $LASTEXITCODE
            $ErrorActionPreference = "Stop"
            if ($isccRc -ne 0) { throw "Inno Setup 失败（exit $isccRc）" }
            $setup = Join-Path $release "AIWatch-$version-Setup.exe"
            if (Test-Path $setup) { Write-Host "OK  $setup" -ForegroundColor Green }
        }
    }

    $sums = Join-Path $release "SHA256SUMS.txt"
    Remove-Item -Force $sums -ErrorAction SilentlyContinue
    Get-ChildItem $release -File | Where-Object { $_.Name -ne "SHA256SUMS.txt" -and $_.Name -like "AIWatch-$version-*" } | ForEach-Object {
        $hash = (Get-FileHash $_.FullName -Algorithm SHA256).Hash.ToLower()
        "$hash  $($_.Name)" | Out-File -Append -Encoding utf8 $sums
    }
    Write-Host "== release ==" -ForegroundColor Cyan
    Get-ChildItem $release -File | Where-Object { $_.Name -like "AIWatch-$version-*" -or $_.Name -eq "SHA256SUMS.txt" } | Select-Object Name, Length | Format-Table -AutoSize
}
finally {
    Pop-Location
}
