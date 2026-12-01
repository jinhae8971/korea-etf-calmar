"""tech_radar 테스트 — 가짜 HTTP 로 수집·선별·메시지·상태 규칙을 확인한다 (네트워크 없음)."""
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import radar  # noqa: E402

KST = radar.KST
CFG = radar.load_json(radar.SETTINGS)
OCR = next(t for t in CFG["topics"] if t["id"] == "ocr")
L2 = next(t for t in CFG["topics"] if t["id"] == "l2")

FEED = """<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns="http://www.w3.org/2005/Atom" xmlns:arxiv="http://arxiv.org/schemas/atom">{}</feed>"""
ENTRY = """<entry><id>http://arxiv.org/abs/{aid}v2</id><published>{pub}</published><title>{title}</title>
<summary>{abstract}</summary><arxiv:primary_category term="{cat}"/></entry>"""

GRANITE = dict(aid="2611.37727", pub="2026-11-27T18:00:00Z", cat="cs.CV", title="Granite Docling V2: Technical Report",
               abstract="Two compact vision-language models convert a page image directly into DocLang, keeping each "
                        "element's type, position and place in the reading order, with tables, formulas and captions.")
GENERIC_VLM = dict(aid="2611.40001", pub="2026-11-28T10:00:00Z", cat="cs.CV", title="One Vision-Language Model for Everything",
                   abstract="We train a general VLM and report strong results on MMMU, MathVista and OCRBench.")
SEM_ROUTER = dict(aid="2611.40002", pub="2026-11-29T09:00:00Z", cat="cs.CL", title="Intent-Aware Semantic Routing for LLM Fleets",
                  abstract="We study LLM routing: a semantic router embeds each query and selects a model under a cost-quality budget.")
MOE = dict(aid="2611.40003", pub="2026-11-29T09:00:00Z", cat="cs.LG", title="Balanced Expert Routing in Sparse Models",
           abstract="We improve the router of Mixture-of-Experts (MoE) layers with token routing that balances load.")


def feed(*entries):
    return FEED.format("".join(ENTRY.format(**e) for e in entries)).encode()


def hf_row(mid, created, modified=None, likes=10, tags=(), pipeline="image-text-to-text"):
    return {"id": mid, "createdAt": created, "lastModified": modified or created, "likes": likes,
            "tags": list(tags), "pipeline_tag": pipeline, "downloads": 0}


GRANITE_TAGS = ["ocr", "vllm", "ko", "en", "arxiv:2611.37727", "license:apache-2.0"]


class FakeHttp(radar.Http):
    """URL 일부 문자열 → 응답(bytes·JSON·Exception). 앞에서부터 처음 맞는 규칙을 쓴다."""

    def __init__(self, routes, send_fail=None):
        super().__init__(gh_token="x", sleep=lambda *_: None)
        self.routes = list(routes) + [
            ("huggingface.co/api/models/", {}),
            ("huggingface.co/api/models?", []),
            ("export.arxiv.org", feed()),
            ("api.github.com/search", {"items": []}),
            ("api.github.com/repos/", []),
        ]
        self.sent, self.send_fail, self.urls = [], send_fail, []

    def get(self, url, headers=None, tries=3):
        self.calls += 1
        self.urls.append(url)
        for key, val in self.routes:
            if key in url:
                if isinstance(val, Exception):
                    raise RuntimeError(str(val))
                return val if isinstance(val, bytes) else json.dumps(val).encode()
        raise RuntimeError("no route " + url)

    def post_form(self, url, data, timeout=20):
        self.calls += 1
        if self.send_fail:
            return self.send_fail
        self.sent.append(data["text"])
        return 200, {"ok": True, "result": {"message_id": 100 + len(self.sent)}}


