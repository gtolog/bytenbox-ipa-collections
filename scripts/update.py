import os
import re
import json
import html
import time
import hashlib
import plistlib
import zipfile
import tempfile
import urllib.request
import urllib.error

from pathlib import Path

# ==========================
# 基础配置
# ==========================

TOKEN = os.environ.get("GITHUB_TOKEN", "")

REPO = os.environ.get(
    "SOURCE_REPO",
    "gtolog/bytenbox-ipa-collections"
)

BRANCH = os.environ.get("SOURCE_BRANCH", "main")

RAW_BASE = (
    f"https://raw.githubusercontent.com/{REPO}/{BRANCH}"
)

SOURCE_FILE = Path("source.json")
ICON_DIR = Path("icons")

ICON_DIR.mkdir(exist_ok=True)

MAX_VERSIONS = 10

# ==========================
# 应用配置
# ==========================

APPS = [
    {
        "name": "GestaltX",
        "repo": "huami1314/GestaltX",
        "developerName": "huamidev",
        "category": "utilities",
        "tintColor": "5856D6",
        "readme_en": ["README.md"],
        "readme_zh": ["README_ZH-CN.md"],
        "asset_pattern": r"(?i)^.*\.ipa$",
    },
    {
        "name": "Facet",
        "repo": "huami1314/Facet",
        "developerName": "huamidev",
        "category": "utilities",
        "tintColor": "007AFF",
        "readme_en": ["README.md"],
        "readme_zh": ["README_ZH-CN.md"],
        "asset_pattern": r"(?i)^.*\.ipa$",
    },
    {
        "name": "MusicFree",
        "repo": "zhuguibiao/MusicFree-ios",
        "developerName": "zhuguibiao",
        "category": "music",
        "tintColor": "FF6B35",
        "readme_en": [
            "readme-en.md",
            "README.md"
        ],
        "readme_zh": [
            "readme.md",
            "README_ZH-CN.md"
        ],
        "asset_pattern": r"(?i)^.*\.ipa$",
    },
]

# ==========================
# HTTP 请求与重试
# ==========================

def request(url, github_api=False):
    headers = {
        "User-Agent": "BytenBox-IPA-Collections"
    }

    if github_api:
        headers["Accept"] = "application/vnd.github+json"

        if TOKEN:
            headers["Authorization"] = f"Bearer {TOKEN}"

    for attempt in range(4):
        try:
            req = urllib.request.Request(
                url,
                headers=headers
            )

            return urllib.request.urlopen(
                req,
                timeout=120
            )

        except (urllib.error.URLError, TimeoutError) as error:
            if isinstance(error, urllib.error.HTTPError):
                if error.code not in (
                    429, 500, 502, 503, 504
                ):
                    raise

            if attempt == 3:
                raise

            delay = 2 ** (attempt + 1)

            print(
                f"Request failed: {error}; "
                f"retry in {delay}s"
            )

            time.sleep(delay)


def github_api(path):
    url = f"https://api.github.com/{path}"

    with request(url, github_api=True) as response:
        return json.load(response)


# ==========================
# 获取 README
# ==========================

def get_readme(repo, branch, filenames):
    for filename in filenames:
        url = (
            f"https://raw.githubusercontent.com/"
            f"{repo}/{branch}/{filename}"
        )

        try:
            with request(url) as response:
                return response.read().decode(
                    "utf-8-sig"
                )

        except urllib.error.HTTPError as error:
            if error.code == 404:
                continue
            raise

    return ""


# ==========================
# 清理 README 格式
# ==========================

def clean_markdown(text):
    # 删除 HTML 注释
    text = re.sub(
        r"<!--.*?-->",
        "",
        text,
        flags=re.S
    )

    # 删除 Markdown 链接形式的图片
    text = re.sub(
        r"\[!\[[^\]]*\]\([^)]*\)\]\([^)]*\)",
        "",
        text
    )

    # 删除普通 Markdown 图片
    text = re.sub(
        r"!\[[^\]]*\]\([^)]*\)",
        "",
        text
    )

    # 删除 HTML 图片
    text = re.sub(
        r"<img\b[^>]*>",
        "",
        text,
        flags=re.I
    )

    # 保留 HTML 链接文字
    text = re.sub(
        r"<a\b[^>]*>(.*?)</a>",
        r"\1",
        text,
        flags=re.I | re.S
    )

    # 删除 HTML 标签
    text = re.sub(r"<[^>]+>", "", text)

    # Markdown 链接保留文字
    text = re.sub(
        r"\[([^\]]+)\]\([^)]*\)",
        r"\1",
        text
    )

    text = html.unescape(text)

    # 清理 Markdown 加粗和代码标记
    text = text.replace("**", "")
    text = text.replace("__", "")
    text = text.replace("`", "")

    return text.strip()


# ==========================
# 提取应用简介
# ==========================

