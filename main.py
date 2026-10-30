import os
import sys
import re
import json
import threading
import subprocess
from datetime import datetime
import exifread
import tkinter as tk
import tkinterdnd2
from tkinter import filedialog, ttk
from PIL import Image, ImageDraw, ImageFont, ImageTk

try:
    from pillow_heif import register_heif_opener
    register_heif_opener()
except ImportError:
    pass

# ====================== 配置与常量 ======================

def get_base_path():
    if getattr(sys, 'frozen', False):
        root_dir = os.path.dirname(sys.executable)
        internal_dir = os.path.join(root_dir, "_internal")
        if os.path.exists(internal_dir):
            return internal_dir
        return sys._MEIPASS
    return os.path.dirname(os.path.abspath(__file__))

BASE_DIR = get_base_path()

INPUT_DIR = os.path.join(BASE_DIR, "input")
OUTPUT_DIR = os.path.join(BASE_DIR, "output")
FONT_NORMAL_PATH = os.path.join(BASE_DIR, "data/fonts", "等线.ttf")
BRAND_LOGO_DIR = os.path.join(BASE_DIR, "data", "logos")
CONFIG_FILE = os.path.join(BASE_DIR, "config.json")
MODEL_FONT_SIZE_RATIO = 31
APP_ICON_PATH = os.path.join(BASE_DIR, "data", "app-icon.ico")
SUPPORTED_EXTS = (".jpg", ".jpeg", ".png", ".bmp", ".webp", ".heic", ".heif")

BRAND_ALIASES = {
    "nikon corporation": "nikon",
    "nikon corp":        "nikon",
    "canon inc.":        "canon",
    "canon":             "canon",
    "sony corporation":  "sony",
    "sony":              "sony",
    "fujifilm":          "fujifilm",
    "fuji":              "fujifilm",
    "apple":             "apple",
    "samsung":           "samsung",
    "huawei":            "huawei",
    "xiaomi":            "xiaomi",
    "redmi":             "redmi",
    "dji":               "dji",
}

_brand_logo_cache = None

# ====================== 工具函数 ======================

def load_config():
    if os.path.exists(CONFIG_FILE):
        try:
            with open(CONFIG_FILE, 'r', encoding='utf-8') as f:
                return json.load(f)
        except (json.JSONDecodeError, OSError):
            pass
    return {"input_dir": INPUT_DIR, "output_dir": OUTPUT_DIR, "jpeg_quality": 96}

def save_config(config):
    with open(CONFIG_FILE, 'w', encoding='utf-8') as f:
        json.dump(config, f, indent=4)

def open_directory(path, logger):
    abs_path = os.path.abspath(path)
    if os.path.exists(abs_path):
        if sys.platform == "win32":
            os.startfile(abs_path)
        elif sys.platform == "darwin":
            subprocess.run(["open", abs_path])
        else:
            subprocess.run(["xdg-open", abs_path])
    else:
        logger.error(f"目录不存在：{abs_path}")

def browse_directory(path_var):
    directory = filedialog.askdirectory()
    if directory:
        path_var.set(directory)

def unique_output_path(save_path):
    if not os.path.exists(save_path):
        return save_path
    base, ext = os.path.splitext(save_path)
    i = 1
    while True:
        candidate = f"{base}_{i}{ext}"
        if not os.path.exists(candidate):
            return candidate
        i += 1

# ====================== 核心业务逻辑 ======================

def _get_logo_path(brand_name):
    global _brand_logo_cache
    if _brand_logo_cache is None:
        _brand_logo_cache = {}
        if os.path.isdir(BRAND_LOGO_DIR):
            for f in os.listdir(BRAND_LOGO_DIR):
                if f.lower().endswith('.png'):
                    _brand_logo_cache[f[:-4].lower()] = os.path.join(BRAND_LOGO_DIR, f)
    return _brand_logo_cache.get(brand_name.lower())

def get_brand_info(make):
    if not make:
        return (None, None)
    make_lower = make.strip().lower()
    brand = BRAND_ALIASES.get(make_lower, make_lower.replace(" ", ""))
    logo_path = _get_logo_path(brand)
    return (brand, logo_path)

