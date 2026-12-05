r"""冒烟测试：不依赖真实窗口，全部使用临时目录，绝不改动仓库里的真实数据。

用法：.\.venv\Scripts\python.exe tools\smoke_test.py
"""

import importlib
import json
import py_compile
import re
import shutil
import sys
import tempfile
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

PASSED = []
FAILED = []


def check(name):
    def wrapper(func):
        try:
            func()
        except Exception:
            FAILED.append(name)
            print(f"[FAIL] {name}")
            traceback.print_exc()
        else:
            PASSED.append(name)
            print(f"[ OK ] {name}")
        return func

    return wrapper


def write_json(path, payload):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False)


def make_jpeg(path, size=(800, 600), with_exif=True):
    from PIL import Image

    img = Image.new("RGB", size, (38, 108, 178))
    if with_exif:
        exif = Image.Exif()
        exif[0x010F] = "Canon"
        exif[0x0110] = "Canon EOS R5"
        ifd = exif.get_ifd(0x8769)
        ifd[0x829D] = (8, 1)
        ifd[0x829A] = (1, 250)
        ifd[0x8827] = 100
        ifd[0x9003] = "2024:05:01 09:12:33"
        ifd[0x920A] = (35, 1)
        img.save(path, "JPEG", quality=95, exif=exif)
    else:
        img.save(path, "JPEG", quality=95)
    img.close()


def main():
    import main as app

    tmp = Path(tempfile.mkdtemp(prefix="pg_smoke_"))
    try:
        run_cases(app, tmp)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    print()
    print(f"通过 {len(PASSED)} 项，失败 {len(FAILED)} 项")
    if FAILED:
        print("失败项：" + "、".join(FAILED))
        return 1
    return 0


