import os
import exifread
from PIL import Image, ImageDraw, ImageFont, ImageFilter, ImageTk
import tkinter as tk
from tkinter import filedialog, scrolledtext
import threading
import sys
import subprocess
import json
from pathlib import Path

def get_base_path():
    """获取程序运行的根目录（兼容开发环境和打包后的环境）"""
    if getattr(sys, 'frozen', False):
        # 打包后的环境
        # sys.executable 是 exe 文件的完整路径
        # os.path.dirname(...) 获取 exe 所在的文件夹路径（即根目录）
        root_dir = os.path.dirname(sys.executable)
        
        # PyInstaller 6.0+ 默认将资源放入 _internal 文件夹
        # 我们需要检查 _internal 文件夹是否存在，如果存在，则将基础路径指向它
        internal_dir = os.path.join(root_dir, "_internal")
        if os.path.exists(internal_dir):
            return internal_dir
        
        return root_dir
    else:
        # 开发环境：__file__ 是当前脚本的完整路径
        # os.path.dirname(...) 获取脚本所在文件夹路径
        return os.path.dirname(os.path.abspath(__file__))


# 获取根目录
BASE_DIR = get_base_path()

# ====================== 配置区 ======================
INPUT_DIR = os.path.join(BASE_DIR, "input")
OUTPUT_DIR = os.path.join(BASE_DIR, "output")
FONT_NORMAL_PATH = os.path.join(BASE_DIR, "data/fonts", "ZhuoTeZiYouTi.otf")
AVATAR_PATH = os.path.join(BASE_DIR, "data", "logo.png")
BRAND_LOGO_DIR = os.path.join(BASE_DIR, "data", "logos")
CONFIG_FILE = "config.json"
TIME_FONT_SIZE_RATIO = 30  # 时间字体大小比例（可调整）
MODEL_FONT_SIZE_RATIO = 30  # 型号字体大小比例（可调整）


class IconButton(tk.Button):
    def __init__(self, parent, icon_path, size=(24, 24), **kwargs):
        # 加载图标
        self.icon = Image.open(icon_path).resize(size, Image.Resampling.LANCZOS)
        self.photo = ImageTk.PhotoImage(self.icon)
        
        # 设置按钮图像
        kwargs['image'] = self.photo
        kwargs['compound'] = 'left'  # 图标在左，文字在右
        
        super().__init__(parent, **kwargs)
        
        # 保持对图像的引用，防止被垃圾回收
        self.image = self.photo


def load_config():
    """加载配置文件"""
    if os.path.exists(CONFIG_FILE):
        with open(CONFIG_FILE, 'r', encoding='utf-8') as f:
            return json.load(f)
    return {
        "input_dir": INPUT_DIR,
        "output_dir": OUTPUT_DIR
    }

def save_config(config):
    """保存配置到文件"""
    with open(CONFIG_FILE, 'w', encoding='utf-8') as f:
        json.dump(config, f, indent=4)

