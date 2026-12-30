import os
import json
import hashlib
import plistlib
import zipfile
import tempfile
import urllib.request
import urllib.error
from pathlib import Path
from datetime import datetime

# ==========================
# 基础配置
# ==========================

TOKEN = os.environ.get("GITHUB_TOKEN", "")
REPO = os.environ.get("SOURCE_REPO", "gtolog/bytenbox-ipa-collections")
BRANCH = os.environ.get("SOURCE_BRANCH", "main")

RAW_BASE = (
    f"https://raw.githubusercontent.com/{REPO}/{BRANCH}"
)

SOURCE_FILE = Path("source.json")
ICON_DIR = Path("icons")

ICON_DIR.mkdir(exist_ok=True)

MAX_VERSIONS = 10

APPS = [
    {
        "name": "GestaltX",
        "repo": "huami1314/GestaltX",
        "developerName": "huamidev",
        "subtitle": "MobileGestalt 编辑工具",
        "description": (
            "GestaltX 是一款 MobileGestalt 编辑工具，"
            "支持设备信息及系统相关配置的个性化修改。"
        ),
        "category": "utilities",
        "tintColor": "5856D6",
    },
    {
        "name": "Facet",
        "repo": "huami1314/Facet",
        "developerName": "huamidev",
        "subtitle": "iOS 系统个性化工具",
        "description": (
            "Facet 是一款 iOS 系统个性化工具，"
            "提供多种系统外观和界面定制功能。"
        ),
        "category": "utilities",
        "tintColor": "007AFF",
    },
]


# ==========================
# HTTP 请求
# ==========================

def request(url, github_api=False):
    headers = {
        "User-Agent": "BariStore-Source-Updater",
    }

    if github_api:
        headers["Accept"] = "application/vnd.github+json"

        if TOKEN:
            headers["Authorization"] = f"Bearer {TOKEN}"

    req = urllib.request.Request(url, headers=headers)

    return urllib.request.urlopen(req, timeout=120)


def get_latest_release(repo):
    url = f"https://api.github.com/repos/{repo}/releases/latest"

    with request(url, github_api=True) as response:
        return json.load(response)


# ==========================
# 查找 IPA 文件
# ==========================

def find_ipa(release):
    assets = [
        asset
        for asset in release.get("assets", [])
        if asset["name"].lower().endswith(".ipa")
    ]

    if not assets:
        raise RuntimeError("Release 中没有找到 IPA 文件")

    if len(assets) > 1:
        names = ", ".join(a["name"] for a in assets)
        raise RuntimeError(
            f"发现多个 IPA，请设置明确的文件匹配规则：{names}"
        )

    return assets[0]


# ==========================
# 下载 IPA 并计算 SHA256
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
# 读取 IPA 内的 Info.plist
# ==========================

def read_ipa_info(ipa_path, app_name):
    with zipfile.ZipFile(ipa_path) as ipa:

        plist_files = [
            name
            for name in ipa.namelist()
            if name.startswith("Payload/")
            and name.endswith(".app/Info.plist")
            and name.count("/") == 2
        ]

        if not plist_files:
            raise RuntimeError("IPA 中未找到主应用 Info.plist")

        plist_path = plist_files[0]
        app_dir = plist_path.rsplit("/", 1)[0]

        info = plistlib.loads(ipa.read(plist_path))

        bundle_id = info["CFBundleIdentifier"]

        version = info.get(
            "CFBundleShortVersionString",
            info.get("CFBundleVersion", "1.0")
        )

        # 尝试提取应用图标
        icon_candidates = []

        for key in ("CFBundleIcons", "CFBundleIcons~ipad"):
            primary = info.get(key, {}).get(
                "CFBundlePrimaryIcon", {}
            )

            icon_candidates.extend(
                primary.get("CFBundleIconFiles", [])
            )

        icon_candidates.extend(
            info.get("CFBundleIconFiles", [])
        )

        icon_candidates.append("AppIcon")

        png_files = [
            name
            for name in ipa.namelist()
            if name.startswith(app_dir + "/")
            and name.count("/") == 2
            and name.lower().endswith(".png")
        ]

        matches = []

        for path in png_files:
            filename = Path(path).stem.lower()

            if any(
                filename.startswith(
                    Path(candidate).stem.lower()
                )
                for candidate in icon_candidates
            ):
                matches.append(path)

        if matches:
            # 优先选择文件体积较大的图标
            best = max(
                matches,
                key=lambda path: ipa.getinfo(path).file_size
            )

            icon_path = ICON_DIR / f"{app_name}.png"
            icon_path.write_bytes(ipa.read(best))

            print(f"Icon extracted: {icon_path}")

        return bundle_id, str(version)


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
# 处理单个应用
# ==========================

def update_app(config, old_apps):
    name = config["name"]
    repo = config["repo"]

    print(f"\nChecking {name}...")

    release = get_latest_release(repo)
    asset = find_ipa(release)

    download_url = asset["browser_download_url"]
    published_at = release["published_at"]
    tag = release["tag_name"]

    print(f"Release: {tag}")
    print(f"IPA: {asset['name']}")

    old_app = old_apps.get(name, {})
    old_versions = old_app.get("versions", [])

    # 已有相同版本时避免重复下载
    if old_versions:
        latest = old_versions[0]

        if (
            latest.get("downloadURL") == download_url
            and latest.get("date") == published_at
            and latest.get("size") == asset["size"]
        ):
            print(f"{name}: already up to date")
            return old_app

    with tempfile.TemporaryDirectory() as temp:
        ipa_path = Path(temp) / asset["name"]

        sha256, size = download_ipa(
            download_url, ipa_path
        )

        bundle_id, version = read_ipa_info(
            ipa_path, name
        )

    print(f"Bundle ID: {bundle_id}")
    print(f"Version: {version}")
    print(f"SHA256: {sha256}")

    new_version = {
        "version": version,
        "date": published_at,
        "localizedDescription": (
            release.get("body") or f"Release {tag}"
        ),
        "downloadURL": download_url,
        "size": size,
        "sha256": sha256,
    }

    # 保留历史版本，避免重复
    versions = [new_version]

    for item in old_versions:
        if item.get("version") != version:
            versions.append(item)

    versions = versions[:MAX_VERSIONS]

    app = {
        "name": name,
        "bundleIdentifier": bundle_id,
        "developerName": config["developerName"],
        "subtitle": config["subtitle"],
        "localizedDescription": config["description"],
        "category": config["category"],
        "tintColor": config["tintColor"],
        "versions": versions,
        "appPermissions": {
            "entitlements": [],
            "privacy": {},
        },
    }

    icon_path = ICON_DIR / f"{name}.png"

    if icon_path.exists():
        app["iconURL"] = (
            f"{RAW_BASE}/icons/{name}.png"
        )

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

            # 请求失败时保留旧版本
            if name in old_apps:
                apps.append(old_apps[name])

    # 任一应用失败时，不覆盖现有订阅源
    if failed:
        raise RuntimeError(
            "更新失败，保留原订阅源："
            + ", ".join(failed)
        )

    source = {
        "name": "BytenBox",
        "identifier": "com.github.gtolog.bytenbox.ipa.collections",
        "subtitle": "BytenBox for BariStore",
        "description": (
            "GestaltX and Facet official releases "
            "for BariStore."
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
        and SOURCE_FILE.read_text(encoding="utf-8") == content
    ):
        print("\nSource unchanged.")
        return

    SOURCE_FILE.write_text(
        content,
        encoding="utf-8"
    )

    print("\nsource.json generated successfully.")


if __name__ == "__main__":
    main()
