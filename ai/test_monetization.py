"""No network, real accounts or actual published media are needed."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError
from uuid import uuid4

import gpt_actions
import link_hub as hub
import reel_renderer as reel
import upcoming_queue as queue
import work_mcp as mcp
from cheongchun_serial import get_next_episode, preview_upcoming_episodes
from content_guardrails import product_accounts, trim_hashtags, validate_draft_guardrails


URL = "https://link.coupang.com/a/testABC"
NOTICE = "이 포스팅은 쿠팡 파트너스 활동의 일환으로 일정액의 수수료를 제공받습니다."
LINK = {"title": "정리대", "url": URL, "is_affiliate": True}


class PartnersTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.enterContext(patch.dict(os.environ, STUDIO_MEDIA_ROOT=temp.name,
                                     COUPANG_ACCESS_KEY="test", COUPANG_SECRET_KEY="test"))
        self.enterContext(patch("link_hub.socket.getaddrinfo", return_value=[(0, 0, 0, "", ("1.1.1.1", 443))]))
        self.http = self.enterContext(patch("link_hub.urlopen"))

    def respond(self, data):
        self.http.return_value.__enter__.return_value.read.return_value = json.dumps(data).encode()

    def test_no_key_or_api_error_is_not_an_empty_success(self):
        with patch.dict(os.environ, COUPANG_SECRET_KEY=""):
            self.assertFalse(hub.search_coupang_products("수납")["configured"])
            self.http.assert_not_called()
        for payload in ({"rCode": "999"}, {}, {"rCode": 0, "data": None}):
            self.respond(payload)
            with self.assertRaises(ValueError):
                hub.search_coupang_products("수납")
        self.respond({"rCode": 0, "data": {"productData": []}})
        self.assertEqual(hub.search_coupang_products("수납")["count"], 0)

    def test_keyless_lookup_scopes_links_and_never_makes_up_prices(self):
        with patch.dict(os.environ, COUPANG_ACCESS_KEY=""):
            hub.register_link("home.pick_kr", "싱크대 정리대", URL, is_affiliate=True)
            res = hub.search_coupang_products("정리대", account="home.pick_kr")
            self.assertFalse(res["configured"])
            self.assertEqual(res["products"], [])
            self.assertFalse(res["registeredCandidates"][0]["priceVerified"])
            self.assertEqual(res["registeredCandidates"][0]["url"], URL)
            self.assertFalse(hub.search_coupang_products("다른상품", account="home.pick_kr")["registeredCandidates"])
            self.assertFalse(hub.search_coupang_products("정리대", account="don.zip_kr")["registeredCandidates"])
            hub.validate_post_link("home.pick_kr", LINK, "affiliate", NOTICE)
            with self.assertRaises(ValueError):
                hub.validate_post_link("don.zip_kr", LINK, "affiliate", NOTICE)
            self.http.assert_not_called()

    def test_keyless_mcp_search_preserves_registered_url(self):
        import asyncio
        with patch.dict(os.environ, COUPANG_ACCESS_KEY=""):
            hub.register_link("home.pick_kr", "싱크대 정리대", URL, is_affiliate=True)
            args = {"account": "home.pick_kr", "keyword": "정리대"}
            token = mcp.personal_authorized.set(True)
            try:
                res = asyncio.run(mcp.call_tool("search_coupang_products", args))
                self.assertFalse(res.isError)
                self.assertEqual(res.structuredContent["registeredCandidates"][0]["url"], URL)
            finally:
                mcp.personal_authorized.reset(token)
            self.http.assert_not_called()

    def test_only_complete_results_and_partner_urls(self):
        url = "https://link.coupang.com/re/AFFSDP?lptag=test&itemId=123"
        valid = dict(productId=123, productName="정리대", productUrl=url, productPrice=17500)
        self.respond({"rCode": "0", "data": {"productData": [
            valid, dict(valid, productPrice=0), dict(valid, productUrl="https://www.coupang.com/x"),
            dict(valid, productUrl=URL.replace(".com", ".com.invalid")), None,
        ]}})
        res = hub.search_coupang_products("정리대")
        self.assertEqual(res["excludedCount"], 4)
        self.assertEqual([p["affiliateUrl"] for p in res["products"]], [url])

    def test_invalid_links_do_not_register(self):
        for url in ("https://www.coupang.com/products/1", "https://link.coupang.com/",
                    "https://bit.ly/x", "https://link.coupang.com:1234/a/testABC"):
            with self.assertRaises(ValueError):
                hub.register_link("home.pick_kr", "상품", url, is_affiliate=True)
        self.assertEqual(hub.list_links("home.pick_kr")["count"], 0)

    def test_no_synthetic_clicks_or_claimed_conversions(self):
        res = hub.register_link("home.pick_kr", "정리대", URL)
        self.assertTrue(res["isAffiliate"])
        self.assertIsNone(res["verification"]["reachable"])
        self.http.assert_not_called()
        self.assertEqual(hub.build_monetization_feedback("home.pick_kr")["topCategory"], "")
        self.assertEqual(hub.record_click_and_get_url("home.pick_kr", res["itemId"]), URL)
        again = hub.register_link("home.pick_kr", "정리대", URL)
        self.assertEqual(again["itemCode"], res["itemCode"])
        feedback = hub.build_monetization_feedback("home.pick_kr")
        self.assertEqual(feedback["affiliateClicks"], 1)
        self.assertIsNone(feedback["commissionKrw"])
        self.assertIsNone(feedback["orders"])
        self.assertIn("제휴 · 구매 시", hub.render_hub_html("home.pick_kr"))
        self.assertEqual(hub.list_links("don.zip_kr")["count"], 0)

    def test_http_block_does_not_mean_verified(self):
        url = "https://www.gov.kr/test"
        self.http.side_effect = HTTPError(url, 403, "Forbidden", {}, None)
        self.assertIsNone(hub.verify_live_url(url)["reachable"])

    def test_link_and_disclosure_must_agree(self):
        for kind, link, caption in [
            ("organic", LINK, NOTICE), ("organic", dict(LINK, is_affiliate=False), NOTICE),
            ("affiliate", LINK, "첫 줄\n" + NOTICE), ("affiliate", LINK, "쿠팡 파트너스"),
            ("affiliate", dict(LINK, is_affiliate=False), NOTICE),
        ]:
            with self.assertRaises(mcp.TransferError):
                gpt_actions._maybe_register_link("home.pick_kr", link, kind, caption)
        self.assertEqual(hub.list_links("home.pick_kr")["count"], 0)
        hub.validate_post_link("home.pick_kr", LINK, "affiliate", NOTICE)

    def test_no_side_effects_on_validation_or_auth_failure(self):
        args = dict(account="home.pick_kr", title="정리대", caption=NOTICE + "\n저장해요. 구매 전 단점 확인해요.",
                    slides=[dict(type="cta", title="저장")]*4, monetization_type="affiliate", link=LINK)
        with patch.object(mcp, "studio", side_effect=mcp.TransferError("auth")) as worker:
            with self.assertRaises(mcp.TransferError):
                mcp.render_and_save_carousel(dict(args, caption="누락"), True)
            worker.assert_not_called()
            with patch.object(mcp, "validate_draft_guardrails", return_value={"status": "PASS"}):
                with self.assertRaises(mcp.TransferError):
                    mcp.render_and_save_carousel(args, True)
            worker.assert_called_once()
        self.assertEqual(hub.list_links("home.pick_kr")["count"], 0)

    def test_no_public_link_until_render_and_no_number_reuse(self):
        slides = [{"type": "cta"}]
        code = hub.preview_link_cta("home.pick_kr", LINK, slides)
        self.assertEqual(code, "01")
        self.assertIn("01번", slides[-1]["ctaKeyword"])
        self.assertEqual(hub.list_links("home.pick_kr")["count"], 0)
        prior = hub.register_link("home.pick_kr", "다른 상품", URL + "other")
        with self.assertRaises(ValueError):
            hub.register_link("home.pick_kr", "정리대", URL, expected_code=code)
        hub.delete_link("home.pick_kr", prior["itemCode"])
        self.assertEqual(hub.register_link("home.pick_kr", "정리대", URL)["itemCode"], "02")

    def test_reel_preserves_disclosure_once(self):
        with patch.object(mcp, "render_reel_mp4_for_run", return_value={"durationSeconds": 8}), \
                patch.object(mcp, "studio", return_value={"draftId": str(uuid4())}) as worker:
            for caption in ("짧은 소개", NOTICE + "\n소개", "가" * 2200):
                mcp.save_companion_reel_draft({}, "home.pick_kr", "제목", NOTICE + "\n본문", [], caption)
                sent = worker.call_args.args[1]["caption"]
                self.assertEqual(sent.splitlines()[0], NOTICE)
                self.assertEqual(sent.count(NOTICE), 1)
                self.assertLessEqual(len(sent), 2200)

    def test_extra_accounts_on_worker_startup(self):
        for name in ("../x", ".a", "a..b", "x"*31, "bad/"):
            with self.assertRaises(ValueError):
                product_accounts(name)
        code = """
