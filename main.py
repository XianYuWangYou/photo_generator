import os
import exifread
from PIL import Image, ImageDraw, ImageFont, ImageFilter

# ====================== 配置区 ======================
INPUT_DIR = "./input"
OUTPUT_DIR = "./output"
AVATAR_PATH = "./data/logo.png"  # 请将作者头像放在此路径
FONT_BOLD_PATH = r"./data/simhei.ttf"
FONT_NORMAL_PATH = r"./data/simhei.ttf"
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
        if make.lower() not in model.lower():
            info["model"] = f"{make} {model}"
        else:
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
        font = ImageFont.truetype(FONT_NORMAL_PATH, base_size // 40)
    except:
        font = ImageFont.load_default(size=base_size // 40)
        
    # 6. 计算垂直居中位置
    text_y = h + pad_side + (pad_bottom // 2) - (base_size // 40) // 2
    
    # 7. 左侧：头像 + 机器型号
    # 加载并处理原有logo
    avatar = Image.open(AVATAR_PATH).convert("RGBA")
    avatar_size = base_size // 25
    avatar = avatar.resize((avatar_size, avatar_size), Image.Resampling.LANCZOS)
    avatar_x = pad_side
    avatar_y = h + pad_side + (pad_bottom // 2) - avatar_size // 2
    canvas.paste(avatar, (avatar_x, avatar_y), avatar)

    # 获取并加载品牌logo
    brand_logo_path = get_brand_logo_path(exif.get("make", ""))
    if brand_logo_path:
        brand_logo = Image.open(brand_logo_path).convert("RGBA")
        # 设置目标高度与头像一致
        target_height = avatar_size
        # 保持原始比例计算宽度
        width_ratio = target_height / brand_logo.height
        target_width = int(brand_logo.width * width_ratio)
        brand_logo = brand_logo.resize((target_width, target_height), Image.Resampling.LANCZOS)
        # 计算位置
        brand_logo_x = avatar_x + avatar_size + avatar_size // 3
        brand_logo_y = avatar_y  # 与顶部对齐
        canvas.paste(brand_logo, (brand_logo_x, brand_logo_y), brand_logo)
        model_x = brand_logo_x + target_width + target_width // 3
    else:
        model_x = avatar_x + avatar_size + avatar_size // 3


    
    # 绘制型号文本
    draw.text((model_x, text_y), model_text, font=font, fill=(0,0,0))
    
    # 8. 绘制参数文本
    param_x = model_x + draw.textlength(model_text, font=font) + 10
    draw.text((param_x, text_y), param_text, font=font, fill=(0,0,0))
    
    # 9. 右侧：时间信息
    if datetime_text:
        dt_bbox = draw.textbbox((0, 0), datetime_text, font=font)
        dt_width = dt_bbox[2] - dt_bbox[0]
        dt_x = canvas_w - pad_side - dt_width
        draw.text((dt_x, text_y), datetime_text, font=font, fill=(0,0,0))

    # 10. 保存
    canvas.convert("RGB").save(save_path, quality=96)
    print(f"✅ 已生成：{os.path.basename(save_path)}")

def batch_process():
    os.makedirs(INPUT_DIR, exist_ok=True)
    os.makedirs(OUTPUT_DIR, exist_ok=True)
    for name in os.listdir(INPUT_DIR):
        ext = name.lower().split(".")[-1]
        if ext in ("jpg", "jpeg", "png"):
            in_path = os.path.join(INPUT_DIR, name)
            out_path = os.path.join(OUTPUT_DIR, name)
            process_photo(in_path, out_path)

if __name__ == "__main__":
    batch_process()
