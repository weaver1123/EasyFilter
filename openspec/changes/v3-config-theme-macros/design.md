## Context

v1 已交付：字节级保真的解析器、命令模式编辑内核（撤销/重做）、导入体检、备份/还原、三区 GUI。v2 在其上新增：中文解读、本地音效库（`CustomAlertSound` 相对路径写回 + `Sounds/` 物化）、分享包（`.easyfilter` JSON，按条件签名匹配，`editor.apply_grouped` 单步撤销）。

本变更叠加三个高层编辑能力：**配置码**（换肤意图 ↔ 文本 + 二维码）、**主题系统**（一套槽位风格一键铺全）、**批量宏**（有序步骤脚本一键执行）。三者共享同一条通道：把"高层意图"翻译成编辑内核命令，统一走 `apply_grouped` 单步撤销，不破坏 v1/v2 的条件只读、往返保真、写回安全约束。约束：纯本地、全中文、纯标准库（无新增依赖）。

## Goals / Non-Goals

**Goals:**
- 配置码：主题/分享方案编为紧凑文本（版本前缀 + base64url 载荷 + CRC32），纯标准库 QR 编码渲染为二维码（自绘到 Qt，不引第三方库）；粘贴文本解码 → 校验 → 预览 → 一键应用。
- 主题系统：主题 = 槽位（货币/地图/命运卡/装备/其他）+ 全局样式的一组风格意图；内置中文主题 + 自定义主题库；一键应用（单步撤销）、保存/重命名/删除/导出导入。
- 批量宏：宏 = 有序步骤（范围：全局/按签名/按槽位；指令：颜色/字号/音效/自定义音效）；内置常用宏 + 把"当前编辑"录成宏；运行前给影响预览，运行整组一步撤销。

**Non-Goals:**
- 不做摄像头扫码识别（二维码仅供手机扫描，解码端只接受粘贴文本）→ 留 v4。
- 不做条件编辑（BaseType/Class 等仍只读）；宏步骤不得含条件指令。
- 不做图片解码/OCR；不引 OpenCV/Pillow/qrcode 等第三方依赖。
- 不做主题/宏的联网市场与账号体系。

## Decisions

### D1: 统一高层意图通道（复用 `apply_grouped`）
主题、宏、配置码解码都收敛到 `StyleEditor` 上已有的 `apply_grouped(fn, desc)`：`fn` 内部对目标块逐指令 `set_blocks_*` / `set_global_*`，整体成为单个撤销步。目标块解析放在三个新模块（`theme.py` / `macro.py` / `codec.py`）中各自实现，但都调用编辑内核命令——保证撤销一致、命令可测。
- 备选：直接改 `doc.styles` 后快照式撤销。→ 否决：破坏既有命令模式，无法与手动编辑混用撤销栈。

### D2: 槽位分类复用规则树逻辑（提取到 `app/grouping.py`）
主题槽位与宏的"按槽位"范围需要"块 → 类别"映射。现逻辑在 `ui/rule_tree.py::categorize`（货币/地图/命运卡/装备），是 UI 层。本变更把它原样提取到 `app/grouping.py`（`categorize(doc, block, mapper) -> kind`），`rule_tree` 改为从 `app.grouping` 导入（零行为变化，有 v1 测试保护）。主题槽位键 = `maps/divination/currency/equipment/other` + 全局。
- 备选：单独重写一套分类。→ 否决：两套分类会互相矛盾，必须单一来源。

### D3: 配置码格式与校验（`app/codec.py`）
文本 = `EFC1:<base64url(json)>:<crc32hex>`（版本前缀 `EFC1`，载荷 base64url 无填充，尾部 CRC32 六位十六进制）。载荷 JSON 为 `{"type": "theme"|"share", ...}`——`theme` 复用主题序列化，`share` 复用 v2 分享包结构，实现"配置码是主题/方案的载体"。解码：前缀/CRC 失败给中文原因；未知 type 拒绝。
QR 容量限制：byte 模式 + EC 级别 M 下，编码长度超上限（约 2300 字符，对应 version ~40）时拒绝生成二维码并给中文提示，但文件导出 `.easyfilter` 始终可用。编码模块自带长度→版本选择，不硬编码单一版本。
- 备选：直接输出 JSON 文本（无前缀无校验）。→ 否决：无法识别格式版本、无法防粘贴截断/手误。