def create_gui():
    # 加载配置
    config = load_config()
    
    # 创建主窗口
    root = tk.Tk()
    root.title("一键水印工具 By:咸鱼网友@52pojie.cn")
    root.geometry("350x500")
    
    # 创建主框架
    main_frame = tk.Frame(root)
    main_frame.pack(fill=tk.BOTH, expand=True, padx=10, pady=10)
    
    # 上方控制区
    control_frame = tk.Frame(main_frame)
    control_frame.pack(fill=tk.X, pady=(0, 10))
    control_frame.grid_columnconfigure(0, weight=1)
    control_frame.grid_columnconfigure(1, weight=3)
    control_frame.grid_columnconfigure(2, weight=1)
    control_frame.grid_columnconfigure(3, weight=1)
    
    # 图标路径
    browse_icon = os.path.join(BASE_DIR, "data", "ico", "browse.png")
    open_icon = os.path.join(BASE_DIR, "data", "ico", "open.png")

    
    # 第一行：源路径
    tk.Label(control_frame, text="图片源路径:").grid(row=0, column=0, sticky="w", pady=5)
    source_path = tk.StringVar(value=config["input_dir"])
    source_entry = tk.Entry(control_frame, textvariable=source_path)
    source_entry.grid(row=0, column=1, padx=5, pady=5, sticky="ew")
    
    # 使用图标按钮
    browse_btn = IconButton(control_frame, icon_path=browse_icon, command=lambda: browse_directory(source_path))
    browse_btn.grid(row=0, column=2, padx=5, pady=5, sticky="ew")
    
    open_btn = IconButton(control_frame, icon_path=open_icon, command=lambda: open_directory(source_path.get(), log_text))
    open_btn.grid(row=0, column=3, padx=5, pady=5, sticky="ew")
    
    # 第二行：输出路径
    tk.Label(control_frame, text="处理后路径:").grid(row=1, column=0, sticky="w", pady=5)
    output_path = tk.StringVar(value=config["output_dir"])
    output_entry = tk.Entry(control_frame, textvariable=output_path)
    output_entry.grid(row=1, column=1, padx=5, pady=5, sticky="ew")
    
    # 使用图标按钮
    browse_btn2 = IconButton(control_frame, icon_path=browse_icon, command=lambda: browse_directory(output_path))
    browse_btn2.grid(row=1, column=2, padx=5, pady=5, sticky="ew")
    
    open_btn2 = IconButton(control_frame, icon_path=open_icon, command=lambda: open_directory(output_path.get(), log_text))
    open_btn2.grid(row=1, column=3, padx=5, pady=5, sticky="ew")
    
    # 第三行：处理按钮
    tk.Button(control_frame, text="开始处理", width=12, 
              command=lambda: start_processing(source_path.get(), output_path.get(), log_text)).grid(
                  row=2, column=0, columnspan=4, pady=10, sticky="ew")
    
    # 下方状态区
    log_frame = tk.Frame(main_frame)
    log_frame.pack(fill=tk.BOTH, expand=True)
    
    # 添加滚动文本框
    log_text = scrolledtext.ScrolledText(log_frame, height=15, state='disabled')
    log_text.pack(fill=tk.BOTH, expand=True)
    
    # 配置窗口大小比例
    root.grid_rowconfigure(0, weight=1)
    root.grid_columnconfigure(0, weight=1)
    
    return root, source_path, output_path

def browse_directory(path_var):
    """浏览目录并更新路径变量"""
    directory = filedialog.askdirectory()
    if directory:
        path_var.set(directory)

def open_directory(path, log_text):
    """在系统文件管理器中打开指定目录"""
    # 转换为绝对路径
    abs_path = os.path.abspath(path)
    if os.path.exists(abs_path):
        if sys.platform == "win32":
            os.startfile(abs_path)
        elif sys.platform == "darwin":  # macOS
            subprocess.run(["open", abs_path])
        else:  # Linux
            subprocess.run(["xdg-open", abs_path])
    else:
        update_log(log_text, f"❌ 目录不存在：{abs_path}\n")



def start_processing(source_dir, output_dir, log_widget):
    """在后台线程中执行处理任务"""
    def process():
        # 更新日志
        update_log(log_widget, f"开始处理...\n源目录: {source_dir}\n输出目录: {output_dir}\n")
        
        # 检查源目录是否存在
        if not os.path.exists(source_dir):
            update_log(log_widget, f"❌ 错误：源目录不存在\n")
            return
        
        # 创建输出目录（如果不存在）
        try:
            os.makedirs(output_dir, exist_ok=True)
        except Exception as e:
            update_log(log_widget, f"❌ 无法创建输出目录: {str(e)}\n")
            return

        # 获取文件列表
        files_to_process = []
        for name in os.listdir(source_dir):
            ext = name.lower().split(".")[-1]
            if ext in ("jpg", "jpeg", "png"):
                files_to_process.append(os.path.join(source_dir, name))
        
        if not files_to_process:
            update_log(log_widget, f"❌ 错误：没有找到图片文件\n")
            return
        
        # 处理文件
        for in_path in files_to_process:
            name = os.path.basename(in_path)
            out_path = os.path.join(output_dir, name)
            try:
                process_photo(in_path, out_path)
                update_log(log_widget, f"✅ 已处理: {name}\n")
            except Exception as e:
                update_log(log_widget, f"❌ 处理失败 {name}: {str(e)}\n")
        
        update_log(log_widget, "✅ 所有文件处理完成\n")
    
    # 在新线程中运行处理任务
    thread = threading.Thread(target=process)
    thread.daemon = True
    thread.start()

