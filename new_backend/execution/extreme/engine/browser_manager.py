"""Built-in browser binary manager for EXtreme.

Downloads, caches, and launches Chromium, Firefox, and WebKit without
requiring Selenium WebDriver, Playwright, or any third-party automation
library.  The browser is started with ``--remote-debugging-port`` so the
CDP client can connect over WebSocket.

Environment variable overrides:
  EXTREME_BROWSER_CACHE   — root directory for cached browser binaries
  EXTREME_CHROMIUM_PATH   — path to a pre-installed Chromium/Chrome binary
  EXTREME_FIREFOX_PATH    — path to a pre-installed Firefox binary
  EXTREME_WEBKIT_PATH     — path to a pre-installed WebKit/Safari binary
"""

from __future__ import annotations

import hashlib
import io
import json
import os
import platform
import shutil
import signal
import socket
import stat
import subprocess
import sys
import tempfile
import time
import zipfile
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any, Optional
from urllib.request import urlopen, Request


class BrowserType(Enum):
    CHROMIUM = "chromium"
    FIREFOX = "firefox"
    WEBKIT = "webkit"


# ---------------------------------------------------------------------------
# Platform detection
# ---------------------------------------------------------------------------

def _detect_platform() -> str:
    system = platform.system().lower()
    machine = platform.machine().lower()
    if system == "linux":
        return "linux64" if "64" in machine or "x86_64" in machine or "aarch64" in machine else "linux32"
    if system == "darwin":
        return "mac-arm64" if "arm" in machine else "mac-x64"
    if system == "windows":
        return "win64" if "64" in machine else "win32"
    return f"{system}-{machine}"


# ---------------------------------------------------------------------------
# Chrome for Testing (CfT) download URLs
# ---------------------------------------------------------------------------

_CFT_KNOWN_GOOD_URL = "https://googlechromelabs.github.io/chrome-for-testing/known-good-versions-with-downloads.json"
_CFT_LAST_KNOWN_GOOD_URL = "https://googlechromelabs.github.io/chrome-for-testing/last-known-good-versions-with-downloads.json"

_FIREFOX_LATEST_URL = "https://download.mozilla.org/?product=firefox-latest-ssl&os={os}&lang=en-US"

_DEFAULT_CACHE_ROOT = Path.home() / ".extreme" / "browsers"


def _find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _wait_for_port(port: int, timeout: float = 30.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=1.0):
                return True
        except OSError:
            time.sleep(0.25)
    return False


