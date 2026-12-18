import os
import shutil
import subprocess
import tempfile
import urllib.parse

CANDIDATES = ("chromium", "chromium-browser", "google-chrome", "google-chrome-stable", "chrome")
MAX_DOM = 6 * 1024 * 1024


def find_browser():
    override = os.environ.get("PLUNDR_BROWSER")
    if override and shutil.which(override):
        return shutil.which(override)
    for name in CANDIDATES:
        path = shutil.which(name)
        if path:
            return path
    return None


def render(url, timeout=45, browser=None):
    browser = browser or find_browser()
    if not browser:
        raise OSError("no browser installed")
    if urllib.parse.urlparse(url).scheme not in ("http", "https"):
        raise ValueError("only http and https pages can be rendered")
    with tempfile.TemporaryDirectory(prefix="plundr-render-") as profile:
        cmd = [browser, "--headless", "--disable-gpu", "--no-sandbox", "--hide-scrollbars", "--mute-audio", "--no-first-run", "--disable-extensions", "--user-data-dir=" + profile, "--virtual-time-budget=9000", "--dump-dom", url]
        try:
            done = subprocess.run(cmd, capture_output=True, timeout=timeout, stdin=subprocess.DEVNULL)
        except subprocess.TimeoutExpired:
            raise OSError("the browser took too long")
    if done.returncode != 0 or not done.stdout.strip():
        raise OSError("the browser could not load the page")
    return done.stdout[:MAX_DOM].decode("utf-8", "replace")


def fetcher(browser=None):
    browser = browser or find_browser()

    def fetch(url, referer=None):
        return url, render(url, browser=browser)

    return fetch
