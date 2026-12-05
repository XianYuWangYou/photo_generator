# 项目规则（photo_generator / 一键水印工具）

> 跨项目通用规则见 User Rules；这里只放本项目专属的目录结构、业务约定和 UI 基准数值。

## 目录与数据

- `main.py` 单文件应用，GUI 与图片处理都在这里，不拆包。
- `data/` 只放只读资源：`fonts/`、`logos/`、`ico/`、`app-icon.ico`、示例图。
- `input/`、`output/` 是默认输入输出目录，实际路径以 `config.json` 为准。
- `config.json` 是运行时配置，按便携约定放程序根目录（已 gitignore）；损坏时重命名为 `config.json.bak` 留档。
- 打包后 `BASE_DIR` 是只读资源目录（onefile 为临时解包目录，onedir 为 exe 旁 `_internal`）；`config.json`、`input/`、`output/` 一律落在 exe 同级的 `APP_DIR`，不能写进解包目录。
- `tools/release.py` 是唯一发版入口：自动判定版本、打包、发布 Gitee/GitHub；`version.txt`、`update.json` 由脚本生成，不要手改。
- 令牌文件 `.gitee_token`、`.github_token` 放仓库父目录（不入库），也支持环境变量 `GITEE_TOKEN` / `GITHUB_TOKEN`。

## 业务约定

- 支持格式以 `SUPPORTED_EXTS` 为准（jpg/jpeg/png/bmp/webp/heic/heif）。
- 输出同名文件已存在时用 `unique_output_path` 追加 `_1`、`_2`，绝不覆盖。
- 品牌 Logo 按 `data/logos/<品牌小写名>.png` 自动加载，别名映射在 `BRAND_ALIASES`。
- 自动更新：启动时后台拉取 `update.json`（Gitee 优先、GitHub 兜底）比对版本；这是唯一允许的联网行为，源码运行只提示下载、不替换自身，打包版校验 sha256 后由批处理重启替换。
- 配置读写必须原子落盘（临时文件 + 替换）；加载失败要备份 `.bak`，不能静默丢弃。
- 后台线程不得直接碰 Tk 控件或 `tk.Variable`，一律用 `root.after(0, ...)`；日志统一走 `LogWidget`，不 `print`。

## UI 基准（沿用现有值，不要发明新数值）

- 主窗口固定 `350x600`，不可缩放；外层 padding 14。
- 字体统一 `Microsoft YaHei`：正文 9 号，按钮 10 号粗体，日志 `Consolas` 9 号。
- 主色 `#10b981`（主按钮/成功），悬停 `#059669`；取消态 `#f59e0b` / `#d97706`。
- 进度条高 22；控件行内 pady 6，模块间 pady 12。
- 信息密度优先：新增控件先考虑并入现有行、降级到日志区或省略，不新开可见区域。

## 验证

- 改动后至少跑：`.\.venv\Scripts\python.exe -m py_compile main.py tools\release.py`
- 冒烟测试：`.\.venv\Scripts\python.exe tools\smoke_test.py`，全部用临时目录；新增功能要补用例。
- 配置读写测试使用临时目录，不要动仓库里的真实 `config.json`。
- 发版前先跑 `tools\release.py --dry-run` 核对版本号与打包计划；`--build-only` 只打包、不发布。
- 发版流程、版本号语义按 User Rules 执行，不在本项目里另写一套。
