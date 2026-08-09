## Context

v1（poe-filter-cn-tool）已交付：解析器（字节级往返保真）、编辑内核（命令模式+撤销/重做）、导入体检、备份/还原、三区 GUI。音效仅有内置合成音（`widgets/tone.py` 程序合成，无捆绑素材）。规则树/预览能展示物品名中文，但玩家看不到"这条规则在做什么"的中文解读；自定义音效（游戏内知名提示音）无法导入；换肤方案无法导出分享。

本变更在既有架构上叠加三个能力，不破坏 v1 的往返保真 / 条件只读 / 写回安全约束。

## Goals / Non-Goals

**Goals:**
- 中文解读详情页：对选中块逐行解释条件与样式指令含义，反推示例物品，给出整块中文结论。
- 本地音效库：导入 wav/mp3（纯标准库校验格式/时长/大小），管理（列表/试听/删除），以 `CustomAlertSound <相对路径>` 写回并在保存时把文件复制到过滤器目录 `Sounds/` 并校验。
- 分享包：把当前过滤器的换肤方案导出为 `.easyfilter` JSON（含说明与匹配键），可导入预览并一键应用（走编辑内核，可撤销）。

**Non-Goals:**
- 不做 v3：配置码、主题系统、批量宏。
- 不做游戏内音效解包/提取，不修改游戏本体。
- 不做条件编辑（仍只读）；不做分享包加密/防盗版。
- 不做 mp3 解码播放（试听用 QtMultimedia 播放器，仅校验用标准库解析头）。

## Decisions

### D1: 音效内部表示扩展（`Sound` 增加 `kind` + `custom_path`）
`app/styles.py` 的 `Sound` 增加 `kind: str = "builtin"`（`builtin`/`custom`）与 `custom_path: str = ""`。内置音效序列化为 `PlayAlertSound[Positional] ID [Vol]`；自定义序列化为 `CustomAlertSound <相对路径>`。`parse_sound` 不变，新增 `parse_custom_sound` 处理路径参数（编辑器 `block_sound` 对 `CustomAlertSound` 行返回 `kind="custom"`）。默认值保证 v1 测试与调用兼容。
- 备选：把音效拆成两个 dataclass。→ 否决：`Sound` 已贯穿控件/编辑内核，单类型加字段改动最小。

### D2: 音效库存储与索引
`config.sounds_dir = data_dir/sounds`；索引 `library.json` 记录 `[{id, name, filename, duration_s, size, source}]`。文件以 `snd_<uuid>.wav` 存储避免重名覆盖。`app/soundlib.py` 的 `SoundLibrary` 提供：`add_from_path`（校验+复制+入库）、`list_entries`、`get(id)`、`remove(id)`、`preview(entry) -> Path`。
- 校验：wav 用 `wave` 模块（读取帧率/帧数算时长）；mp3 手工解析（跳过 ID3v2，扫描 MPEG 帧同步字，用 bitrate 估算时长），失败给中文原因。大小/时长上限读 `config.settings`（`sound_size_max_mb`/`sound_duration_max_s`）。
- 备选：直接存原文件名。→ 否决：重名/路径穿越风险，用内部 ID 文件名更稳。

### D3: 写回时物化自定义音效（`writeback` 钩子）
`save_document`/`save_document_as` 在备份后、自检前调用 `SoundLibrary.materialize(doc, target.parent)`：遍历所有块的自定义音效引用，把库文件复制到 `<过滤器目录>/Sounds/<文件名>`（目录不存在则创建）；引用缺失/无法复制 → 抛 `WritebackError`（中文原因），不覆盖原文件。自检（重新解析+块数一致）随后执行，保证写入内容可解析。
- 相对路径命名：`Sounds/<原文件名>`，若与现有文件重名且内容不同则加序号后缀，保证引用与实际文件一致。

### D4: 中文解读为纯函数（`app/explain.py`）
`explain_block(doc, block, mapper) -> Explanation`：纯数据，含条件列表（指令中文名/解释/已翻译值）、样式列表（指令中文名/解释/当前值）、结论句。指令解释表 `CONDITION_EXPLAIN`/`STYLE_EXPLAIN` 集中定义。UI（`ui/explain_panel.py`）只做渲染。示例物品反推复用 `preview_panel` 的反推逻辑（提取到共享函数）。
- 备选：解读内嵌 UI。→ 否决：与解析器一样需要单测，纯函数更好测。

### D5: 分享包按"条件签名"匹配，不走行号
导出时每个块记录 `conditions`（(指令, 规范化值) 列表）与当前样式；导入时按条件签名匹配当前文档的块（同一过滤器重新导入时命中率高），对命中块用编辑内核 `set_blocks` 逐个指令应用 → 整体可撤销。签名去重块（连续同签名）合并，避免重复应用。元数据含 `name/author/description/created_at/app_version`；`format` 字段校验，未知格式拒绝导入。
- 备选：按块行号/序号映射。→ 否决：他人过滤器块序不同，不可靠。

### D6: 预览区改为标签页（预览 | 中文解读）
`preview_panel` 外层加 `QTabWidget`，第二个 tab 放解读面板。选中块变化时两侧同步刷新。保持 v1 预览行为不变。

## Risks / Trade-offs

- [自定义音效路径与文件分离] → 物化钩子保证保存时文件就位；还原历史版本时若 `Sounds/` 被删，体检/预览给出中文提示（不崩溃）。
- [mp3 时长估算精度] → 仅用于上限校验，允许 ±10% 误差；估算异常时保守拒绝并给出中文原因。
- [分享包匹配失败块多] → 导入预览明确列出"可匹配 N / 未匹配 M"，未匹配块不应用，玩家可确认后继续。
- [库文件增长] → 删除入口 + 入库时大小校验；沿用配置上限。
- [v1 行为回归] → 全量单测（127 项）保持通过；新增能力均有独立单测。

## Migration Plan

无数据迁移：新能力全部增量添加，音效库/分享包为新目录与文件。旧过滤器不引用自定义音效时行为与 v1 完全一致。

## Open Questions

- 分享包是否要包含"全局设置"整包？→ v2 先导出/导入全局样式（font/color/sound）与块样式，两者都走编辑内核可撤销；主题系统（整套一键换肤）留给 v3。
