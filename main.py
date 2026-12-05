import os
import sys
import re
import ssl
import json
import hashlib
import tempfile
import threading
import subprocess
import urllib.request
import webbrowser
from datetime import datetime
import exifread
import tkinter as tk
import tkinterdnd2
from tkinter import filedialog, ttk, messagebox
from PIL import Image, ImageDraw, ImageFont, ImageTk

try:
    from pillow_heif import register_heif_opener
    register_heif_opener()
except ImportError:
    pass

def get_base_path():
    if getattr(sys, 'frozen', False):
        root_dir = os.path.dirname(sys.executable)
        internal_dir = os.path.join(root_dir, "_internal")
        if os.path.exists(internal_dir):
            return internal_dir
        return sys._MEIPASS
    return os.path.dirname(os.path.abspath(__file__))

BASE_DIR = get_base_path()

# 打包后 BASE_DIR 是临时解包目录（退出即删），可写数据必须落在 exe 同级
APP_DIR = os.path.dirname(sys.executable) if getattr(sys, 'frozen', False) else BASE_DIR

INPUT_DIR = os.path.join(APP_DIR, "input")
OUTPUT_DIR = os.path.join(APP_DIR, "output")
FONT_NORMAL_PATH = os.path.join(BASE_DIR, "data/fonts", "等线.ttf")
BRAND_LOGO_DIR = os.path.join(BASE_DIR, "data", "logos")
CONFIG_FILE = os.path.join(APP_DIR, "config.json")
DEFAULT_CONFIG = {"input_dir": INPUT_DIR, "output_dir": OUTPUT_DIR, "jpeg_quality": 96}
MODEL_FONT_SIZE_RATIO = 31
APP_ICON_PATH = os.path.join(BASE_DIR, "data", "app-icon.ico")
SUPPORTED_EXTS = (".jpg", ".jpeg", ".png", ".bmp", ".webp", ".heic", ".heif")

VERSION_FILE = os.path.join(BASE_DIR, "version.txt")
# 与 tools/release.py 生成的 update.json 里 manifest 地址保持一致：Gitee 优先，GitHub 兜底
UPDATE_MANIFEST_URLS = (
    "https://gitee.com/xianyuwangyou/photo_generator/raw/main/update.json",
    "https://raw.githubusercontent.com/XianYuWangYou/photo_generator/main/update.json",
)
UPDATE_USER_AGENT = "PhotoGenerator-Updater"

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

def load_config():
    config = dict(DEFAULT_CONFIG)
    if not os.path.exists(CONFIG_FILE):
        return config
    try:
        with open(CONFIG_FILE, 'r', encoding='utf-8') as f:
            loaded = json.load(f)
        if isinstance(loaded, dict):
            for key in DEFAULT_CONFIG:
                if key in loaded:
                    config[key] = loaded[key]
    except (json.JSONDecodeError, OSError):
        # 损坏的配置留档，下次启动用默认值，避免用户设置被静默清空
        try:
            os.replace(CONFIG_FILE, CONFIG_FILE + ".bak")
        except OSError:
            pass
        return config

    try:
        config["jpeg_quality"] = max(1, min(100, int(config["jpeg_quality"])))
    except (TypeError, ValueError):
        config["jpeg_quality"] = DEFAULT_CONFIG["jpeg_quality"]
    return config

def save_config(config):
    tmp_path = CONFIG_FILE + ".tmp"
    try:
        with open(tmp_path, 'w', encoding='utf-8') as f:
            json.dump(config, f, indent=4, ensure_ascii=False)
        os.replace(tmp_path, CONFIG_FILE)
        return True
    except (OSError, TypeError, ValueError):
        try:
            os.remove(tmp_path)
        except OSError:
            pass
        return False

def parse_version(text):
    match = re.fullmatch(r"v?(\d+)\.(\d+)\.(\d+)", str(text).strip())
    return tuple(int(part) for part in match.groups()) if match else None

def format_version(version):
    return ".".join(str(part) for part in version)

def get_current_version():
    try:
        with open(VERSION_FILE, "r", encoding="utf-8") as f:
            version = parse_version(f.read())
    except OSError:
        version = None
    return version or (0, 0, 0)

def is_newer_version(remote_version, current_version):
    remote = parse_version(remote_version)
    return bool(remote and remote > current_version)

def _ssl_context():
    try:
        import certifi
        return ssl.create_default_context(cafile=certifi.where())
    except ImportError:
        return ssl.create_default_context()

def _open_url(url, timeout):
    request = urllib.request.Request(url, headers={"User-Agent": UPDATE_USER_AGENT})
    return urllib.request.urlopen(request, timeout=timeout, context=_ssl_context())

