
# README

## 项目简介

这是一个照片处理工具，可以帮助用户批量处理照片，添加品牌标识、相机型号、拍摄参数等信息。支持读取照片的EXIF信息，并自动生成带有品牌标识的样式化图片。

## 功能特点

- 批量处理照片
- 自动读取EXIF信息（光圈、快门、ISO、相机型号、拍摄时间等）
- 添加品牌标识和相机型号
- 自动生成带有拍摄参数的样式化图片
- 图形化界面，操作简单直观
- 支持自定义输入输出目录
- 保存用户配置，下次打开自动记住上次选择

## 系统要求

- Python 3.6+
- Windows/macOS/Linux 操作系统
- 以下 Python 库：
  - Pillow
  - exifread
  - tkinter（通常随 Python 一起安装）

## 安装说明

1. 克隆或下载项目代码
2. 创建虚拟环境（推荐）：
   ```bash
   python -m venv venv
   source venv/bin/activate  # Linux/macOS
   venv\Scripts\activate     # Windows
   ```
3. 安装依赖：
   ```bash
   pip install -r requirements.txt
   ```

## 使用说明

1. 运行程序：
   ```bash
   python main.py
   ```

2. 界面操作：
   - 选择输入目录：点击"浏览"按钮选择包含照片的目录
   - 选择输出目录：点击"浏览"按钮选择处理后的图片保存位置
   - 开始处理：点击"开始处理"按钮开始批量处理
   - 查看进度：处理进度会在下方状态栏显示

3. 配置说明：
   - 程序会自动保存用户选择的目录
   - 下次启动时会自动使用上次选择的目录
   - 配置文件存储在 `config.json` 中

## 目录结构

```
photo_generator/
├── main.py              # 主程序
├── requirements.txt     # 依赖列表
├── .gitignore          # Git忽略文件
├── README.md           # 说明文档
├── data/               # 数据目录
│   ├── logo.png       # 默认头像
│   ├── ZhuoTeZiYouTi.otf  # 字体文件
│   ├── logos/         # 品牌logo目录
│   └── ico/           # 图标目录
│       ├── browse.png # 浏览按钮图标
│       └── open.png   # 打开按钮图标
├── input/             # 默认输入目录
└── output/            # 默认输出目录
```

## 品牌标识

程序支持自动识别以下品牌的相机：
- Nikon
- Canon
- Sony

如果需要添加其他品牌，请在 `get_brand_logo_path` 函数中添加相应的映射。

## 注意事项

1. 确保输入目录中有照片文件（支持 JPG、JPEG、PNG 格式）
2. 程序会自动创建输出目录（如果不存在）
3. 处理后的图片会覆盖同名文件
4. 建议处理前备份重要照片

## 常见问题

1. **Q: 程序无法启动？**
   A: 请确保已安装所有必要的依赖库

2. **Q: 处理后的图片没有品牌标识？**
   A: 请检查 `data/logos` 目录是否有对应的品牌logo文件

3. **Q: 如何修改界面样式？**
   A: 可以修改 `create_gui` 函数中的界面布局代码

## 许可证

MIT License