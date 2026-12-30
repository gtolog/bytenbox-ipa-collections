#!/usr/bin/env python3

import hashlib
import io
import json
import os
import plistlib
import re
import time
import urllib.request
import urllib.error
import zipfile

from pathlib import Path
from urllib.parse import quote


# ============================================================
# 基础配置
# ============================================================

GITHUB_TOKEN = os.getenv("GITHUB_TOKEN", "")

SOURCE_REPO = os.getenv(
    "SOURCE_REPO",
    "gtolog/bytenbox-ipa-collections"
)

SOURCE_BRANCH = os.getenv("SOURCE_BRANCH", "main")

SOURCE_FILE = Path("source.json")
ICON_DIR = Path("icons")

MAX_VERSIONS = 10
MAX_RETRIES = 4
TIMEOUT = 120

ICON_DIR.mkdir(parents=True, exist_ok=True)

RAW_BASE = (
    f"https://raw.githubusercontent.com/"
    f"{SOURCE_REPO}/{SOURCE_BRANCH}"
)

# GitHub Pages 地址
PAGES_BASE = (
    f"https://{SOURCE_REPO.split('/')[0]}.github.io/"
    f"{SOURCE_REPO.split('/')[1]}"
)


# ============================================================
# 应用列表
# ============================================================

APPS = [
    {
        "name": "GestaltX",
        "repo": "huami1314/GestaltX",
        "category": "utilities",
        "subtitle": "MobileGestalt 系统功能增强工具",
    },
    {
        "name": "Facet",
        "repo": "huami1314/Facet",
        "category": "utilities",
        "subtitle": "iOS 系统个性化工具",
    },
    {
        "name": "MusicFree",
        "repo": "zhuguibiao/MusicFree-ios",
        "category": "music",
        "subtitle": "插件化音乐播放器",
    },
    {
        "name": "WQFiles",
        "repo": "kolbicz/WQFiles",
        "category": "utilities",
        "subtitle": "文件管理与应用数据清理",
        "asset_pattern": r"(?i)^WQFiles\.ipa$",
    },
    {
        "name": "Regitela",
        "repo": "ichitaso/Regitela",
        "category": "utilities",
        "subtitle": "iOS 文件浏览与系统工具箱",
        "asset_pattern": r"(?i)^Regitela.*\.ipa$",
    },
    {
        "name": "WorkTweaks",
        "repo": "adnan120hz/WorkTweaks",
        "category": "utilities",
        "subtitle": "MobileGestalt 系统功能增强",
        "asset_pattern": r"(?i)^WorkTweaks.*\.ipa$",
    },
    {
        "name": "Spotube",
        "repo": "team-spotube/spotube",
        "category": "music",
        "subtitle": "开源跨平台音乐播放器",
        "asset_pattern": r"(?i)^Spotube.*iOS.*\.ipa$",

        # 使用 GitHub Release Tag 作为版本号
        # 避免 IPA 内版本号始终为 1.0 / 1
        "version_from_tag": True,
    },
]


# ============================================================
# 网络请求
# ============================================================

def request_bytes(url, github_api=False):
    headers = {
        "User-Agent": "BytenBox-Collections-Updater",
        "Accept": "application/octet-stream",
    }

    if github_api:
        headers["Accept"] = "application/vnd.github+json"
        headers["X-GitHub-Api-Version"] = "2022-11-28"

        if GITHUB_TOKEN:
            headers["Authorization"] = f"Bearer {GITHUB_TOKEN}"

    for attempt in range(MAX_RETRIES):
        try:
            req = urllib.request.Request(
                url,
                headers=headers
            )

            with urllib.request.urlopen(
                req,
                timeout=TIMEOUT
            ) as response:
                return response.read()

        except (
            urllib.error.URLError,
            TimeoutError,
            OSError
        ) as exc:

            print(
                f"  Request failed "
                f"({attempt + 1}/{MAX_RETRIES}): {exc}"
            )

            if attempt == MAX_RETRIES - 1:
                raise

            time.sleep(2 ** attempt)


def github_api(path):
    data = request_bytes(
        f"https://api.github.com/{path}",
        github_api=True
    )

    return json.loads(data)


# ============================================================
# Release Tag 版本号处理
# ============================================================

