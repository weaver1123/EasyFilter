## Purpose

将工具打包为 Windows 独立 exe 分发包，使玩家无需安装 Python 即可解压即用，并保证冻结模式下资源加载与日志行为与源码运行一致。

## ADDED Requirements

### Requirement: 解压即用 exe 分发包
系统 SHALL 提供 Windows 版 exe 分发包：解压后双击 `EasyFilter.exe` 即可启动应用，无需预装 Python 或安装任何依赖。

#### Scenario: 解压后双击启动
- **WHEN** 玩家解压 exe 分发包并双击 `EasyFilter.exe`
- **THEN** 应用正常启动，且不依赖本机是否安装 Python

#### Scenario: 无控制台窗口
- **WHEN** 玩家双击 exe 启动
- **THEN** 不弹出黑色控制台窗口，应用以图形界面运行

### Requirement: 冻结模式资源加载
系统 SHALL 在 exe（冻结）模式下正确加载 `resources/` 下的中英映射、主题、物品分类资源，与源码运行行为一致。

#### Scenario: 冻结模式加载映射
- **WHEN** 以 exe 方式运行并打开过滤器
- **THEN** 中英映射正常加载，不出现"词表加载失败"提示

#### Scenario: 内置主题可加载
- **WHEN** 以 exe 方式打开主题对话框
- **THEN** 内置主题正常显示，无资源路径错误

### Requirement: exe 分发包校验
系统 SHALL 提供构建脚本，产出 `EasyFilter-vX.Y.Z-win64.zip` 及对应的 SHA256 校验文件（每行 "哈希值  文件名"），版本号取自 `app/config.py` 的 `APP_VERSION`。

#### Scenario: 运行构建脚本
- **WHEN** 执行 `scripts/build_exe.ps1`
- **THEN** 生成 exe 分发包与 SHA256 校验文件，且包名版本号与 `APP_VERSION` 一致

#### Scenario: 校验文件格式
- **WHEN** 检查生成的校验文件
- **THEN** 每行包含 64 位十六进制哈希、两个空格与对应文件名

### Requirement: 可重复构建
系统 SHALL 提供从源码一键产出 exe 分发包的可重复构建脚本，构建过程中无人工步骤。

#### Scenario: 重复执行构建
- **WHEN** 再次执行构建脚本
- **THEN** 无人工干预即产出最新 exe 分发包与校验文件

### Requirement: 窗口模式日志落盘
系统 SHALL 在 exe 无控制台窗口模式下，仍将日志写入数据目录的 `logs/app.log`（含版本号首行），不因控制台缺失而崩溃。

#### Scenario: 无控制台时日志仍写文件
- **WHEN** 以 exe 窗口模式运行应用
- **THEN** 数据目录下生成包含版本号首行的 `logs/app.log`，应用正常运行
