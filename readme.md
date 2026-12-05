
# README

## 项目简介

这是一个图片水印一键添加工具：批量读取照片 EXIF，在图片底部加白边并绘制品牌标识、相机型号与拍摄参数。

## 界面预览

![软件界面](data/screenshot.png)

## 处理效果

同一张示例照片（SONY ILCE-6000，50mm、F11、1/100s、ISO100）的处理前后对比：

![处理前后对比](data/demo-compare.jpg)

## 功能特点

- 批量处理照片
- 自动读取EXIF信息（光圈、快门、ISO、相机型号、拍摄时间等）
- 添加品牌标识和相机型号
- 自动生成带有拍摄参数的样式化图片
- 图形化界面，操作简单直观
- 支持自定义输入输出目录
- 支持 JPG/JPEG/PNG/BMP/WEBP/HEIC/HEIF，可递归处理子目录
- 输出同名文件自动追加序号，不覆盖原文件
- 启动时自动检查新版本，确认后自动下载、校验并重启更新（源码运行只提示下载地址）

## 系统要求

- Python 3.8+
- 平台范围：Windows 已验证；macOS/Linux 源码可运行但未做完整测试
- 依赖见 `requirements.txt`：
  - Pillow（>=10.1.0）
  - pillow-heif（HEIC/HEIF 支持）
  - exifread
  - tkinterdnd2（拖拽目录）

## 使用说明

1. 运行程序：
   ```bash
   python main.py
   ```
   Windows 下推荐用仓库内虚拟环境：`.\.venv\Scripts\python.exe main.py`

2. 界面操作：
   - 选择输入目录：点击"浏览"按钮选择包含照片的目录
   - 选择输出目录：点击"浏览"按钮选择处理后的图片保存位置
   - 开始处理：点击"开始处理"按钮开始批量处理
   - 查看进度：处理进度会在下方状态栏显示

3. 配置说明：
   - 程序会自动保存用户选择的目录
   - 下次启动时会自动使用上次选择的目录
   - 配置文件存储在 `config.json` 中

## 开发与验证

- 冒烟测试：`.\.venv\Scripts\python.exe tools\smoke_test.py`，全部使用临时目录，不会改动仓库里的 `config.json`。
- 编译检查：`.\.venv\Scripts\python.exe -m py_compile main.py tools\release.py`
## 打包与发版

- 打包：`tools\release.py --build-only`，产物为 `dist\PhotoGenerator.exe`；`version.txt` 会一并打进 exe，供自动更新判断版本。
- 打包会先把 `data/` 里运行时需要的资源拷到 `build/app-data/`，并用 fonttools 裁剪字体、排除未使用的 AVIF 插件；发版成功后自动删除 `dist/` 里的 exe 和 `build/` 缓存。
- 发版：先 `tools\release.py --dry-run` 核对版本号，再 `tools\release.py`。脚本按提交信息自动判定 major/minor/patch，写入 `version.txt`、`update.json`，打标签并发布到 Gitee 与 GitHub。
- 令牌：`.gitee_token`、`.github_token` 放仓库父目录（不要提交），或设置环境变量 `GITEE_TOKEN` / `GITHUB_TOKEN`。
- 常用参数：`--skip-build` 复用已有 exe、`--no-push` 不推送、`--no-upload` 不发 Release、`--yes` 跳过确认。

## 品牌标识

支持自动识别以下品牌的设备：
- Nikon
- Canon
- Sony
- Fujifilm
- Apple
- Samsung
- Huawei
- Xiaomi
- Redmi
- DJI

新增品牌只需把图片命名为「品牌小写名.png」放入 `data/logos/`；若相机 EXIF 里的厂商名与文件名不一致，再在 `main.py` 的 `BRAND_ALIASES` 中补一条映射。

## 注意事项

1. 输入目录需包含受支持的图片格式（JPG/JPEG/PNG/BMP/WEBP/HEIC/HEIF）
2. 程序会自动创建输出目录（如果不存在）
3. 输出目录已有同名文件时会自动追加 `_1`、`_2` 序号，不会覆盖原文件
4. 建议处理前备份重要照片

## 隐私与数据

- 所有照片只在本机读取和处理；除启动时的版本检查外不联网，不上传、不埋点、不收集任何数据
- 版本检查只读取公开的 `update.json`（Gitee 优先、GitHub 兜底），不发送本机信息；源码运行时只提示下载，不替换文件
- 配置只保存在本机 `config.json`；若配置文件损坏，会被重命名为 `config.json.bak` 并回退到默认设置
- 单文件 exe 未做代码签名，首次运行可能被 Windows Defender / SmartScreen 拦截，选择「更多信息 → 仍要运行」即可；也可以直接用源码运行

## 许可证

MIT License
