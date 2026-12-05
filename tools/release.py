#!/usr/bin/env python3
"""发版脚本：自动判定版本号、打包 exe、发布到 Gitee / GitHub、生成 update.json。

版本号只由提交信息判定，不要手改 version.txt / update.json。
"""

import argparse
import hashlib
import json
import os
import re
import shutil
import ssl
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
APP_NAME = "PhotoGenerator"
ENTRY_FILE = ROOT / "main.py"
VERSION_FILE = ROOT / "version.txt"
MANIFEST_FILE = ROOT / "update.json"
EXE_PATH = ROOT / "dist" / f"{APP_NAME}.exe"
ICON_PATH = ROOT / "data" / "app-icon.ico"
DATA_DIR = ROOT / "data"
# 打进 exe 的版本号来自构建目录，避免为打包提前改动仓库里的 version.txt
BUILD_VERSION_FILE = ROOT / "build" / "version.txt"
# 只把运行时用到的资源拷到这里再打包；字体做子集化，避免整包字库进 exe
BUILD_DIR = ROOT / "build"
STAGED_DATA_DIR = BUILD_DIR / "app-data"
FONT_SOURCE = DATA_DIR / "fonts" / "等线.ttf"
# 水印只画品牌名、相机型号和参数，ASCII + 拉丁 + 常用标点足够；不塞整块 CJK
FONT_SUBSET_RANGES = "U+0020-007E,U+00A0-00FF,U+2000-206F,U+3000-303F,U+FF00-FFEF"

GITEE_REPO = "xianyuwangyou/photo_generator"
GITHUB_REPO = "XianYuWangYou/photo_generator"
RELEASE_BRANCH = "main"
DEFAULT_BASE_VERSION = "1.0.0"

MAJOR_RE = re.compile(r"BREAKING CHANGE|不兼容|破坏性|里程碑|\[major\]|feat(?:\([^)]*\))?!:", re.IGNORECASE)
MINOR_RE = re.compile(r"\[minor\]|新模块|独立模块", re.IGNORECASE)

TOKEN_FILES = {
    "gitee": ROOT.parent / ".gitee_token",
    "github": ROOT.parent / ".github_token",
}
TOKEN_ENV = {"gitee": "GITEE_TOKEN", "github": "GITHUB_TOKEN"}

try:
    import certifi

    SSL_CONTEXT = ssl.create_default_context(cafile=certifi.where())
except ImportError:
    SSL_CONTEXT = ssl.create_default_context()


class ReleaseError(Exception):
    pass


def git(*args, check=True):
    proc = subprocess.run(
        ["git", *args],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env={**os.environ, "GIT_TERMINAL_PROMPT": "0"},
    )
    if check and proc.returncode != 0:
        detail = proc.stderr.strip() or proc.stdout.strip()
        raise ReleaseError(f"git {' '.join(args)} 失败：{detail}")
    # 只去掉行尾换行：porcelain 首行可能以空格开头（如 " M file"），strip 会吃掉状态位
    return proc.stdout.rstrip("\r\n")


def parse_version(text):
    m = re.fullmatch(r"v?(\d+)\.(\d+)\.(\d+)", text.strip())
    return tuple(int(x) for x in m.groups()) if m else None


def fmt_version(version):
    return ".".join(str(x) for x in version)


def read_base_version():
    if VERSION_FILE.exists():
        version = parse_version(VERSION_FILE.read_text(encoding="utf-8"))
        if version:
            return version
    tags = [t for t in git("tag", "-l").splitlines() if parse_version(t)]
    if tags:
        return max((parse_version(t) for t in tags), key=lambda v: v)
    return parse_version(DEFAULT_BASE_VERSION)


def collect_messages(base_version):
    tag = f"v{fmt_version(base_version)}"
    known_tags = git("tag", "-l", tag).splitlines()
    range_spec = f"{tag}..HEAD" if tag in known_tags else "HEAD"
    out = git("log", "--pretty=format:%s", range_spec)
    return [line.strip() for line in out.splitlines() if line.strip()]


def decide_version(base_version, messages):
    if not messages:
        return base_version, "无新提交，沿用当前版本重新发布"
    for message in messages:
        if MAJOR_RE.search(message):
            return (base_version[0] + 1, 0, 0), "检测到破坏性变更 → major"
    for message in messages:
        if MINOR_RE.search(message):
            return (base_version[0], base_version[1] + 1, 0), "检测到新模块 → minor"
    return (base_version[0], base_version[1], base_version[2] + 1), "常规改动 → patch"