import asyncio, link_hub, work_mcp, gpt_actions
assert work_mcp.ACCOUNT_TO_NICHE['yagi_bbi'] == 'character_toon'
assert work_mcp.build_guidelines('living_item','instagram','info','new.shop')['account'] == '@new.shop'
tools = {t.name:t for t in asyncio.run(work_mcp.lite_tools())}
for name in ('register_profile_link','render_and_save_carousel_draft','get_monetization_feedback','get_upcoming_script_queue'):
    assert 'new.shop' in tools[name].inputSchema['properties']['account']['enum']
assert 'new.shop' in str(gpt_actions.build_openapi_schema('https://example.org'))
assert '@new.shop' in link_hub.render_hub_html('new.shop')
assert 'new.shop' in link_hub.render_hub_index_html()
assert link_hub.build_monetization_feedback('new.shop')['totalClicks'] == 0
import upcoming_queue
assert upcoming_queue.get_upcoming_scripts('new.shop')['supported'] is True
"""
        subprocess.run([sys.executable, "-c", code], cwd=Path(__file__).parent, check=True,
                       env=dict(os.environ, STUDIO_PRODUCT_ACCOUNTS="@New.Shop,yagi_bbi"))

    def test_series_requires_published_feed(self):
        done = dict(title="《청춘일기》 EP.01", format="CAROUSEL", state="PUBLISHED", publishedAt="2026-12-10")
        done_complete = dict(title="Work 이미지 초안", captionPreview="《청춘일기》 EP.01 나는 어른이 되었다",
                             format="CAROUSEL", state="COMPLETE", publishedAt="2026-12-10")
        self.assertEqual(get_next_episode([done_complete])["episodeNumber"], 2)
        self.assertEqual([c["episodeCode"] for c in preview_upcoming_episodes([done_complete])],
                         ["EP.02", "EP.03", "EP.04"])
        second = dict(done, title="《청춘일기》 EP.02")
        for state in ("WORK_DRAFT", "FAILED", "CANCELLED"):
            self.assertEqual(get_next_episode([done, dict(second, state=state)])["episodeNumber"], 2)
        self.assertEqual(get_next_episode([done, dict(second, format="REEL")])["episodeNumber"], 2)
        self.assertEqual(get_next_episode([done, dict(second, state="COMPLETE")])["episodeNumber"], 3)
        for state in ("QUEUE_PUBLISH", "PUBLISH_UNCERTAIN", "PUBLISHED"):
            with self.assertRaises(ValueError):
                get_next_episode([done, dict(second, state=state, publishedAt=None)])
        with self.assertRaises(ValueError):
            get_next_episode([])

    def test_upcoming_queue_staging_rollover_swap_and_publish_consumption(self):
        with patch.dict(os.environ, COUPANG_ACCESS_KEY=""):
            initial = queue.get_upcoming_scripts("home.pick_kr")
            self.assertTrue(initial["supported"])
            self.assertEqual(len(initial["cards"]), 3)
            self.assertEqual(initial["readyCount"], 0)

            # Unlinked day rolls over cards untouched and falls back to organic tip
            fallback = queue.get_today_assignment("home.pick_kr")
            self.assertEqual(fallback["mode"], "organic_fallback")
            self.assertEqual([c["id"] for c in queue.get_upcoming_scripts("home.pick_kr")["cards"]],
                             [c["id"] for c in initial["cards"]])

            # Swap replaces one card and keeps 3 cards
            first_id = initial["cards"][0]["id"]
            swapped = queue.replace_upcoming_card("home.pick_kr", first_id)
            self.assertEqual(len(swapped["cards"]), 3)
            self.assertNotIn(first_id, [c["id"] for c in swapped["cards"]])

            # Attaching a Coupang link stages it privately (not on public hub yet) and promotes card to slot #1
            target_card = swapped["cards"][2]
            linked = queue.attach_coupang_link("home.pick_kr", target_card["id"], URL, "스텐 배수 선반")
            self.assertEqual(linked["readyCount"], 1)
            self.assertEqual(linked["cards"][0]["id"], target_card["id"])
            self.assertEqual(linked["cards"][0]["status"], "READY")
            self.assertEqual(hub.list_links("home.pick_kr")["count"], 0)

            # Staged link passes keyless post validation before 8 PM render
            staged_link = {"title": "스텐 배수 선반", "url": URL, "is_affiliate": True}
            hub.validate_post_link("home.pick_kr", staged_link, "affiliate", NOTICE)
            assignment = queue.get_today_assignment("home.pick_kr")
            self.assertEqual(assignment["mode"], "affiliate_ready")
            self.assertEqual(assignment["linkToUse"]["url"], URL)

            # After 8 PM render succeeds, link registers to hub and card is consumed + refilled
            hub.register_link("home.pick_kr", "스텐 배수 선반", URL, is_affiliate=True)
            consumed = queue.consume_published_assignment("home.pick_kr", used_url=URL)
            self.assertIsNotNone(consumed)
            self.assertEqual(consumed["id"], target_card["id"])
            self.assertEqual(hub.list_links("home.pick_kr")["count"], 1)
            after = queue.get_upcoming_scripts("home.pick_kr")
            self.assertEqual(len(after["cards"]), 3)
            self.assertEqual(after["readyCount"], 0)
            self.assertNotIn(target_card["id"], [c["id"] for c in after["cards"]])

            # Other 2 accounts also return 3 upcoming previews (including dopamine toon swap)
            self.assertEqual(len(queue.get_upcoming_scripts("don.zip_kr")["cards"]), 3)
            yagi_q = queue.get_upcoming_scripts("yagi_bbi")
            self.assertEqual(len(yagi_q["cards"]), 3)
            self.assertEqual(queue.get_today_assignment("yagi_bbi")["mode"], "scheduled_dopamine_toon")
            yagi_swapped = queue.replace_upcoming_card("yagi_bbi", yagi_q["cards"][0]["id"])
            self.assertEqual(len(yagi_swapped["cards"]), 3)
            self.assertNotIn(yagi_q["cards"][0]["id"], [c["id"] for c in yagi_swapped["cards"]])

    def test_hashtag_cap_reel_v2_and_format_scoring(self):
        # P4: 6 hashtags rejected as error; trim_hashtags caps cleanly to 5
        six_tags = "자취방 싱크대 정리 꿀팁이에요. 단점도 확인해 주세요. 프로필 링크 저장해요.\n#1 #2 #3 #4 #5 #6"
        res = validate_draft_guardrails("home.pick_kr", "싱크대 정리 3초 끝?", six_tags, slides=["단점 확인"])
        self.assertEqual(res["status"], "REJECT")
        self.assertTrue(any(v["gate"] == "hashtag_spam" and v["severity"] == "error" for v in res["violations"]))
        trimmed = trim_hashtags(six_tags)
        self.assertEqual(trimmed.count("#"), 5)
        self.assertNotIn("#6", trimmed)

        # P1 & P2: Reel v2 slide selection (5 for carousel, 6 for comic), reading durations, synth BGM & loop
        fake_slides = [f"s{i}".encode() for i in range(7)]
        fake_texts = [f"슬라이드 {i} 내용" * (i + 1) for i in range(7)]
        picked, picked_texts = reel.select_reel_slides(fake_slides, "home.pick_kr", fake_texts)
        self.assertEqual(picked, [b"s0", b"s1", b"s2", b"s5", b"s6"])
        self.assertEqual(len(picked_texts), 5)
        comic_picked, _ = reel.select_reel_slides(fake_slides, "yagi_bbi")
        self.assertEqual(len(comic_picked), 6)

        durs = reel._slide_durations(len(picked), slide_texts=picked_texts)
        self.assertLessEqual(durs[0], 2.35)
        cmd, total_dur = reel._build_ffmpeg_cmd(
            [Path(f"/tmp/f{i}.png") for i in range(5)], durs, "home.pick_kr", Path("/tmp/out.mp4"), True
        )
        cmd_str = " ".join(cmd)
        self.assertIn("aevalsrc=", cmd_str)
        self.assertIn("xfade=transition=fade", cmd_str)
        self.assertIn("crop=1080:1920", cmd_str)
        self.assertGreater(total_dur, 8.0)

        # P5: Format-specific performance signals (Reels shares + watch time vs Carousel saves)
        posts = [
            {
                "title": "[릴스] 욕실 배수구 물때 3초 해결",
                "format": "REEL",
                "metrics": {
                    "reach": {"value": 1000, "status": "available"},
                    "shares": {"value": 30, "status": "available"},
                    "saved": {"value": 5, "status": "available"},
                    "ig_reels_avg_watch_time": {"value": 9500, "status": "available"},
                },
            },
            {
                "title": "주방 서랍 정리 팁",
                "format": "CAROUSEL",
                "metrics": {
                    "reach": {"value": 1000, "status": "available"},
                    "shares": {"value": 2, "status": "available"},
                    "saved": {"value": 10, "status": "available"},
                },
            },
        ]
        perf = queue.summarize_performance_signals("home.pick_kr", posts)
        self.assertEqual(perf["topCategories"][0], "욕실")
        self.assertEqual(perf["formatBreakdown"]["avgReelWatchSeconds"], 9.5)
        self.assertIn("욕실", perf["formatBreakdown"]["bestReelTitle"])

    def test_donzip_petty_hook_guard_and_vertical_toon_guard(self):
        import io
        from PIL import Image
        import carousel_renderer as cr

        # Petty unit hook like '200원' or '1㎥당' triggers finance_petty_hook rewrite
        petty = validate_draft_guardrails(
            "don.zip_kr", "1㎥당 최대 200원", "공식 홈페이지 신청해요. 프로필 링크 저장해요. #절약", slides=["신청 방법"]
        )
        self.assertTrue(any(v["gate"] == "finance_petty_hook" for v in petty["violations"]))

        # Toss-style stat_cover omits 01/07 on cover slide 0 and renders stat-card
        theme = cr.ACCOUNT_THEMES["don.zip_kr"]
        css = cr._build_css(theme)
        html0 = cr._render_slide_html(
            {"type": "stat_cover", "badge": "고정비 점검", "title": "안 끄면 매달 8만 원 새요",
             "statLabel": "1년이면", "statValue": "연 96만 원", "subtitle": "오늘 3분만 확인해요"},
            0, 6, theme, css, {}, "",
        )
        self.assertNotIn("01 / 06", html0)
        self.assertIn("stat-card", html0)

        # Horizontal multi-panel sheet is rejected; portrait slide fits losslessly into 1080x1350
        buf_wide = io.BytesIO()
        Image.new("RGB", (1536, 1024), "white").save(buf_wide, "PNG")
        with self.assertRaises(mcp.TransferError):
            mcp.as_vertical_carousel_jpeg(buf_wide.getvalue(), 2)

        buf_tall = io.BytesIO()
        Image.new("RGB", (1024, 1536), "white").save(buf_tall, "PNG")
        out_jpg = mcp.as_vertical_carousel_jpeg(buf_tall.getvalue(), 1)
        with Image.open(io.BytesIO(out_jpg)) as checked:
            self.assertEqual(checked.size, (1080, 1350))
