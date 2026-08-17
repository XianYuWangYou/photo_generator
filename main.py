import os
import sys
import json
import threading
import subprocess
import exifread
import tkinter as tk
from tkinter import filedialog, scrolledtext
from PIL import Image, ImageDraw, ImageFont, ImageTk

# ====================== 配置与常量 ======================

def get_base_path():
    if getattr(sys, 'frozen', False):
        root_dir = os.path.dirname(sys.executable)
        internal_dir = os.path.join(root_dir, "_internal")
        if os.path.exists(internal_dir):
            return internal_dir
        return root_dir, sys._MEIPASS
    return os.path.dirname(os.path.abspath(__file__))

BASE_DIR = get_base_path()

INPUT_DIR = os.path.join(BASE_DIR, "input")
OUTPUT_DIR = os.path.join(BASE_DIR, "output")
FONT_NORMAL_PATH = os.path.join(BASE_DIR, "data/fonts", "等线.ttf")
BRAND_LOGO_DIR = os.path.join(BASE_DIR, "data", "logos")
CONFIG_FILE = "config.json"
MODEL_FONT_SIZE_RATIO = 31
APP_ICON_PATH = os.path.join(BASE_DIR, "data", "app-icon.ico")

# ====================== 工具函数 ======================

def load_config():
    if os.path.exists(CONFIG_FILE):
        with open(CONFIG_FILE, 'r', encoding='utf-8') as f:
            return json.load(f)
    return {"input_dir": INPUT_DIR, "output_dir": OUTPUT_DIR}

def save_config(config):
    with open(CONFIG_FILE, 'w', encoding='utf-8') as f:
        json.dump(config, f, indent=4)

def update_log(log_widget, message):
    log_widget.config(state='normal')
    log_widget.insert(tk.END, message)
    log_widget.see(tk.END)
    log_widget.config(state='disabled')

def open_directory(path, log_text):
    abs_path = os.path.abspath(path)
    if os.path.exists(abs_path):
        if sys.platform == "win32":
            os.startfile(abs_path)
        elif sys.platform == "darwin":
            subprocess.run(["open", abs_path])
        else:
            subprocess.run(["xdg-open", abs_path])
    else:
        update_log(log_text, f"❌ 目录不存在：{abs_path}\n")

def browse_directory(path_var):
    directory = filedialog.askdirectory()
    if directory:
        path_var.set(directory)

# ====================== 核心业务逻辑 ======================

def get_brand_logo_path(make):
    if not make:
        return None
    
    brand_map = {
        "nikon corporation": "nikon",
        "canon inc.": "canon",
        "sony corporation": "sony",
    }
    
    make_lower = make.lower()
    for full_name, short_name in brand_map.items():
        if full_name in make_lower:
            brand_name = short_name
            break
    else:
        brand_name = make_lower.replace(" ", "")
    
    logo_path = os.path.join(BRAND_LOGO_DIR, f"{brand_name}.png")
    return logo_path if os.path.exists(logo_path) else make

def get_exif_param(img_path):
    with open(img_path, "rb") as f:
        tags = exifread.process_file(f, details=False)
        
    info = {"model": "Unknown", "aperture": "f/0", "shutter": "0s", "iso": "ISO0", "location": "", "datetime": ""}
    
    make = str(tags.get("Image Make", ""))
    model = str(tags.get("Image Model", ""))
    info["make"] = make
    
    if make and model:
        if make.lower() in model.lower():
            model = " ".join(model.replace(make, "").strip().split())
        if not model:
            model = str(tags.get("Image Model", ""))
    info["model"] = model
    
    fnum_tag = tags.get("EXIF FNumber")
    if fnum_tag:
        val = fnum_tag.values[0].num / fnum_tag.values[0].den
        info["aperture"] = f"f/{val:.1f}"
        
    exp_tag = tags.get("EXIF ExposureTime")
    if exp_tag:
        n, d = exp_tag.values[0].num, exp_tag.values[0].den
        info["shutter"] = f"1/{d}s" if n == 1 else f"{n/d:.2f}s"
        
    iso_tag = tags.get("EXIF ISOSpeedRatings")
    if iso_tag:
        info["iso"] = f"ISO/{iso_tag.values[0]}"
    
    datetime_tag = tags.get("EXIF DateTimeOriginal")
    if datetime_tag:
        try:
            from datetime import datetime
            dt = datetime.strptime(str(datetime_tag), "%Y:%m:%d %H:%M:%S")
            info["datetime"] = dt.strftime("%Y-%m-%d %H:%M:%S")
        except:
            pass
    else:
        try:
            from datetime import datetime
            dt = datetime.fromtimestamp(os.path.getmtime(img_path))
            info["datetime"] = dt.strftime("%Y-%m-%d %H:%M:%S")
        except:
            pass
    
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

    focal_tag = tags.get("EXIF FocalLength")
    if focal_tag:
        val = focal_tag.values[0].num / focal_tag.values[0].den
        info["focal"] = f"{val:.1f}mm"
    else:
        info["focal"] = "0mm"
        
    return info