def build_notes(version, messages):
    date = datetime.now().astimezone().strftime("%Y-%m-%d")
    lines = [f"版本 {version}（{date}）", ""]
    if messages:
        lines.extend(f"- {m}" for m in messages[:80])
    else:
        lines.append("- 重新发布当前版本")
    return "\n".join(lines)


def sha256_of(path):
    digest = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def build_manifest(version, tag, exe_path, notes):
    return {
        "name": APP_NAME,
        "version": version,
        "published_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "notes": notes,
        "asset": {
            "name": exe_path.name,
            "size": exe_path.stat().st_size,
            "sha256": sha256_of(exe_path),
        },
        "downloads": {
            "gitee": f"https://gitee.com/{GITEE_REPO}/releases/download/{tag}/{exe_path.name}",
            "github": f"https://github.com/{GITHUB_REPO}/releases/download/{tag}/{exe_path.name}",
        },
        "manifest": {
            "gitee": f"https://gitee.com/{GITEE_REPO}/raw/{RELEASE_BRANCH}/update.json",
            "github": f"https://raw.githubusercontent.com/{GITHUB_REPO}/{RELEASE_BRANCH}/update.json",
        },
    }


def clean_built_exe(path=None):
    """删除本地打包产物；发布成功后调用，避免残留大体积 exe。"""
    target = Path(path) if path else EXE_PATH
    if not target.exists():
        return False
    target.unlink()
    return True


def clean_build_dir(path=None):
    """删除 PyInstaller 中间缓存；发版成功后调用，可随时重建。"""
    target = Path(path) if path else BUILD_DIR
    if not target.exists():
        return False
    shutil.rmtree(target)
    return True


def subset_font(src, dst, ranges=FONT_SUBSET_RANGES):
    """按字符集裁剪字体，16 MB 的整包字库可压到几十 KB。"""
    try:
        from fontTools import subset
    except ImportError as exc:
        raise ReleaseError("缺少 fonttools，请先执行 pip install fonttools") from exc
    options = subset.Options()
    options.layout_features = ["*"]
    options.hinting = False
    font = subset.load_font(str(src), options)
    subsetter = subset.Subsetter(options=options)
    subsetter.populate(unicodes=subset.parse_unicodes(ranges))
    subsetter.subset(font)
    subset.save_font(font, str(dst), options)


def stage_data(target=None):
    """收集运行时真正需要的资源到 build/app-data，供打包使用。"""
    target = Path(target) if target else STAGED_DATA_DIR
    if target.exists():
        shutil.rmtree(target)
    (target / "fonts").mkdir(parents=True)
    for name in ("ico", "logos"):
        shutil.copytree(DATA_DIR / name, target / name)
    shutil.copy2(ICON_PATH, target / ICON_PATH.name)
    if FONT_SOURCE.exists():
        subset_font(FONT_SOURCE, target / "fonts" / FONT_SOURCE.name)
    return target


def build_command():
    return [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--specpath",
        str(ROOT / "build"),
        "--onefile",
        "--windowed",
        "--name",
        APP_NAME,
        "--icon",
        str(ICON_PATH),
        "--add-data",
        f"{STAGED_DATA_DIR}{os.pathsep}data",
        # 项目不支持 AVIF，Pillow 的 avif 插件会白占 4 MB
        "--exclude-module",
        "PIL.AvifImagePlugin",
        "--exclude-module",
        "PIL._avif",
        "--add-data",
        f"{BUILD_VERSION_FILE}{os.pathsep}.",
        "--collect-all",
        "tkinterdnd2",
        "--collect-all",
        "pillow_heif",
        "--hidden-import",
        "exifread",
        str(ENTRY_FILE),
    ]


def build_exe(version=None):
    if not ENTRY_FILE.exists():
        raise ReleaseError(f"入口文件不存在：{ENTRY_FILE}")
    if not ICON_PATH.exists():
        raise ReleaseError(f"图标不存在：{ICON_PATH}")
    if not version:
        if not VERSION_FILE.exists():
            raise ReleaseError(f"版本文件不存在：{VERSION_FILE}")
        version = VERSION_FILE.read_text(encoding="utf-8").strip()
    BUILD_DIR.mkdir(exist_ok=True)
    BUILD_VERSION_FILE.write_text(version + "\n", encoding="utf-8")
    staged = stage_data()
    print(f"已准备打包资源：{staged}", flush=True)
    cmd = build_command()
    print("执行打包：", " ".join(cmd))
    proc = subprocess.run(cmd, cwd=str(ROOT))
    if proc.returncode != 0:
        raise ReleaseError("PyInstaller 打包失败，请查看上方输出")
    if not EXE_PATH.exists():
        raise ReleaseError(f"打包产物不存在：{EXE_PATH}")
    size = EXE_PATH.stat().st_size / (1024 * 1024)
    print(f"打包完成：{EXE_PATH}（{size:.1f} MB）")


