import os
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Optional

from playwright.sync_api import Browser, Page, sync_playwright

WINDOWS_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/160.0.0.0 Safari/537.36"
)

_SHARED_BROWSER: Optional[Browser] = None


def _launch_browser(playwright) -> Browser:
    os.environ.setdefault("PLAYWRIGHT_BROWSERS_PATH", "0")
    headless = sys.platform.startswith("linux") and not os.environ.get("DISPLAY")
    launch_kwargs = {"headless": headless}
    if headless:
        # Use full Chromium binary instead of chromium_headless_shell (fixes Zigzag blank page on ARM64 Linux)
        launch_kwargs["channel"] = "chromium"
    return playwright.chromium.launch(**launch_kwargs)


@contextmanager
def browser_session() -> Iterator[None]:
    """Launch one shared Chromium process for the entire batch run to dramatically speed up Raspberry Pi scraping."""
    global _SHARED_BROWSER
    if _SHARED_BROWSER is not None:
        yield
        return

    os.environ.setdefault("PLAYWRIGHT_BROWSERS_PATH", "0")
    with sync_playwright() as playwright:
        browser = _launch_browser(playwright)
        _SHARED_BROWSER = browser
        try:
            yield
        finally:
            _SHARED_BROWSER = None
            browser.close()


@contextmanager
def open_product_page(storage_state: str | None = None) -> Iterator[Page]:
    os.environ.setdefault("PLAYWRIGHT_BROWSERS_PATH", "0")
    ctx_kwargs = {
        "user_agent": WINDOWS_USER_AGENT,
        "locale": "ko-KR",
        "viewport": {"width": 1920, "height": 1080},
    }
    if storage_state and os.path.exists(storage_state):
        ctx_kwargs["storage_state"] = storage_state

    if _SHARED_BROWSER is not None:
        context = _SHARED_BROWSER.new_context(**ctx_kwargs)
        try:
            page = context.new_page()
            page.set_default_timeout(30_000)
            yield page
        finally:
            context.close()
        return

    with sync_playwright() as playwright:
        browser = _launch_browser(playwright)
        try:
            context = browser.new_context(**ctx_kwargs)
            try:
                page = context.new_page()
                page.set_default_timeout(30_000)
                yield page
            finally:
                context.close()
        finally:
            browser.close()
