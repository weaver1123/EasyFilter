## 1. 基础共享层

- [x] 1.1 提取 `categorize` 从 `ui/rule_tree.py` 到 `app/grouping.py`（`categorize(doc, block, mapper) -> kind`，kind ∈ maps/divination/currency/equipment/other），`rule_tree` 改为从新模块导入，全量测试保持绿
- [x] 1.2 `config.py` 增加 `themes_dir` / `macros_dir` 配置
- [x] 1.3 `app/intent.py`：`StyleIntent`（文字/背景/边框色、字号、音效）与 `apply_intent(editor, doc, blocks, intent)` 走编辑内核（含全局样式走 `set_global_*`）

## 2. 主题系统（theme-system）

- [x] 2.1 `app/theme.py`：`Theme` 模型（name/author/description + slots + global_intent），序列化/反序列化（版本字段）
- [x] 2.2 `app/theme.py`：`resolve_slots(doc, mapper) -> dict[kind, list[block]]`（复用 grouping）与 `apply_theme(doc, theme)`（`apply_grouped` 单步撤销，返回命中/未影响统计）
- [x] 2.3 `app/theme.py`：`ThemeLibrary`（内置 `resources/themes.json` 只读 + 用户 `data_dir/themes/`，save/remove/rename/list）
- [x] 2.4 `ui/theme_dialog.py`：主题列表 + 详情预览（各槽位样式展示）+ 应用/保存当前风格/重命名/删除/导入导出
- [x] 2.5 `ui/main_window.py` 工具栏加入"主题"入口并接线；`ui/texts.py` 补全文案

## 3. 批量宏（batch-macro）

- [x] 3.1 `app/macro.py`：`MacroStep`（scope ∈ global/signature/slot, instruction, params）与 `Macro` 模型，禁止条件指令
- [x] 3.2 `app/macro.py`：`apply_macro(doc, macro)` 按序执行（global 走全局、signature 复用 share.match_blocks、slot 复用 grouping），整组 `apply_grouped` 单步撤销；自定义音效缺失给中文原因并中止该步骤
- [x] 3.3 `app/macro.py`：`record_macro(before_doc, after_doc, name)` 指令级 diff 生成步骤，聚合相同"目标+指令+参数"
- [x] 3.4 `app/macro.py`：`MacroLibrary`（内置 `resources/macros.json` 只读 + 用户 `data_dir/macros/`）
- [x] 3.5 `ui/macro_dialog.py`：宏列表 + 步骤编辑器（范围/指令/参数）+ 影响预览 + 运行/录制/删除/导入导出
- [x] 3.6 `ui/main_window.py` 工具栏加入"宏"入口并接线；`ui/texts.py` 补全文案

## 4. 配置码（config-code）

- [x] 4.1 `app/codec.py`：`encode_intent(theme|share_pkg) -> str`（`EFC1:` 前缀 + base64url + CRC32）与 `decode_intent(str) -> intent`（前缀/CRC/未知 type 给中文原因）
- [x] 4.2 `app/qrcode.py`：纯标准库 QR 编码器（byte 模式、ECC 级别 M、version 1–40 自动选择、掩码 penalty 评分），输出模块布尔矩阵
- [x] 4.3 `app/qrcode.py`：ISO/IEC 18004"HELLO WORLD"标准向量测试 + 长度→version 容量检查（超限抛中文原因）
- [x] 4.4 `widgets/qr_view.py`：`QPainter` 自绘二维码控件（白边 + 像素缩放）
- [x] 4.5 `ui/config_code_dialog.py`：导出 tab（选主题/方案 → 文本 + 二维码 + 复制）与导入 tab（粘贴 → 校验 → 预览 → 应用）
- [x] 4.6 `ui/main_window.py` 工具栏加入"配置码"入口并接线；`ui/texts.py` 补全文案

## 5. 内置资源

- [x] 5.1 `resources/themes.json`：内置中文主题（≥3 套："亮眼通货""护眼暗色""经典蓝"）
- [x] 5.2 `resources/macros.json`：内置常用宏（隐藏普通装备、统一字体、精简杂色、放大通货提示、清空全部自定义音效）

## 6. 测试与收尾

- [ ] 6.1 单测：`app/grouping.py` 分类与 `rule_tree` 兼容（复用 v1 用例）
- [ ] 6.2 单测：theme 应用/撤销/统计/库 CRUD/序列化 round-trip
- [ ] 6.3 单测：macro 应用/撤销/覆盖顺序/自定义音效缺失中止/录制 diff/库 CRUD
- [ ] 6.4 单测：codec 编解码 round-trip、CRC 篡改拒绝、超限拒绝；qrcode 标准向量 + 随机文本 round-trip 自校验
- [ ] 6.5 UI 冒烟：主题对话框、宏对话框、配置码对话框 E2E（导出→复制→粘贴→导入→应用→撤销）
- [ ] 6.6 README 更新（v3 能力 + 冒烟清单），tasks.md 全部标记完成；全量测试保持通过