def update_log(log_widget, message):
    """更新日志文本框"""
    log_widget.config(state='normal')
    log_widget.insert(tk.END, message)
    log_widget.see(tk.END)
    log_widget.config(state='disabled')


def get_brand_logo_path(make):
    """根据品牌名称获取对应的logo路径，如果不存在则返回品牌名称"""
    if not make:
        return None
    
    # 品牌名称映射表
    brand_map = {
        "nikon corporation": "nikon",
        "canon inc.": "canon",
        "sony corporation": "sony",
        # 可以继续添加其他品牌的映射
    }
    
    # 将品牌名转换为小写
    make_lower = make.lower()
    
    # 检查映射表
    for full_name, short_name in brand_map.items():
        if full_name in make_lower:
            brand_name = short_name
            break
    else:
        # 如果没有匹配到，使用原始处理方式
        brand_name = make_lower.replace(" ", "")
    
    logo_path = os.path.join(BRAND_LOGO_DIR, f"{brand_name}.png")
    
    if os.path.exists(logo_path):
        return logo_path
    return make


def get_exif_param(img_path):
    """读取EXIF：光圈、快门、ISO、相机型号、地点、时间、焦段"""
    with open(img_path, "rb") as f:
        tags = exifread.process_file(f, details=False)
    info = {
        "model": "Unknown", 
        "aperture": "f/0", 
        "shutter": "0s", 
        "iso": "ISO0",
        "location": "",
        "datetime": ""
    }
    
    make = str(tags.get("Image Make", ""))
    model = str(tags.get("Image Model", ""))

    # 在返回的字典中添加 make 信息
    info["make"] = make
    
    if make and model:
        # 移除品牌名，只保留具体型号
        if make.lower() in model.lower():
            # 如果品牌名在型号中，只保留型号部分
            model = model.replace(make, "").strip()
            # 移除多余的空格
            model = " ".join(model.split())
        if not model:  # 如果移除后为空，则使用原始型号
            model = str(tags.get("Image Model", ""))
    
    info["model"] = model
    
    fnum_tag = tags.get("EXIF FNumber")
    if fnum_tag:
        val = fnum_tag.values[0].num / fnum_tag.values[0].den
        info["aperture"] = f"f/{val:.1f}"
        
    exp_tag = tags.get("EXIF ExposureTime")
    if exp_tag:
        n, d = exp_tag.values[0].num, exp_tag.values[0].den
        if n == 1: info["shutter"] = f"1/{d}s"
        else: info["shutter"] = f"{n/d:.2f}s"
        
    iso_tag = tags.get("EXIF ISOSpeedRatings")
    if iso_tag:
        info["iso"] = f"ISO/{iso_tag.values[0]}"
    
    # 读取拍摄时间
    datetime_tag = tags.get("EXIF DateTimeOriginal")
    if datetime_tag:
        try:
            from datetime import datetime
            dt = datetime.strptime(str(datetime_tag), "%Y:%m:%d %H:%M:%S")
            info["datetime"] = dt.strftime("%Y-%m-%d %H:%M:%S")
        except:
            pass
    else:
        # 如果没有EXIF日期时间，使用文件修改时间
        try:
            from datetime import datetime
            mod_time = os.path.getmtime(img_path)
            dt = datetime.fromtimestamp(mod_time)
            info["datetime"] = dt.strftime("%Y-%m-%d %H:%M:%S")
        except:
            pass
    
    # 读取GPS坐标（如果有）
    lat_tag = tags.get("GPS GPSLatitude")
    lat_ref = tags.get("GPS GPSLatitudeRef")
    lon_tag = tags.get("GPS GPSLongitude")
    lon_ref = tags.get("GPS GPSLongitudeRef")
    
    if lat_tag and lon_tag and lat_ref and lon_ref:
        try:
            def convert_to_degrees(value):
                d = float(value.values[0].num) / float(value.values[0].den)
                m = float(value.values[1].num) / float(value.values[1].den)
                s = float(value.values[2].num) / float(value.values[2].den)
                return d + m / 60 + s / 3600
            
            lat = convert_to_degrees(lat_tag)
            lon = convert_to_degrees(lon_tag)
            
            if str(lat_ref) == "S": lat = -lat
            if str(lon_ref) == "W": lon = -lon
            
            info["location"] = f"{lat:.6f}, {lon:.6f}"
        except:
            pass

    # 读取焦距
    focal_tag = tags.get("EXIF FocalLength")
    if focal_tag:
        val = focal_tag.values[0].num / focal_tag.values[0].den
        info["focal"] = f"{val:.1f}mm"
    else:
        info["focal"] = "0mm"
    
    return info

