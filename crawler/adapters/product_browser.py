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
def open_product_page() -> Iterator[Page]:
    os.environ.setdefault("PLAYWRIGHT_BROWSERS_PATH", "0")
    headless = sys.platform.startswith("linux") and not os.environ.get("DISPLAY")

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=headless)
        try:
            context = browser.new_context(user_agent=WINDOWS_USER_AGENT)
            page = context.new_page()
            page.set_default_timeout(15_000)
            yield page
        finally:
            browser.close()
