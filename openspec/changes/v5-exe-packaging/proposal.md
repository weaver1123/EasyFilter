# 流放之路国服过滤器中文工具（v5：exe 解压即用打包）

> 前置：v1-v3 功能已完成，v4（官方分发与品牌）已归档。本变更实施 B 层的"打包"部分：用 PyInstaller 把工具打包为 Windows exe，让玩家**解压即用、无需安装 Python**。资源加密、自检、签名等完整防盗版加固留待后续变更。

## Why

当前工具以 Python 源码 + `start.bat` 分发，玩家必须预装 Python 3.11+ 并（首次）联网安装 PyQt6，绝大多数玩家不具备此环境，"解压即用"的承诺无法兑现。宣传视频需要实机演示"下载 → 解压 → 双击就能用"，必须先产出独立 exe 分发包。

## What Changes

- **独立 exe 打包**：用 PyInstaller（onedir 模式）构建 Windows 版 `EasyFilter.exe`，内置 Python 运行时与 PyQt6，玩家解压后双击 exe 即可运行，不再依赖本机 Python。
- **冻结模式资源定位**：中英映射/主题/分类等 `resources/` 在 exe 内仍可正确加载（新增统一资源路径助手，兼容冻结与源码两种运行方式）。
- **窗口模式适配**：exe 以无控制台窗口模式运行，日志仅写文件；冻结窗口模式下 `stderr` 为 `None` 时优雅降级。
- **exe 发布脚本**：新增 `scripts/build_exe.ps1`：构建 exe → 打包为 `EasyFilter-vX.Y.Z-win64.zip` → 生成 SHA256 校验文件（版本号仍取自 `app/config.py` 的 `APP_VERSION`）。
- **文档更新**：README 增加 exe 版运行方式（解压 → 双击 → 首次 SmartScreen/杀软提示处理）、无 Python 依赖说明与校验方法。

## Capabilities

### New Capabilities
- `exe-packaging`: Windows 独立 exe 分发——解压即用、无 Python 依赖、冻结模式资源加载、无控制台窗口、exe 分发包 + SHA256 校验

### Modified Capabilities
（无——`official-distribution` 的源码包与校验要求不变，exe 作为新增分发形态单独成能力）

## Impact

- 新文件：`app/paths.py`（冻结/源码统一资源路径）、`scripts/build_exe.ps1`（构建 + 打包 + 校验）、`EasyFilter.spec`（可选，PyInstaller 配置）。
- 修改：`app/mapper.py`、`app/grouping.py`、`app/theme.py`（改用统一资源路径）、`app/logging_util.py`（stderr 为 None 时跳过控制台 handler）、`README.md`。
- 新增依赖：`pyinstaller`（仅构建机，不进入运行时依赖）。
- 分发包形态：`EasyFilter-vX.Y.Z-win64.zip`（内含 `EasyFilter.exe` 与依赖目录），与源码包 `EasyFilter-vX.Y.Z.zip` 并存。
- 约束保持：纯本地、全中文、免登录、无自动网络、不修改游戏本体、数据目录仍为 `%LOCALAPPDATA%\EasyFilter`。

## 说明（与后续防盗版的关系）

本变更只做"打包"（解压即用），不做资源加密/自检/签名。PyInstaller 的 pyc 可被反编译，属预期取舍；若后续需要更强防盗版，可换 Nuitka 或叠加加密/签名，届时打包产物与 SHA256 校验机制可复用。
