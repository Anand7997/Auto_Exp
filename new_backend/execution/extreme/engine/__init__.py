"""EXtreme Native Engine — Direct CDP/BiDi browser communication.

This package gives the EXtreme executor its own independent browser automation
capability without depending on Selenium, Playwright, or Cypress.

Sub-modules:
  browser_manager   — Download, cache, and launch Chromium/Firefox/WebKit binaries
  cdp_client        — Low-level Chrome DevTools Protocol WebSocket client
  dom_service       — querySelector, element resolution, attribute reads
  input_service     — Mouse clicks, keyboard input, drag-and-drop via CDP
  navigation_service— Page.navigate, wait-for-load, history navigation
  screenshot_service— Page.captureScreenshot, full-page and element captures
  network_service   — Fetch/Network domain interception and mocking
  wait_service      — Smart polling, DOM mutation observers, network idle detection
"""

from .browser_manager import BrowserManager, BrowserType
from .cdp_client import CDPClient, CDPSession
from .dom_service import DOMService
from .input_service import InputService
from .navigation_service import NavigationService
from .screenshot_service import ScreenshotService
from .network_service import NetworkService
from .wait_service import WaitService

__all__ = [
    "BrowserManager",
    "BrowserType",
    "CDPClient",
    "CDPSession",
    "DOMService",
    "InputService",
    "NavigationService",
    "ScreenshotService",
    "NetworkService",
    "WaitService",
]