def routes_day1():
    """12/01 아침 — Granite V2(2B + MLX 변형), 커뮤니티 양자화본, 인기 신규 모델, 논문 4편, 릴리스 1건."""
    return [
        ("search_query=%28abs%3A%22document+parsing", feed(GRANITE, GENERIC_VLM)),
        ("search_query=%28abs%3A%22LLM+routing", feed(SEM_ROUTER, MOE)),
        ("author=ibm-granite", [
            hf_row("ibm-granite/granite-docling-v2-2b", "2026-11-23T14:03:57Z", "2026-11-30T16:53:44Z", 125, GRANITE_TAGS),
            hf_row("ibm-granite/granite-docling-v2-2b-mlx", "2026-11-26T13:23:52Z", likes=16, tags=GRANITE_TAGS),
            hf_row("ibm-granite/granite-embedding-748m-vision-r2", "2026-10-30T21:37:00Z", "2026-12-01T01:16:00Z", 17),
            hf_row("ibm-granite/granite-docling-258M", "2025-05-19T00:00:00Z", "2026-11-30T00:00:00Z", 1310),
        ]),
        ("search=ocr", [
            hf_row("davanstrien/ocr-decision-0.8b", "2026-11-29T00:00:00Z", likes=19),
            hf_row("someone/fresh-ocr-test", "2026-11-30T00:00:00Z", likes=2),
            hf_row("AtomicChat/Unlimited-OCR-2-GGUF", "2026-11-28T00:00:00Z", likes=26),
            hf_row("ibm-granite/granite-docling-v2-2b", "2026-11-23T14:03:57Z", likes=125),
        ]),
        ("huggingface.co/api/models/ibm-granite/granite-docling-v2-2b?", {"safetensors": {"total": 2683522544}}),
        ("repos/vllm-project/semantic-router/releases", [
            {"tag_name": "v0.4.0", "published_at": "2026-11-28T03:00:00Z", "html_url": "https://github.com/vllm-project/semantic-router/releases/tag/v0.4.0"},
            {"tag_name": "v0.3.0", "published_at": "2026-06-05T03:00:00Z", "html_url": "https://github.com/vllm-project/semantic-router/releases/tag/v0.3.0"},
        ]),
    ]


