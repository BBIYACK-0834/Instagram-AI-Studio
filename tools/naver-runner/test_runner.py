"""Playwright smoke tests with a local, non-publishing SmartEditor-style fixture."""
from datetime import datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from threading import Thread
import unittest

from playwright.sync_api import sync_playwright

from runner import SEOUL, run_job

EDITOR = """<!doctype html><meta charset="utf-8">
<div class="se-documentTitle"><p class="se-text-paragraph" contenteditable></p></div>
<div class="se-component se-text"><p class="se-text-paragraph" contenteditable></p></div>
<button class="se-image-toolbar-button" onclick="document.querySelector('#file').click()">사진</button>
<input type="file" id="file" accept="image/png,image/jpeg" hidden onchange="previewImage(this.files[0])">
<button class="publish_btn" onclick="document.querySelector('#panel').hidden=false">발행</button>
<div id="panel" hidden>
  <label><input type="radio" name="when" checked> 현재</label>
  <label><input type="radio" name="when" onchange="document.querySelector('#timing').hidden=false"> 예약</label>
  <div id="timing" hidden><input type="date"><input type="time"></div>
  <button class="confirm_btn" onclick="verifyReservation()">발행</button>
</div>
<p id="saved" hidden>예약 발행이 완료되었습니다</p>
<script>
function previewImage(file) {
  const div = document.createElement('div');
  div.className = 'se-component se-image';
  const img = document.createElement('img');
  img.src = URL.createObjectURL(file);
  div.append(img);
  document.body.append(div);
}
function verifyReservation() {
  const values = {
    title: document.querySelector('.se-documentTitle p').innerText,
    body: document.querySelector('.se-text p').innerText,
    date: document.querySelector('input[type=date]').value,
    time: document.querySelector('input[type=time]').value,
    reserved: document.querySelectorAll('input[type=radio]')[1].checked
  };
  if (!values.reserved || !values.title || !values.body || !values.date || !values.time) return;
  document.documentElement.dataset.saved = JSON.stringify(values);
  document.querySelector('#saved').hidden = false;
}
</script>"""


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/GoBlogWrite.naver":
            self.send_response(302)
            self.send_header("Location", "/example_blog?Redirect=Write")
            self.end_headers()
            return
        html = EDITOR if self.path == "/editor" else '<iframe name="mainFrame" id="mainFrame" src="/editor"></iframe>'
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        self.wfile.write(html.encode())

    def log_message(self, format, *args):
        pass


class TestBrowserReservation(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        Thread(target=cls.server.serve_forever, daemon=True).start()
        cls.url = f"http://127.0.0.1:{cls.server.server_port}"
        cls.playwright = sync_playwright().start()
        cls.browser = cls.playwright.chromium.launch(executable_path=os.environ.get("SNS_TEST_CHROMIUM"))

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.playwright.stop()
        cls.server.shutdown()
        cls.server.server_close()

    def setUp(self):
        self.calls = []
        self.page = self.browser.new_page()
        self.page.set_default_timeout(1800)
        self.addCleanup(self.page.close)
        self.when = (datetime.now(SEOUL) + timedelta(days=1)).replace(hour=14, minute=20, second=0, microsecond=0)
        self.job = {"id": "fixture", "blogId": "example_blog", "title": "삐야기 원고",
                    "body": "첫 문단\n둘째 문단", "publishAt": self.when.isoformat()}

    def call(self, path, body=None):
        self.calls.append((path, body))

    def test_reservation_uses_expected_title_body_and_time(self):
        self.assertEqual(run_job(self, self.page, self.job, self.url), "reserved")
        self.assertEqual(self.calls, [("fixture/begin", None), ("fixture/result", {"outcome": "reserved"})])
        frame = self.page.frame(name="mainFrame")
        saved = frame.locator("html").get_attribute("data-saved")
        result = json.loads(saved)
        self.assertEqual(result["title"], self.job["title"])
        self.assertIn("둘째 문단", result["body"])
        self.assertEqual(result["date"], self.when.date().isoformat())
        self.assertEqual(result["time"], "14:20")
        self.assertTrue(result["reserved"])

    def test_optional_image_is_sent_through_the_file_chooser(self):
        self.job["image"] = ("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/"
                             "x8AAusB9Wl6lG8AAAAASUVORK5CYII=")
        self.job["imageType"] = "image/png"
        self.assertEqual(run_job(self, self.page, self.job, self.url), "reserved")
        self.assertTrue(self.page.frame(name="mainFrame").locator(".se-image img").is_visible())

    def test_wrong_blog_stops_before_opening_the_editor(self):
        self.job["blogId"] = "different_blog"
        self.assertEqual(run_job(self, self.page, self.job, self.url), "wrong_blog")
        self.assertEqual(self.calls, [("fixture/result", {"outcome": "wrong_blog"})])

    def test_failed_schedule_cannot_submit(self):
        self.page.route("**/editor", lambda route: route.fulfill(status=200,
            content_type="text/html; charset=utf-8", body=EDITOR.replace('<input type="date">', "")))
        self.assertEqual(run_job(self, self.page, self.job, self.url), "schedule_unavailable")
        self.assertEqual(self.calls, [("fixture/result", {"outcome": "schedule_unavailable"})])


if __name__ == "__main__":
    unittest.main()
