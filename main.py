import os
import exifread
from PIL import Image, ImageDraw, ImageFont, ImageFilter
import tkinter as tk
from tkinter import filedialog

def select_input_source():
    """弹出对话框让用户选择输入源"""
    root = tk.Tk()
    root.withdraw() # 隐藏主窗口
    
    choice = input("请选择输入方式 (1: 选择图片文件, 2: 选择文件夹): ").strip()
    if choice == '1':
        # 允许选择多个图片文件
        file_paths = filedialog.askopenfilenames(
            title="选择需要修改的图片",
            filetypes=[("Image Files", "*.jpg *.jpeg *.png")]
        )
        root.destroy()
        return list(file_paths) if file_paths else []
    else:
        # 选择文件夹
        folder_path = filedialog.askdirectory(title="选择图片所在文件夹")
        root.destroy()
        return folder_path

def select_output_dir():
    """弹出对话框让用户选择保存位置"""
    root = tk.Tk()
    root.withdraw()
    folder_path = filedialog.askdirectory(title="选择自定义保存位置")
    root.destroy()
    return folder_path

# ====================== 配置区 ======================
INPUT_DIR = "./input"
OUTPUT_DIR = "./output"
AVATAR_PATH = "./data/logo.png"  # 请将作者头像放在此路径
# FONT_BOLD_PATH = r"./data/simhei.ttf"
FONT_NORMAL_PATH = r"./data/wzr.ttf"
BRAND_LOGO_DIR = "./data/logos"  # 品牌logo路径

def get_brand_logo_path(make):
    """根据品牌名称获取对应的logo路径"""
    if not make:
        return None
    # 将品牌名转换为小写并移除空格
    brand_name = make.lower().replace(" ", "")
    logo_path = os.path.join(BRAND_LOGO_DIR, f"{brand_name}.png")
    return logo_path if os.path.exists(logo_path) else None

def get_exif_param(img_path):
    """读取EXIF：光圈、快门、ISO、相机型号、地点、时间"""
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
            info["datetime"] = dt.strftime("%Y年%m月%d日 %H:%M:%S")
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
    avatar_size = base_size // 25
    avatar = avatar.resize((avatar_size, avatar_size), Image.Resampling.LANCZOS)
    avatar_x = pad_side
    avatar_y = h + pad_side + (pad_bottom // 3) - avatar_size // 2
    canvas.paste(avatar, (avatar_x, avatar_y), avatar)

    # 6. 计算中间文字顶部位置
    text_y = avatar_y

        # 获取并加载品牌logo
    brand_logo_path = get_brand_logo_path(exif.get("make", ""))
    
    # 1. 初始化品牌logo坐标默认值（无品牌logo时与型号文本对齐）
    brand_logo_x = avatar_x + avatar_size + avatar_size // 3
    brand_logo_y = avatar_y
    target_height = 0
    
    if brand_logo_path:
        brand_logo = Image.open(brand_logo_path).convert("RGBA")
        # 设置目标高度与头像一致
        target_height = avatar_size
        # 保持原始比例计算宽度
        width_ratio = target_height / brand_logo.height
        target_width = int(brand_logo.width * width_ratio)
        brand_logo = brand_logo.resize((target_width, target_height), Image.Resampling.LANCZOS)
        
        # 2. 存在品牌logo时，更新坐标
        brand_logo_x = avatar_x + avatar_size + avatar_size // 3
        brand_logo_y = avatar_y  # 与顶部对齐
        canvas.paste(brand_logo, (brand_logo_x, brand_logo_y), brand_logo)

    # 3. 移除原本硬编码的坐标赋值，直接使用动态变量
    model_x = brand_logo_x
    model_y = brand_logo_y + target_height + 5  # 在品牌logo下方5像素处

    # 绘制型号文本
    draw.text((model_x, avatar_y + avatar_size + 10), model_text, font=font, fill=(80,80,80))


    # 绘制参数文本（单行）
    # 分别获取ISO、光圈和快门的文本
    iso_text = f"{exif['iso']}"
    aperture_text = f"{exif['aperture']}"
    shutter_text = f"{exif['shutter']}"

    # 组合成单行文本，用空格分隔
    param_text = f"{iso_text} {aperture_text} {shutter_text}"

    # 1. 先使用更大的字体
    font = ImageFont.truetype(FONT_NORMAL_PATH, base_size // 25)

    # 2. 使用新字体计算组合文本的实际渲染边界
    bbox = draw.textbbox((0, 0), param_text, font=font)
    actual_width = bbox[2] - bbox[0]
    actual_x_offset = bbox[0]  # 修正某些字体的左侧偏移

    # 3. 计算x坐标，使文本精准水平居中
    x = (canvas_w - actual_width) // 2 - actual_x_offset

    # 绘制单行文本
    draw.text((x, text_y), param_text, font=font, fill=(0,0,0))


    
    # 9. 右侧：时间信息
    if datetime_text:
        # 将日期时间拆分成日期和时间两行
        date_part = datetime_text.split()[0]  # 获取日期部分
        time_part = datetime_text.split()[1]  # 获取时间部分
        
        # 使用相同的字体
        font = ImageFont.truetype(FONT_NORMAL_PATH, base_size // 35)
        
        # 计算日期文本的宽度和位置
        date_bbox = draw.textbbox((0, 0), date_part, font=font)
        date_width = date_bbox[2] - date_bbox[0]
        date_x = canvas_w - pad_side - date_width
        date_y = avatar_y
        
        # 计算时间文本的宽度和位置
        time_bbox = draw.textbbox((0, 0), time_part, font=font)
        time_width = time_bbox[2] - time_bbox[0]
        time_x = canvas_w - pad_side - time_width
        time_y = text_y + (base_size // 35)  # 向下移动一个字体大小的距离
        
        # 分别绘制日期和时间
        draw.text((date_x, date_y), date_part, font=font, fill=(0,0,0))
        draw.text((time_x, time_y), time_part, font=font, fill=(0,0,0))


    # 10. 保存
    canvas.convert("RGB").save(save_path, quality=96)
    print(f"✅ 已生成：{os.path.basename(save_path)}")

def batch_process():
    # 1. 获取用户选择的输入源
    input_source = select_input_source()
    if not input_source:
        print("❌ 未选择任何输入源，程序退出。")
        return

    # 2. 获取用户选择的保存位置
    output_dir = select_output_dir()
    if not output_dir:
        print("❌ 未选择保存位置，程序退出。")
        return
    
    os.makedirs(output_dir, exist_ok=True)
    
    # 3. 处理文件列表
    files_to_process = []
    if isinstance(input_source, list):
        # 用户选择的是多个文件
        files_to_process = input_source
    else:
        # 用户选择的是文件夹，遍历获取图片
        for name in os.listdir(input_source):
            ext = name.lower().split(".")[-1]
            if ext in ("jpg", "jpeg", "png"):
                files_to_process.append(os.path.join(input_source, name))
    
    # 4. 批量处理
    for in_path in files_to_process:
        name = os.path.basename(in_path)
        out_path = os.path.join(output_dir, name)
        process_photo(in_path, out_path)


if __name__ == "__main__":
    batch_process()