def normalize_tag(tag):
    """
    将 GitHub Release Tag 转换为版本号。

    v6.3.0 -> 6.3.0
    v6.2.0 -> 6.2.0
    v6.1.0 -> 6.1.0
    """

    tag = str(tag).strip()

    return re.sub(
        r"^[vV](?=\d)",
        "",
        tag
    )


def apply_tag_version(info, app, release):
    """
    对指定应用使用 Release Tag 作为版本号。
    """

    if not app.get("version_from_tag", False):
        return info

    version = normalize_tag(release["tag_name"])

    info["version"] = version
    info["buildVersion"] = version

    print(
        f"  Version from tag: "
        f"{version} (build {version})"
    )

    return info


def fix_cached_version(old_version, app, release):
    """
    修复 source.json 中已经缓存的历史版本。

    即使不重新下载 IPA，也能更新 Spotube 的版本号。
    """

    version = old_version.copy()

    if app.get("version_from_tag", False):
        tag_version = normalize_tag(release["tag_name"])

        version["version"] = tag_version
        version["buildVersion"] = tag_version

        print(
            f"  Cached version corrected: "
            f"{tag_version}"
        )

    return version


# ============================================================
# README 简介
# ============================================================

def clean_readme(content):

    # 移除 HTML 注释
    content = re.sub(
        r"<!--.*?-->",
        "",
        content,
        flags=re.S
    )

    # 移除代码块
    content = re.sub(
        r"```.*?```",
        "",
        content,
        flags=re.S
    )

    # 移除 Markdown 图片
    content = re.sub(
        r"!\[[^\]]*\]\([^)]*\)",
        "",
        content
    )

    # 移除 HTML 图片及标签
    content = re.sub(
        r"<[^>]+>",
        "",
        content
    )

    # Markdown 链接保留文字
    content = re.sub(
        r"\[([^\]]+)\]\([^)]+\)",
        r"\1",
        content
    )

    content = re.sub(r"[*_`]", "", content)

    paragraphs = []

    for line in content.splitlines():
        line = line.strip()

        if not line:
            continue

        if line.startswith(("#", ">", "|", "---", "===")):
            continue

        if line.startswith(("- ", "* ", "1. ")):
            break

        if re.search(r"https?://", line):
            continue

        if "shields.io" in line:
            continue

        if len(line) < 15:
            continue

        paragraphs.append(line)

        if len(" ".join(paragraphs)) >= 250:
            break

        if len(paragraphs) >= 3:
            break

    return " ".join(paragraphs)[:600]


def get_readme(repo, chinese=False):

    if chinese:
        names = [
            "README_ZH-CN.md",
            "README_zh-CN.md",
            "README_zh_CN.md",
            "README.zh-CN.md",
            "README_CN.md",
        ]
    else:
        names = ["README.md"]

    for name in names:
        try:
            data = github_api(
                f"repos/{repo}/contents/{name}"
            )

            import base64

            content = base64.b64decode(
                data["content"]
            ).decode("utf-8", errors="replace")

            description = clean_readme(content)

            if description:
                return description

        except Exception:
            continue

    return ""


# ============================================================
# Release 资源选择
# ============================================================

def select_asset(release, app):

    assets = release.get("assets", [])
    pattern = app.get("asset_pattern")

    if pattern:
        matches = [
            asset for asset in assets
            if re.search(pattern, asset["name"])
        ]

        if matches:
            # 优先选择直接提供的 IPA
            matches.sort(
                key=lambda x: (
                    not x["name"].lower().endswith(".ipa"),
                    x["name"].lower()
                )
            )

            return matches[0]

    # 通用 IPA 匹配
    matches = [
        asset for asset in assets
        if asset["name"].lower().endswith(".ipa")
        and not any(
            word in asset["name"].lower()
            for word in [
                "trollstore",
                "troll-store",
                "simulator",
                "debug",
            ]
        )
    ]

    if matches:
        return matches[0]

    return None


