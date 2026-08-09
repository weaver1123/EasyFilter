## Context

动机见 proposal.md（Why）。现状约束：
- 版本号已有单一真源 `app/config.py` 的 `APP_VERSION = "0.1.0"`，但 `ui/texts.py` 两处硬编码 `v0.1.0 MVP`（`APP_VERSION_LABEL` 与 `ABOUT_TEXT` 内嵌），存在漂移风险。
- `ui/texts.py` 目前是纯文本常量模块，不导入任何应用模块；`ABOUT_TEXT` 存在但无"关于"入口使用它。
- 主窗口标题：`main_window.py:75` 未打开文档时用 `texts.APP_TITLE`；`:391` 打开文档后 `f"{marker}{name} - {texts.APP_TITLE}"`。
- 纯本地、免登录、无自动网络请求是既有约束，本变更不得破坏。

## Goals / Non-Goals

**Goals:**
- 版本号单点维护，标题栏/关于/日志全部派生。
- 提供"关于"入口并承载官方渠道、免责与禁止二次贩卖声明。
- 发布脚本产出分发包 + SHA256 校验文件，README 文档化校验。
- 保持纯本地（无自动网络）。

**Non-Goals:**
- 不做 B 层：Nuitka 编译、资源加密、自检、签名（见 proposal.md 说明）。
- 不做自动更新检查/网络请求；不引入第三方依赖。

## Decisions

### D1：版本单一来源 = `app/config.py.APP_VERSION`，文案模板化
`ui/texts.py` 删除硬编码版本：`APP_VERSION_LABEL` 改为从 `config.APP_VERSION` 派生（`f"v{APP_VERSION}"`），`ABOUT_TEXT` 改为含 `{version}` 占位的 `ABOUT_TEMPLATE`，由调用方 `format`。
理由：texts.py 保持纯文本模块不导入 config，避免循环依赖；版本真源唯一。
替代方案：texts.py 直接 `from app.config import APP_VERSION` → 放弃，耦合文本层与配置层。

### D2：标题栏统一拼接
`main_window.py` 增加一个 `_title()` 辅助：`EasyFilter vX.Y.Z`（未打开）/ `{marker}{name} - EasyFilter vX.Y.Z`（打开）。两处 `setWindowTitle`（:75、:391）改为调用它，从 `config.APP_VERSION` 取版本。
理由：消除两处标题逻辑分叉；与既有 `marker` 未保存标记兼容。

### D3：关于对话框 = 新建 `ui/about_dialog.py`
新建独立 `QDialog`（只读多行文本 + 关闭按钮），内容由 `ABOUT_TEMPLATE.format(version=...)` 生成，含名称/版本/简介/免责/纯本地/官方渠道/更新指引/禁止二次分发。主窗口工具栏末尾新增"关于"按钮（`texts.ABOUT_BTN`）。
理由：字段多、需测试可读，独立对话框比 `QMessageBox.about` 更易排版与单测（与 theme_dialog/share_dialog 的既有风格一致）。

### D4：发布脚本 `scripts/release.ps1` 采用"显式清单"打包
脚本：读取 `app/config.py` 的 `APP_VERSION`（正则提取）→ 按显式清单（`app/ ui/ widgets/ resources/ main.py requirements.txt README.md start.bat`）压缩为 `dist/EasyFilter-vX.Y.Z.zip` → `Get-FileHash -Algorithm SHA256` 生成 `dist/EasyFilter-vX.Y.Z.zip.SHA256`（`<hash>  <文件名>` 格式，两个空格）。
理由：显式清单避免排除法漏打 resources 或误打包 `.opencode/openspec/tests`；版本号强制来自 config，杜绝包名与版本漂移。
替代方案：排除法（排除 .git/.opencode/openspec/tests）→ 放弃，易漏。

### D5：声明文本收敛于 `ui/texts.py`，README 发版时人工同步
免责/渠道/禁止二次分发等声明在 texts.py 定义（真源），README 在发版清单中人工同步同一份声明（README 无法引用 Python 常量）。发布脚本不自动改写 README。
理由：不引入文档生成工具；声明文本量小，同步成本低。

### D6：不做自动网络更新
"更新指引"仅展示官方渠道文本与当前版本（`QDesktopServices` 打开链接属于用户手动操作，可选实现）。保持"启动无网络请求"规范。
理由：遵守既有"纯本地、无自动网络"约束。

## Risks / Trade-offs

- [texts.py 模板化破坏现有引用点] → 全仓 grep `APP_VERSION_LABEL` / `ABOUT_TEXT` 引用，逐点改，pytest 全量回归。
- [README 与界面声明漂移] → 声明以 texts.py 为真源，发版冒烟清单加"同步 README 声明"项。
- [release.ps1 误漏 resources/ 或打包无关文件] → 显式清单 + 任务里加"包内文件清单与 config 版本号一致"断言单测。
- [发布版号未随更新推进] → 包名/校验文件由 config 版本派生，脚本内置断言：存在 `dist` 下同名 zip 时报错提示先更新 `APP_VERSION`。

## Migration Plan

纯增量：无数据迁移。发布流程从"改代码 → 运行/覆盖文件"变为"改代码 → 跑 `scripts/release.ps1` → 发布 zip + SHA256 到官方渠道"。回滚：删除本次改动即回到旧行为。

## Open Questions

无。