class UnitTest(unittest.TestCase):
    def test_term_hit(self):
        self.assertTrue(radar.term_hit("OCR", "OvisOCR3 Technical Report"))
        self.assertFalse(radar.term_hit("OCR", "on democracy and law"))
        self.assertFalse(radar.term_hit("ocr", "on democracy and law"))
        self.assertTrue(radar.term_hit("reading order", "in the Reading Order of a page"))

    def test_paper_scoring(self):
        s, strong = radar.score_paper(GRANITE["title"], GRANITE["abstract"], OCR["arxiv"])
        self.assertGreaterEqual(s, OCR["arxiv"]["min_score"])
        self.assertIn("DocLang", strong)
        self.assertLess(radar.score_paper(GENERIC_VLM["title"], GENERIC_VLM["abstract"], OCR["arxiv"])[0], 5)
        self.assertGreaterEqual(radar.score_paper(SEM_ROUTER["title"], SEM_ROUTER["abstract"], L2["arxiv"])[0], 5)
        self.assertLess(radar.score_paper(MOE["title"], MOE["abstract"], L2["arxiv"])[0], 5)

    def test_parse_arxiv(self):
        ps = radar.parse_arxiv(feed(GRANITE))
        self.assertEqual(ps[0]["aid"], "2611.37727")
        self.assertEqual(ps[0]["cat"], "cs.CV")
        self.assertEqual(ps[0]["published"].year, 2026)

    def test_family(self):
        d = CFG["derivative_re"]
        self.assertEqual(radar.family("granite-docling-v2-2b-mlx", d), "granite-docling-v2-2b")
        self.assertEqual(radar.family("Arch-Router-1.5B.gguf", d), "Arch-Router-1.5B")
        self.assertEqual(radar.family("surya-ocr-2.5-gguf", d), "surya-ocr-2.5")
        self.assertEqual(radar.family("PaddleOCR-VL-1.6", d), "PaddleOCR-VL-1.6")

    def test_hf_items(self):
        now = datetime(2026, 12, 1, 7, 45, tzinfo=KST)
        r = dict(routes_day1())
        items = radar.hf_items(OCR, {"ibm-granite": r["author=ibm-granite"]}, {"ocr": r["search=ocr"]}, now, CFG, 30)
        ids = {i.id: i for i in items}
        self.assertEqual(set(ids), {"hf:ibm-granite/granite-docling-v2-2b", "hf:davanstrien/ocr-decision-0.8b"})
        g = ids["hf:ibm-granite/granite-docling-v2-2b"]
        self.assertIn("apache-2.0(상업 가능)", g.facts)
        self.assertIn("한국어", g.facts)
        self.assertIn("+변형 1", g.facts)
        self.assertIn("논문 2611.37727", g.facts)
        # 258M(생성 180일 초과, README 만 최근 수정)·이름이 안 맞는 임베딩·양자화본·좋아요 부족은 후보에서 빠진다
        self.assertEqual(g.when.isoformat(), "2026-11-26T13:23:52+00:00")       # 창 안에서 만든 것 → 계열 중 가장 늦은 생성일

    def test_hf_newly_public_vs_old_popular(self):
        now = datetime(2026, 12, 1, 7, 45, tzinfo=KST)
        rows = [hf_row("ibm-granite/granite-docling-v2-500m", "2026-07-24T00:00:00Z", "2026-11-30T16:53:43Z", 87, GRANITE_TAGS),
                hf_row("baidu/Unlimited-OCR", "2026-06-19T00:00:00Z", "2026-12-01T02:19:47Z", 5093)]
        rows[0]["downloads"], rows[1]["downloads"] = 7, 5136881
        items = radar.hf_items(OCR, {"ibm-granite": rows[:1], "baidu": rows[1:]}, {}, now, CFG, 10)
        self.assertEqual([i.id for i in items], ["hf:ibm-granite/granite-docling-v2-500m"])   # 막 공개 O, 오래된 인기작 X

    def test_paper_needs_strong_term(self):
        crest = dict(aid="2611.36454", pub="2026-11-27T00:00:00Z", cat="cs.CV",
                     title="CREST: Continual Adaptation of Vision-Language Models via Shared Subspace Flow Routing",
                     abstract="A router with embedding classifier and routing for continual learning at low latency and cost.")
        self.assertEqual(radar.arxiv_items(L2, radar.parse_arxiv(feed(crest))), [])

    def test_pr_noise_filtered(self):
        rows = [{"created_at": "2026-11-29T00:00:00Z", "repository_url": "https://api.github.com/repos/huggingface/transformers",
                 "number": 1, "title": "[CI] Fix tests for GLM-OCR flash attention", "state": "closed", "html_url": "u"},
                {"created_at": "2026-11-28T00:00:00Z", "repository_url": "https://api.github.com/repos/huggingface/transformers",
                 "number": 2, "title": "Granite docling v2 naming", "state": "open", "html_url": "u"},
                {"created_at": "2026-11-28T00:00:00Z", "repository_url": "https://api.github.com/repos/vllm-project/vllm",
                 "number": 3, "title": "Speed up sampler", "state": "open", "html_url": "u"}]
        self.assertEqual([i.id for i in radar.pr_items(OCR, rows)], ["gh-pr:huggingface/transformers#2"])

    def test_tiny_param_hidden(self):
        self.assertIsNone(radar.fmt_params(1_000_000))
        self.assertEqual(radar.fmt_params(852_985_920), "853M")
        self.assertEqual(radar.fmt_params(2_683_522_544), "2.68B")

    def test_derivative_only_and_low_likes_skipped(self):
        now = datetime(2026, 12, 1, 7, 45, tzinfo=KST)
        rows = [hf_row("llamaindex/OCRia-1-GGUF", "2026-11-25T00:00:00Z", likes=10),
                hf_row("opendatalab/MinerU-4_models_torch", "2026-11-23T00:00:00Z", likes=2),
                hf_row("opendatalab/MinerU-4_models_onnx", "2026-11-23T00:00:00Z", likes=1)]
        self.assertEqual(radar.hf_items(OCR, {"llamaindex": rows[:1], "opendatalab": rows[1:]}, {}, now, CFG, 10), [])

    def test_release_grouping_and_rename(self):
        now = datetime(2026, 12, 1, 7, 45, tzinfo=KST)
        rows = [{"tag_name": f"v2.15{i}.0", "published_at": f"2026-11-2{i}T00:00:00Z",
                 "html_url": f"https://github.com/docling-project/docling/releases/tag/v2.15{i}.0"} for i in range(3, 6)]
        items = radar.release_items(OCR, "docling-project/docling", rows)
        items += radar.release_items(L2, "katanemo/archgw", [{"tag_name": "0.4.40", "published_at": "2026-11-30T00:00:00Z",
                                                             "html_url": "https://github.com/katanemo/plano/releases/tag/0.4.40"}])
        msg = radar.build_message(OCR, [i for i in items if i.topic == "ocr"], now, CFG["caps"])
        self.assertEqual(msg.count("docling-project/docling v2.15"), 1)
        self.assertIn("v2.155.0", msg)
        self.assertIn("+이전 2개", msg)
        self.assertEqual(items[-1].title, "katanemo/plano 0.4.40")
        self.assertEqual(items[-1].id, "gh-rel:katanemo/archgw@0.4.40")

    def test_select_new(self):
        now = datetime(2026, 12, 1, 7, 45, tzinfo=KST)
        fresh = radar.Item("a", "ocr", "paper", "t", "u", now - timedelta(days=2))
        stale = radar.Item("b", "ocr", "paper", "t", "u", now - timedelta(days=9))
        seen = radar.Item("c", "ocr", "paper", "t", "u", now - timedelta(days=1))
        got = radar.select_new([fresh, stale, seen], {"c": "2026-11-30"}, now, CFG["lookback_days"])
        self.assertEqual([i.id for i in got], ["a"])

    def test_message_escape_and_caps(self):
        now = datetime(2026, 12, 1, 7, 45, tzinfo=KST)
        items = [radar.Item(f"p{i}", "ocr", "paper", f"Paper <{i}> & co", "https://x/?a=1&b=2", now, 10 - i, ["11/30"])
                 for i in range(8)]
        msg = radar.build_message(OCR, items, now, CFG["caps"], first=True)
        self.assertIn("&lt;0&gt; &amp; co", msg)
        self.assertIn('href="https://x/?a=1&amp;b=2"', msg)
        self.assertIn("외 3건", msg)
        self.assertIn("첫 알림", msg)
        self.assertTrue(msg.startswith("<b>OCR·문서 파싱 신기술</b> · 12/01(화)"))

    def test_message_length_limit(self):
        now = datetime(2026, 12, 1, 7, 45, tzinfo=KST)
        items = [radar.Item(f"m{i}", "ocr", k, "x" * 110, "https://h/" + "y" * 80, now, 1, ["f" * 60])
                 for i in range(12) for k in ("model", "paper", "release", "pr")]
        msg = radar.build_message(OCR, items, now, CFG["caps"])
        import re
        self.assertLessEqual(len(re.sub(r"<[^>]+>", "", msg)), radar.MSG_LIMIT)

    def test_send_error_redacts_token(self):
        h = FakeHttp([], send_fail=(401, {"description": "Unauthorized for SECRET123"}))
        with self.assertRaises(radar.SendError) as cm:
            radar.send_telegram(h, "SECRET123", "1", "hi")
        self.assertNotIn("SECRET123", str(cm.exception))
        h = FakeHttp([], send_fail=(403, {"description": "Forbidden: bot can't initiate conversation with a user"}))
        with self.assertRaises(radar.SendError) as cm:
            radar.send_telegram(h, "T", "1", "hi")
        self.assertIn("시작", str(cm.exception))


