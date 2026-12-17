"""
무신사 1회 로그인 세션 저장 스크립트 (지그재그와 동일한 storage_state.json 방식)

- Git 레포 바깥(~/.secrets/price-tracker/musinsa_state.json)에 세션만 저장하므로
  아이디/비밀번호 평문을 저장하지 않으며 Git에 절대 올라가지 않습니다.
- --upload-pi 옵션을 붙이면 저장 직후 라즈베리파이(~/.secrets/price-tracker/)로 자동 복사합니다.

사용법:
  python crawler/musinsa_login.py --upload-pi
"""

import argparse
import os
import subprocess
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

DEFAULT_STATE_PATH = Path.home() / ".secrets" / "price-tracker" / "musinsa_state.json"
WINDOWS_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/160.0.0.0 Safari/537.36"
)


def main():
    parser = argparse.ArgumentParser(description="무신사 로그인 세션(storage_state.json) 생성")
    parser.add_argument("--output", default=str(DEFAULT_STATE_PATH), help="세션 저장 경로 (레포 바깥 권장)")
    parser.add_argument("--upload-pi", action="store_true", help="저장 후 ssh RaspberryPi로 자동 복사")
    parser.add_argument("--pi-host", default="RaspberryPi", help="SSH 호스트명 (기본: RaspberryPi)")
    parser.add_argument(
        "--wait-login",
        action="store_true",
        help="터미널 Enter 대신 로그인 완료(리다이렉트/세션 생성)를 자동 감지해 저장",
    )
    args = parser.parse_args()

    out_path = Path(args.output).expanduser().resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)

    os.environ.setdefault("PLAYWRIGHT_BROWSERS_PATH", "0")
    print("브라우저가 열리면 무신사에 로그인해 주세요.")

    with sync_playwright() as p:
        browser = p.chromium.launch(
            headless=False,
            args=["--disable-blink-features=AutomationControlled"],
        )
        context = browser.new_context(
            user_agent=WINDOWS_USER_AGENT,
            locale="ko-KR",
            timezone_id="Asia/Seoul",
            viewport={"width": 1920, "height": 1080},
        )
        page = context.new_page()
        try:
            from playwright_stealth import Stealth

            Stealth(
                navigator_languages_override=("ko-KR", "ko", "en-US", "en")
            ).apply_stealth_sync(page)
        except ImportError:
            pass
        page.goto("https://www.musinsa.com/auth/login", wait_until="domcontentloaded")

        if args.wait_login:
            print("로그인 완료를 기다리는 중입니다 (최대 5분)...")
            deadline = time.time() + 300
            logged_in = False
            while time.time() < deadline:
                try:
                    cur_url = page.url.lower()
                    cookie_names = {
                        c.get("name")
                        for c in context.cookies()
                        if "musinsa.com" in (c.get("domain") or "") and str(c.get("value") or "").strip()
                    }
                    has_auth_cookie = bool({"app_atk", "myAInfo"} & cookie_names)
                    url_logged_in = (
                        "musinsa.com" in cur_url
                        and "/login" not in cur_url
                        and "/auth" not in cur_url
                        and "member.one.musinsa.com" not in cur_url
                    )
                    if has_auth_cookie or url_logged_in:
                        # Confirm login cookies exist after redirect settles
                        page.wait_for_timeout(2500)
                        logged_in = True
                        break
                except Exception:
                    break
                time.sleep(1)
            if not logged_in:
                browser.close()
                raise RuntimeError("로그인 완료를 감지하지 못했습니다 (시간 초과 또는 창 닫힘).")
        else:
            print("로그인 완료 후 메인 화면이 보이면 터미널에서 [Enter]를 눌러주세요.\n")
            input(">> 무신사 로그인을 완료한 뒤 Enter 키를 누르세요... ")

        context.storage_state(path=str(out_path))
        browser.close()

    try:
        os.chmod(out_path, 0o600)
    except OSError:
        pass

    print(f"\n✅ 무신사 세션이 저장되었습니다: {out_path}")

    if args.upload_pi:
        print(f"\n라즈베리파이({args.pi_host})로 세션 파일을 복사합니다...")
        subprocess.run(
            ["ssh", "-o", "BatchMode=yes", args.pi_host, "mkdir -p ~/.secrets/price-tracker && chmod 700 ~/.secrets/price-tracker"],
            check=True,
        )
        subprocess.run(
            ["scp", "-o", "BatchMode=yes", str(out_path), f"{args.pi_host}:~/.secrets/price-tracker/musinsa_state.json"],
            check=True,
        )
        subprocess.run(
            ["ssh", "-o", "BatchMode=yes", args.pi_host, "chmod 600 ~/.secrets/price-tracker/musinsa_state.json"],
            check=True,
        )
        print("✅ 라즈베리파이 복사 및 권한(600) 설정 완료!")


if __name__ == "__main__":
    main()
