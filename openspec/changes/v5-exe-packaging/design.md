## Context

动机见 proposal.md（Why）。关键技术事实：
- PyInstaller 默认把应用 .py 模块打进 PYZ 归档，冻结后模块的 `Path(__file__)` 指向归档内不存在的路径 → 现有 `app/mapper.py:14`、`app/grouping.py:106`、`app/theme.py:30` 用 `Path(__file__).parent.parent / "resources"` 定位资源，**冻结下会失效**，必须改为冻结感知。
- 冻结 windowed 模式下 `sys.stderr` 为 `None`，`logging.StreamHandler()` 默认写 `sys.stderr` 会告警/异常 → `app/logging_util.py:33` 需降级。
- `resources/` 用 `--add-data` 放进 `sys._MEIPASS`（onedir 下即 `_internal/`）。
- 本机：Python 3.12.10 + PyQt6 已装，无 C 编译器、无 PyInstaller（构建前 pip 安装即可）。

## Goals / Non-Goals

**Goals:**
- 产出可解压即用的 Windows exe（PyInstaller onedir）。
- 冻结与源码两种运行方式下资源加载、日志行为一致。
- 一键构建脚本 + exe 分发包 SHA256 校验。
- README 面向玩家讲清 exe 版用法。

**Non-Goals:**
- 不做资源加密/自检/签名（完整防盗版留后续变更）。
- 不做 macOS/Linux 打包（国服玩家为 Windows）。
- 不做"单个 exe 文件"（onefile）形态，见 D1。

## Decisions

### D1：打包工具 = PyInstaller，形态 = onedir（目录式）
`pyinstaller --noconfirm --clean --onedir --noconsole --name EasyFilter --add-data "resources;resources" main.py`，产物为 `dist/EasyFilter/EasyFilter.exe` + `_internal/`。
选择 onedir 而非 onefile：onedir 启动即用、杀软误报更低、便于后续加密/签名；把整个 `dist/EasyFilter/` 目录 zip 后玩家解压即用。PyInstaller 自带的 PyQt6 hook 会收集 Qt 插件，无需手工 `--collect-all`（若冒烟发现缺插件再补）。
替代方案：Nuitka（需装 C 编译器、构建慢、误报高）——本轮不做，防盗版升级时再议。

### D2：冻结感知资源路径 = 新建 `app/paths.py`
```python
def resources_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys._MEIPASS) / "resources"
    return Path(__file__).resolve().parent.parent / "resources"
```
`mapper.py`/`grouping.py`/`theme.py` 三处改为 `from app.paths import resources_dir`。`sys._MEIPASS` 在 onedir 下指向 `_internal/`，与 `--add-data "resources;resources"` 落点一致。
替代方案：逐个模块写 `sys.frozen` 判断——重复且易漏，否决。

### D3：无控制台适配 = `setup_logging` 优雅降级
`logging_util.setup_logging` 仅在 `sys.stderr is not None` 时添加 StreamHandler；文件 handler 始终添加。exe 用 `--noconsole`，日志只落 `logs/app.log`（首行版本号逻辑不变）。

### D4：构建脚本 = `scripts/build_exe.ps1`，exe 发布自成一体
复用 `release.ps1` 的版本提取方式（正则取 `APP_VERSION`），流程：pip 安装 pyinstaller（无则装）→ 跑 pyinstaller 命令 → 用 bsdtar 把 `dist/EasyFilter/` 打成 `dist/EasyFilter-vX.Y.Z-win64.zip`（剔除 `__pycache__`）→ `Get-FileHash` 生成 `.SHA256`。`dist` 已有同名产物时报错，与源码包规则一致。脚本文件以 UTF-8 BOM 保存（PowerShell 5.1 解析中文注释必需，v4 已有教训）。

### D5：exe 冒烟 = 无头启动验证
构建后以 `QT_QPA_PLATFORM=offscreen` + 临时 `EASYFILTER_DATA_DIR` 启动 `dist\EasyFilter\EasyFilter.exe`，等待数秒后结束进程，断言：进程存活（未崩溃）、数据目录生成含版本号的 `logs/app.log`。真实 GUI 交互走人工冒烟清单。

### D6：版本元数据（低优先级）
可选 `--version-file`（FileVersion=APP_VERSION、CompanyName=EasyFilter）让 exe 属性页可见版本。若与 APP_VERSION 注入耦合复杂，本变更可跳过，仅做 FileDescription。

## Risks / Trade-offs

- [杀软/SmartScreen 误报 PyInstaller exe] → README 明示"首次提示点更多信息→仍要运行"，引导 SHA256 校验，必要时提交误报申诉。
- [PyQt6 插件/依赖收集不全导致 exe 启动崩溃] → 构建后必须跑 D5 无头冒烟；缺插件时补 `--collect-all PyQt6`。
- [冻结下 `__file__` 失效导致资源找不到] → 统一走 `resources_dir()`，D2 全覆盖三处引用；单测覆盖非冻结路径。
- [exe 体积大（PyQt6 约 50-100MB）] → onedir 用 zip 压缩交付，接受体积换取零依赖。
- [`sys._MEIPASS` 语义随 PyInstaller 版本变化] → 构建脚本固定 PyInstaller 版本（requirements 记录），升级前重跑冒烟。

## Migration Plan

无数据迁移。分发形态从"源码包"扩展为"源码包 + exe 包"并存；发布流程新增一步 `scripts/build_exe.ps1`。回滚：删除 build_exe.ps1 与 `dist/EasyFilter` 即可回到纯源码分发。

## Open Questions

无。
