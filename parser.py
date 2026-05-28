import os
import re
import requests
from bs4 import BeautifulSoup
from urllib.parse import urljoin, urlparse
import hashlib

from selenium import webdriver
from selenium.webdriver.chrome.service import Service
from webdriver_manager.chrome import ChromeDriverManager


FOLDER = "step7"
os.makedirs(FOLDER, exist_ok=True)

options = webdriver.ChromeOptions()
driver = webdriver.Chrome(service=Service(ChromeDriverManager().install()), options=options)

print("🌐 Браузер открыт.")
print("Перейди на нужную страницу.")
input("Нажми ENTER когда страница полностью загрузится...")

URL = driver.current_url
parsed_main = urlparse(URL)
BASE = parsed_main.scheme + "://" + parsed_main.netloc
html = driver.page_source
driver.quit()

print("📄 Сохраняем страницу:", URL)

soup = BeautifulSoup(html, "html.parser")
session = requests.Session()
session.headers.update({"User-Agent": "Mozilla/5.0"})

downloaded_cache = {}  # url -> local_path


def clean_url(url):
    return url.split("?")[0].split("#")[0]


def url_to_local_path(resource_url):
    """Convert a resource URL to a safe local file path."""
    parsed = urlparse(resource_url)
    path = parsed.path.lstrip("/")

    # If path is empty or ends with '/', treat as index file
    if not path:
        return None
    if path.endswith("/"):
        path = path.rstrip("/") + "/index.html"

    # For external domains, prefix with domain to avoid collisions
    if parsed.netloc and parsed.netloc != parsed_main.netloc:
        path = os.path.join("_ext", parsed.netloc, path)

    local_path = os.path.join(FOLDER, path)

    # Truncate very long paths
    if len(local_path) > 240:
        ext = os.path.splitext(path)[1] or ""
        short = hashlib.md5(resource_url.encode()).hexdigest()
        local_path = os.path.join(FOLDER, "_hashed", short + ext)

    return local_path


def download(resource_url):
    if not resource_url or resource_url.startswith("data:"):
        return None

    resource_url = clean_url(resource_url)

    # Make absolute
    if not resource_url.startswith("http"):
        resource_url = urljoin(BASE, resource_url)

    if resource_url in downloaded_cache:
        return downloaded_cache[resource_url]

    local_path = url_to_local_path(resource_url)
    if not local_path:
        return None

    # Skip if already exists
    if os.path.isfile(local_path):
        downloaded_cache[resource_url] = "/" + os.path.relpath(local_path, FOLDER).replace("\\", "/")
        return downloaded_cache[resource_url]

    try:
        os.makedirs(os.path.dirname(local_path), exist_ok=True)
    except Exception as e:
        print("❌ makedirs error:", local_path, e)
        return None

    # If target path is a directory (edge case), skip
    if os.path.isdir(local_path):
        print("⚠️  Path is a directory, skipping:", local_path)
        return None

    try:
        r = session.get(resource_url, timeout=20)
        if r.status_code == 200:
            with open(local_path, "wb") as f:
                f.write(r.content)

            rel = "/" + os.path.relpath(local_path, FOLDER).replace("\\", "/")
            downloaded_cache[resource_url] = rel

            if local_path.endswith(".css"):
                parse_css(local_path, resource_url)

            return rel
        else:
            print(f"⚠️  HTTP {r.status_code}: {resource_url}")
    except Exception as e:
        print("❌ error:", resource_url, e)

    return None


def parse_css(file_path, css_base_url):
    """Download all url() resources referenced inside a CSS file."""
    try:
        with open(file_path, "r", encoding="utf-8", errors="ignore") as f:
            css = f.read()

        urls = re.findall(r'url\(\s*["\']?(.*?)["\']?\s*\)', css)
        replacements = {}

        for u in urls:
            if not u or u.startswith("data:"):
                continue
            absolute = urljoin(css_base_url, u)
            local = download(absolute)
            if local:
                replacements[u] = local

        if replacements:
            for original, local in replacements.items():
                css = css.replace(f"url({original})", f"url({local})")
                css = css.replace(f'url("{original}")', f'url("{local}")')
                css = css.replace(f"url('{original}')", f"url('{local}')")
            with open(file_path, "w", encoding="utf-8") as f:
                f.write(css)

    except Exception as e:
        print("CSS parse error:", e)


def process_attr(tag, attr):
    val = tag.get(attr)
    if val and not val.startswith("data:"):
        local = download(val)
        if local:
            tag[attr] = local


# ── IMG ──────────────────────────────────────────────────────────────
for tag in soup.find_all("img"):
    process_attr(tag, "src")
    process_attr(tag, "data-src")
    process_attr(tag, "data-lazy-src")

# ── SCRIPT ───────────────────────────────────────────────────────────
for tag in soup.find_all("script"):
    process_attr(tag, "src")

# ── LINK (css, fonts, preload) ────────────────────────────────────────
for tag in soup.find_all("link"):
    process_attr(tag, "href")

# ── INLINE STYLES ────────────────────────────────────────────────────
for tag in soup.find_all(style=True):
    urls = re.findall(r'url\(\s*["\']?(.*?)["\']?\s*\)', tag["style"])
    for u in urls:
        if not u or u.startswith("data:"):
            continue
        local = download(u)
        if local:
            tag["style"] = re.sub(
                r'url\(\s*["\']?' + re.escape(u) + r'["\']?\s*\)',
                f"url({local})",
                tag["style"]
            )

# ── FAVICONS ─────────────────────────────────────────────────────────
for icon in ["/favicon.ico", "/apple-touch-icon.png", "/apple-touch-icon-precomposed.png"]:
    download(urljoin(BASE, icon))

# ── SAVE HTML ────────────────────────────────────────────────────────
out_path = os.path.join(FOLDER, "index.html")
with open(out_path, "w", encoding="utf-8") as f:
    f.write(str(soup))

print()
print("✅ Сайт сохранён в папку:", FOLDER)
print()
print("🚀 Запуск локально:")
print(f"  cd {FOLDER} && python3 -m http.server 8000")
print()
print("Открыть: http://localhost:8000")