def write_atomic(path, text):
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def dirty_blockers():
    allowed = {VERSION_FILE.name, MANIFEST_FILE.name}
    entries = []
    for line in git("status", "--porcelain", "--untracked-files=normal").splitlines():
        if not line.strip():
            continue
        path = line[3:].strip()
        if " -> " in path:
            path = path.split(" -> ")[-1]
        path = path.strip('"')
        if path not in allowed:
            entries.append(path)
    return entries


def read_token(name):
    env_value = os.environ.get(TOKEN_ENV[name], "").strip()
    if env_value:
        return env_value
    path = TOKEN_FILES[name]
    if path.exists():
        return path.read_text(encoding="utf-8").strip()
    return ""


def require_tokens():
    tokens = {name: read_token(name) for name in ("gitee", "github")}
    missing = [name for name, value in tokens.items() if not value]
    if missing:
        locations = "、".join(str(TOKEN_FILES[name]) for name in missing)
        raise ReleaseError(
            f"缺少 {'、'.join(missing)} 令牌：把令牌写到 {locations}，"
            f"或设置环境变量 {', '.join(TOKEN_ENV[name] for name in missing)}"
        )
    return tokens


def http_request(method, url, data=None, headers=None, timeout=300):
    req = urllib.request.Request(url, data=data, method=method, headers=headers or {})
    try:
        with urllib.request.urlopen(req, timeout=timeout, context=SSL_CONTEXT) as resp:
            raw = resp.read()
            ctype = resp.headers.get("Content-Type", "")
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", "replace")[:600]
        raise ReleaseError(f"HTTP {exc.code} 请求失败：{detail}") from None
    except urllib.error.URLError as exc:
        raise ReleaseError(f"网络错误：{exc.reason}") from None
    if raw and "json" in ctype:
        return json.loads(raw.decode("utf-8"))
    return raw


def gitee_api(method, path, token, params=None, data=None, headers=None, timeout=300):
    query = dict(params or {})
    query["access_token"] = token
    url = f"https://gitee.com/api/v5/repos/{GITEE_REPO}{path}?{urllib.parse.urlencode(query)}"
    return http_request(method, url, data=data, headers=headers, timeout=timeout)


def encode_multipart(fields, files):
    boundary = f"----release{int(time.time() * 1000)}"
    out = bytearray()
    for key, value in fields.items():
        out += f"--{boundary}\r\n".encode("utf-8")
        out += f'Content-Disposition: form-data; name="{key}"\r\n\r\n'.encode("utf-8")
        out += f"{value}\r\n".encode("utf-8")
    for key, path in files.items():
        out += f"--{boundary}\r\n".encode("utf-8")
        out += f'Content-Disposition: form-data; name="{key}"; filename="{path.name}"\r\n'.encode("utf-8")
        out += b"Content-Type: application/octet-stream\r\n\r\n"
        out += path.read_bytes() + b"\r\n"
    out += f"--{boundary}--\r\n".encode("utf-8")
    return bytes(out), f"multipart/form-data; boundary={boundary}"


def gitee_publish(token, tag, name, body):
    try:
        release = gitee_api("GET", f"/releases/tags/{urllib.parse.quote(tag)}", token)
    except ReleaseError as exc:
        if "HTTP 404" not in str(exc):
            raise
        release = None
    payload = {"name": name, "body": body}
    if release is None:
        payload.update({"tag_name": tag, "target_commitish": RELEASE_BRANCH, "prerelease": False})
        return gitee_api(
            "POST", "/releases", token,
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers={"Content-Type": "application/json"},
        )
    return gitee_api(
        "PATCH", f"/releases/{release['id']}", token,
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )


def gitee_upload_asset(token, release_id, file_path):
    existing = gitee_api("GET", f"/releases/{release_id}/attach_files", token, {"per_page": 100})
    for asset in existing if isinstance(existing, list) else []:
        if asset.get("name") == file_path.name:
            gitee_api("DELETE", f"/releases/{release_id}/attach_files/{asset['id']}", token)
    data, ctype = encode_multipart({"access_token": token}, {"file": file_path})
    gitee_api(
        "POST", f"/releases/{release_id}/attach_files", token,
        data=data, headers={"Content-Type": ctype}, timeout=900,
    )