def extract_ipa(data, filename):

    if filename.lower().endswith(".ipa"):
        return data

    if filename.lower().endswith(".zip"):

        with zipfile.ZipFile(io.BytesIO(data)) as archive:

            candidates = [
                name for name in archive.namelist()
                if name.lower().endswith(".ipa")
                and "__MACOSX/" not in name
                and "trollstore" not in name.lower()
            ]

            if not candidates:
                raise ValueError("ZIP 中没有找到 IPA")

            candidates.sort(
                key=lambda x: (
                    "unsigned" not in x.lower(),
                    len(x)
                )
            )

            print(f"  Extract IPA: {candidates[0]}")

            return archive.read(candidates[0])

    raise ValueError("不支持的资源格式")


# ============================================================
# IPA 信息与图标
# ============================================================

def get_ipa_info(data, app_name):

    with zipfile.ZipFile(io.BytesIO(data)) as archive:

        files = archive.namelist()

        plist_files = [
            name for name in files
            if re.fullmatch(
                r"Payload/[^/]+\.app/Info\.plist",
                name
            )
        ]

        if not plist_files:
            raise ValueError("IPA 中没有找到 Info.plist")

        plist_path = plist_files[0]
        info = plistlib.loads(archive.read(plist_path))

        app_dir = plist_path.rsplit("/", 1)[0]

        bundle_id = info.get(
            "CFBundleIdentifier",
            ""
        )

        version = str(
            info.get(
                "CFBundleShortVersionString",
                "1.0"
            )
        )

        build = str(
            info.get(
                "CFBundleVersion",
                "1"
            )
        )

        min_os = info.get(
            "MinimumOSVersion",
            "15.0"
        )

        icon_candidates = []

        for name in files:

            if not name.startswith(app_dir + "/"):
                continue

            relative = name[len(app_dir) + 1:]

            if "/" in relative:
                continue

            if not relative.lower().endswith(".png"):
                continue

            if "icon" not in relative.lower():
                continue

            icon_candidates.append(name)

        # 优先选择大尺寸图标
        icon_candidates.sort(
            key=lambda name: (
                "1024" in name,
                "180" in name,
                "@3x" in name,
                archive.getinfo(name).file_size
            ),
            reverse=True
        )

        icon_file = None

        if icon_candidates:

            icon_file = ICON_DIR / f"{app_name}.png"

            icon_file.write_bytes(
                archive.read(icon_candidates[0])
            )

        return {
            "bundleIdentifier": bundle_id,
            "version": version,
            "buildVersion": build,
            "minOSVersion": min_os,
            "icon": icon_file,
        }


# ============================================================
# 读取已有 source.json
# ============================================================

def load_old_source():

    if SOURCE_FILE.exists():

        try:
            return json.loads(
                SOURCE_FILE.read_text(
                    encoding="utf-8"
                )
            )

        except Exception as exc:
            print(f"读取旧 source.json 失败: {exc}")

    return {}


# ============================================================
# 生成单个应用
# ============================================================