def _ratio_value(tag):
    values = tag.values
    if not values:
        return 0.0
    first = values[0]
    if hasattr(first, "num") and hasattr(first, "den"):
        den = first.den
        return first.num / den if den != 0 else 0.0
    if len(values) >= 2 and isinstance(values[1], (int, float)):
        den = values[1]
        return values[0] / den if den != 0 else 0.0
    try:
        return float(first)
    except (TypeError, ValueError):
        return 0.0

def _ratio_nd(tag):
    values = tag.values
    if not values:
        return 0, 1
    first = values[0]
    if hasattr(first, "num") and hasattr(first, "den"):
        return first.num, first.den
    if len(values) >= 2:
        return values[0], values[1]
    try:
        return int(first), 1
    except (TypeError, ValueError):
        return 0, 1

def _gps_to_degrees(tag):
    values = tag.values
    components = []
    if len(values) == 3 and all(hasattr(v, "num") and hasattr(v, "den") for v in values):
        for v in values:
            components.append(v.num / v.den if v.den != 0 else 0.0)
    elif len(values) >= 6:
        for i in range(3):
            num, den = values[i * 2], values[i * 2 + 1]
            components.append(num / den if den != 0 else 0.0)
    else:
        return 0.0
    d, m, s = components
    return d + m / 60 + s / 3600

def get_exif_param(img_path):
    with open(img_path, "rb") as f:
        tags = exifread.process_file(f, details=False)
        
    info = {"model": "Unknown", "aperture": "f/0", "shutter": "0s", "iso": "ISO0", "location": "", "datetime": ""}
    
    make = str(tags.get("Image Make", ""))
    model = str(tags.get("Image Model", ""))
    info["make"] = make
    
    if make and model:
        model_lower = model.lower()
        for word in make.lower().split():
            if len(word) > 2 and word in model_lower:
                model = re.sub(re.escape(word), "", model, flags=re.IGNORECASE)
        model = " ".join(model.strip().split())
        if not model:
            model = str(tags.get("Image Model", ""))
    info["model"] = model
    
    fnum_tag = tags.get("EXIF FNumber")
    if fnum_tag:
        val = _ratio_value(fnum_tag)
        info["aperture"] = f"f/{val:.1f}"
        
    exp_tag = tags.get("EXIF ExposureTime")
    if exp_tag:
        n, d = _ratio_nd(exp_tag)
        info["shutter"] = f"1/{d}s" if n == 1 else f"{n/d:.2f}s"
        
    iso_tag = tags.get("EXIF ISOSpeedRatings")
    if iso_tag:
        info["iso"] = f"ISO/{iso_tag.values[0]}"
    
    datetime_tag = tags.get("EXIF DateTimeOriginal")
    if datetime_tag:
        try:
            dt = datetime.strptime(str(datetime_tag), "%Y:%m:%d %H:%M:%S")
            info["datetime"] = dt.strftime("%Y-%m-%d %H:%M:%S")
        except Exception:
            pass
    else:
        try:
            dt = datetime.fromtimestamp(os.path.getmtime(img_path))
            info["datetime"] = dt.strftime("%Y-%m-%d %H:%M:%S")
        except Exception:
            pass
    
    lat_tag = tags.get("GPS GPSLatitude")
    lat_ref = tags.get("GPS GPSLatitudeRef")
    lon_tag = tags.get("GPS GPSLongitude")
    lon_ref = tags.get("GPS GPSLongitudeRef")
    
    if lat_tag and lon_tag and lat_ref and lon_ref:
        try:
            lat = _gps_to_degrees(lat_tag)
            lon = _gps_to_degrees(lon_tag)
            if str(lat_ref) == "S": lat = -lat
            if str(lon_ref) == "W": lon = -lon
            info["location"] = f"{lat:.6f}, {lon:.6f}"
        except Exception:
            pass

    focal_tag = tags.get("EXIF FocalLength")
    if focal_tag:
        val = _ratio_value(focal_tag)
        info["focal"] = f"{val:.1f}mm"
    else:
        info["focal"] = "0mm"

    info["has_params"] = bool(fnum_tag and exp_tag and iso_tag and focal_tag)
        
    return info

