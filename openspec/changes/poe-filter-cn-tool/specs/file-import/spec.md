## ADDED Requirements

### Requirement: 自动扫描游戏过滤器目录
系统 SHALL 通过系统 API 获取真实"我的文档"路径（处理 OneDrive 重定向与自定义文档位置），并自动扫描 `My Games\Path of Exile 2\*.filter` 与 `My Games\Path of Exile\*.filter` 两个目录。
系统 SHALL 在列表中为每个过滤器文件显示：文件名、最后修改时间、文件大小，并标注 PoE1/PoE2。
系统 SHALL 在目录不存在或游戏未安装时给出中文提示，并引导玩家使用手动导入。

#### Scenario: 两个目录均存在文件
- **WHEN** 玩家打开"导入过滤器"界面且两个游戏目录中均有 .filter 文件
- **THEN** 系统列出全部文件，每项含文件名、修改时间、大小与 PoE1/PoE2 标注

#### Scenario: 目录不存在
- **WHEN** 玩家打开"导入过滤器"界面且两个游戏目录都不存在
- **THEN** 系统显示中文提示"未检测到游戏目录"并引导手动选择文件导入

#### Scenario: 文档路径被 OneDrive 重定向
- **WHEN** 系统文档路径实际位于 OneDrive 重定向目录
- **THEN** 系统仍能定位并扫描到游戏过滤器目录

### Requirement: 手动选择导入
系统 SHALL 提供文件选择器，允许玩家打开任意 `.filter` 文件。
系统 SHALL 在导入成功后立即解析该文件并进入主编辑界面。
系统 SHALL 对文件名含中文/空格的文件按 UTF-8 全流程处理。

#### Scenario: 选择有效过滤器
- **WHEN** 玩家通过文件选择器选中一个可解析的 .filter 文件
- **THEN** 系统立即解析并进入主编辑界面，界面显示该文件路径与状态

#### Scenario: 文件损坏无法解析
- **WHEN** 玩家选中的 .filter 文件内容损坏或乱码
- **THEN** 系统显示中文错误提示且不崩溃，不进入编辑界面

### Requirement: 拖拽导入
系统 SHALL 支持将 `.filter` 文件拖拽到主窗口进行导入。

#### Scenario: 拖入过滤器文件
- **WHEN** 玩家将一个 .filter 文件拖入主窗口
- **THEN** 系统按手动导入流程处理并进入主编辑界面

### Requirement: PoE1/PoE2 自动识别
系统 SHALL 优先按文件所在目录判断版本（`Path of Exile 2` 为 PoE2，`Path of Exile` 为 PoE1）。
系统 SHALL 在目录无法明确版本时，按文件内容语法特征做兜底判断；无特征时默认 PoE1。
系统 SHALL 在界面显示识别出的版本，并允许玩家手动切换。

#### Scenario: 目录明确
- **WHEN** 文件位于 `My Games\Path of Exile 2` 目录
- **THEN** 系统标注该文件为 PoE2

#### Scenario: 目录不明确
- **WHEN** 文件来自手动选择且目录无法判断版本
- **THEN** 系统按内容特征判断，无特征时默认 PoE1 并在界面提示可手动切换

### Requirement: 首次导入自动备份
系统 SHALL 在首次导入某个过滤器文件时，自动将该文件原样保存到工具备份目录作为"导入前原样"备份。

#### Scenario: 首次导入创建备份
- **WHEN** 玩家首次导入一个新的过滤器文件
- **THEN** 系统在备份目录创建该文件的原样副本

#### Scenario: 重复导入同一文件
- **WHEN** 玩家再次导入已导入过的同一文件
- **THEN** 系统不重复创建"导入前原样"备份

### Requirement: 界面显示当前文件状态
系统 SHALL 在编辑界面显示当前过滤器文件的：路径、最后修改时间、所属版本（PoE1/PoE2）。

#### Scenario: 导入后状态展示
- **WHEN** 玩家成功导入过滤器并进入主编辑界面
- **THEN** 系统在界面固定位置展示文件路径、修改时间与版本
