## MODIFIED Requirements

### Requirement: 音效系统（内置）
系统 SHALL 提供内置音效 ID（1-50）选择与音量滑杆。
系统 SHALL 在音效选择旁提供试听按钮，播放当前选中的内置音效。
系统 SHALL 支持应用前试听与随时更换，应用后按音量写入过滤器。
系统 SHALL 在 v2 起支持自定义音效：可从本地音效库选择自定义音效，写入 `CustomAlertSound` 与相对路径，并支持音量设置与试听。

#### Scenario: 选择并试听内置音效
- **WHEN** 玩家选择音效 ID 并点击试听
- **THEN** 系统播放对应内置提示音

#### Scenario: 应用音效到块
- **WHEN** 玩家确认音效 ID 与音量并应用
- **THEN** 目标规则块的音效指令写入指定 ID 与音量

#### Scenario: 应用自定义音效
- **WHEN** 玩家从音效库选择自定义音效应用到块
- **THEN** 目标规则块写入 `CustomAlertSound` 相对路径，并保持音量设置