def extract_description(readme):
    if not readme:
        return ""

    # 仅提取第一个二级标题之前的内容
    intro = re.split(
        r"(?m)^#{2,6}\s+",
        readme,
        maxsplit=1
    )[0]

    # 删除一级标题
    intro = re.sub(
        r"(?m)^#\s+.*$",
        "",
        intro
    )

    # 删除 HTML 一级标题
    intro = re.sub(
        r"<h1\b[^>]*>.*?</h1>",
        "",
        intro,
        flags=re.I | re.S
    )

    intro = clean_markdown(intro)

    lines = []

    for line in intro.splitlines():
        line = line.strip()

        if not line:
            continue

        # 删除语言切换行
        if re.fullmatch(
            r"(?:English|简体中文|繁體中文|日本語|"
            r"한국어|Türkçe|Español|[\s·|/])+",
            line,
            flags=re.I
        ):
            continue

        # 删除徽章残留及纯符号
        if not re.search(r"[\w\u4e00-\u9fff]", line):
            continue

        lines.append(line)

    description = "\n".join(lines).strip()

    return description[:2000]


def get_descriptions(config, branch):
    repo = config["repo"]

    en = extract_description(
        get_readme(
            repo,
            branch,
            config["readme_en"]
        )
    )

    zh = extract_description(
        get_readme(
            repo,
            branch,
            config["readme_zh"]
        )
    )

    return {
        "en": en or zh or config["name"],
        "zh": zh or en or config["name"]
    }


# ==========================
# 获取最新正式版 Release
# ==========================

def get_latest_release(repo):
    return github_api(
        f"repos/{repo}/releases/latest"
    )


# ==========================
# 匹配 IPA
# ==========================

def find_ipa(release, config):
    pattern = config["asset_pattern"]

    assets = [
        asset
        for asset in release.get("assets", [])
        if re.fullmatch(pattern, asset["name"])
    ]

    # 排除旧版、调试版、模拟器版本
    assets = [
        asset
        for asset in assets
        if not re.search(
            r"(?i)(?:^|[-_.])"
            r"(?:old|debug|simulator|ipad)"
            r"(?:[-_.]|$)",
            asset["name"]
        )
    ]

    if not assets:
        raise RuntimeError(
            f"No matching IPA: {config['name']}"
        )

    # MusicFree 优先选择 iOS 主安装包
    if config["name"] == "MusicFree":
        preferred = [
            asset for asset in assets
            if re.search(
                r"(?i)(?:^|[-_.])ios(?:[-_.]|$)",
                asset["name"]
            )
        ]

        if preferred:
            assets = preferred

    if len(assets) != 1:
        names = ", ".join(
            asset["name"] for asset in assets
        )

        raise RuntimeError(
            f"Multiple matching IPA files: {names}"
        )

    return assets[0]


# ==========================
# 下载 IPA 和计算 SHA256
# ==========================

def download_ipa(url, destination):
    sha256 = hashlib.sha256()
    size = 0

    with request(url) as response:
        with open(destination, "wb") as output:
            while True:
                chunk = response.read(1024 * 1024)

                if not chunk:
                    break

                output.write(chunk)
                sha256.update(chunk)
                size += len(chunk)

    return sha256.hexdigest(), size


# ==========================
# 解析 IPA
# ==========================

def read_ipa_info(ipa_path, app_name):
    with zipfile.ZipFile(ipa_path) as ipa:
        plist_files = [
            name for name in ipa.namelist()
            if re.fullmatch(
                r"Payload/[^/]+\.app/Info\.plist",
                name
            )
        ]

        if not plist_files:
            raise RuntimeError(
                "Main app Info.plist not found"
            )

        plist_path = plist_files[0]
        app_dir = plist_path.rsplit("/", 1)[0]

        info = plistlib.loads(
            ipa.read(plist_path)
        )

        bundle_id = info["CFBundleIdentifier"]

        version = str(
            info.get(
                "CFBundleShortVersionString",
                info.get("CFBundleVersion", "1.0")
            )
        )

        # ==========================
        # 提取应用图标
        # ==========================

        candidates = []

        for key in (
            "CFBundleIcons",
            "CFBundleIcons~ipad"
        ):
            primary = info.get(
                key, {}
            ).get("CFBundlePrimaryIcon", {})

            candidates.extend(
                primary.get("CFBundleIconFiles", [])
            )

        candidates.extend(
            info.get("CFBundleIconFiles", [])
        )

        candidates.append("AppIcon")

        matches = []

        for path in ipa.namelist():
            if not path.startswith(app_dir + "/"):
                continue

            if path.count("/") != 2:
                continue

            if not path.lower().endswith(".png"):
                continue

            filename = Path(path).stem.lower()

            if any(
                filename.startswith(
                    Path(candidate).stem.lower()
                )
                for candidate in candidates
            ):
                matches.append(path)

        if matches:
            best = max(
                matches,
                key=lambda path: ipa.getinfo(path).file_size
            )

            icon_path = ICON_DIR / f"{app_name}.png"

            icon_path.write_bytes(
                ipa.read(best)
            )

            print(f"Icon extracted: {icon_path}")

    return bundle_id, version


# ==========================
# 读取已有订阅源
# ==========================