def _safe_font(size):
    try:
        return ImageFont.truetype(FONT_NORMAL_PATH, size)
    except Exception:
        return ImageFont.load_default(size=size)

def process_photo(img_path, save_path, quality=96):
    save_path = unique_output_path(save_path)

    with Image.open(img_path) as raw:
        exif_data = raw.info.get('exif')
        origin = raw.convert("RGBA")

    w, h = origin.size

    if w < h:
        pad_side, pad_bottom = h // 60, w // 8
    else:
        pad_side, pad_bottom = w // 60, h // 8

    base_size = min(w, h)
    canvas_w, canvas_h = w + pad_side * 2, h + pad_side + pad_bottom

    canvas = Image.new("RGBA", (canvas_w, canvas_h), (255, 255, 255, 255))
    canvas.paste(origin, (pad_side, pad_side))
    origin.close()

    exif = get_exif_param(img_path)
    model_text = exif["model"]

    draw = ImageDraw.Draw(canvas)
    text_y = h + pad_side + (pad_bottom // 2) - (base_size // 30)
    brand_name, logo_path = get_brand_info(exif.get("make", ""))

    brand_width = 0
    brand_gap = base_size // 30
    model_font = _safe_font(base_size // MODEL_FONT_SIZE_RATIO)
    brand_logo = None

    if logo_path:
        with Image.open(logo_path) as raw_logo:
            brand_logo = raw_logo.convert("RGBA")
        target_height = base_size // 42
        width_ratio = target_height / brand_logo.height
        target_width = int(brand_logo.width * width_ratio)
        brand_logo = brand_logo.resize((target_width, target_height), Image.Resampling.LANCZOS)
        brand_width, brand_height = target_width, target_height
    elif brand_name:
        font = _safe_font(base_size // 19)
        bbox = draw.textbbox((0, 0), brand_name, font=font)
        brand_width, brand_height = bbox[2] - bbox[0], bbox[3] - bbox[1]

    model_bbox = draw.textbbox((0, 0), model_text, font=model_font)
    model_width = model_bbox[2] - model_bbox[0]
    model_y_offset = model_bbox[1]

    total_width = brand_width + brand_gap + model_width
    start_x = (canvas_w - total_width) // 2

    if brand_logo:
        canvas.paste(brand_logo, (start_x, text_y), brand_logo)
        brand_logo.close()
    elif brand_name:
        font = _safe_font(base_size // 19)
        brand_bbox = draw.textbbox((0, 0), brand_name, font=font)
        draw.text((start_x, text_y - brand_bbox[1]), brand_name, font=font, fill=(50,50,50))

    model_x = start_x + brand_width + brand_gap
    draw.text((model_x, text_y - model_y_offset), model_text, font=model_font, fill=(0,0,0))

    if exif['has_params']:
        aperture_value = exif['aperture'].replace('f/', '')
        shutter_value = exif['shutter'].replace('s', '')
        iso_value = exif['iso'].replace('ISO/', '')
        focal_value = exif['focal'].replace('mm', '')
        param_text = f"{focal_value}mm | F{aperture_value} | {shutter_value}s | ISO{iso_value}"

        font = _safe_font(base_size // 45)
        bbox = draw.textbbox((0, 0), param_text, font=font)
        actual_width = bbox[2] - bbox[0]
        actual_x_offset = bbox[0]

        x = (canvas_w - actual_width) // 2 - actual_x_offset
        y = text_y + (base_size // 20)
        draw.text((x, y), param_text, font=font, fill=(50,50,50))

    save_kwargs = {"quality": quality}
    if exif_data:
        save_kwargs["exif"] = exif_data
    canvas.convert("RGB").save(save_path, **save_kwargs)
    canvas.close()
    return save_path

# ====================== GUI 交互 ======================

class IconButton(tk.Button):
    def __init__(self, parent, icon_path, size=(24, 24), **kwargs):
        self.icon = Image.open(icon_path).resize(size, Image.Resampling.LANCZOS)
        self.photo = ImageTk.PhotoImage(self.icon)
        kwargs['image'] = self.photo
        kwargs['compound'] = 'left'
        super().__init__(parent, **kwargs)
        self.image = self.photo


class ProgressBar(tk.Canvas):
    def __init__(self, parent, height=22, **kwargs):
        kwargs.setdefault("highlightthickness", 0)
        kwargs.setdefault("height", height)
        super().__init__(parent, **kwargs)
        self._value = 0
        self._maximum = 100
        self._text = ""
        self._h = height
        self._radius = height // 2
        self._font = ("Microsoft YaHei", 9)
        self.bind("<Configure>", lambda e: self._redraw())

    def _round_rect(self, x1, y1, x2, y2, r, **opts):
        r = min(r, (x2 - x1) // 2, (y2 - y1) // 2)
        points = [x1+r, y1, x2-r, y1, x2, y1, x2, y1+r,
                  x2, y2-r, x2, y2, x2-r, y2, x1+r, y2,
                  x1, y2, x1, y2-r, x1, y1+r, x1, y1]
        return self.create_polygon(points, smooth=True, **opts)

    def _redraw(self):
        self.delete("all")
        w = self.winfo_width()

        self._round_rect(1, 1, w - 1, self._h - 1, self._radius,
                         fill="#e5e7eb", outline="#d1d5db", width=1)

        if self._maximum > 0:
            ratio = min(self._value / self._maximum, 1.0)
            fill_w = int((w - 2) * ratio)
            if fill_w > 0:
                self._round_rect(1, 1, 1 + fill_w, self._h - 1, self._radius,
                                 fill="#10b981", outline="")
                if fill_w > self._radius * 2:
                    self._round_rect(1, 1, 1 + fill_w, self._h // 2, self._radius,
                                     fill="#34d399", outline="")

        self.create_text(w // 2, self._h // 2,
                         text=self._text, fill="#1f2937", font=self._font)

    def config(self, **kwargs):
        if "value" in kwargs:
            self._value = kwargs.pop("value")
        if "maximum" in kwargs:
            self._maximum = kwargs.pop("maximum")
        if "text" in kwargs:
            self._text = kwargs.pop("text")
        super().config(**kwargs)
        self._redraw()


class LogWidget(ttk.LabelFrame):
    def __init__(self, parent, root, **kwargs):
        # kwargs.setdefault("text", "日志输出")
        kwargs.setdefault("padding", (0, 0))
        super().__init__(parent, **kwargs)
        self.root = root

        text_frame = tk.Frame(self, bg="#252526")
        text_frame.pack(fill=tk.BOTH, expand=True, padx=2, pady=2)

        scrollbar = tk.Scrollbar(text_frame)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)

        self.text = tk.Text(
            text_frame, yscrollcommand=scrollbar.set,
            state=tk.DISABLED, wrap=tk.WORD,
            font=("Consolas", 9), bg="#1e1e1e", fg="#d4d4d4",
            insertbackground="#d4d4d4", borderwidth=0, highlightthickness=0,
            padx=6, pady=4,
        )
        self.text.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scrollbar.config(command=self.text.yview)

        self.text.tag_configure("TIME", foreground="#6a9955")
        self.text.tag_configure("INFO", foreground="#d4d4d4")
        self.text.tag_configure("SUCCESS", foreground="#4ec9b0")
        self.text.tag_configure("WARN", foreground="#dcdcaa")
        self.text.tag_configure("ERROR", foreground="#f48771")
        self.text.tag_configure("HEADER", foreground="#569cd6")

    def _write(self, tag, level, message):
        ts = datetime.now().strftime("%H:%M:%S")
        self.text.config(state=tk.NORMAL)
        self.text.insert(tk.END, f"[{ts}] ", "TIME")
        self.text.insert(tk.END, f"[{level}] ", tag)
        self.text.insert(tk.END, f"{message}\n", tag)
        self.text.see(tk.END)
        self.text.config(state=tk.DISABLED)

    def append_log(self, message, level="INFO"):
        tag_map = {"INFO": "INFO", "SUCCESS": "SUCCESS", "WARN": "WARN",
                   "ERROR": "ERROR", "HEADER": "HEADER"}
        tag = tag_map.get(level, "INFO")

        def _do():
            if level == "HEADER":
                self.text.config(state=tk.NORMAL)
                self.text.insert(tk.END, f"{message}\n", "HEADER")
                self.text.see(tk.END)
                self.text.config(state=tk.DISABLED)
            else:
                self._write(tag, level, message)

        if threading.current_thread() is threading.main_thread():
            _do()
        else:
            self.root.after(0, _do)

    def info(self, message):
        self.append_log(message, "INFO")

    def success(self, message):
        self.append_log(message, "SUCCESS")

    def error(self, message):
        self.append_log(message, "ERROR")

    def warning(self, message):
        self.append_log(message, "WARN")

    def header(self, message):
        self.append_log(message, "HEADER")

    def clear(self):
        def _do():
            self.text.config(state=tk.NORMAL)
            self.text.delete("1.0", tk.END)
            self.text.config(state=tk.DISABLED)
        if threading.current_thread() is threading.main_thread():
            _do()
        else:
            self.root.after(0, _do)

def create_gui():
    config = load_config()
    root = tkinterdnd2.Tk()
    root.title("一键水印工具  By:咸鱼网友@52pojie.cn")
    root.geometry("350x600")
    root.resizable(False, False)

    if os.path.exists(APP_ICON_PATH):
        root.iconbitmap(APP_ICON_PATH)

    main_frame = tk.Frame(root)
    main_frame.pack(fill=tk.BOTH, expand=True, padx=14, pady=14)

    control_frame = tk.Frame(main_frame)
    control_frame.pack(fill=tk.X)
    control_frame.grid_columnconfigure(0, weight=0)
    control_frame.grid_columnconfigure(1, weight=1)
    control_frame.grid_columnconfigure(2, weight=0)
    control_frame.grid_columnconfigure(3, weight=0)

    browse_icon = os.path.join(BASE_DIR, "data", "ico", "browse.png")
    open_icon = os.path.join(BASE_DIR, "data", "ico", "open.png")

    logger = LogWidget(main_frame, root)

    tk.Label(control_frame, text="图片源:", font=("Microsoft YaHei", 9)).grid(
        row=0, column=0, sticky="w", pady=6)
    source_path = tk.StringVar(value=config["input_dir"])
    source_entry = tk.Entry(control_frame, textvariable=source_path,
                            font=("Microsoft YaHei", 9), relief=tk.SOLID,
                            borderwidth=1, highlightthickness=1,
                            highlightbackground="#d1d5db", highlightcolor="#10b981")
    source_entry.grid(row=0, column=1, padx=(6, 6), pady=6, sticky="ew")

    def on_drop(event):
        data = event.data.strip()
        if data.startswith("{") and data.endswith("}"):
            data = data[1:-1]
        dropped = data.split("} {")[0] if "} {" in data else data
        dropped = dropped.strip("{}").strip()
        if os.path.isdir(dropped):
            source_path.set(dropped)
        elif os.path.isfile(dropped):
            source_path.set(os.path.dirname(dropped))
        else:
            return
        logger.info(f"拖入: {source_path.get()}")

    root.drop_target_register("DND_Files")
    root.dnd_bind("<<Drop>>", on_drop)

    IconButton(control_frame, icon_path=browse_icon, command=lambda: browse_directory(source_path)).grid(row=0, column=2, padx=2, pady=6, sticky="ew")
    IconButton(control_frame, icon_path=open_icon, command=lambda: open_directory(source_path.get(), logger)).grid(row=0, column=3, padx=(2, 0), pady=6, sticky="ew")

    tk.Label(control_frame, text="保存到:", font=("Microsoft YaHei", 9)).grid(
        row=1, column=0, sticky="w", pady=6)
    output_path = tk.StringVar(value=config["output_dir"])
    output_entry = tk.Entry(control_frame, textvariable=output_path,
                            font=("Microsoft YaHei", 9), relief=tk.SOLID,
                            borderwidth=1, highlightthickness=1,
                            highlightbackground="#d1d5db", highlightcolor="#10b981")
    output_entry.grid(row=1, column=1, padx=(6, 6), pady=6, sticky="ew")

    IconButton(control_frame, icon_path=browse_icon, command=lambda: browse_directory(output_path)).grid(row=1, column=2, padx=2, pady=6, sticky="ew")
    IconButton(control_frame, icon_path=open_icon, command=lambda: open_directory(output_path.get(), logger)).grid(row=1, column=3, padx=(2, 0), pady=6, sticky="ew")

    options_frame = tk.Frame(main_frame)
    options_frame.pack(fill=tk.X, pady=(12, 0))
    options_frame.grid_columnconfigure(2, weight=1)

    recursive_var = tk.BooleanVar(value=False)
    tk.Checkbutton(options_frame, text="包含子目录", variable=recursive_var,
                   font=("Microsoft YaHei", 9), activebackground=root.cget("bg")
                   ).grid(row=0, column=0, padx=(0, 12), sticky="w")

    tk.Label(options_frame, text="质量:", font=("Microsoft YaHei", 9)).grid(row=0, column=1, sticky="w")
    quality_var = tk.IntVar(value=config.get("jpeg_quality", 96))
    quality_scale = tk.Scale(options_frame, from_=1, to=100, orient=tk.HORIZONTAL,
                             variable=quality_var, showvalue=False, length=120,
                             font=("Microsoft YaHei", 8), relief=tk.FLAT,
                             highlightthickness=0)
    quality_scale.grid(row=0, column=2, padx=(6, 4), sticky="ew")
    quality_label = tk.Label(options_frame, text=str(quality_var.get()),
                             font=("Microsoft YaHei", 9), width=3, anchor="e")
    quality_label.grid(row=0, column=3)

    def _on_quality_change(*_):
        quality_label.config(text=str(quality_var.get()))
    quality_var.trace_add("write", _on_quality_change)

    ttk.Separator(main_frame, orient=tk.HORIZONTAL).pack(fill=tk.X, pady=12)

    run_btn = tk.Button(main_frame, text="▶  开始处理", font=("Microsoft YaHei", 10, "bold"),
                        fg="white", bg="#10b981", activebackground="#059669",
                        activeforeground="white", relief=tk.FLAT,
                        cursor="hand2", height=1, padx=12)
    run_btn.pack(fill=tk.X, pady=(0, 8))
    run_btn.config(command=lambda: start_processing(
        source_path.get(), output_path.get(), logger, progress_bar, root, run_btn,
        source_path, output_path, recursive_var, quality_var))

    progress_frame = tk.Frame(main_frame)
    progress_bar = ProgressBar(progress_frame)
    progress_frame.pack(fill=tk.X, pady=(0, 8))
    progress_bar.pack(fill=tk.X)

    logger.pack(fill=tk.BOTH, expand=True)

    root.grid_rowconfigure(0, weight=1)
    root.grid_columnconfigure(0, weight=1)
    return root, source_path, output_path, logger, progress_bar, quality_var

def start_processing(source_dir, output_dir, logger, progress_bar, root, run_btn, source_path, output_path, recursive_var, quality_var):
    if run_btn.cget("text") == "取消":
        logger.info("正在取消...")
        run_btn.config(state="disabled", text="正在取消...", bg="#6b7280",
                       activebackground="#6b7280", fg="white")
        return

    recursive = recursive_var.get()
    cancel_event = threading.Event()

    def restore_button():
        run_btn.config(
            text="▶  开始处理",
            state="normal",
            bg="#10b981", fg="white",
            activebackground="#059669", activeforeground="white",
            command=lambda: start_processing(
                source_path.get(), output_path.get(), logger, progress_bar, root, run_btn,
                source_path, output_path, recursive_var, quality_var))

    def collect_files(src_dir, is_recursive):
        results = []
        if is_recursive:
            for root_dir, _, files in os.walk(src_dir):
                for name in files:
                    full = os.path.join(root_dir, name)
                    if os.path.splitext(name)[1].lower() in SUPPORTED_EXTS:
                        results.append(full)
        else:
            for name in os.listdir(src_dir):
                full = os.path.join(src_dir, name)
                if os.path.isfile(full) and os.path.splitext(name)[1].lower() in SUPPORTED_EXTS:
                    results.append(full)
        return results

    def process():
        jpg_quality = quality_var.get()
        logger.header("══════ 开始处理 ══════")
        logger.info(f"源目录: {source_dir}")
        logger.info(f"输出目录: {output_dir}")
        logger.info(f"JPEG 质量: {jpg_quality}")
        if recursive:
            logger.info("模式: 递归子目录")

        if not os.path.exists(source_dir):
            logger.error("源目录不存在")
            root.after(0, lambda: progress_bar.config(text="就绪"))
            root.after(0, restore_button)
            return

        try:
            os.makedirs(output_dir, exist_ok=True)
        except Exception as e:
            logger.error(f"无法创建输出目录: {e}")
            root.after(0, lambda: progress_bar.config(text="就绪"))
            root.after(0, restore_button)
            return

        files_to_process = collect_files(source_dir, recursive)

        if not files_to_process:
            logger.warning(f"没有找到图片文件 ({'/'.join(e[1:] for e in SUPPORTED_EXTS)})")
            root.after(0, lambda: progress_bar.config(text="就绪"))
            root.after(0, restore_button)
            return

        total = len(files_to_process)
        logger.info(f"找到 {total} 个文件待处理")
        root.after(0, lambda: progress_bar.config(maximum=total, value=0, text=f"0 / {total}"))

        success_count = 0
        fail_count = 0
        fail_list = []

        for idx, in_path in enumerate(files_to_process, 1):
            if cancel_event.is_set():
                logger.warning("已取消处理")
                break

            name = os.path.basename(in_path)
            if recursive:
                rel = os.path.relpath(in_path, source_dir)
                out_path = os.path.join(output_dir, rel)
                os.makedirs(os.path.dirname(out_path), exist_ok=True)
            else:
                out_path = os.path.join(output_dir, name)

            try:
                process_photo(in_path, out_path, quality=jpg_quality)
                logger.success(f"已处理: {rel if recursive else name}")
                success_count += 1
            except Exception as e:
                logger.error(f"处理失败 {rel if recursive else name}: {e}")
                fail_count += 1
                fail_list.append(rel if recursive else name)

            current = idx
            root.after(0, lambda c=current, t=total: progress_bar.config(
                value=c, text=f"{c} / {t}"))

        logger.header("══════ 处理完成 ══════")
        logger.info(f"总计 {total} 张")
        logger.success(f"成功 {success_count} 张")
        if fail_count:
            logger.error(f"失败 {fail_count} 张：{', '.join(fail_list)}")
        root.after(0, lambda: progress_bar.config(text="完成"))
        root.after(0, restore_button)

    run_btn.config(text="取消", state="normal", command=cancel_event.set,
                   bg="#f59e0b", activebackground="#d97706", fg="white", activeforeground="white")

    thread = threading.Thread(target=process)
    thread.daemon = True
    thread.start()

# ====================== 主入口 ======================

if __name__ == "__main__":
    config = load_config()
    os.makedirs(BRAND_LOGO_DIR, exist_ok=True)
    root, source_path, output_path, logger, progress_bar, quality_var = create_gui()

    def save_config_on_exit():
        config["input_dir"] = source_path.get()
        config["output_dir"] = output_path.get()
        config["jpeg_quality"] = quality_var.get()
        save_config(config)
        root.destroy()

    root.protocol("WM_DELETE_WINDOW", save_config_on_exit)
    root.mainloop()