## Purpose

提供官方分发与品牌呈现：版本号单一来源并统一展示，关于对话框声明官方渠道、免责与禁止二次贩卖条款，发布脚本生成可校验的 SHA256 分发物，帮助玩家辨识官方版本、降低"盗版值得"的动机。

## ADDED Requirements

### Requirement: 版本号单一来源与统一展示
系统 SHALL 从 `app/config.py` 的 `APP_VERSION` 派生所有界面/日志中的版本展示（标题栏、关于对话框、日志首行），不得在文案中硬编码版本号。

#### Scenario: 版本更新后各处一致
- **WHEN** 维护者把 `APP_VERSION` 改为新版本号
- **THEN** 标题栏、关于对话框、日志首行展示的版本号全部为新版本号且相互一致

#### Scenario: 关于对话框版本不硬编码
- **WHEN** 打开关于对话框
- **THEN** 其中展示的版本号与当前 `APP_VERSION` 一致

### Requirement: 标题栏品牌与版本
系统 SHALL 在未打开文档时标题栏显示 "EasyFilter vX.Y.Z"，打开文档后显示 "<文件名> - EasyFilter vX.Y.Z"。

#### Scenario: 启动未打开文档
- **WHEN** 应用启动且尚未导入过滤器
- **THEN** 标题栏显示工具名称与当前版本号

#### Scenario: 打开文档后
- **WHEN** 用户打开一个过滤器
- **THEN** 标题栏显示 "<文件名> - EasyFilter vX.Y.Z"，存在未保存修改时带未保存标记

### Requirement: 关于对话框
系统 SHALL 提供"关于 EasyFilter"入口，展示工具名称、当前版本、工具简介、免责声明（非官方粉丝工具、与 GGG/腾讯无关）、纯本地运行声明、官方渠道、更新指引、禁止二次打包贩卖/篡改分发声明。

#### Scenario: 打开关于对话框
- **WHEN** 用户点击"关于"入口
- **THEN** 展示上述全部字段，版本号来自 `APP_VERSION`

#### Scenario: 关键声明齐全
- **WHEN** 检查关于对话框文本
- **THEN** 包含"非官方"、"纯本地"、禁止二次打包贩卖等关键声明

### Requirement: 发布校验文件
系统 SHALL 提供发布脚本，把分发包打包为 `EasyFilter-vX.Y.Z.zip` 并生成对应的 SHA256 校验文件（每行 "哈希值  文件名"）。

#### Scenario: 运行发布脚本
- **WHEN** 执行发布脚本（`scripts/release.ps1`）
- **THEN** 生成分发包与对应 SHA256 校验文件，且包名中的版本号与 `APP_VERSION` 一致

#### Scenario: 校验文件格式
- **WHEN** 检查生成的校验文件
- **THEN** 每行包含 64 位十六进制哈希、两个空格与对应文件名

### Requirement: 校验与渠道文档化
系统 SHALL 在 README 文档化官方唯一分发渠道、分发包 SHA256 校验方法、版本记录与更新指引。

#### Scenario: 校验方法可用
- **WHEN** 用户按 README 提供的命令校验下载的分发包
- **THEN** 可获得与官方公布的 SHA256 一致的哈希值（被篡改时结果不一致）

#### Scenario: 更新指引可查
- **WHEN** 用户在关于对话框或 README 中查看更新指引
- **THEN** 可获知官方渠道与当前版本号，且工具自身无需联网自动更新

### Requirement: 禁止二次分发声明
系统 SHALL 在 README 与关于对话框中声明：本工具免费供个人学习使用，禁止二次打包贩卖、篡改后重新分发、夹带恶意代码。

#### Scenario: 声明存在
- **WHEN** 查看 README 或打开关于对话框
- **THEN** 展示上述禁止二次分发声明

### Requirement: 无自动网络更新
系统 SHALL 不发起任何自动网络更新请求；获取新版依赖用户手动前往官方渠道。

#### Scenario: 启动不联网
- **WHEN** 应用启动或运行过程中
- **THEN** 不发生任何网络请求（用户手动操作打开官方渠道除外）