def load_existing():
    if SOURCE_FILE.exists():
        return json.loads(
            SOURCE_FILE.read_text(encoding="utf-8")
        )

    return {"apps": []}


# ==========================
# 更新单个应用
# ==========================

def update_app(config, old_apps):
    name = config["name"]
    repo = config["repo"]

    print(f"\nChecking {name}...")

    release = get_latest_release(repo)

    asset = find_ipa(release, config)

    download_url = asset["browser_download_url"]
    published_at = release["published_at"]
    tag = release["tag_name"]

    print(f"Release: {tag}")
    print(f"IPA: {asset['name']}")

    # 自动获取默认分支
    repo_info = github_api(f"repos/{repo}")
    default_branch = repo_info["default_branch"]

    # 每次运行都更新 README 描述
    descriptions = get_descriptions(
        config,
        default_branch
    )

    old_app = old_apps.get(name, {})
    old_versions = old_app.get("versions", [])

    versions = old_versions
    bundle_id = old_app.get("bundleIdentifier", "")

    need_download = True

    digest = asset.get("digest") or ""
    remote_sha256 = ""

    if digest.startswith("sha256:"):
        remote_sha256 = digest.split(":", 1)[1]

    # 检查 IPA 是否变化
    if old_versions:
        latest = old_versions[0]

        same_asset = (
            latest.get("downloadURL") == download_url
            and latest.get("size") == asset["size"]
            and latest.get("date") == published_at
        )

        if remote_sha256:
            same_asset = (
                same_asset
                and latest.get("sha256") == remote_sha256
            )

        if same_asset:
            need_download = False

    # ==========================
    # 下载并解析新版本
    # ==========================

    if need_download:
        with tempfile.TemporaryDirectory() as temp:
            ipa_path = Path(temp) / asset["name"]

            sha256, size = download_ipa(
                download_url,
                ipa_path
            )

            if size != asset["size"]:
                raise RuntimeError("IPA size mismatch")

            if remote_sha256 and sha256 != remote_sha256:
                raise RuntimeError("IPA SHA256 mismatch")

            bundle_id, version = read_ipa_info(
                ipa_path,
                name
            )

        print(f"Bundle ID: {bundle_id}")
        print(f"Version: {version}")
        print(f"SHA256: {sha256}")

        new_version = {
            "version": version,
            "date": published_at,
            "localizedDescription": (
                release.get("body")
                or f"Release {tag}"
            ),
            "downloadURL": download_url,
            "size": size,
            "sha256": sha256,
        }

        versions = [new_version]

        for item in old_versions:
            if item.get("version") != version:
                versions.append(item)

        versions = versions[:MAX_VERSIONS]

    else:
        print(f"{name}: IPA unchanged")

    if not bundle_id:
        raise RuntimeError("Missing bundle identifier")

    # ==========================
    # 构建应用信息
    # ==========================

    subtitle = descriptions["zh"].split("\n")[0]

    if len(subtitle) > 60:
        subtitle = subtitle[:60] + "…"

    app = {
        "name": name,
        "bundleIdentifier": bundle_id,
        "developerName": config["developerName"],
        "subtitle": subtitle,
        "localizedDescription": descriptions["zh"],
        "category": config["category"],
        "tintColor": config["tintColor"],
        "versions": versions,
        "appPermissions": {
            "entitlements": [],
            "privacy": {}
        }
    }

    icon_path = ICON_DIR / f"{name}.png"

    if icon_path.exists():
        app["iconURL"] = (
            f"{RAW_BASE}/icons/{name}.png"
        )

    print(f"{name}: metadata updated")

    return app


# ==========================
# 主程序
# ==========================

def main():
    existing = load_existing()

    old_apps = {
        app["name"]: app
        for app in existing.get("apps", [])
    }

    apps = []
    failed = []

    for config in APPS:
        try:
            app = update_app(config, old_apps)
            apps.append(app)

        except Exception as error:
            name = config["name"]

            print(f"ERROR: {name}: {error}")
            failed.append(name)

    # 任一应用失败时，不覆盖旧订阅源
    if failed:
        raise RuntimeError(
            "Update failed; keeping existing source: "
            + ", ".join(failed)
        )

    source = {
        "name": "BytenBox",
        "identifier": (
            "com.github.gtolog.bytenbox.ipa.collections"
        ),
        "subtitle": "BytenBox for BariStore",
        "description": (
            "Personal IPA collections for BariStore."
        ),
        "website": f"https://github.com/{REPO}",
        "tintColor": "5856D6",
        "featuredApps": [
            app["bundleIdentifier"]
            for app in apps
        ],
        "apps": apps,
        "news": [],
    }

    content = json.dumps(
        source,
        ensure_ascii=False,
        indent=2
    ) + "\n"

    if (
        SOURCE_FILE.exists()
        and SOURCE_FILE.read_text(
            encoding="utf-8"
        ) == content
    ):
        print("\nSource unchanged.")
        return

    SOURCE_FILE.write_text(
        content,
        encoding="utf-8"
    )

    print("\nSource generated successfully.")


if __name__ == "__main__":
    main()
