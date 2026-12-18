import os
import re
import shutil
import subprocess
import tempfile
import urllib.parse
from pathlib import Path

CANDIDATES = ("chromium", "chromium-browser", "google-chrome", "google-chrome-stable", "chrome")
MAX_DOM = 6 * 1024 * 1024
JS_DIR = Path(__file__).resolve().parent / "jsrender"
PRIVATE_NETS = "10.0.0.0/8 172.16.0.0/12 192.168.0.0/16 169.254.0.0/16 127.0.0.0/8 100.64.0.0/10 fc00::/7 fe80::/10 ::1/128"


def find_browser():
    override = os.environ.get("PLUNDR_BROWSER")
    if override and shutil.which(override):
        return shutil.which(override)
    for name in CANDIDATES:
        path = shutil.which(name)
        if path:
            return path
    return None


def find_node():
    return shutil.which("node")


def js_ready():
    return bool(find_node()) and (JS_DIR / "node_modules" / "jsdom").is_dir() and (JS_DIR / "render.js").is_file()


def nameservers():
    try:
        text = Path("/etc/resolv.conf").read_text()
    except OSError:
        return []
    return re.findall(r"^\s*nameserver\s+(\S+)", text, re.M)


def sandbox_prefix(timeout):
    if os.environ.get("PLUNDR_JS_SANDBOX") == "off":
        return []
    run = shutil.which("systemd-run")
    if not run or os.geteuid() != 0:
        raise OSError("no sandbox for page scripts is available, set PLUNDR_JS_SANDBOX=off to run without one")
    props = [
        "ProtectSystem=strict", "ProtectHome=tmpfs", "PrivateTmp=yes", "PrivateDevices=yes", "NoNewPrivileges=yes",
        "CapabilityBoundingSet=", "ProtectKernelTunables=yes", "ProtectKernelModules=yes", "ProtectControlGroups=yes",
        "RestrictAddressFamilies=AF_INET AF_INET6", "RestrictNamespaces=yes", "MemoryMax=768M", "TasksMax=128",
        f"RuntimeMaxSec={int(timeout) + 15}", "IPAddressDeny=" + PRIVATE_NETS,
        f"BindReadOnlyPaths={JS_DIR}", f"BindReadOnlyPaths={Path(find_node()).resolve()}",
    ]
    servers = nameservers()
    if servers:
        props.append("IPAddressAllow=" + " ".join(servers))
    cmd = [run, "--pipe", "--wait", "--quiet", "--collect"]
    for p in props:
        cmd += ["-p", p]
    return cmd


def check_url(url):
    if urllib.parse.urlparse(url).scheme not in ("http", "https"):
        raise ValueError("only http and https pages can be rendered")


def render_js(url, timeout=30):
    check_url(url)
    if not js_ready():
        raise OSError("the script engine is not installed")
    cmd = sandbox_prefix(timeout) + [find_node(), str(JS_DIR / "render.js"), url, str(int(timeout * 1000 - 5000)), "1500"]
    try:
        done = subprocess.run(cmd, capture_output=True, timeout=timeout + 20, stdin=subprocess.DEVNULL, cwd="/")
    except subprocess.TimeoutExpired:
        raise OSError("the script engine took too long")
    if done.returncode != 0 or not done.stdout.strip():
        raise OSError("the script engine could not load the page")
    return done.stdout[:MAX_DOM].decode("utf-8", "replace")


def render_browser(url, timeout=45, browser=None):
    browser = browser or find_browser()
    if not browser:
        raise OSError("no browser installed")
    check_url(url)
    with tempfile.TemporaryDirectory(prefix="plundr-render-") as profile:
        cmd = [browser, "--headless", "--disable-gpu", "--no-sandbox", "--hide-scrollbars", "--mute-audio", "--no-first-run", "--disable-extensions", "--user-data-dir=" + profile, "--virtual-time-budget=9000", "--dump-dom", url]
        try:
            done = subprocess.run(cmd, capture_output=True, timeout=timeout, stdin=subprocess.DEVNULL)
        except subprocess.TimeoutExpired:
            raise OSError("the browser took too long")
    if done.returncode != 0 or not done.stdout.strip():
        raise OSError("the browser could not load the page")
    return done.stdout[:MAX_DOM].decode("utf-8", "replace")


def available():
    return js_ready() or bool(find_browser())


def render(url, timeout=45, browser=None):
    if browser is None and js_ready():
        try:
            return render_js(url, min(timeout, 40))
        except OSError:
            if not find_browser():
                raise
    return render_browser(url, timeout, browser)


def fetcher(browser=None):
    def fetch(url, referer=None):
        return url, render(url, browser=browser)

    return fetch
