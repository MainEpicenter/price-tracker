import os
import sys
from collections.abc import Iterator
from contextlib import contextmanager

from playwright.sync_api import Page, sync_playwright

WINDOWS_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/160.0.0.0 Safari/537.36"
)


@contextmanager
def open_product_page(storage_state: str | None = None) -> Iterator[Page]:
    os.environ.setdefault("PLAYWRIGHT_BROWSERS_PATH", "0")
    headless = sys.platform.startswith("linux") and not os.environ.get("DISPLAY")

    with sync_playwright() as playwright:
        launch_kwargs = {"headless": headless}
        if headless:
            # Use full Chromium binary instead of chromium_headless_shell (fixes Zigzag blank page on ARM64 Linux)
            launch_kwargs["channel"] = "chromium"
        browser = playwright.chromium.launch(**launch_kwargs)
        try:
            ctx_kwargs = {"user_agent": WINDOWS_USER_AGENT}
            if storage_state and os.path.exists(storage_state):
                ctx_kwargs["storage_state"] = storage_state
            context = browser.new_context(**ctx_kwargs)
            page = context.new_page()
            page.set_default_timeout(30_000)
            yield page
        finally:
            browser.close()