def fetch_update_manifest(timeout=6):
    last_error = None
    for url in UPDATE_MANIFEST_URLS:
        try:
            with _open_url(url, timeout) as response:
                data = json.loads(response.read().decode("utf-8"))
            if isinstance(data, dict):
                return data, None
            last_error = ValueError("更新清单格式不正确")
        except Exception as exc:
            last_error = exc
    return None, last_error

def find_available_update(current_version, timeout=6):
    manifest, error = fetch_update_manifest(timeout)
    if manifest is None:
        return None, error
    if is_newer_version(manifest.get("version", ""), current_version):
        return manifest, None
    return None, None

def sha256_of(path):
    digest = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()

def download_update(manifest, target_dir):
    downloads = manifest.get("downloads") or {}
    expected = (manifest.get("asset") or {}).get("sha256") or ""
    last_error = None
    for key in ("gitee", "github"):
        url = downloads.get(key)
        if not url:
            continue
        part_path = os.path.join(target_dir, "PhotoGenerator_update.exe.part")
        try:
            with _open_url(url, 30) as response, open(part_path, "wb") as out:
                for chunk in iter(lambda: response.read(256 * 1024), b""):
                    out.write(chunk)
            if expected and sha256_of(part_path) != expected:
                raise ValueError("更新包校验失败")
            final_path = os.path.join(target_dir, "PhotoGenerator_update.exe")
            os.replace(part_path, final_path)
            return final_path
        except Exception as exc:
            last_error = exc
            try:
                os.remove(part_path)
            except OSError:
                pass
    raise last_error or RuntimeError("更新包地址缺失")