def update_app(app, old_app=None):

    name = app["name"]
    repo = app["repo"]

    print(f"\n{'=' * 60}")
    print(f"Updating {name}: {repo}")
    print(f"{'=' * 60}")

    # 获取最近的正式 Release
    releases = github_api(
        f"repos/{repo}/releases?per_page=30"
    )

    releases = [
        release for release in releases
        if not release.get("draft")
        and not release.get("prerelease")
    ]

    if not releases:
        raise ValueError("没有正式 Release")

    old_versions = (
        old_app.get("versions", [])
        if old_app else []
    )

    old_by_url = {
        version["downloadURL"]: version
        for version in old_versions
        if version.get("downloadURL")
    }

    versions = []
    latest_info = None

    for release in releases:

        if len(versions) >= MAX_VERSIONS:
            break

        asset = select_asset(release, app)

        if not asset:
            continue

        download_url = asset["browser_download_url"]
        filename = asset["name"]

        print(f"  Release: {release['tag_name']}")
        print(f"  Asset: {filename}")

        # 已存在的版本直接复用
        if download_url in old_by_url:

            old_version = old_by_url[download_url]

            # ZIP 需要重新处理，避免将 ZIP 当成 IPA
            if not filename.lower().endswith(".zip"):

                # 修复 Spotube 已缓存的版本号
                old_version = fix_cached_version(
                    old_version,
                    app,
                    release
                )

                versions.append(old_version)
                continue

        try:

            data = request_bytes(download_url)

            ipa_data = extract_ipa(
                data,
                filename
            )

            info = get_ipa_info(
                ipa_data,
                name
            )

            # Spotube 等指定应用使用 Release Tag 版本号
            info = apply_tag_version(
                info,
                app,
                release
            )

            if not latest_info:
                latest_info = info

            # ZIP 资源必须发布解压后的 IPA
            # AltStore 不支持直接安装 ZIP
            if filename.lower().endswith(".zip"):

                ipa_path = (
                    Path("ipas")
                    / name
                    / f"{release['tag_name']}.ipa"
                )

                ipa_path.parent.mkdir(
                    parents=True,
                    exist_ok=True
                )

                ipa_path.write_bytes(ipa_data)

                download_url = (
                    f"{RAW_BASE}/"
                    f"{quote(ipa_path.as_posix(), safe='/')}"
                )

            version = {
                "version": info["version"],
                "buildVersion": info["buildVersion"],
                "date": release["published_at"],
                "downloadURL": download_url,
                "size": len(ipa_data),
                "minOSVersion": info["minOSVersion"],
                "sha256": hashlib.sha256(
                    ipa_data
                ).hexdigest(),
                "localizedDescription": (
                    release.get("body") or
                    f"{name} {release['tag_name']}"
                )[:3000],
            }

            versions.append(version)

            print(
                f"  Version: {version['version']} "
                f"(build {version['buildVersion']})"
            )

        except Exception as exc:
            print(f"  Release failed: {exc}")
            continue

    if not versions:
        raise ValueError("没有可用的 IPA 版本")

    # 从已有应用恢复元数据
    if not latest_info and old_app:

        bundle_id = old_app["bundleIdentifier"]

    elif latest_info:

        bundle_id = latest_info["bundleIdentifier"]

    else:
        raise ValueError("无法获取 Bundle ID")

    # README 简介
    english = get_readme(repo)
    chinese = get_readme(repo, chinese=True)

    description = (
        chinese
        or english
        or app["subtitle"]
    )

    if english and chinese:
        description = f"{chinese}\n\n{english}"

    icon_path = ICON_DIR / f"{name}.png"

    if icon_path.exists():

        icon_url = f"{RAW_BASE}/icons/{name}.png"

    elif old_app:

        icon_url = old_app.get("iconURL", "")

    else:

        icon_url = ""

    result = {
        "name": name,
        "bundleIdentifier": bundle_id,
        "developerName": repo.split("/")[0],
        "subtitle": app["subtitle"],
        "localizedDescription": description,
        "iconURL": icon_url,
        "tintColor": "#007AFF",
        "category": app["category"],
        "versions": versions[:MAX_VERSIONS],
    }

    print(f"  Updated: {name}")
    print(f"  Bundle ID: {bundle_id}")
    print(f"  Versions: {len(versions)}")

    return result


# ============================================================
# 主程序
# ============================================================

def main():

    old_source = load_old_source()

    old_apps = {
        app["name"].lower(): app
        for app in old_source.get("apps", [])
    }

    new_apps = []

    for app in APPS:

        old_app = old_apps.get(
            app["name"].lower()
        )

        try:

            updated = update_app(
                app,
                old_app
            )

            new_apps.append(updated)

        except Exception as exc:

            print(
                f"ERROR: {app['name']} "
                f"update failed: {exc}"
            )

            if old_app:
                print("  保留旧版本")
                new_apps.append(old_app)

    if not new_apps:
        raise RuntimeError(
            "所有应用更新失败，保留原 source.json"
        )

    source = {
        "name": "BytenBox Collections",
        "identifier": (
            "com.github.gtolog.bytenbox.ipa.collections"
        ),
        "subtitle": "BytenBox IPA Collections",
        "description": (
            "精选实用 IPA 应用集合，"
            "支持自动更新与历史版本下载。"
        ),
        "website": (
            f"https://github.com/{SOURCE_REPO}"
        ),
        "iconURL": old_source.get("iconURL", ""),
        "tintColor": "#007AFF",
        "apps": new_apps,
        "news": [],
    }

    SOURCE_FILE.write_text(
        json.dumps(
            source,
            ensure_ascii=False,
            indent=2
        ) + "\n",
        encoding="utf-8"
    )

    print("\n========================================")
    print(f"完成，共 {len(new_apps)} 个应用")
    print("source.json 已生成")
    print("========================================")


if __name__ == "__main__":
    main()
