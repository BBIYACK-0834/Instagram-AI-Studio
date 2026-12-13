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
import work_mcp as mcp
from cheongchun_serial import get_next_episode
from content_guardrails import product_accounts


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
for name in ('register_profile_link','render_and_save_carousel_draft','get_monetization_feedback'):
    assert 'new.shop' in tools[name].inputSchema['properties']['account']['enum']
assert 'new.shop' in str(gpt_actions.build_openapi_schema('https://example.org'))
assert '@new.shop' in link_hub.render_hub_html('new.shop')
assert 'new.shop' in link_hub.render_hub_index_html()
assert link_hub.build_monetization_feedback('new.shop')['totalClicks'] == 0
"""
        subprocess.run([sys.executable, "-c", code], cwd=Path(__file__).parent, check=True,
                       env=dict(os.environ, STUDIO_PRODUCT_ACCOUNTS="@New.Shop,yagi_bbi"))

    def test_series_requires_published_feed(self):
        done = dict(title="《청춘일기》 EP.01", format="CAROUSEL", state="PUBLISHED", publishedAt="2026-12-10")
        second = dict(done, title="《청춘일기》 EP.02")
        for state in ("WORK_DRAFT", "FAILED", "CANCELLED"):
            self.assertEqual(get_next_episode([done, dict(second, state=state)])["episodeNumber"], 2)
        self.assertEqual(get_next_episode([done, dict(second, format="REEL")])["episodeNumber"], 2)
        self.assertEqual(get_next_episode([done, second])["episodeNumber"], 3)
        for state in ("QUEUE_PUBLISH", "PUBLISH_UNCERTAIN", "PUBLISHED"):
            with self.assertRaises(ValueError):
                get_next_episode([done, dict(second, state=state, publishedAt=None)])
        with self.assertRaises(ValueError):
            get_next_episode([])
