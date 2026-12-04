"""Register approved Naver Blog reservations using a dedicated local browser profile."""
import argparse
import base64
from datetime import datetime
import json
import os
from pathlib import Path
import re
import time
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener
from zoneinfo import ZoneInfo

from playwright.sync_api import Error as PlaywrightError, sync_playwright

NAVER = "https://blog.naver.com"
SEOUL = ZoneInfo("Asia/Seoul")
TITLE = ".se-documentTitle .se-text-paragraph"
BODY = ".se-component.se-text .se-text-paragraph"
SUCCESS = re.compile(r"예약\s*(?:(?:발행|등록)(?:이)?\s*)?(?:완료되었습니다|되었습니다|됐습니다|완료됐습니다)")


class RunnerError(Exception):
    """A stable status code without page contents or credentials."""


class NoRedirects(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class Studio:
    def __init__(self, url, key):
        parts = urlsplit(url)
        local = parts.scheme == "http" and parts.hostname in {"127.0.0.1", "localhost", "::1"}
        if (not parts.hostname or (parts.scheme != "https" and not local)
                or parts.username or parts.password or parts.query or parts.fragment
                or parts.path not in {"", "/"}):
            raise ValueError("Use the Studio HTTPS origin or a local HTTP origin.")
        if not re.fullmatch(r"nvr_[A-Za-z0-9_-]{32}", key):
            raise ValueError("Enter the runner key from the Naver Blog tab.")
        self.url = url.rstrip("/") + "/api/naver/runner/"
        self.key = key
        self.opener = build_opener(NoRedirects())

    def call(self, path, payload=None):
        request = Request(self.url + path, data=json.dumps(payload or {}).encode(), headers={
            "Content-Type": "application/json", "X-Naver-Runner": self.key,
        })
        with self.opener.open(request, timeout=20) as response:
            return None if response.status == 204 else json.load(response)


def exact_visible(locator):
    visible = locator.filter(visible=True)
    return visible if visible.count() == 1 else None


def normalized(text):
    return " ".join(text.replace("\u200b", "").replace("\xa0", " ").split())


def date_matches(text, expected):
    parts = re.findall(r"\d+", text)
    return len(parts) == 3 and [int(part) for part in parts] == [
        expected.year, expected.month, expected.day,
    ]


def select_date(frame, expected):
    field = exact_visible(frame.locator("input[type=date]"))
    if field and field.is_editable():
        field.fill(expected.date().isoformat())
        return field

    field = field or exact_visible(frame.get_by_role("textbox", name=re.compile("예약 날짜|발행 날짜|날짜")))
    if not field:
        field = exact_visible(frame.locator('input[readonly]').and_(
            frame.locator('input[value*="-"], input[value*="."], input[value*="/"]')))
    if not field:
        raise RunnerError("schedule_unavailable")
    if date_matches(field.input_value(), expected):
        return field
    field.click()
    names = [
        expected.strftime("%Y-%m-%d"),
        f"{expected.year}년 {expected.month}월 {expected.day}일",
        f"{expected.month}월 {expected.day}일",
    ]
    for name in names:
        day = exact_visible(frame.get_by_role("button", name=name, exact=True))
        if day and day.is_enabled():
            day.click()
            if date_matches(field.input_value(), expected):
                return field
    raise RunnerError("schedule_unavailable")


def pick_time(frame, kind, value):
    pattern = re.compile("시간|시$|hour", re.IGNORECASE) if kind == "hour" else re.compile("분|minute", re.IGNORECASE)
    select = exact_visible(frame.get_by_role("combobox", name=pattern))
    if select:
        for option in select.locator("option").all():
            option_value = option.get_attribute("value")
            if option_value is not None and option_value.isdecimal() and int(option_value) == value:
                select.select_option(value=option_value)
                return lambda: int(select.input_value()) == value
    button = exact_visible(frame.get_by_role("button", name=pattern))
    if button:
        button.click()
        choice = exact_visible(frame.get_by_role("option", name=re.compile(rf"^0?{value}\s*(시|분)?$")))
        if choice:
            choice.click()
            return lambda: re.fullmatch(rf"0?{value}\s*(시|분)?", button.inner_text().strip()) is not None
    raise RunnerError("schedule_unavailable")


def prepare_reservation(page, job, origin=NAVER):
    target = datetime.fromisoformat(job["publishAt"]).astimezone(SEOUL)
    if target <= datetime.now(SEOUL):
        raise RunnerError("schedule_unavailable")

    page.goto(origin + "/GoBlogWrite.naver", wait_until="domcontentloaded")
    if urlsplit(page.url).hostname == "nid.naver.com":
        raise RunnerError("login_required")
    page.wait_for_url(re.compile(r"/[^/?]+\?[^#]*Redirect=Write|https://nid\.naver\.com/"))
    current = urlsplit(page.url)
    if current.hostname == "nid.naver.com":
        raise RunnerError("login_required")
    if current.netloc != urlsplit(origin).netloc or current.path.rstrip("/") != "/" + job["blogId"]:
        raise RunnerError("wrong_blog")

    frame = page.frame_locator("iframe#mainFrame")
    title = frame.locator(TITLE).first
    body = frame.locator(BODY).first
    title.wait_for()
    body.wait_for()
    if normalized(title.inner_text()) not in {"", "제목"} or normalized(body.inner_text()) not in {"", "본문"}:
        raise RunnerError("editor_not_empty")
    title.click()
    page.keyboard.insert_text(job["title"])
    body.click()
    page.keyboard.insert_text(job["body"])
    if normalized(title.inner_text()) != normalized(job["title"]):
        raise RunnerError("editor_changed")
    if normalized(" ".join(frame.locator(BODY).all_inner_texts())) != normalized(job["body"]):
        raise RunnerError("editor_changed")

    if job.get("image"):
        try:
            mime = job["imageType"]
            name = "studio-image.png" if mime == "image/png" else "studio-image.jpg"
            with page.expect_file_chooser() as chooser:
                frame.locator("button.se-image-toolbar-button").click()
            chooser.value.set_files({"name": name, "mimeType": mime, "buffer": base64.b64decode(job["image"], validate=True)})
            frame.locator(".se-component.se-image img").first.wait_for(state="visible")
        except (ValueError, PlaywrightError):
            raise RunnerError("image_upload_failed") from None

    frame.locator('button[class*="publish_btn"]').click()
    reserve_option = frame.get_by_text("예약", exact=True).filter(visible=True)
    reserve_option.click()
    try:
        radio = exact_visible(frame.get_by_role("radio", name="예약", exact=True))
        if radio and not radio.is_checked():
            raise RunnerError("schedule_unavailable")
        field = select_date(frame, target)
        minute_precision = frame.locator('input[type="time"]').filter(visible=True)
        if minute_precision.count() == 1 and minute_precision.is_editable():
            minute_precision.fill(target.strftime("%H:%M"))
            time_ok = lambda: minute_precision.input_value() == target.strftime("%H:%M")
        else:
            hour_ok = pick_time(frame, "hour", target.hour)
            minute_ok = pick_time(frame, "minute", target.minute)
            time_ok = lambda: hour_ok() and minute_ok()
        if not field.is_visible() or not date_matches(field.input_value(), target) or not time_ok():
            raise RunnerError("schedule_unavailable")
    except PlaywrightError:
        raise RunnerError("schedule_unavailable") from None
    confirm = frame.locator('button[class*="confirm_btn"]').filter(visible=True)
    confirm.wait_for(state="visible")
    if frame.get_by_text(SUCCESS).or_(page.get_by_text(SUCCESS)).filter(visible=True).count():
        raise RunnerError("editor_changed")
    return frame, confirm


def run_job(studio, page, job, origin=NAVER):
    job_id = job["id"]
    try:
        frame, confirm = prepare_reservation(page, job, origin)
    except RunnerError as error:
        studio.call(f"{job_id}/result", {"outcome": str(error)})
        return str(error)
    except PlaywrightError:
        studio.call(f"{job_id}/result", {"outcome": "editor_changed"})
        return "editor_changed"

    studio.call(f"{job_id}/begin")
    outcome = "confirmation_unverified"
    try:
        confirm.click()
        frame.get_by_text(SUCCESS).or_(page.get_by_text(SUCCESS)).filter(visible=True).first.wait_for(timeout=8000)
        outcome = "reserved"
    except PlaywrightError:
        pass
    studio.call(f"{job_id}/result", {"outcome": outcome})
    return outcome


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("login", "run"))
    parser.add_argument("--profile", type=Path, default=Path.home() / ".sns-naver-playwright")
    parser.add_argument("--once", action="store_true", help="Process at most one approved job.")
    parser.add_argument("--authorized", action="store_true",
                        help="Confirm that Naver has authorized automated reservation submission.")
    args = parser.parse_args()
    if args.command == "run" and not args.authorized:
        parser.error("Live automated submission requires Naver authorization. See the README.")
    if args.command == "run":
        try:
            studio = Studio(os.environ.get("SNS_STUDIO_URL", ""), os.environ.get("SNS_NAVER_RUNNER_KEY", ""))
        except ValueError as error:
            parser.error(str(error))
    with sync_playwright() as playwright:
        context = playwright.chromium.launch_persistent_context(str(args.profile.expanduser()), headless=False)
        try:
            page = context.pages[0] if context.pages else context.new_page()
            page.set_default_timeout(7000)
            if args.command == "login":
                page.goto(NAVER + "/GoBlogWrite.naver")
                input("브라우저에서 내 블로그 글쓰기 화면을 확인한 후 Enter를 누르세요. ")
                return
            while True:
                try:
                    job = studio.call("claim")
                    if job:
                        print(f'{job["id"]} {run_job(studio, page, job)}', flush=True)
                    if args.once:
                        return
                except HTTPError as error:
                    print(f"Studio HTTP {error.code}", flush=True)
                    if error.code in (401, 403) or args.once:
                        raise SystemExit(1) from None
                except OSError:
                    print("Studio 연결 실패", flush=True)
                    if args.once:
                        raise SystemExit(1) from None
                time.sleep(10)
        finally:
            context.close()


if __name__ == "__main__":
    main()