def github_headers(token, extra=None):
    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
        "User-Agent": f"{APP_NAME}-release-script",
    }
    headers.update(extra or {})
    return headers


def github_publish(token, tag, name, body):
    base = f"https://api.github.com/repos/{GITHUB_REPO}/releases"
    try:
        release = http_request(
            "GET", f"{base}/tags/{urllib.parse.quote(tag)}", headers=github_headers(token)
        )
    except ReleaseError as exc:
        if "HTTP 404" not in str(exc):
            raise
        release = None
    payload = {"name": name, "body": body}
    if release is None:
        payload.update({"tag_name": tag, "draft": False, "prerelease": False})
        return http_request(
            "POST", base,
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers=github_headers(token, {"Content-Type": "application/json"}),
        )
    return http_request(
        "PATCH", f"{base}/{release['id']}",
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers=github_headers(token, {"Content-Type": "application/json"}),
    )


def github_upload_asset(token, release_id, file_path):
    base = f"https://api.github.com/repos/{GITHUB_REPO}/releases"
    assets = http_request("GET", f"{base}/{release_id}/assets", headers=github_headers(token))
    for asset in assets if isinstance(assets, list) else []:
        if asset.get("name") == file_path.name:
            http_request(
                "DELETE",
                f"https://api.github.com/repos/{GITHUB_REPO}/releases/assets/{asset['id']}",
                headers=github_headers(token),
            )
    upload_url = (
        f"https://uploads.github.com/repos/{GITHUB_REPO}/releases/{release_id}/assets"
        f"?name={urllib.parse.quote(file_path.name)}"
    )
    http_request(
        "POST", upload_url,
        data=file_path.read_bytes(),
        headers=github_headers(token, {"Content-Type": "application/octet-stream"}),
        timeout=900,
    )


def with_credentials(url, username, token):
    parts = urllib.parse.urlsplit(url)
    netloc = f"{urllib.parse.quote(username, safe='')}:{urllib.parse.quote(token, safe='')}@{parts.hostname}"
    if parts.port:
        netloc += f":{parts.port}"
    return urllib.parse.urlunsplit((parts.scheme, netloc, parts.path, parts.query, parts.fragment))


def mask_tokens(text, tokens):
    for value in tokens.values():
        if value:
            text = text.replace(value, "***")
    return text


def ensure_remote(name, url):
    if name not in git("remote").splitlines():
        git("remote", "add", name, url)


def git_push(base_url, username, token, tag, branch, attempts=3):
    url = with_credentials(base_url, username, token)
    refs = [f"refs/heads/{branch}:refs/heads/{branch}", f"refs/tags/{tag}:refs/tags/{tag}"]
    detail = ""
    # GitHub 在国内常被重置连接，单次失败就中断会留下半成品发布，所以重试
    for attempt in range(1, attempts + 1):
        proc = subprocess.run(
            ["git", "push", url, *refs],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            env={**os.environ, "GIT_TERMINAL_PROMPT": "0"},
        )
        if proc.returncode == 0:
            return
        detail = mask_tokens((proc.stderr or proc.stdout).strip(), {"token": token})
        if attempt < attempts:
            print(f"  推送失败，{attempt}/{attempts}，{attempt * 5} 秒后重试…", flush=True)
            time.sleep(attempt * 5)
    raise ReleaseError(f"推送失败：{detail}")


def parse_args():
    parser = argparse.ArgumentParser(description="一键水印工具发版脚本")
    parser.add_argument("--dry-run", action="store_true", help="只打印发版计划，不打包、不改文件、不上传")
    parser.add_argument("--build-only", action="store_true", help="只打包 exe，不判定版本、不发布")
    parser.add_argument("--skip-build", action="store_true", help="跳过打包，复用 dist 里已有的 exe")
    parser.add_argument("--no-commit", action="store_true", help="不自动提交 version.txt / update.json")
    parser.add_argument("--no-push", action="store_true", help="不推送分支和标签")
    parser.add_argument("--no-upload", action="store_true", help="不创建 Release、不上传附件")
    parser.add_argument("--yes", action="store_true", help="跳过确认提示")
    return parser.parse_args()


