# EasyFilter exe 打包脚本：用 PyInstaller 构建独立 exe 分发包。
# 用法：powershell -ExecutionPolicy Bypass -File scripts\build_exe.ps1
# 产物：
#   dist\EasyFilter\                              PyInstaller onedir 产物目录
#   dist\EasyFilter-v<版本>-win64.zip             exe 分发包（解压后双击 EasyFilter.exe）
#   dist\EasyFilter-v<版本>-win64.zip.SHA256      SHA256 校验文件
# 要求：版本号必须来自 app/config.py 的 APP_VERSION；dist 已有同名 win64 zip 时报错。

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

# 2. 构建机依赖：无 pyinstaller 则安装（固定版本，避免 sys._MEIPASS 语义漂移）
if (-not (Get-Command pyinstaller -ErrorAction SilentlyContinue)) {
    Write-Host "[build_exe] 未检测到 pyinstaller，正在安装 pyinstaller==6.11.1 ..."
    python -m pip install "pyinstaller==6.11.1"
    if ($LASTEXITCODE -ne 0) {
        Write-Error "pyinstaller 安装失败。"
        exit 1
    }
}

$dist = Join-Path $root "dist"
New-Item -ItemType Directory -Path $dist -Force | Out-Null
$win64Name = "EasyFilter-v$version-win64.zip"
$win64Path = Join-Path $dist $win64Name
if (Test-Path $win64Path) {
    Write-Error "已存在 $win64Path。请先更新 app/config.py 的 APP_VERSION，或删除旧产物后重试。"
    exit 1
}

# 3. PyInstaller 构建（onedir + 无控制台窗口 + 内嵌 resources）
# 注意：--noupx 显式禁用 UPX 压缩，可显著降低 Defender 对 PyInstaller
# exe 的启发式误报；若误报仍出现，请用代码签名证书对 exe 签名后再分发。
Write-Host "[build_exe] PyInstaller 构建 EasyFilter v$version ..."
python -m PyInstaller --noconfirm --clean --onedir --noconsole --noupx --name EasyFilter `
    --add-data "resources;resources" (Join-Path $root "main.py")
if ($LASTEXITCODE -ne 0) {
    Write-Error "PyInstaller 构建失败。"
    exit 1
}

# 4. 把 dist\EasyFilter\ 打成 win64 zip（剔除 __pycache__ 与 .pyc）
Write-Host "[build_exe] 打包 win64 zip ..."
$exeDir = Join-Path $dist "EasyFilter"
$items = (Get-ChildItem -Force -LiteralPath $exeDir) | ForEach-Object { $_.Name }
tar -a -cf $win64Path -C $exeDir --exclude=__pycache__ --exclude=*.pyc $items
if ($LASTEXITCODE -ne 0) {
    Write-Error "tar 打包失败。"
    exit 1
}

# 5. 生成 SHA256 校验文件（<hash>  <文件名>，双空格，与 sha256sum 风格一致）
Write-Host "[build_exe] 生成 SHA256 校验文件 ..."
$hash = (Get-FileHash -Algorithm SHA256 -Path $win64Path).Hash.ToLower()
"{0}  {1}" -f $hash, $win64Name | Set-Content -Path "$win64Path.SHA256" -Encoding ascii

Write-Host ""
Write-Host "完成："
Write-Host "  $win64Path"
Write-Host "  $win64Path.SHA256"