def process_photo(img_path, save_path):
    # 1. 打开原图并获取尺寸
    origin = Image.open(img_path).convert("RGBA")
    w, h = origin.size
    
    # 2. 计算边距（根据横纵向自适应）
    if w < h:
        pad_side = h // 50
        pad_bottom = w // 8
    else:
        pad_side = w // 50
        pad_bottom = h // 8

    base_size = min(w, h)
    canvas_w = w + pad_side * 2
    canvas_h = h + pad_side + pad_bottom
    
    # 3. 创建纯白画布并粘贴原图
    canvas = Image.new("RGBA", (canvas_w, canvas_h), (255, 255, 255, 255))
    canvas.paste(origin, (pad_side, pad_side))
    
    # 4. 读取EXIF参数
    exif = get_exif_param(img_path)
    model_text = exif["model"]
    param_text = f"{exif['iso']}  {exif['aperture']}  {exif['shutter']}"
    datetime_text = exif["datetime"]
    
    # 5. 准备绘制对象和字体（统一使用普通字体）
    draw = ImageDraw.Draw(canvas)
    try:
        font = ImageFont.truetype(FONT_NORMAL_PATH, base_size // 35)
    except:
        font = ImageFont.load_default(size=base_size // 35)
    
    # 7. 左侧：头像 + 机器型号
    # 加载并处理原有logo
    avatar = Image.open(AVATAR_PATH).convert("RGBA")
    avatar_size = base_size // 13 # 头像大小
    avatar = avatar.resize((avatar_size, avatar_size), Image.Resampling.LANCZOS)
    avatar_x = pad_side
    avatar_y = h + pad_side + (pad_bottom // 2) - avatar_size // 2
    canvas.paste(avatar, (avatar_x, avatar_y), avatar)

    # 6. 计算中间文字顶部位置
    text_y = avatar_y

    # 获取品牌logo路径或品牌名称
    brand_info = get_brand_logo_path(exif.get("make", ""))

    # 初始化变量
    brand_logo_x = avatar_x + avatar_size + avatar_size // 3
    brand_logo_y = avatar_y
    target_height = 0

    if brand_info:
    # 判断是否是有效的logo路径（文件存在）
        if isinstance(brand_info, str) and os.path.exists(brand_info):
            # 加载并绘制logo图片
            brand_logo = Image.open(brand_info).convert("RGBA")
            target_height = avatar_size // 2 # 品牌logo大小
            width_ratio = target_height / brand_logo.height
            target_width = int(brand_logo.width * width_ratio)
            brand_logo = brand_logo.resize((target_width, target_height), Image.Resampling.LANCZOS)
            canvas.paste(brand_logo, (brand_logo_x, brand_logo_y), brand_logo)
        else:
            # 绘制品牌名称文字
            font = ImageFont.truetype(FONT_NORMAL_PATH, base_size // 19)
            bbox = draw.textbbox((0, 0), brand_info, font=font)
            text_height = bbox[3] - bbox[1]
            draw.text((brand_logo_x, brand_logo_y), brand_info, font=font, fill=(50,50,50))
            target_height = text_height

    # 3. 移除原本硬编码的坐标赋值，直接使用动态变量
    model_x = brand_logo_x

    # 绘制型号文本
    model_font = ImageFont.truetype(FONT_NORMAL_PATH, base_size // MODEL_FONT_SIZE_RATIO)
    draw.text((model_x, avatar_y + avatar_size // 2 + 30), model_text, font=model_font, fill=(100,100,100))


    # 绘制参数文本（单行）
    # 分别获取ISO、光圈和快门和焦距的文本
    iso_text = f"{exif['iso']}"
    aperture_text = f"{exif['aperture']}"
    shutter_text = f"{exif['shutter']}"
    focal_text = f"{exif['focal']}"


    # 只有当四个参数都有效时才显示
    if (exif['iso'] != "ISO0" and 
        exif['aperture'] != "f/0" and 
        exif['shutter'] != "0s" and
        exif['focal'] != "0mm"):
        
         # 提取光圈数值（去掉"f/"前缀）
        aperture_value = exif['aperture'].replace('f/', '')
        
        # 提取快门数值（去掉"s"后缀）
        shutter_value = exif['shutter'].replace('s', '')
        
        # 提取ISO数值（去掉"ISO/"前缀）
        iso_value = exif['iso'].replace('ISO/', '')
        
        # 提取焦距数值（去掉"mm"后缀）
        focal_value = exif['focal'].replace('mm', '')
        
        # 按照新格式组合：mm F* 1/*s ISO*
        param_text = f"{focal_value}mm F{aperture_value} {shutter_value}s ISO{iso_value}"

        # 1. 先使用更大的字体
        font = ImageFont.truetype(FONT_NORMAL_PATH, base_size // 25)

        # 2. 使用新字体计算组合文本的实际渲染边界
        bbox = draw.textbbox((0, 0), param_text, font=font)
        actual_width = bbox[2] - bbox[0]
        actual_x_offset = bbox[0]  # 修正某些字体的左侧偏移

        # 3. 计算x坐标，使文本精准水平居中
        x = (canvas_w - actual_width) // 2 - actual_x_offset

        # 4. 计算y坐标，并添加向下偏移
        y = text_y + (base_size // 25)  # 向下偏移

        # 绘制单行文本
        draw.text((x, y), param_text, font=font, fill=(50,50,50))

   
    # 9. 右侧：时间信息
    if datetime_text:
        # 将日期时间拆分成日期和时间两行
        date_part = datetime_text.split()[0]  # 获取日期部分
        time_part = datetime_text.split()[1]  # 获取时间部分
        
        # 使用配置的字体大小
        font = ImageFont.truetype(FONT_NORMAL_PATH, base_size // TIME_FONT_SIZE_RATIO)
        
        # 计算日期文本的宽度和位置
        date_bbox = draw.textbbox((0, 0), date_part, font=font)
        date_width = date_bbox[2] - date_bbox[0]
        date_x = canvas_w - pad_side - date_width
        date_y = avatar_y
        
        # 计算时间文本的宽度和位置
        time_bbox = draw.textbbox((0, 0), time_part, font=font)
        time_width = time_bbox[2] - time_bbox[0]
        time_x = canvas_w - pad_side - time_width
        time_y = text_y + (base_size // TIME_FONT_SIZE_RATIO)  # 使用相同的字体大小比例
        
        # 分别绘制日期和时间
        draw.text((date_x, date_y), date_part, font=font, fill=(100,100,100))
        draw.text((time_x, time_y), time_part, font=font, fill=(100,100,100))

    # 10. 保存
    canvas.convert("RGB").save(save_path, quality=96)
    print(f"✅ 已生成：{os.path.basename(save_path)}")

# 删除 select_output_dir 函数，不再需要

def batch_process():
    # 1. 使用默认输入目录
    input_dir = INPUT_DIR
    if not os.path.exists(input_dir):
        print(f"❌ 输入目录不存在：{input_dir}")
        return
    
    # 2. 使用默认输出目录
    output_dir = OUTPUT_DIR
    os.makedirs(output_dir, exist_ok=True)
    
    # 3. 处理文件列表
    files_to_process = []
    for name in os.listdir(input_dir):
        ext = name.lower().split(".")[-1]
        if ext in ("jpg", "jpeg", "png"):
            files_to_process.append(os.path.join(input_dir, name))
    
    # 4. 批量处理
    if not files_to_process:
        print(f"❌ 输入目录中没有找到图片文件：{input_dir}")
        return
        
    for in_path in files_to_process:
        name = os.path.basename(in_path)
        out_path = os.path.join(output_dir, name)
        process_photo(in_path, out_path)


# 修改主程序入口
if __name__ == "__main__":
    # 加载配置
    config = load_config()
    
    # 只确保品牌logo目录存在（这是程序运行必需的）
    os.makedirs(BRAND_LOGO_DIR, exist_ok=True)
    
    # 创建并运行GUI
    root, source_path, output_path = create_gui()
    
    # 保存配置的函数
    def save_config_on_exit():
        config["input_dir"] = source_path.get()
        config["output_dir"] = output_path.get()
        save_config(config)
        root.destroy()
    
    # 设置窗口关闭事件
    root.protocol("WM_DELETE_WINDOW", save_config_on_exit)
    
    # 运行主循环
    root.mainloop()