def _read_ws_url_from_port(port: int, timeout: float = 15.0) -> str | None:
    """Read the WebSocket debugger URL from Chrome's /json/version endpoint."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            req = Request(
                f"http://127.0.0.1:{port}/json/version",
                headers={"Accept": "application/json"},
            )
            with urlopen(req, timeout=3) as resp:
                data = json.loads(resp.read().decode())
                ws_url = data.get("webSocketDebuggerUrl")
                if ws_url:
                    return ws_url
        except Exception:
            time.sleep(0.3)
    return None


@dataclass
class BrowserProcess:
    """Handle to a running browser launched by BrowserManager."""

    process: subprocess.Popen
    browser_type: BrowserType
    debug_port: int
    ws_url: str
    binary_path: str
    user_data_dir: str
    pid: int = 0

    def __post_init__(self) -> None:
        self.pid = self.process.pid

    def is_alive(self) -> bool:
        return self.process.poll() is None

    def kill(self) -> None:
        try:
            if sys.platform == "win32":
                self.process.terminate()
            else:
                os.killpg(os.getpgid(self.process.pid), signal.SIGTERM)
        except (OSError, ProcessLookupError):
            pass
        try:
            self.process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            self.process.kill()
        # Clean up temp user data dir
        try:
            if self.user_data_dir and os.path.isdir(self.user_data_dir):
                shutil.rmtree(self.user_data_dir, ignore_errors=True)
        except Exception:
            pass


@dataclass
class BrowserManager:
    """Download, cache, and launch browser binaries for EXtreme.

    Usage::

        mgr = BrowserManager()
        browser = mgr.launch(BrowserType.CHROMIUM, headless=True)
        print(browser.ws_url)   # ws://127.0.0.1:PORT/devtools/browser/...
        browser.kill()
    """

    cache_root: Path = field(default_factory=lambda: Path(
        os.environ.get("EXTREME_BROWSER_CACHE", str(_DEFAULT_CACHE_ROOT))
    ))

    def __post_init__(self) -> None:
        self.cache_root.mkdir(parents=True, exist_ok=True)

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def launch(
        self,
        browser_type: BrowserType = BrowserType.CHROMIUM,
        *,
        headless: bool = True,
        extra_args: list[str] | None = None,
        debug_port: int | None = None,
        timeout: float = 30.0,
    ) -> BrowserProcess:
        """Launch a browser and return a handle with the CDP WebSocket URL."""

        binary = self._resolve_binary(browser_type)
        port = debug_port or _find_free_port()
        user_data_dir = tempfile.mkdtemp(prefix="extreme_profile_")

        args = self._build_args(
            binary, browser_type, port, user_data_dir,
            headless=headless, extra_args=extra_args,
        )

        creation_flags = 0
        preexec_fn = None
        if sys.platform == "win32":
            creation_flags = subprocess.CREATE_NEW_PROCESS_GROUP
        else:
            preexec_fn = os.setsid

        proc = subprocess.Popen(
            args,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            creationflags=creation_flags,
            preexec_fn=preexec_fn,
        )

        # Wait for CDP port to accept connections
        if not _wait_for_port(port, timeout=timeout):
            proc.kill()
            raise RuntimeError(
                f"[EXTREME] Browser did not open CDP port {port} within {timeout}s. "
                f"Binary: {binary}"
            )

        ws_url = _read_ws_url_from_port(port, timeout=10.0)
        if not ws_url:
            proc.kill()
            raise RuntimeError(
                f"[EXTREME] Could not read WebSocket URL from http://127.0.0.1:{port}/json/version"
            )

        print(f"[EXTREME_ENGINE] Launched {browser_type.value} (pid={proc.pid}, port={port})")
        return BrowserProcess(
            process=proc,
            browser_type=browser_type,
            debug_port=port,
            ws_url=ws_url,
            binary_path=str(binary),
            user_data_dir=user_data_dir,
        )

    def ensure_browser(self, browser_type: BrowserType = BrowserType.CHROMIUM) -> Path:
        """Ensure a browser binary is available (download if needed)."""
        return self._resolve_binary(browser_type)

    def available_browsers(self) -> dict[str, dict[str, Any]]:
        """Report which browsers are available and their paths."""
        info: dict[str, dict[str, Any]] = {}
        for bt in BrowserType:
            try:
                path = self._resolve_binary(bt)
                info[bt.value] = {"available": True, "path": str(path)}
            except Exception as exc:
                info[bt.value] = {"available": False, "error": str(exc)}
        return info

    # ------------------------------------------------------------------
    # Binary resolution
    # ------------------------------------------------------------------

    def _resolve_binary(self, browser_type: BrowserType) -> Path:
        """Find or download the browser binary."""

        # 1. Check environment variable overrides
        env_map = {
            BrowserType.CHROMIUM: "EXTREME_CHROMIUM_PATH",
            BrowserType.FIREFOX: "EXTREME_FIREFOX_PATH",
            BrowserType.WEBKIT: "EXTREME_WEBKIT_PATH",
        }
        env_path = os.environ.get(env_map.get(browser_type, ""))
        if env_path and Path(env_path).is_file():
            return Path(env_path)

        # 2. Check system-installed browsers
        system_binary = self._find_system_browser(browser_type)
        if system_binary:
            return system_binary

        # 3. Check cached download
        cached = self._find_cached_binary(browser_type)
        if cached:
            return cached

        # 4. Download
        return self._download_browser(browser_type)

    def _find_system_browser(self, browser_type: BrowserType) -> Path | None:
        """Look for a system-installed browser."""
        candidates: list[str] = []

        if browser_type == BrowserType.CHROMIUM:
            if sys.platform == "win32":
                candidates = [
                    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
                    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
                    shutil.which("chrome") or "",
                    shutil.which("chromium") or "",
                    shutil.which("chromium-browser") or "",
                ]
            elif sys.platform == "darwin":
                candidates = [
                    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
                    "/Applications/Chromium.app/Contents/MacOS/Chromium",
                    shutil.which("google-chrome") or "",
                    shutil.which("chromium") or "",
                ]
            else:
                candidates = [
                    shutil.which("google-chrome") or "",
                    shutil.which("google-chrome-stable") or "",
                    shutil.which("chromium") or "",
                    shutil.which("chromium-browser") or "",
                    "/usr/bin/google-chrome",
                    "/usr/bin/google-chrome-stable",
                    "/usr/bin/chromium",
                    "/usr/bin/chromium-browser",
                    "/snap/bin/chromium",
                ]

        elif browser_type == BrowserType.FIREFOX:
            if sys.platform == "win32":
                candidates = [
                    r"C:\Program Files\Mozilla Firefox\firefox.exe",
                    r"C:\Program Files (x86)\Mozilla Firefox\firefox.exe",
                    shutil.which("firefox") or "",
                ]
            elif sys.platform == "darwin":
                candidates = [
                    "/Applications/Firefox.app/Contents/MacOS/firefox",
                    shutil.which("firefox") or "",
                ]
            else:
                candidates = [
                    shutil.which("firefox") or "",
                    "/usr/bin/firefox",
                    "/snap/bin/firefox",
                ]

        for candidate in candidates:
            if candidate and Path(candidate).is_file():
                return Path(candidate)
        return None

    def _find_cached_binary(self, browser_type: BrowserType) -> Path | None:
        """Look for a previously downloaded browser in the cache."""
        browser_dir = self.cache_root / browser_type.value
        if not browser_dir.exists():
            return None

        # Find the executable inside the cached directory tree
        exe_name = self._executable_name(browser_type)
        for path in browser_dir.rglob(exe_name):
            if path.is_file():
                return path
        return None

    # ------------------------------------------------------------------
    # Download
    # ------------------------------------------------------------------

    def _download_browser(self, browser_type: BrowserType) -> Path:
        """Download a browser binary to the cache directory."""
        if browser_type == BrowserType.CHROMIUM:
            return self._download_chromium()
        elif browser_type == BrowserType.FIREFOX:
            return self._download_firefox()
        else:
            raise RuntimeError(
                f"[EXTREME] Auto-download not yet implemented for {browser_type.value}. "
                f"Set {('EXTREME_WEBKIT_PATH')} to your WebKit binary."
            )

    def _download_chromium(self) -> Path:
        """Download Chromium via Chrome for Testing (CfT)."""
        plat = _detect_platform()
        print(f"[EXTREME_ENGINE] Downloading Chromium for platform: {plat}...")

        try:
            req = Request(_CFT_LAST_KNOWN_GOOD_URL, headers={"Accept": "application/json"})
            with urlopen(req, timeout=30) as resp:
                data = json.loads(resp.read().decode())

            channel = data.get("channels", {}).get("Stable", {})
            version = channel.get("version", "unknown")
            downloads = channel.get("downloads", {}).get("chrome", [])

            # Map our platform string to CfT platform
            cft_platform_map = {
                "linux64": "linux64",
                "mac-x64": "mac-x64",
                "mac-arm64": "mac-arm64",
                "win64": "win64",
                "win32": "win32",
            }
            cft_plat = cft_platform_map.get(plat)
            if not cft_plat:
                raise RuntimeError(f"[EXTREME] Unsupported platform for CfT download: {plat}")

            download_url = None
            for entry in downloads:
                if entry.get("platform") == cft_plat:
                    download_url = entry.get("url")
                    break

            if not download_url:
                raise RuntimeError(f"[EXTREME] No CfT download found for platform: {cft_plat}")

        except Exception as exc:
            raise RuntimeError(f"[EXTREME] Failed to resolve Chromium download URL: {exc}") from exc

        dest_dir = self.cache_root / "chromium" / version
        dest_dir.mkdir(parents=True, exist_ok=True)

        zip_path = dest_dir / "chrome.zip"
        print(f"[EXTREME_ENGINE] Downloading {download_url}...")
        self._download_file(download_url, zip_path)

        print(f"[EXTREME_ENGINE] Extracting to {dest_dir}...")
        with zipfile.ZipFile(zip_path, "r") as zf:
            zf.extractall(dest_dir)
        zip_path.unlink(missing_ok=True)

        # Make binaries executable on POSIX
        if sys.platform != "win32":
            for f in dest_dir.rglob("*"):
                if f.is_file() and not f.suffix:
                    f.chmod(f.stat().st_mode | stat.S_IEXEC | stat.S_IXGRP | stat.S_IXOTH)

        binary = self._find_cached_binary(BrowserType.CHROMIUM)
        if not binary:
            raise RuntimeError(f"[EXTREME] Downloaded Chromium but could not find executable in {dest_dir}")

        print(f"[EXTREME_ENGINE] Chromium {version} ready at {binary}")
        return binary

    def _download_firefox(self) -> Path:
        """Download Firefox for the current platform."""
        plat = _detect_platform()
        print(f"[EXTREME_ENGINE] Firefox auto-download for {plat} not yet implemented.")
        raise RuntimeError(
            "[EXTREME] Firefox auto-download is not yet available. "
            "Please install Firefox and set EXTREME_FIREFOX_PATH."
        )

    def _download_file(self, url: str, dest: Path) -> None:
        req = Request(url, headers={"User-Agent": "EXtreme-Browser-Manager/1.0"})
        with urlopen(req, timeout=120) as resp:
            with open(dest, "wb") as fh:
                shutil.copyfileobj(resp, fh)

    # ------------------------------------------------------------------
    # Launch arguments
    # ------------------------------------------------------------------

    def _build_args(
        self,
        binary: Path,
        browser_type: BrowserType,
        port: int,
        user_data_dir: str,
        *,
        headless: bool,
        extra_args: list[str] | None,
    ) -> list[str]:
        if browser_type in (BrowserType.CHROMIUM,):
            args = [
                str(binary),
                f"--remote-debugging-port={port}",
                "--remote-allow-origins=*",
                f"--user-data-dir={user_data_dir}",
                "--no-first-run",
                "--no-default-browser-check",
                "--disable-background-networking",
                "--disable-background-timer-throttling",
                "--disable-backgrounding-occluded-windows",
                "--disable-breakpad",
                "--disable-component-extensions-with-background-pages",
                "--disable-component-update",
                "--disable-default-apps",
                "--disable-dev-shm-usage",
                "--disable-extensions",
                "--disable-features=TranslateUI",
                "--disable-hang-monitor",
                "--disable-ipc-flooding-protection",
                "--disable-popup-blocking",
                "--disable-prompt-on-repost",
                "--disable-renderer-backgrounding",
                "--disable-sync",
                "--enable-features=NetworkService,NetworkServiceInProcess",
                "--force-color-profile=srgb",
                "--metrics-recording-only",
                "--no-sandbox",
                "--password-store=basic",
                "--use-mock-keychain",
                "--window-size=1920,1080",
                "--disable-gpu",
            ]
            if headless:
                args.append("--headless=new")
            args.append("about:blank")

        elif browser_type == BrowserType.FIREFOX:
            args = [
                str(binary),
                "--remote-debugging-port", str(port),
                "--profile", user_data_dir,
                "--no-remote",
                "--new-instance",
                "--width", "1920",
                "--height", "1080",
            ]
            if headless:
                args.append("--headless")
            args.append("about:blank")

        else:
            args = [str(binary)]
            if headless:
                args.append("--headless")

        if extra_args:
            args.extend(extra_args)

        return args

    def _executable_name(self, browser_type: BrowserType) -> str:
        if browser_type == BrowserType.CHROMIUM:
            if sys.platform == "win32":
                return "chrome.exe"
            if sys.platform == "darwin":
                return "Google Chrome for Testing"
            return "chrome"
        if browser_type == BrowserType.FIREFOX:
            return "firefox.exe" if sys.platform == "win32" else "firefox"
        if browser_type == BrowserType.WEBKIT:
            return "MiniBrowser" if sys.platform != "win32" else "MiniBrowser.exe"
        return "browser"