### D4: 纯标准库 QR 编码器（`app/qrcode.py`）
实现 byte 模式、ECC 级别 M、version 1–40 自动选择的完整编码器：数据段编码、Reed-Solomon（GF(256)，内置各版本 EC 码字表）、掩码选择（标准 8 种掩码按 penalty 评分）、定位/校正/时序图形。输出为模块布尔矩阵，由 `widgets/qr_view.py` 用 `QPainter` 按像素缩放自绘（不依赖 Pillow/图片文件）。
验证策略：用 ISO/IEC 18004 附录标准向量（"HELLO WORLD" 固定掩码 011）比对模块矩阵；round-trip 测试用我们自己的解码路径校验 CRC/结构（扫码精度属手机端，文本本身已带 CRC 防误）。
- 备选：引入 `qrcode` + `Pillow` 依赖。→ 否决：工具承诺纯标准库、零捆绑；自绘控件还可按 DPI 清晰缩放。

### D5: 宏的表示与录制（`app/macro.py`）
`MacroStep = (scope, instruction, params)`；scope ∈ {global, signature, slot}；instruction ∈ {SetTextColor, SetBackgroundColor, SetBorderColor, SetFontSize, PlayAlertSound, CustomAlertSound}。`apply_macro` 逐步骤走编辑内核，整组 `apply_grouped` 一步撤销；`global` 步直接 `set_global_*`，`signature` 步复用 `share.match_blocks` 签名匹配，`slot` 步用 D2 分类。
录制：`record_macro(before_doc, after_doc, name)` 对每个块做指令级 diff（比对新旧 `block.styles` 的 Sound/颜色/字号/边框），按"相同的 目标+指令+参数"聚合为步骤，并给全局差异生成 `global` 步。内置宏数据 `resources/macros.json`，用户宏存 `data_dir/macros/`。
- 备选：录制记录 UI 操作序列。→ 否决：依赖会话状态、不可复现；文档 diff 稳定可测。

### D6: 内置资源与库目录（`app/theme.py` + config）
内置主题/宏打包为 `resources/themes.json`、`resources/macros.json`（启动加载为只读库）；用户保存/导入的存 `data_dir/themes/`、`data_dir/macros/`。`config.py` 增加 `themes_dir` / `macros_dir`。主题保存后出现在"主题库"下拉；宏同理。删除用户库条目需确认（中文提示）。

### D7: 应用前的预览与范围确认
主题/宏/配置码应用前都先"模拟"计算影响范围（槽位命中块数、每步影响的块数、将写入的指令），在对话框中展示中文预览，玩家确认后才真正调用编辑内核（随后可用撤销回退）。模拟与执行共用同一解析函数（先解析后执行），避免"预览与结果不一致"。

## Risks / Trade-offs

- [纯标准库 QR 编码器实现量大、易错] → 内置编码表随源码可控；用 ISO 标准向量 + 自解码 round-trip 双验证；渲染仅展示，误扫风险由文本 CRC 兜底。
- [配置码超长（大分享包）] → 超 QR 容量给中文提示并引导用文件导出；配置码定位为"主题/轻量方案"载体。
- [槽位分类与玩家预期不符] → 应用前预览命中块数与示例，玩家确认；未命中槽位的块不触碰。
- [宏引用音效库中被删除的音效] → 应用时校验自定义音效引用，缺失给中文原因并中止该步骤（前面步骤仍保留、整体可撤销）；写回时 v2 物化钩子已兜底。
- [v1/v2 行为回归] → 全量单测（186 项）保持通过；`categorize` 提取只改导入位置不改逻辑；新能力全部独立单测。

## Migration Plan

纯增量，无数据迁移。新增 `data_dir/themes/`、`data_dir/macros/` 目录与配置项，旧数据（backups/state/sounds/library.json）不动。旧过滤器不引用新能力时行为与 v2 完全一致。回滚：删除新模块与入口即可回到 v2 状态。

## Open Questions

- 主题应用粒度"按物品类别（4 类 + 其他）"是否够用？装备类是否要细分为"普通/魔法/稀有/传奇"子槽？→ 默认先按 4+1 大类（与规则树一致，v1/v2 既有分类），子槽留待后续。
- 配置码是否需要"截图扫码"的反向路径（本地图片 → 解码）？→ v3 不做，粘贴文本足够，留 v4。
- 宏步骤顺序冲突（两步改同一块同一指令）→ 按步骤顺序后者覆盖前者，预览中提示将被覆盖的指令。
