import os
import random
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Optional

import playwright as _playwright_pkg
from playwright.sync_api import Browser, Page, sync_playwright

WINDOWS_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/160.0.0.0 Safari/537.36"
)

USER_AGENTS = [
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/149.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/158.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/155.0.0.0 Safari/537.36",
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/158.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/145.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/158.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/159.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/133.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/133.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/137.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/154.0.0.0 Safari/537.36",
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/159.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/159.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/151.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/145.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/149.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/155.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/157.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/152.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/157.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/141.0.0.0 Safari/537.36",
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/148.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/142.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/150.0.0.0 Safari/537.36",
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/156.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/146.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/153.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/144.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/156.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/156.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/148.0.0.0 Safari/537.36",
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/157.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/150.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/146.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/132.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/154.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/147.0.0.0 Safari/537.36",
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/152.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/147.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/138.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/136.0.0.0 Safari/537.36",
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/145.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/143.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/135.0.0.0 Safari/537.36",
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/155.0.0.0 Safari/537.36",
]

_SHARED_BROWSER: Optional[Browser] = None

# Chromium C++ network-layer ad/telemetry host blocking (zero Playwright IPC overhead)
LOW_RESOURCE_HOST_RULES = ", ".join(
    f"MAP {host} ~NOTFOUND"
    for host in (
        "www.google-analytics.com",
        "analytics.google.com",
        "www.googletagmanager.com",
        "stats.g.doubleclick.net",
        "googleads.g.doubleclick.net",
        "www.googleadservices.com",
        "connect.facebook.net",
        "www.facebook.com",
        "analytics.twitter.com",
        "static.ads-twitter.com",
        "t.co",
        "static.criteo.net",
        "gum.criteo.com",
        "cdn.taboola.com",
        "trc.taboola.com",
        "static.hotjar.com",
        "script.hotjar.com",
        "ct.pinterest.com",
        "bat.bing.com",
    )
)


def _configure_browsers_path() -> None:
    """Use package-local browsers ('0') only if installed there; otherwise use Playwright's default cache."""
    if "PLAYWRIGHT_BROWSERS_PATH" in os.environ:
        return
    local_browsers = Path(_playwright_pkg.__file__).resolve().parent / "driver" / "package" / ".local-browsers"
    if local_browsers.is_dir() and any(local_browsers.glob("chromium-*")):
        os.environ["PLAYWRIGHT_BROWSERS_PATH"] = "0"


def _launch_browser(playwright) -> Browser:
    _configure_browsers_path()
    headless = sys.platform.startswith("linux") and not os.environ.get("DISPLAY")
    args = [
        "--disable-blink-features=AutomationControlled",
        "--disable-extensions",
        "--mute-audio",
        f"--host-resolver-rules={LOW_RESOURCE_HOST_RULES}",
        "--blink-settings=imagesEnabled=false",
        "--renderer-process-limit=2",
        "--num-raster-threads=1",
        "--js-flags=--max-old-space-size=256",
        "--disable-background-networking",
        "--disable-sync",
        "--disable-translate",
        "--disable-features=Translate,OptimizationHints,MediaRouter,DialMediaRouteProvider",
    ]
    if sys.platform.startswith("linux"):
        # Critical on Raspberry Pi 4 (4GB RAM / small /dev/shm / avoid SwiftShader CPU spike)
        args.extend(["--disable-dev-shm-usage", "--disable-gpu"])
    launch_kwargs = {
        "headless": headless,
        "args": args,
    }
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

    _configure_browsers_path()
    with sync_playwright() as playwright:
        browser = _launch_browser(playwright)
        _SHARED_BROWSER = browser
        try:
            yield
        finally:
            _SHARED_BROWSER = None
            browser.close()


@contextmanager
def open_product_page(
    storage_state: str | dict | None = None,
    stealth: bool = False,
    rotate_user_agent: bool = False,
) -> Iterator[Page]:
    _configure_browsers_path()
    selected_ua = random.choice(USER_AGENTS) if rotate_user_agent else WINDOWS_USER_AGENT
    if "Macintosh" in selected_ua:
        platform_override = "MacIntel"
    elif "Linux" in selected_ua:
        platform_override = "Linux x86_64"
    else:
        platform_override = "Win32"

    ctx_kwargs = {
        "user_agent": selected_ua,
        "locale": "ko-KR",
        "timezone_id": "Asia/Seoul",
        "viewport": {"width": 1920, "height": 1080},
    }
    if isinstance(storage_state, dict):
        ctx_kwargs["storage_state"] = storage_state
    elif storage_state and os.path.exists(storage_state):
        ctx_kwargs["storage_state"] = storage_state

    def _prepare_page(page: Page) -> Page:
        if stealth:
            from playwright_stealth import Stealth

            Stealth(
                navigator_languages_override=("ko-KR", "ko", "en-US", "en"),
                navigator_platform_override=platform_override,
            ).apply_stealth_sync(page)
        page.set_default_timeout(30_000)
        return page

    if _SHARED_BROWSER is not None and _SHARED_BROWSER.is_connected():
        context = _SHARED_BROWSER.new_context(**ctx_kwargs)
        try:
            page = _prepare_page(context.new_page())
            yield page
        finally:
            try:
                context.close()
            except Exception:
                pass
        return

    with sync_playwright() as playwright:
        browser = _launch_browser(playwright)
        try:
            context = browser.new_context(**ctx_kwargs)
            try:
                page = _prepare_page(context.new_page())
                yield page
            finally:
                try:
                    context.close()
                except Exception:
                    pass
        finally:
            try:
                browser.close()
            except Exception:
                pass
