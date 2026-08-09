## 1. 冻结资源定位与窗口模式适配

- [x] 1.1 新建 `app/paths.py`：`resources_dir()`（`sys.frozen` → `Path(sys._MEIPASS)/resources`，否则 `Path(__file__).parent.parent/resources`）
- [x] 1.2 `app/mapper.py`、`app/grouping.py`、`app/theme.py` 改用 `resources_dir()` 定位资源
- [x] 1.3 `app/logging_util.py`：`sys.stderr is None` 时跳过 StreamHandler，文件 handler 不变
- [x] 1.4 单测 `tests/test_paths.py`：非冻结下 `resources_dir()` 指向仓库 `resources`；mapper/grouping/theme 三模块资源加载正常

## 2. exe 构建脚本

- [x] 2.1 新建 `scripts/build_exe.ps1`（UTF-8 BOM 保存）：正则提取 `app/config.py` 的 `APP_VERSION`；无 pyinstaller 则 pip 安装；`pyinstaller --noconfirm --clean --onedir --noconsole --name EasyFilter --add-data "resources;resources" main.py`；`dist` 已有同名 win64 zip 时报错；用 bsdtar 把 `dist/EasyFilter/` 打成 `dist/EasyFilter-vX.Y.Z-win64.zip`（剔除 `__pycache__`）；`Get-FileHash` 生成 `.SHA256`
- [x] 2.2 冒烟：运行 `scripts/build_exe.ps1` 产出 exe 包与校验文件；以 `QT_QPA_PLATFORM=offscreen` + 临时数据目录启动 `dist\EasyFilter\EasyFilter.exe`，数秒后结束进程，断言进程存活且数据目录 `logs/app.log` 含版本号首行
- [x] 2.3 校验文件格式断言（复用 v4 测试方式）：每行 64 位十六进制 + 双空格 + 文件名

## 3. README 与文档

- [x] 3.1 `README.md`：新增 exe 版运行方式——解压 `EasyFilter-vX.Y.Z-win64.zip` → 双击 `EasyFilter.exe`，无需安装 Python；首次 SmartScreen 提示处理说明
- [x] 3.2 `README.md`：exe 分发包 SHA256 校验方法与杀软误报处理说明
- [x] 3.3 发布冒烟清单新增 exe 项（解压 zip → 双击启动 → 标题/关于/映射正常）

## 4. 回归与交付

- [x] 4.1 全量跑 `python -m pytest tests` 通过
- [x] 4.2 exe 端到端冒烟：把 win64 zip 解压到全新目录，无头运行 exe，确认资源加载与日志落盘
