#!/usr/bin/env python3

import base64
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


# ============================================================
# 应用列表
#
# 所有 IPA 均使用上游 GitHub Release 下载地址
# 不保存 IPA 文件
# 不创建 IPA 镜像
# 不创建额外的 GitHub Release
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
        "asset_pattern": r"(?i)^WQFiles.*\.ipa$",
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

        # 使用 Release Tag 作为版本号
        # 避免 IPA 内版本始终为 1.0 / 1
        "version_from_tag": True,
    },
]


# ============================================================
# 网络请求
# ============================================================

def request_bytes(url, github_api=False):

    headers = {
        "User-Agent": "BytenBox-Collections-Updater",
        "Accept": "*/*",
    }

    if github_api:

        headers["Accept"] = "application/vnd.github+json"
        headers["X-GitHub-Api-Version"] = "2022-11-28"

        if GITHUB_TOKEN:
            headers["Authorization"] = (
                f"Bearer {GITHUB_TOKEN}"
            )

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
    指定应用使用 Release Tag 作为版本号。
    """

    if not app.get("version_from_tag", False):
        return info

    version = normalize_tag(
        release["tag_name"]
    )

    info["version"] = version
    info["buildVersion"] = version

    print(
        f"  Version from tag: "
        f"{version} (build {version})"
    )

    return info


def fix_cached_version(old_version, app, release):
    """
    修复已缓存的 Spotube 版本号。
    无须重新下载 IPA。
    """

    version = old_version.copy()

    if app.get("version_from_tag", False):

        tag_version = normalize_tag(
            release["tag_name"]
        )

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

    # 移除 HTML 标签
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

    content = re.sub(
        r"[*_`]",
        "",
        content
    )

    paragraphs = []

    for line in content.splitlines():

        line = line.strip()

        if not line:
            continue

        if line.startswith(
            ("#", ">", "|", "---", "===")
        ):
            continue

        if line.startswith(
            ("- ", "* ", "1. ")
        ):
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

            content = base64.b64decode(
                data["content"]
            ).decode(
                "utf-8",
                errors="replace"
            )

            description = clean_readme(content)

            if description:
                return description

        except Exception:
            continue

    return ""


# ============================================================
# Release 资源选择
#
# 只接受独立 IPA
# 不接受 ZIP
# 不解压 ZIP
# 不创建 IPA 镜像
# ============================================================

def select_asset(release, app):

    assets = release.get("assets", [])
    pattern = app.get("asset_pattern")

    excluded = [
        "trollstore",
        "troll-store",
        "simulator",
        "debug",
    ]

    # 只保留独立 IPA
    candidates = [
        asset
        for asset in assets
        if asset["name"].lower().endswith(".ipa")
        and not any(
            word in asset["name"].lower()
            for word in excluded
        )
    ]

    if not candidates:
        return None

    # 优先匹配指定应用的资源名称
    if pattern:

        matches = [
            asset
            for asset in candidates
            if re.search(
                pattern,
                asset["name"]
            )
        ]

        if matches:

            matches.sort(
                key=lambda x: x["name"].lower()
            )

            return matches[0]

        # 设置了匹配规则但没有匹配资源时跳过
        return None

    return candidates[0]


# ============================================================
# IPA 信息与图标
#
# IPA 仅在内存中处理
# 只将 PNG 图标保存到 icons/ 目录
# 不将 IPA 写入磁盘
# ============================================================

def get_ipa_info(data, app_name):

    with zipfile.ZipFile(
        io.BytesIO(data)
    ) as archive:

        files = archive.namelist()

        plist_files = [
            name
            for name in files
            if re.fullmatch(
                r"Payload/[^/]+\.app/Info\.plist",
                name
            )
        ]

        if not plist_files:

            raise ValueError(
                "IPA 中没有找到 Info.plist"
            )

        plist_path = plist_files[0]

        info = plistlib.loads(
            archive.read(plist_path)
        )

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

        min_os = str(
            info.get(
                "MinimumOSVersion",
                "15.0"
            )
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

            icon_file = (
                ICON_DIR / f"{app_name}.png"
            )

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

            print(
                f"读取旧 source.json 失败: {exc}"
            )

    return {}


# ============================================================
# GitHub Release 应用更新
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
        release
        for release in releases
        if not release.get("draft")
        and not release.get("prerelease")
    ]

    if not releases:

        raise ValueError(
            "没有正式 Release"
        )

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

        asset = select_asset(
            release,
            app
        )

        if not asset:

            print(
                f"  Skip: {release['tag_name']} "
                f"(no standalone IPA)"
            )

            continue

        download_url = asset["browser_download_url"]
        filename = asset["name"]

        print(
            f"  Release: {release['tag_name']}"
        )

        print(
            f"  Asset: {filename}"
        )

        # ====================================================
        # 已缓存的版本直接复用
        # 不重新下载 IPA
        # ====================================================

        if download_url in old_by_url:

            old_version = fix_cached_version(
                old_by_url[download_url],
                app,
                release
            )

            versions.append(old_version)

            print("  Reusing cached version")

            continue

        try:

            # ================================================
            # 新版本仅下载到内存
            # 不保存 IPA
            # 不创建镜像
            # ================================================

            data = request_bytes(download_url)

            # 读取 IPA 信息与图标
            info = get_ipa_info(
                data,
                name
            )

            # Spotube 使用 Release Tag
            info = apply_tag_version(
                info,
                app,
                release
            )

            if not latest_info:
                latest_info = info

            # 直接使用上游 Release 下载地址
            version = {
                "version": info["version"],
                "buildVersion": info["buildVersion"],
                "date": release["published_at"],
                "downloadURL": download_url,
                "size": len(data),
                "minOSVersion": info["minOSVersion"],
                "sha256": hashlib.sha256(
                    data
                ).hexdigest(),
                "localizedDescription": (
                    release.get("body")
                    or f"{name} {release['tag_name']}"
                )[:3000],
            }

            versions.append(version)

            print(
                f"  Version: {version['version']} "
                f"(build {version['buildVersion']})"
            )

            print(
                f"  Download URL: {download_url}"
            )

            # 释放内存中的 IPA
            del data

        except Exception as exc:

            print(
                f"  Release failed: {exc}"
            )

            continue

    if not versions:

        raise ValueError(
            "没有可用的 IPA 版本"
        )

    # ========================================================
    # 从已有应用恢复元数据
    # ========================================================

    if latest_info:

        bundle_id = latest_info["bundleIdentifier"]

    elif old_app:

        bundle_id = old_app["bundleIdentifier"]

    else:

        raise ValueError(
            "无法获取 Bundle ID"
        )

    # ========================================================
    # README 简介
    # ========================================================

    english = get_readme(repo)

    chinese = get_readme(
        repo,
        chinese=True
    )

    description = (
        chinese
        or english
        or app["subtitle"]
    )

    if english and chinese:

        description = (
            f"{chinese}\n\n{english}"
        )

    # ========================================================
    # 应用图标
    # ========================================================

    icon_path = ICON_DIR / f"{name}.png"

    if icon_path.exists():

        icon_url = (
            f"{RAW_BASE}/icons/{name}.png"
        )

    elif old_app:

        icon_url = old_app.get(
            "iconURL",
            ""
        )

    else:

        icon_url = ""

    # ========================================================
    # 生成应用信息
    # ========================================================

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
    print("  IPA mirror: disabled")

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

    # ========================================================
    # 生成 source.json
    # ========================================================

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
        "iconURL": old_source.get(
            "iconURL",
            ""
        ),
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
    print("IPA mirror: disabled")
    print("========================================")


if __name__ == "__main__":
    main()