def process_photo(img_path, save_path):
    origin = Image.open(img_path).convert("RGBA")
    w, h = origin.size
    
    if w < h:
        pad_side, pad_bottom = h // 60, w // 8
    else:
        pad_side, pad_bottom = w // 60, h // 8

    base_size = min(w, h)
    canvas_w, canvas_h = w + pad_side * 2, h + pad_side + pad_bottom
    
    canvas = Image.new("RGBA", (canvas_w, canvas_h), (255, 255, 255, 255))
    canvas.paste(origin, (pad_side, pad_side))
    
    exif = get_exif_param(img_path)
    model_text = exif["model"]
    
    draw = ImageDraw.Draw(canvas)
    try:
        font = ImageFont.truetype(FONT_NORMAL_PATH, base_size // 35)
    except:
        font = ImageFont.load_default(size=base_size // 35)
    
    text_y = h + pad_side + (pad_bottom // 2) - (base_size // 30)
    brand_info = get_brand_logo_path(exif.get("make", ""))

    brand_width = 0
    brand_gap = base_size // 30
    model_font = ImageFont.truetype(FONT_NORMAL_PATH, base_size // MODEL_FONT_SIZE_RATIO)
    
    if brand_info:
        if isinstance(brand_info, str) and os.path.exists(brand_info):
            brand_logo = Image.open(brand_info).convert("RGBA")
            target_height = base_size // 42
            width_ratio = target_height / brand_logo.height
            target_width = int(brand_logo.width * width_ratio)
            brand_logo = brand_logo.resize((target_width, target_height), Image.Resampling.LANCZOS)
            brand_width, brand_height = target_width, target_height
        else:
            font = ImageFont.truetype(FONT_NORMAL_PATH, base_size // 19)
            bbox = draw.textbbox((0, 0), brand_info, font=font)
            brand_width, brand_height = bbox[2] - bbox[0], bbox[3] - bbox[1]

    model_bbox = draw.textbbox((0, 0), model_text, font=model_font)
    model_width = model_bbox[2] - model_bbox[0]
    model_y_offset = model_bbox[1]

    total_width = brand_width + brand_gap + model_width
    start_x = (canvas_w - total_width) // 2

    if brand_info:
        if isinstance(brand_info, str) and os.path.exists(brand_info):
            canvas.paste(brand_logo, (start_x, text_y), brand_logo)
        else:
            font = ImageFont.truetype(FONT_NORMAL_PATH, base_size // 19)
            brand_bbox = draw.textbbox((0, 0), brand_info, font=font)
            draw.text((start_x, text_y - brand_bbox[1]), brand_info, font=font, fill=(50,50,50))

    model_x = start_x + brand_width + brand_gap
    draw.text((model_x, text_y - model_y_offset), model_text, font=model_font, fill=(0,0,0))

    if (exif['iso'] != "ISO0" and exif['aperture'] != "f/0" and exif['shutter'] != "0s" and exif['focal'] != "0mm"):
        aperture_value = exif['aperture'].replace('f/', '')
        shutter_value = exif['shutter'].replace('s', '')
        iso_value = exif['iso'].replace('ISO/', '')
        focal_value = exif['focal'].replace('mm', '')
        param_text = f"{focal_value}mm | F{aperture_value} | {shutter_value}s | ISO{iso_value}"

        font = ImageFont.truetype(FONT_NORMAL_PATH, base_size // 45)
        bbox = draw.textbbox((0, 0), param_text, font=font)
        actual_width = bbox[2] - bbox[0]
        actual_x_offset = bbox[0]

        x = (canvas_w - actual_width) // 2 - actual_x_offset
        y = text_y + (base_size // 20)
        draw.text((x, y), param_text, font=font, fill=(50,50,50))

    canvas.convert("RGB").save(save_path, quality=96)
    print(f"✅ 已生成：{os.path.basename(save_path)}")

def batch_process():
    if not os.path.exists(INPUT_DIR):
        print(f"❌ 输入目录不存在：{INPUT_DIR}")
        return
    
    os.makedirs(OUTPUT_DIR, exist_ok=True)
    files_to_process = [os.path.join(INPUT_DIR, name) for name in os.listdir(INPUT_DIR) if name.lower().split(".")[-1] in ("jpg", "jpeg", "png")]
    
    if not files_to_process:
        print(f"❌ 输入目录中没有找到图片文件：{INPUT_DIR}")
        return
        
    for in_path in files_to_process:
        process_photo(in_path, os.path.join(OUTPUT_DIR, os.path.basename(in_path)))

# ====================== GUI 交互 ======================

class IconButton(tk.Button):
    def __init__(self, parent, icon_path, size=(24, 24), **kwargs):
        self.icon = Image.open(icon_path).resize(size, Image.Resampling.LANCZOS)
        self.photo = ImageTk.PhotoImage(self.icon)
        kwargs['image'] = self.photo
        kwargs['compound'] = 'left'
        super().__init__(parent, **kwargs)
        self.image = self.photo

def create_gui():
    config = load_config()
    root = tk.Tk()
    root.title("一键水印工具 By:咸鱼网友@52pojie.cn")
    root.geometry("350x500")

    # 设置窗口图标
    if os.path.exists(APP_ICON_PATH):
        root.iconbitmap(APP_ICON_PATH)
    
    main_frame = tk.Frame(root)
    main_frame.pack(fill=tk.BOTH, expand=True, padx=10, pady=10)
    
    control_frame = tk.Frame(main_frame)
    control_frame.pack(fill=tk.X, pady=(0, 10))
    control_frame.grid_columnconfigure(0, weight=1)
    control_frame.grid_columnconfigure(1, weight=3)
    control_frame.grid_columnconfigure(2, weight=1)
    control_frame.grid_columnconfigure(3, weight=1)
    
    browse_icon = os.path.join(BASE_DIR, "data", "ico", "browse.png")
    open_icon = os.path.join(BASE_DIR, "data", "ico", "open.png")

    tk.Label(control_frame, text="图片源路径:").grid(row=0, column=0, sticky="w", pady=5)
    source_path = tk.StringVar(value=config["input_dir"])
    source_entry = tk.Entry(control_frame, textvariable=source_path)
    source_entry.grid(row=0, column=1, padx=5, pady=5, sticky="ew")
    
    IconButton(control_frame, icon_path=browse_icon, command=lambda: browse_directory(source_path)).grid(row=0, column=2, padx=5, pady=5, sticky="ew")
    IconButton(control_frame, icon_path=open_icon, command=lambda: open_directory(source_path.get(), log_text)).grid(row=0, column=3, padx=5, pady=5, sticky="ew")
    
    tk.Label(control_frame, text="处理后路径:").grid(row=1, column=0, sticky="w", pady=5)
    output_path = tk.StringVar(value=config["output_dir"])
    output_entry = tk.Entry(control_frame, textvariable=output_path)
    output_entry.grid(row=1, column=1, padx=5, pady=5, sticky="ew")
    
    IconButton(control_frame, icon_path=browse_icon, command=lambda: browse_directory(output_path)).grid(row=1, column=2, padx=5, pady=5, sticky="ew")
    IconButton(control_frame, icon_path=open_icon, command=lambda: open_directory(output_path.get(), log_text)).grid(row=1, column=3, padx=5, pady=5, sticky="ew")
    
    tk.Button(control_frame, text="开始处理", width=12, command=lambda: start_processing(source_path.get(), output_path.get(), log_text)).grid(row=2, column=0, columnspan=4, pady=10, sticky="ew")
    
    log_frame = tk.Frame(main_frame)
    log_frame.pack(fill=tk.BOTH, expand=True)
    log_text = scrolledtext.ScrolledText(log_frame, height=15, state='disabled')
    log_text.pack(fill=tk.BOTH, expand=True)
    
    root.grid_rowconfigure(0, weight=1)
    root.grid_columnconfigure(0, weight=1)
    return root, source_path, output_path

def start_processing(source_dir, output_dir, log_widget):
    def process():
        update_log(log_widget, f"开始处理...\n源目录: {source_dir}\n输出目录: {output_dir}\n")
        if not os.path.exists(source_dir):
            update_log(log_widget, f"❌ 错误：源目录不存在\n")
            return
        
        try:
            os.makedirs(output_dir, exist_ok=True)
        except Exception as e:
            update_log(log_widget, f"❌ 无法创建输出目录: {str(e)}\n")
            return

        files_to_process = [os.path.join(source_dir, name) for name in os.listdir(source_dir) if name.lower().split(".")[-1] in ("jpg", "jpeg", "png")]
        
        if not files_to_process:
            update_log(log_widget, f"❌ 错误：没有找到图片文件\n")
            return
        
        for in_path in files_to_process:
            name = os.path.basename(in_path)
            out_path = os.path.join(output_dir, name)
            try:
                process_photo(in_path, out_path)
                update_log(log_widget, f"✅ 已处理: {name}\n")
            except Exception as e:
                update_log(log_widget, f"❌ 处理失败 {name}: {str(e)}\n")
        update_log(log_widget, "✅ 所有文件处理完成\n")
    
    thread = threading.Thread(target=process)
    thread.daemon = True
    thread.start()

# ====================== 主入口 ======================

if __name__ == "__main__":
    config = load_config()
    os.makedirs(BRAND_LOGO_DIR, exist_ok=True)
    root, source_path, output_path = create_gui()
    
    def save_config_on_exit():
        config["input_dir"] = source_path.get()
        config["output_dir"] = output_path.get()
        save_config(config)
        root.destroy()
    
    root.protocol("WM_DELETE_WINDOW", save_config_on_exit)
    root.mainloop()