class RunTest(unittest.TestCase):
    ENV = {"WORK_BOT_TOKEN": "T", "TELEGRAM_CHAT_ID": "1"}

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.state = os.path.join(self.tmp, "state.json")
        self.latest = os.path.join(self.tmp, "latest.json")
        self.log = []

    def go(self, mode, http, now, env=None):
        return radar.run(mode, http, env if env is not None else self.ENV, now, CFG, self.state, self.latest,
                         out=self.log.append)

    def test_bootstrap_then_daily(self):
        d1 = datetime(2026, 12, 1, 11, 40, tzinfo=KST)
        h = FakeHttp(routes_day1())
        self.assertEqual(self.go("normal", h, d1), 0)                 # 상태 없음 → bootstrap
        self.assertEqual(len(h.sent), 2)                               # OCR·L2 주제별 별도 메시지
        ocr, l2 = h.sent
        self.assertIn("첫 알림", ocr)
        self.assertIn("granite-docling-v2-2b", ocr)
        self.assertIn("2.68B", ocr)
        self.assertIn("Granite Docling V2: Technical Report", ocr)
        self.assertNotIn("One Vision-Language Model", ocr)          # OCRBench 언급만 한 범용 VLM 제외
        self.assertNotIn("GGUF", ocr)                                  # 커뮤니티 양자화본 제외
        self.assertNotIn("fresh-ocr-test", ocr)                        # 좋아요 부족
        self.assertNotIn("granite-docling-258M", ocr)                  # 오래된 모델
        self.assertIn("Semantic Routing", l2)
        self.assertNotIn("Expert Routing", l2)                         # MoE 라우팅 제외
        self.assertIn("v0.4.0", l2)
        self.assertNotIn("v0.3.0", l2)                                 # 창 밖 릴리스
        st = radar.load_json(self.state)
        self.assertEqual(st["processed_date"], "2026-12-01")
        self.assertIn("hf:ibm-granite/granite-docling-v2-2b", st["seen"])   # bootstrap 은 보이는 후보 전부 기록
        self.assertIn("arxiv:2611.37727", st["seen"])
        # 같은 날 다시 → 아무것도 안 함
        h2 = FakeHttp(routes_day1())
        self.assertEqual(self.go("normal", h2, d1 + timedelta(hours=1)), 0)
        self.assertEqual(h2.sent, [])
        self.assertEqual(h2.calls, 0)
        # 다음 날 07:45 — 새 모델 1개만 나간다
        d2 = datetime(2026, 12, 2, 7, 45, tzinfo=KST)
        r2 = routes_day1()
        r2.insert(0, ("author=datalab-to", [hf_row("datalab-to/indra-ocr-2", "2026-12-01T20:00:00Z", likes=40,
                                                    tags=["license:openrail", "vllm"])]))
        h3 = FakeHttp(r2)
        self.assertEqual(self.go("normal", h3, d2), 0)
        self.assertEqual(len(h3.sent), 1)
        self.assertIn("indra-ocr-2", h3.sent[0])
        self.assertNotIn("첫 알림", h3.sent[0])
        self.assertNotIn("granite-docling-v2-2b", h3.sent[0])            # 어제 보낸 건 다시 안 보냄

    def test_outside_window_and_dry_run(self):
        prev = {"version": 1, "seen": {}, "sent_log": [], "consecutive_fail": 0, "processed_date": "2026-11-30"}
        radar.save_json(self.state, prev)
        h = FakeHttp(routes_day1())
        self.assertEqual(self.go("normal", h, datetime(2026, 12, 1, 13, 5, tzinfo=KST)), 0)
        self.assertEqual(h.calls, 0)                                   # 창 밖 → 수집도 안 함
        h = FakeHttp(routes_day1())
        self.assertEqual(self.go("dry_run", h, datetime(2026, 12, 1, 13, 5, tzinfo=KST)), 0)
        self.assertEqual(h.sent, [])
        self.assertEqual(radar.load_json(self.state), prev)            # 저장 없음
        self.assertFalse(os.path.exists(self.latest))

    def test_missing_secret_keeps_items(self):
        h = FakeHttp(routes_day1())
        self.assertEqual(self.go("normal", h, datetime(2026, 12, 1, 7, 45, tzinfo=KST), env={}), 0)
        self.assertEqual(h.sent, [])
        self.assertFalse(os.path.exists(self.state))                   # 다음 실행에서 첫 알림 그대로
        self.assertTrue(any("WORK_BOT_TOKEN" in x for x in self.log))

    def test_send_failure_not_marked_processed(self):
        h = FakeHttp(routes_day1(), send_fail=(403, {"description": "Forbidden: bot can't initiate conversation"}))
        self.assertEqual(self.go("normal", h, datetime(2026, 12, 1, 7, 45, tzinfo=KST)), 1)
        st = radar.load_json(self.state)
        self.assertNotIn("processed_date", st)
        self.assertEqual(st["seen"], {})

    def test_all_sources_fail_alerts_on_second_day(self):
        radar.save_json(self.state, {"version": 1, "seen": {}, "sent_log": [], "consecutive_fail": 0})
        down = [("huggingface.co", RuntimeError("HTTP 503")), ("arxiv.org", RuntimeError("HTTP 503")),
                ("api.github.com", RuntimeError("HTTP 503"))]
        h = FakeHttp(down)
        self.assertEqual(self.go("normal", h, datetime(2026, 12, 1, 7, 45, tzinfo=KST)), 0)
        self.assertEqual(h.sent, [])
        h = FakeHttp(down)
        self.assertEqual(self.go("normal", h, datetime(2026, 12, 2, 7, 45, tzinfo=KST)), 1)
        self.assertEqual(len(h.sent), 1)
        self.assertIn("수집 실패", h.sent[0])
        h = FakeHttp(down)
        self.go("normal", h, datetime(2026, 12, 3, 7, 45, tzinfo=KST))
        self.assertEqual(h.sent, [])                                   # 경보는 회복 전까지 한 번만

    def test_heartbeat_first_monday(self):
        radar.save_json(self.state, {"version": 1, "seen": {}, "consecutive_fail": 0,
                                     "sent_log": [{"date": "2026-11-20", "topic": "ocr", "count": 3}]})
        quiet = [("export.arxiv.org", feed())]
        h = FakeHttp(quiet)
        self.assertEqual(self.go("normal", h, datetime(2026, 12, 7, 7, 45, tzinfo=KST)), 0)   # 12/7 = 첫 월요일
        self.assertEqual(len(h.sent), 1)
        self.assertIn("정상 동작 중", h.sent[0])
        self.assertIn("OCR 3건", h.sent[0])
        h = FakeHttp(quiet)
        self.go("normal", h, datetime(2026, 12, 8, 7, 45, tzinfo=KST))
        self.assertEqual(h.sent, [])                                   # 화요일·평일엔 조용히

    def test_bad_mode(self):
        self.assertEqual(self.go("rm -rf", FakeHttp([]), datetime(2026, 12, 1, 7, 45, tzinfo=KST)), 2)


if __name__ == "__main__":
    unittest.main(verbosity=1)
