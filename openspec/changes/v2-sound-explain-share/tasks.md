## 1. 音效库核心

- [x] 1.1 `app/soundlib.py`：`SoundEntry` dataclass（id/name/filename/duration_s/size/source）与 `SoundLibrary`（config 驱动 `sounds_dir` + `library.json` 索引）
- [x] 1.2 `app/soundlib.py`：wav 校验（`wave` 模块读帧率/帧数算时长）与 mp3 校验（跳过 ID3v2、扫描 MPEG 帧同步、bitrate 估算时长），超限给中文原因
- [x] 1.3 `SoundLibrary.add_from_path / list_entries / get / remove / preview`，文件以 `snd_<uuid>.wav` 存储
- [x] 1.4 `config.py`：`sounds_dir` 设置与 `sound_size_max_mb` / `sound_duration_max_s` 上限配置
- [x] 1.5 `app/styles.py`：`Sound` 增加 `kind` 与 `custom_path` 字段（默认值兼容 v1），内置/自定义序列化与 `parse_custom_sound`
- [x] 1.6 `app/editor.py`：`block_sound` 识别 `CustomAlertSound`（kind=custom），新增 `set_blocks_custom_sound` / `set_global_custom_sound`
- [x] 1.7 `app/writeback.py`：`materialize_custom_sounds` 钩子——保存时复制音效文件到 `<过滤器目录>/Sounds/` 并校验，缺失抛 `WritebackError`
- [x] 1.8 `app/checker.py`：`CustomAlertSound` 行参数合法性纳入体检（中文提示，不自动改）

## 2. 中文解读

- [x] 2.1 `app/explain.py`：`CONDITION_EXPLAIN` / `STYLE_EXPLAIN` 指令中文解释表与值翻译（稀有度/物品类/颜色等）
- [x] 2.2 `app/explain.py`：`explain_block(doc, block, mapper) -> Explanation`（条件列表/样式列表/整块结论句，未知指令标注）
- [x] 2.3 示例物品反推逻辑从 `preview_panel` 提取为共享函数 `infer_example_names`，预览与解读复用
- [x] 2.4 `ui/explain_panel.py`：解读渲染（逐行中文 + 结论 + 示例物品 + 切换下拉），纯渲染不持逻辑

## 3. GUI 接线

- [x] 3.1 `widgets/sound_widget.py`：加入"自定义音效…"入口（打开库选择/清除），返回 `Sound(kind=custom)`；试听内置走合成、自定义走 QMediaPlayer
- [x] 3.2 `ui/sound_library_dialog.py`：音效库管理对话框（列表/导入/试听/删除，删除被引用音效给中文提示），`pick_custom_sound` 供选用
- [x] 3.3 `ui/main_window.py`：预览区改为标签页（预览 | 中文解读），选中块/样式变化联动刷新解读
- [x] 3.4 `ui/main_window.py`：工具栏加入"音效库""分享"入口并接线
- [x] 3.5 编辑面板/全局样式对话框支持自定义音效设置

## 4. 分享包

- [x] 4.1 `app/share.py`：包数据结构与导出（元数据 + 全局样式 + 逐块条件签名与样式 + 差异摘要，JSON + 格式标识/版本）
- [x] 4.2 `app/share.py`：导入解析校验（未知格式/损坏给中文原因）与按条件签名匹配（返回 matched/unmatched 统计）
- [x] 4.3 `app/share.py`：`apply_package(doc, pkg) -> doc`（走编辑内核 `apply_grouped` 单步撤销，条件只读）
- [x] 4.4 `ui/share_dialog.py`：导出对话框（名称/作者/说明 → 保存）与导入预览对话框（匹配结果 → 确认应用）

## 5. 测试与收尾

- [x] 5.1 单测：soundlib 校验（wav/mp3/超限/损坏）与库 CRUD
- [x] 5.2 单测：editor 自定义音效序列化/解析/撤销，writeback 物化与缺失拦截
- [x] 5.3 单测：explain 逐行解读/结论/未知指令/示例反推
- [x] 5.4 单测：share 导出→导入→匹配→应用→撤销 round-trip
- [x] 5.5 UI 冒烟：音效库对话框、解读标签页、分享对话框 E2E
- [x] 5.6 README 更新（v2 能力 + 冒烟清单），tasks.md 全部标记完成
