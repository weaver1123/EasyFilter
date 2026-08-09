# EasyFilter 发布打包脚本：按显式清单打包源码并生成 SHA256 校验文件。
# 用法：powershell -ExecutionPolicy Bypass -File scripts\release.ps1
# 产物：dist\EasyFilter-v<版本>.zip 与 dist\EasyFilter-v<版本>.zip.SHA256
# 要求：版本号必须来自 app/config.py 的 APP_VERSION，dist 中已有同名产物时报错。

$ErrorActionPreference = "Stop"

$root = Split-Path -Parent $PSScriptRoot

# 1. 从 app/config.py 提取 APP_VERSION
$configPath = Join-Path $root "app\config.py"
$match = Select-String -Path $configPath -Pattern '^APP_VERSION\s*=\s*"([^"]+)"' | Select-Object -First 1
if (-not $match) {
    Write-Error "未能在 app/config.py 中找到 APP_VERSION，请先定义版本号。"
    exit 1
}
$version = $match.Matches[0].Groups[1].Value
if ($version -notmatch '^\d+\.\d+\.\d+$') {
    Write-Error "APP_VERSION 格式非法（应为 x.y.z）：$version"
    exit 1
}

$dist = Join-Path $root "dist"
New-Item -ItemType Directory -Path $dist -Force | Out-Null
$zipName = "EasyFilter-v$version.zip"
$zipPath = Join-Path $dist $zipName
if (Test-Path $zipPath) {
    Write-Error "已存在 $zipPath。请先更新 app/config.py 的 APP_VERSION，或删除旧产物后重试。"
    exit 1
}

# 2. 显式清单（避免排除法漏打 resources 或误打包无关目录）
$manifest = @("app", "ui", "widgets", "resources", "main.py", "requirements.txt", "README.md", "start.bat")
foreach ($item in $manifest) {
    if (-not (Test-Path (Join-Path $root $item))) {
        Write-Error "清单中的路径不存在：$item"
        exit 1
    }
}

# 3. 用 bsdtar 打包（标准 zip：正斜杠分隔，剔除 __pycache__ 与 .pyc）
Write-Host "[release] 打包 EasyFilter v$version ..."
tar -a -cf $zipPath -C $root --exclude=__pycache__ --exclude=*.pyc @manifest
if ($LASTEXITCODE -ne 0) {
    Write-Error "tar 打包失败。"
    exit 1
}

# 4. 生成 SHA256 校验文件（<hash>  <文件名>，双空格，与 sha256sum 风格一致）
Write-Host "[release] 生成 SHA256 校验文件 ..."
$hash = (Get-FileHash -Algorithm SHA256 -Path $zipPath).Hash.ToLower()
"{0}  {1}" -f $hash, $zipName | Set-Content -Path "$zipPath.SHA256" -Encoding ascii

Write-Host ""
Write-Host "完成："
Write-Host "  $zipPath"
Write-Host "  $zipPath.SHA256"
