## 1. 版本单一来源与统一展示

- [x] 1.1 `ui/texts.py`：删除硬编码版本（`APP_VERSION_LABEL` 改为从 `app.config.APP_VERSION` 派生 `f"v{APP_VERSION}"`；`ABOUT_TEXT` 改为含 `{version}` 占位的 `ABOUT_TEMPLATE`）
- [x] 1.2 `ui/main_window.py`：新增 `_title()` 辅助（未打开 = `EasyFilter vX.Y.Z`；打开 = `{marker}{name} - EasyFilter vX.Y.Z`，版本取自 `config.APP_VERSION`），替换两处 `setWindowTitle`（:75、:391）
- [x] 1.3 `app/logging_util.py`：日志首行输出工具名与 `APP_VERSION`
- [x] 1.4 单测 `tests/test_branding.py`：修改 `APP_VERSION`（monkeypatch）后标题/关于文本/日志首行版本一致且无残留旧版本字符串

## 2. 关于对话框

- [x] 2.1 新建 `ui/about_dialog.py`：只读多行文本（`ABOUT_TEMPLATE.format(version=...)`）+ 关闭按钮的 QDialog
- [x] 2.2 `ui/texts.py`：新增官方渠道、免责、纯本地、更新指引、禁止二次打包贩卖/篡改分发声明文本常量，及 `ABOUT_BTN` 按钮文案
- [x] 2.3 `ui/main_window.py`：工具栏末尾新增"关于"按钮，弹出 about 对话框
- [x] 2.4 单测：关于对话框文本包含"非官方""纯本地""禁止"等关键声明，版本来自 `APP_VERSION`；标题栏在打开/未打开文档两种状态正确

## 3. 发布脚本与校验

- [x] 3.1 新建 `scripts/release.ps1`：正则提取 `app/config.py` 的 `APP_VERSION`；`dist` 下已存在同名 zip 时报错提示先更新版本；按显式清单（`app/ ui/ widgets/ resources/ main.py requirements.txt README.md start.bat`）压缩为 `dist/EasyFilter-vX.Y.Z.zip`；用 `Get-FileHash -Algorithm SHA256` 生成 `dist/EasyFilter-vX.Y.Z.zip.SHA256`（`<hash>  <文件名>` 双空格格式）
- [x] 3.2 冒烟/单测：运行脚本生成 zip 与 SHA256；断言包名版本 = `APP_VERSION`、校验文件每行 64 位十六进制 + 双空格 + 文件名、包内含 `resources/` 与 `main.py`

## 4. README 与文档

- [x] 4.1 `README.md`：新增"官方渠道与下载"、"SHA256 校验方法"（Get-FileHash / sha256sum 命令）、"版本记录与更新指引"
- [x] 4.2 `README.md`：同步免责与禁止二次打包贩卖/篡改分发声明（与 `ui/texts.py` 真源一致），发布冒烟清单加"同步声明文本"项

## 5. 回归与交付

- [x] 5.1 全量跑 `python -m pytest tests` 通过
- [x] 5.2 按 README 冒烟清单走一遍，确认标题栏/关于/启动日志展示正确
