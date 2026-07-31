from PIL import Image, ImageDraw, ImageFilter, ImageFont
import exifread
import os

# ====================== 配置区（按需修改） ======================
INPUT_DIR = "./input"       # 待处理原图文件夹
OUTPUT_DIR = "./douyin_out" # 成品输出文件夹
CANVAS_RATIO = (1080, 1920) # 抖音竖版 宽×高 9:16
CARD_PADDING = 80           # 照片卡片距离画布左右边距
SHADOW_OFFSET = 12          # 卡片外阴影大小
TEXT_AREA_HEIGHT = 180     # 底部参数半透明黑条高度
FONT_BOLD_PATH = r"C:\\Windows\\Fonts\\simhei.ttf" # 粗体字体路径（SONY标题）
FONT_NORMAL_PATH = r"C:\\Windows\\Fonts\\simhei.ttf" # 常规参数字体
# ==============================================================

def get_exif_param(img_path):
    """读取EXIF：焦距、光圈、快门、ISO、相机型号"""
    with open(img_path, "rb") as f:
        tags = exifread.process_file(f, details=False)
    info = {
        "model": "SONY ILCE-6000",
        "focal": "50.0mm",
        "aperture": "f/25.0",
        "shutter": "1/60",
        "iso": "ISO100"
    }
    # 相机型号
    make = str(tags.get("Image Make", ""))
    model = str(tags.get("Image Model", ""))
    if make and model:
        info["model"] = f"{make} {model}"
    # 焦距
    focal_tag = tags.get("EXIF FocalLength")
    if focal_tag:
        val = focal_tag.values[0].num / focal_tag.values[0].den
        info["focal"] = f"{val:.1f}mm"
    # 光圈
    fnum_tag = tags.get("EXIF FNumber")
    if fnum_tag:
        val = fnum_tag.values[0].num / fnum_tag.values[0].den
        info["aperture"] = f"f/{val:.1f}"
    # 快门
    exp_tag = tags.get("EXIF ExposureTime")
    if exp_tag:
        n, d = exp_tag.values[0].num, exp_tag.values[0].den
        if n == 0:
            info["shutter"] = "1/xxx"
        elif n == 1:
            info["shutter"] = f"1/{d}s"
        else:
            info["shutter"] = f"{n/d:.2f}s"
    # ISO
    iso_tag = tags.get("EXIF ISOSpeedRatings")
    if iso_tag:
        info["iso"] = f"ISO{iso_tag.values[0]}"
    return info

def add_rounded_corners(img, radius):
    """给图片添加圆角"""
    w, h = img.size
    mask = Image.new("L", (w, h), 0)
    draw = ImageDraw.Draw(mask)
    draw.rounded_rectangle([(0, 0), (w, h)], radius=radius, fill=255)
    new_img = img.copy()
    new_img.putalpha(mask)
    return new_img

def make_douyin_style_photo(origin_img_path, save_path):
    # 1. 打开原图
    origin = Image.open(origin_img_path).convert("RGB")
    canvas_w, canvas_h = CANVAS_RATIO

    # ---------------------- 步骤1：制作模糊背景图 ----------------------
    # 把原图拉伸铺满整个画布，再高斯模糊
    bg_img = origin.resize((canvas_w, canvas_h), Image.Resampling.LANCZOS)
    bg_img = bg_img.filter(ImageFilter.GaussianBlur(radius=28)) # 模糊强度
    canvas = bg_img.copy()

    # ---------------------- 步骤2：生成居中圆角照片卡片 ----------------------
    card_w = canvas_w - CARD_PADDING * 2
    # 原图等比例缩放适配卡片宽度
    origin.thumbnail((card_w, canvas_h - TEXT_AREA_HEIGHT - 100), Image.Resampling.LANCZOS)
    pic_w, pic_h = origin.size
    # 给照片加圆角
    rounded_pic = add_rounded_corners(origin, radius=18)
    # 计算照片在画布的位置（水平居中）
    pic_x = (canvas_w - pic_w) // 2
    pic_y = 120 # 照片距离顶部距离

    # 画外阴影（模拟发光边框）
    shadow = Image.new("RGBA", (pic_w + SHADOW_OFFSET*2, pic_h + SHADOW_OFFSET*2), (0,0,0,80))
    shadow = add_rounded_corners(shadow, radius=22)
    canvas.paste(shadow, (pic_x - SHADOW_OFFSET, pic_y - SHADOW_OFFSET), shadow)
    # 把圆角照片贴到画布
    canvas.paste(rounded_pic, (pic_x, pic_y), rounded_pic)

    # ---------------------- 步骤3：绘制底部半透明黑色参数栏 ----------------------
    text_top_y = pic_y + pic_h
    text_bottom_y = text_top_y + TEXT_AREA_HEIGHT
    draw = ImageDraw.Draw(canvas, "RGBA")
    # 半透黑矩形
    draw.rectangle(
        [(pic_x, text_top_y), (pic_x + pic_w, text_bottom_y)],
        fill=(0, 0, 0, 160) # 黑色+透明度
    )

    # 读取EXIF参数
    exif = get_exif_param(origin_img_path)
    param_text = f"{exif['focal']}  {exif['aperture']}  {exif['shutter']}  {exif['iso']}"
    model_text = exif["model"]

    # 加载字体（容错：找不到字体用默认）
    try:
        font_sony = ImageFont.truetype(FONT_BOLD_PATH, 42)
        font_param = ImageFont.truetype(FONT_NORMAL_PATH, 26)
    except:
        font_sony = ImageFont.load_default(size=42)
        font_param = ImageFont.load_default(size=26)

    # 居中绘制 SONY + 机型
    sony_content = f"SONY  {model_text}"
    bbox_sony = draw.textbbox((0,0), sony_content, font=font_sony)
    sony_w = bbox_sony[2] - bbox_sony[0]
    sony_x = pic_x + (pic_w - sony_w)//2
    draw.text((sony_x, text_top_y + 35), sony_content, font=font_sony, fill="white")

    # 下方拍摄参数
    bbox_param = draw.textbbox((0,0), param_text, font=font_param)
    param_w = bbox_param[2] - bbox_param[0]
    param_x = pic_x + (pic_w - param_w)//2
    draw.text((param_x, text_top_y + 90), param_text, font=font_param, fill="#dddddd")

    # 保存成品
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
            make_douyin_style_photo(in_path, out_path)

if __name__ == "__main__":
    batch_process()