def run_cases(app, tmp):
    original_config = app.CONFIG_FILE
    config_file = tmp / "config.json"

    @check("入口与发布脚本可编译")
    def _compile():
        for name in ("main.py", "tools/release.py"):
            py_compile.compile(
                str(ROOT / name),
                cfile=str(tmp / (Path(name).stem + ".pyc")),
                doraise=True,
            )

    @check("未打包时资源目录与可写目录一致")
    def _paths():
        expected = Path(app.__file__).resolve().parent
        assert Path(app.BASE_DIR) == expected, app.BASE_DIR
        assert Path(app.APP_DIR) == expected, app.APP_DIR
        assert Path(original_config).parent == expected

    @check("打包后 BASE_DIR 取解包目录、APP_DIR 取 exe 同级")
    def _frozen_paths():
        saved = {}
        for key in ("frozen", "executable", "_MEIPASS"):
            saved[key] = getattr(sys, key, None)
        try:
            sys.frozen = True
            sys.executable = str(tmp / "PhotoGenerator.exe")
            sys._MEIPASS = str(tmp / "_mei")
            module = importlib.reload(app)
            assert Path(module.BASE_DIR) == tmp / "_mei"
            assert Path(module.APP_DIR) == tmp
            assert Path(module.CONFIG_FILE) == tmp / "config.json"
        finally:
            for key, value in saved.items():
                if value is None:
                    if hasattr(sys, key):
                        delattr(sys, key)
                else:
                    setattr(sys, key, value)
            importlib.reload(app)
            app.CONFIG_FILE = str(config_file)

    @check("配置缺失时返回默认值")
    def _config_default():
        if config_file.exists():
            config_file.unlink()
        cfg = app.load_config()
        assert cfg["jpeg_quality"] == app.DEFAULT_CONFIG["jpeg_quality"]
        assert cfg["input_dir"] == app.DEFAULT_CONFIG["input_dir"]

    @check("配置损坏时留档 .bak 并回退默认值")
    def _config_broken():
        config_file.write_text("{not json", encoding="utf-8")
        cfg = app.load_config()
        assert Path(str(config_file) + ".bak").exists()
        assert cfg["jpeg_quality"] == app.DEFAULT_CONFIG["jpeg_quality"]
        assert not config_file.exists()

    @check("配置质量参数收敛到 1-100")
    def _config_clamp():
        write_json(config_file, {"jpeg_quality": 500})
        assert app.load_config()["jpeg_quality"] == 100
        write_json(config_file, {"jpeg_quality": "abc"})
        assert app.load_config()["jpeg_quality"] == app.DEFAULT_CONFIG["jpeg_quality"]
        write_json(config_file, {"jpeg_quality": 0})
        assert app.load_config()["jpeg_quality"] == 1

    @check("配置原子落盘且失败不残留临时文件")
    def _config_atomic():
        write_json(config_file, {"jpeg_quality": 88})
        assert app.save_config(app.load_config()) is True
        assert json.loads(config_file.read_text(encoding="utf-8"))["jpeg_quality"] == 88
        assert not Path(str(config_file) + ".tmp").exists()

        before = config_file.read_text(encoding="utf-8")
        assert app.save_config({"bad": {1, 2}}) is False
        assert not Path(str(config_file) + ".tmp").exists()
        assert config_file.read_text(encoding="utf-8") == before

    @check("版本号解析、比较与读取")
    def _versions():
        assert app.parse_version("v1.2.3") == (1, 2, 3)
        assert app.parse_version("1.0.1\n") == (1, 0, 1)
        assert app.parse_version("abc") is None
        assert app.format_version((2, 0, 0)) == "2.0.0"
        assert app.is_newer_version("1.0.2", (1, 0, 1)) is True
        assert app.is_newer_version("1.0.1", (1, 0, 1)) is False
        assert app.is_newer_version("bad", (1, 0, 1)) is False
        current = app.get_current_version()
        assert app.format_version(current) == Path(app.VERSION_FILE).read_text(encoding="utf-8").strip()

    @check("更新包哈希校验与下载失败兜底")
    def _update():
        import hashlib

        sample = tmp / "sample.bin"
        sample.write_bytes(b"photo")
        assert app.sha256_of(str(sample)) == hashlib.sha256(b"photo").hexdigest()
        try:
            app.download_update({"downloads": {}, "asset": {}}, str(tmp))
        except RuntimeError:
            pass
        else:
            raise AssertionError("缺少下载地址时未报错")
        assert not (tmp / "PhotoGenerator_update.exe.part").exists()

    @check("同名输出自动追加序号")
    def _unique():
        target = tmp / "out" / "a.jpg"
        target.parent.mkdir(exist_ok=True)
        assert app.unique_output_path(str(target)) == str(target)
        target.write_bytes(b"x")
        assert app.unique_output_path(str(target)) == str(tmp / "out" / "a_1.jpg")
        (tmp / "out" / "a_1.jpg").write_bytes(b"x")
        assert app.unique_output_path(str(target)) == str(tmp / "out" / "a_2.jpg")

    @check("品牌别名映射到 Logo 文件")
    def _brand():
        app._brand_logo_cache = None
        brand, logo = app.get_brand_info("Canon Inc.")
        assert brand == "canon"
        assert logo and Path(logo).exists()
        brand, logo = app.get_brand_info("NoSuchBrand")
        assert brand == "nosuchbrand"
        assert logo is None

    @check("单张处理生成加白边水印图并保留 EXIF")
    def _process():
        src = tmp / "src.jpg"
        make_jpeg(src, (800, 600))
        dst = tmp / "dst" / "out.jpg"
        dst.parent.mkdir(exist_ok=True)

        saved = app.process_photo(str(src), str(dst), quality=90)
        assert Path(saved).exists()
        from PIL import Image

        with Image.open(saved) as out:
            pad_side, pad_bottom = 800 // 60, 600 // 8
            assert out.size == (800 + pad_side * 2, 600 + pad_side + pad_bottom), out.size
            assert out.info.get("exif"), "EXIF 未保留"
            assert min(out.getpixel((1, 1))[:3]) >= 250, "白边缺失"

        second = app.process_photo(str(src), str(dst), quality=90)
        assert Path(second).name == "out_1.jpg", second

    @check("文件收集按扩展名过滤并支持递归")
    def _collect():
        src = tmp / "collect"
        sub = src / "sub"
        sub.mkdir(parents=True, exist_ok=True)
        (src / "a.JPG").write_bytes(b"x")
        (src / "note.txt").write_bytes(b"x")
        (sub / "c.png").write_bytes(b"x")

        job = app.ProcessJob(object(), str(src), str(tmp / "o"), False, 90)
        flat = [Path(p).name for p in job.collect_files()]
        assert flat == ["a.JPG"], flat

        job.recursive = True
        deep = sorted(Path(p).name for p in job.collect_files())
        assert deep == ["a.JPG", "c.png"], deep

    @check("批量任务跑通并驱动进度与按钮复位")
    def _job():
        class DummyRoot:
            def after(self, delay, func):
                func()

        class DummyLogger:
            def __init__(self):
                self.lines = []

            def header(self, message):
                self.lines.append(("HEADER", message))

            def info(self, message):
                self.lines.append(("INFO", message))

            def success(self, message):
                self.lines.append(("SUCCESS", message))

            def warning(self, message):
                self.lines.append(("WARN", message))

            def error(self, message):
                self.lines.append(("ERROR", message))

        class DummyProgress:
            def __init__(self):
                self.calls = []

            def config(self, **kwargs):
                self.calls.append(kwargs)

        class DummyApp:
            def __init__(self):
                self.root = DummyRoot()
                self.logger = DummyLogger()
                self.progress = DummyProgress()
                self.reset_called = 0

            def reset_button(self):
                self.reset_called += 1

        src = tmp / "job_src"
        src.mkdir()
        make_jpeg(src / "p1.jpg", (320, 240))
        make_jpeg(src / "p2.jpg", (320, 240))
        out = tmp / "job_out"
        dummy = DummyApp()
        app.ProcessJob(dummy, str(src), str(out), False, 80).run()

        assert sorted(p.name for p in out.iterdir()) == ["p1.jpg", "p2.jpg"]
        assert any("maximum" in c for c in dummy.progress.calls), dummy.progress.calls
        assert any(c.get("value") == 2 for c in dummy.progress.calls), dummy.progress.calls
        assert dummy.reset_called == 1
        assert any("成功 2 张" in message for _, message in dummy.logger.lines)

        src2 = tmp / "job_src2"
        src2.mkdir()
        make_jpeg(src2 / "p1.jpg", (320, 240))
        out2 = tmp / "job_out2"
        dummy2 = DummyApp()
        job2 = app.ProcessJob(dummy2, str(src2), str(out2), False, 80)
        job2.cancel_event.set()
        job2.run()
        assert not out2.exists() or not list(out2.iterdir())
        assert any("已取消" in message for _, message in dummy2.logger.lines)
    @check("支持格式清单覆盖 HEIC/HEIF")
    def _exts():
        assert ".heic" in app.SUPPORTED_EXTS
        assert ".heif" in app.SUPPORTED_EXTS
        assert all(ext.startswith(".") and ext == ext.lower() for ext in app.SUPPORTED_EXTS)

    @check("发布脚本打包参数齐全")
    def _release():
        release = importlib.import_module("tools.release")
        assert Path(release.ROOT).resolve() == ROOT
        cmd = release.build_command()
        assert "--onefile" in cmd
        assert "--windowed" in cmd
        assert "--specpath" in cmd
        assert str(release.ENTRY_FILE).endswith("main.py")
        assert str(release.EXE_PATH).endswith("PhotoGenerator.exe")

    @check("发版成功后清理本地打包产物与缓存")
    def _clean_exe():
        release = importlib.import_module("tools.release")
        fake = tmp / "PhotoGenerator.exe"
        fake.write_bytes(b"fake")
        assert release.clean_built_exe(fake) is True
        assert not fake.exists()
        assert release.clean_built_exe(fake) is False
        fake_dir = tmp / "build_cache"
        (fake_dir / "sub").mkdir(parents=True)
        (fake_dir / "sub" / "x.txt").write_text("x", encoding="utf-8")
        assert release.clean_build_dir(fake_dir) is True
        assert not fake_dir.exists()
        assert release.clean_build_dir(fake_dir) is False

    @check("打包资源只含运行时所需，字体已子集化")
    def _stage_data():
        release = importlib.import_module("tools.release")
        staged = release.stage_data(tmp / "app-data")
        assert (staged / "app-icon.ico").exists()
        assert (staged / "ico" / "browse.png").exists()
        assert (staged / "logos").is_dir()
        font = staged / "fonts" / release.FONT_SOURCE.name
        assert font.exists()
        assert font.stat().st_size < 200 * 1024
        assert not (staged / "screenshot.png").exists()
        assert not (staged / "demo-compare.jpg").exists()

    @check("README 引用的图片都存在")
    def _readme():
        text = (ROOT / "readme.md").read_text(encoding="utf-8")
        refs = re.findall(r"!\[[^\]]*\]\(([^)]+)\)", text)
        assert refs, "README 没有预览图"
        for ref in refs:
            assert (ROOT / ref).exists(), f"缺少图片 {ref}"


if __name__ == "__main__":
    sys.exit(main())