def main():
    args = parse_args()

    if args.build_only:
        build_exe()
        return 0

    base_version = read_base_version()
    messages = collect_messages(base_version)
    new_version, reason = decide_version(base_version, messages)
    version = fmt_version(new_version)
    tag = f"v{version}"
    tokens = {name: read_token(name) for name in ("gitee", "github")}
    blockers = dirty_blockers()
    tag_exists = tag in git("tag", "-l", tag).splitlines()

    print("== 发版计划 ==", flush=True)
    print(f"  当前版本：{fmt_version(base_version)}", flush=True)
    print(f"  待发布版本：{version}（{reason}）", flush=True)
    print(f"  待发布提交：{len(messages)} 条")
    print(f"  版本标签：{tag}（{'已存在' if tag_exists else '将新建'}）")
    print(f"  打包产物：{EXE_PATH}")
    print(f"  更新清单：{MANIFEST_FILE}")
    print(f"  Gitee 令牌：{'已读取' if tokens['gitee'] else '缺失'}")
    print(f"  GitHub 令牌：{'已读取' if tokens['github'] else '缺失'}")
    if blockers:
        print("  未提交改动（需先提交）：" + "、".join(blockers))
    print("  打包命令：" + " ".join(build_command()))

    if args.dry_run:
        print("== dry-run 结束，未做任何改动 ==")
        return 0

    if blockers:
        raise ReleaseError("工作区有未提交改动，先提交再发版")
    if tag_exists and version != fmt_version(base_version):
        raise ReleaseError(f"标签 {tag} 已存在，但版本号刚被提升，请检查 version.txt 与标签")

    branch = git("rev-parse", "--abbrev-ref", "HEAD")
    if branch != RELEASE_BRANCH:
        raise ReleaseError(f"当前分支是 {branch}，发版只允许在 {RELEASE_BRANCH} 分支")

    if not args.no_push or not args.no_upload:
        tokens = require_tokens()

    if not args.yes:
        answer = input(f"确认发布 {tag} 到 Gitee / GitHub？输入 y 继续：").strip().lower()
        if answer not in ("y", "yes"):
            print("已取消")
            return 1

    if not args.skip_build:
        build_exe(version)
    if not EXE_PATH.exists():
        raise ReleaseError(f"找不到打包产物：{EXE_PATH}")

    notes = build_notes(version, messages)
    manifest = build_manifest(version, tag, EXE_PATH, notes)
    write_atomic(VERSION_FILE, version + "\n")
    write_atomic(MANIFEST_FILE, json.dumps(manifest, ensure_ascii=False, indent=2) + "\n")
    print(f"已写入 {VERSION_FILE.name} / {MANIFEST_FILE.name}")

    if not args.no_commit:
        git("add", VERSION_FILE.name, MANIFEST_FILE.name)
        # 重跑时清单内容可能没变，git commit 会因无改动失败，这里直接跳过
        if git("diff", "--cached", "--name-only").strip():
            git("commit", "-m", f"chore: 发布 {tag}")
            print(f"已提交：chore: 发布 {tag}")
        else:
            print("清单无变化，跳过提交")

    if not tag_exists:
        git("tag", "-a", tag, "-m", f"release {tag}")
        print(f"已创建标签 {tag}", flush=True)

    if not args.no_push:
        git_push(f"https://gitee.com/{GITEE_REPO}.git", "oauth2", tokens["gitee"], tag, RELEASE_BRANCH)
        print("已推送到 Gitee", flush=True)
        ensure_remote("github", f"https://github.com/{GITHUB_REPO}.git")
        git_push(f"https://github.com/{GITHUB_REPO}.git", "x-access-token", tokens["github"], tag, RELEASE_BRANCH)
        print("已推送到 GitHub", flush=True)

    if not args.no_upload:
        gitee_release = gitee_publish(tokens["gitee"], tag, f"{APP_NAME} {tag}", notes)
        gitee_upload_asset(tokens["gitee"], gitee_release["id"], EXE_PATH)
        gitee_upload_asset(tokens["gitee"], gitee_release["id"], MANIFEST_FILE)
        print("已发布 Gitee Release")
        github_release = github_publish(tokens["github"], tag, f"{APP_NAME} {tag}", notes)
        github_upload_asset(tokens["github"], github_release["id"], EXE_PATH)
        github_upload_asset(tokens["github"], github_release["id"], MANIFEST_FILE)
        print("已发布 GitHub Release")

    print("== 发版完成 ==")
    print("  Gitee 下载：" + manifest["downloads"]["gitee"])
    print("  GitHub 下载：" + manifest["downloads"]["github"])

    # 发布成功后清掉本地 exe：产物已上传，留着白占空间；失败时保留以便重试
    if clean_built_exe():
        print(f"已清理本地打包产物：{EXE_PATH}", flush=True)
    if clean_build_dir():
        print(f"已清理打包缓存：{BUILD_DIR}", flush=True)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except ReleaseError as exc:
        print(f"发版失败：{exc}")
        sys.exit(1)
    except KeyboardInterrupt:
        print("已中断")
        sys.exit(130)