def launch_update(new_exe_path):
    if sys.platform != "win32":
        raise RuntimeError("当前平台不支持自动替换，请手动下载")
    exe_path = sys.executable
    bat_path = os.path.join(tempfile.gettempdir(), "photo_generator_update.bat")
    # 运行中的 exe 不能直接覆盖，交给批处理等进程退出后替换并重启
    script = f"""@echo off
setlocal enabledelayedexpansion
set "target={exe_path.replace('%', '%%')}"
set "source={new_exe_path.replace('%', '%%')}"
set /a tries=0
:wait
move /y "%source%" "%target%" >nul 2>&1
if errorlevel 1 (
    set /a tries+=1
    if !tries! geq 30 exit /b 1
    timeout /t 1 /nobreak >nul
    goto wait
)
start "" "%target%"
del "%~f0"
"""
    with open(bat_path, "w", encoding="mbcs") as f:
        f.write(script)
    subprocess.Popen(
        ["cmd", "/c", bat_path],
        creationflags=subprocess.CREATE_NO_WINDOW,
        close_fds=True,
    )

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
        
    info = {"make": "", "model": "Unknown", "aperture": "f/0", "shutter": "0s",
            "iso": "ISO0", "location": "", "datetime": ""}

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
    brand_font = None
    brand_bbox = None
    brand_logo = None

    if logo_path:
        with Image.open(logo_path) as raw_logo:
            brand_logo = raw_logo.convert("RGBA")
        target_height = base_size // 42
        width_ratio = target_height / brand_logo.height
        target_width = int(brand_logo.width * width_ratio)
        brand_logo = brand_logo.resize((target_width, target_height), Image.Resampling.LANCZOS)
        brand_width = target_width
    elif brand_name:
        brand_font = _safe_font(base_size // 19)
        brand_bbox = draw.textbbox((0, 0), brand_name, font=brand_font)
        brand_width = brand_bbox[2] - brand_bbox[0]

    model_bbox = draw.textbbox((0, 0), model_text, font=model_font)
    model_width = model_bbox[2] - model_bbox[0]
    model_y_offset = model_bbox[1]

    total_width = brand_width + brand_gap + model_width
    start_x = (canvas_w - total_width) // 2

    if brand_logo:
        canvas.paste(brand_logo, (start_x, text_y), brand_logo)
        brand_logo.close()
    elif brand_bbox:
        draw.text((start_x, text_y - brand_bbox[1]), brand_name, font=brand_font, fill=(50,50,50))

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
    rgb = canvas.convert("RGB")
    canvas.close()
    try:
        rgb.save(save_path, **save_kwargs)
    except Exception:
        # 半截文件会被后续 unique_output_path 当成已存在，必须删掉
        try:
            os.remove(save_path)
        except OSError:
            pass
        raise
    finally:
        rgb.close()
    return save_path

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

    def _write(self, level, message):
        tag = level if level in ("INFO", "SUCCESS", "WARN", "ERROR", "HEADER") else "INFO"
        try:
            self.text.config(state=tk.NORMAL)
            if level == "HEADER":
                self.text.insert(tk.END, f"{message}\n", "HEADER")
            else:
                ts = datetime.now().strftime("%H:%M:%S")
                self.text.insert(tk.END, f"[{ts}] ", "TIME")
                self.text.insert(tk.END, f"[{level}] ", tag)
                self.text.insert(tk.END, f"{message}\n", tag)
            self.text.see(tk.END)
            self.text.config(state=tk.DISABLED)
        except tk.TclError:
            # 窗口已销毁时日志写不进去，静默降级
            pass

    def append_log(self, message, level="INFO"):
        def _do():
            self._write(level, message)

        try:
            if threading.current_thread() is threading.main_thread():
                _do()
            else:
                self.root.after(0, _do)
        except tk.TclError:
            pass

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
            try:
                self.text.config(state=tk.NORMAL)
                self.text.delete("1.0", tk.END)
                self.text.config(state=tk.DISABLED)
            except tk.TclError:
                pass
        try:
            if threading.current_thread() is threading.main_thread():
                _do()
            else:
                self.root.after(0, _do)
        except tk.TclError:
            pass

def create_gui(config):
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

    progress_frame = tk.Frame(main_frame)
    progress_bar = ProgressBar(progress_frame)
    progress_frame.pack(fill=tk.X, pady=(0, 8))
    progress_bar.pack(fill=tk.X)

    logger.pack(fill=tk.BOTH, expand=True)

    root.grid_rowconfigure(0, weight=1)
    root.grid_columnconfigure(0, weight=1)
    return root, source_path, output_path, logger, progress_bar, quality_var, recursive_var, run_btn

class ProcessJob:
    """一次批量处理任务；run() 跑在后台线程，界面更新统一调度回主线程。"""

    def __init__(self, app, source_dir, output_dir, recursive, jpg_quality):
        self.app = app
        self.source_dir = source_dir
        self.output_dir = output_dir
        self.recursive = recursive
        self.jpg_quality = jpg_quality
        self.cancel_event = threading.Event()

    def post(self, func, *args, **kwargs):
        try:
            self.app.root.after(0, lambda: func(*args, **kwargs))
        except tk.TclError:
            pass

    def collect_files(self):
        results = []
        if self.recursive:
            for root_dir, _, names in os.walk(self.source_dir):
                for name in names:
                    if os.path.splitext(name)[1].lower() in SUPPORTED_EXTS:
                        results.append(os.path.join(root_dir, name))
        else:
            for name in os.listdir(self.source_dir):
                full = os.path.join(self.source_dir, name)
                if os.path.isfile(full) and os.path.splitext(name)[1].lower() in SUPPORTED_EXTS:
                    results.append(full)
        return results

    def run(self):
        app = self.app
        log = app.logger
        log.header("══════ 开始处理 ══════")
        log.info(f"源目录: {self.source_dir}")
        log.info(f"输出目录: {self.output_dir}")
        log.info(f"JPEG 质量: {self.jpg_quality}")
        if self.recursive:
            log.info("模式: 递归子目录")

        if not os.path.isdir(self.source_dir):
            log.error("源目录不存在")
            self.post(app.progress.config, text="就绪")
            self.post(app.reset_button)
            return

        try:
            os.makedirs(self.output_dir, exist_ok=True)
        except OSError as e:
            log.error(f"无法创建输出目录: {e}")
            self.post(app.progress.config, text="就绪")
            self.post(app.reset_button)
            return

        files = self.collect_files()
        if not files:
            log.warning(f"没有找到图片文件 ({'/'.join(e[1:] for e in SUPPORTED_EXTS)})")
            self.post(app.progress.config, text="就绪")
            self.post(app.reset_button)
            return

        total = len(files)
        log.info(f"找到 {total} 个文件待处理")
        self.post(app.progress.config, maximum=total, value=0, text=f"0 / {total}")

        success_count = 0
        fail_list = []
        for idx, in_path in enumerate(files, 1):
            if self.cancel_event.is_set():
                log.warning("已取消处理")
                break
            name = os.path.basename(in_path)
            rel = os.path.relpath(in_path, self.source_dir) if self.recursive else name
            out_path = os.path.join(self.output_dir, rel)
            try:
                process_photo(in_path, out_path, quality=self.jpg_quality)
                log.success(f"已处理: {rel}")
                success_count += 1
            except Exception as e:
                log.error(f"处理失败 {rel}: {e}")
                fail_list.append(rel)
            self.post(app.progress.config, value=idx, text=f"{idx} / {total}")

        log.header("══════ 处理完成 ══════")
        log.info(f"总计 {total} 张")
        log.success(f"成功 {success_count} 张")
        if fail_list:
            log.error(f"失败 {len(fail_list)} 张：{', '.join(fail_list)}")
        self.post(app.progress.config, text="完成")
        self.post(app.reset_button)


class App:
    def __init__(self):
        self.config = load_config()
        (self.root, self.source_path, self.output_path, self.logger,
         self.progress, self.quality_var, self.recursive_var, self.run_btn) = create_gui(self.config)
        self.job = None
        self.run_btn.config(command=self.toggle_run)
        self.root.protocol("WM_DELETE_WINDOW", self.on_close)
        self.root.after(500, self.check_updates)

    def _dispatch(self, func, *args):
        try:
            self.root.after(0, lambda: func(*args))
        except tk.TclError:
            pass

    def check_updates(self):
        threading.Thread(target=self._check_updates_worker, daemon=True).start()

    def _check_updates_worker(self):
        current = get_current_version()
        manifest, error = find_available_update(current)
        if manifest is None:
            if error:
                self.logger.warning(f"检查更新失败：{error}")
            else:
                self.logger.info(f"已是最新版本 {format_version(current)}")
            return
        self.logger.info(f"发现新版本 {manifest.get('version')}（当前 {format_version(current)}）")
        self._dispatch(self.prompt_update, manifest)

    def prompt_update(self, manifest):
        downloads = manifest.get("downloads") or {}
        if not getattr(sys, "frozen", False):
            self.logger.info(
                f"源码运行不自动替换，请手动下载：{downloads.get('gitee') or downloads.get('github')}"
            )
            return
        if self.job and not self.job.cancel_event.is_set():
            self.logger.warning("有处理任务正在运行，跳过本次自动更新")
            return
        notes = [line.strip() for line in str(manifest.get("notes", "")).splitlines() if line.strip()]
        summary = "\n".join(notes[1:5])
        message = (
            f"当前版本：{format_version(get_current_version())}\n"
            f"最新版本：{manifest.get('version')}\n\n{summary}\n\n现在下载并自动更新吗？"
        )
        if not messagebox.askyesno("发现新版本", message):
            self.logger.info("已跳过本次更新")
            return
        threading.Thread(target=self._download_update_worker, args=(manifest,), daemon=True).start()

    def _download_update_worker(self, manifest):
        self.logger.info("正在下载更新包...")
        try:
            new_exe = download_update(manifest, tempfile.gettempdir())
        except Exception as exc:
            self.logger.error(f"更新下载失败：{exc}")
            self._dispatch(self._offer_manual_download, manifest)
            return
        self.logger.success("更新包下载完成，正在重启安装")
        self._dispatch(self._apply_update, new_exe)

    def _offer_manual_download(self, manifest):
        downloads = manifest.get("downloads") or {}
        url = downloads.get("gitee") or downloads.get("github")
        if not url:
            return
        if messagebox.askyesno("更新下载失败", "自动下载失败，是否打开下载页面手动更新？"):
            try:
                webbrowser.open(url)
            except Exception:
                self.logger.error(f"请手动访问：{url}")

    def _apply_update(self, new_exe):
        try:
            launch_update(new_exe)
        except Exception as exc:
            self.logger.error(f"启动更新程序失败：{exc}")
            return
        self.on_close()

    def toggle_run(self):
        if self.job and not self.job.cancel_event.is_set():
            self.logger.info("正在取消...")
            self.run_btn.config(state="disabled", text="正在取消...", bg="#6b7280",
                                activebackground="#6b7280", fg="white")
            self.job.cancel_event.set()
            return
        self.job = ProcessJob(self, self.source_path.get(), self.output_path.get(),
                              self.recursive_var.get(), self.quality_var.get())
        self.run_btn.config(text="取消", state="normal", bg="#f59e0b",
                            activebackground="#d97706", fg="white", activeforeground="white")
        threading.Thread(target=self.job.run, daemon=True).start()

    def reset_button(self):
        self.job = None
        self.run_btn.config(text="▶  开始处理", state="normal", bg="#10b981", fg="white",
                            activebackground="#059669", activeforeground="white",
                            command=self.toggle_run)

    def on_close(self):
        self.config["input_dir"] = self.source_path.get()
        self.config["output_dir"] = self.output_path.get()
        self.config["jpeg_quality"] = self.quality_var.get()
        if not save_config(self.config):
            self.logger.warning("配置保存失败，下次启动将使用默认设置")
        self.root.destroy()


def main():
    os.makedirs(BRAND_LOGO_DIR, exist_ok=True)
    App().root.mainloop()


if __name__ == "__main__":
    main()
