"""tech_radar 테스트 — 가짜 HTTP 로 수집·선별·메시지·상태 규칙을 확인한다 (네트워크 없음)."""
import json
import os
import socket
import sys
import tempfile
import threading
import unittest
from datetime import datetime, timedelta
from unittest import mock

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

    def __init__(self, routes, send_fail=None, send_script=()):
        self.waits = []                                # 재시도 대기(초) — 실제로 기다리지 않고 기록만
        super().__init__(gh_token="x", sleep=self.waits.append)
        self.send_script = list(send_script)           # 발송 응답을 순서대로(None = 성공), 다 쓰면 send_fail·성공
        self.routes = list(routes) + [
            ("huggingface.co/api/models/", {}),
            ("huggingface.co/api/models?", []),
            ("huggingface.co/api/papers/search", []),
            ("huggingface.co/api/papers/", {}),
            ("/raw/main/README.md", b"# card\nA model card without numbers."),
            ("raw.githubusercontent.com", b""),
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
        r = self.send_script.pop(0) if self.send_script else self.send_fail
        if r:
            return r
        self.sent.append(data["text"])
        return 200, {"ok": True, "result": {"message_id": 100 + len(self.sent)}}


DOWN = (0, {"description": "연결 실패: [Errno 104] Connection reset by peer", "unsent": True})   # 서버가 못 받음
NO_REPLY = (0, {"description": "응답 없음: TimeoutError The read operation timed out"})          # 전달 여부 모름


def brief(imp, what, perf="공개 벤치 수치 없음", diff="", for_us=""):
    return {"importance": imp, "what": what, "perf": perf, "diff": diff, "for_us": for_us, "drop_reason": ""}


DROP = {"importance": 2, "what": "기타 항목", "perf": "공개 벤치 수치 없음", "diff": "", "for_us": "", "drop_reason": "소규모 변경"}
BRIEFS_DAY = [
    ("ibm-granite/granite-docling-v2-2b", brief(5, "IBM 의 2B 문서 변환 VLM", diff="DocLang 출력")),
    ("Granite Docling V2: Technical Report", brief(4, "Granite Docling V2 기술보고서")),
    ("Intent-Aware Semantic Routing", brief(4, "의도 인식 시맨틱 라우터 논문")),
    ("semantic-router v0.4.0", brief(3, "vLLM Semantic Router 새 버전")),
    ("datalab-to/indra-ocr-2", brief(4, "Datalab 의 새 OCR 모델")),
]


def make_briefs(inbox, table=BRIEFS_DAY, skip=()):
    """예약 Claude 작업 대신 — inbox 항목 제목으로 요약을 고른다. 표에 없으면 중요도 2(제외)."""
    items = {}
    for t in inbox["topics"]:
        for e in t["items"]:
            title = e["item"]["title"]
            if any(k in title for k in skip):
                continue
            items[e["item"]["id"]] = dict(next((r for k, r in table if k in title), DROP))
    return {"date": inbox["date"], "by": "test", "items": items}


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

    def test_domain_topic(self):
        """2026-12-08 추가 주제 — ChipNeMo 같은 특화모델·DAPT 방법은 잡고, 의료 응용·범용 VLM 은 거른다."""
        dom = next(t for t in CFG["topics"] if t["id"] == "domain")
        chip = dict(aid="2612.50001", pub="2026-12-05T10:00:00Z", cat="cs.CL",
                    title="Domain-Adapted LLMs for Semiconductor Chip Design",
                    abstract="We apply domain-adaptive pretraining (DAPT) with a domain tokenizer, continued pretraining on "
                             "internal design documents and SFT, and compare against the general-purpose base model.")
        clinic = dict(aid="2612.50002", pub="2026-12-05T11:00:00Z", cat="cs.CL",
                      title="Continual Pretraining of a Clinical LLM",
                      abstract="We continue pretraining on clinical notes of patients for medical question answering.")
        ids = [i.id for i in radar.arxiv_items(dom, radar.parse_arxiv(feed(chip, clinic, GENERIC_VLM)))]
        self.assertEqual(ids, ["arxiv:2612.50001"])
        self.assertEqual(dom["short"], "특화 sLLM")
        self.assertNotIn("reference", dom)          # 공식 기준표 없음 — perf 는 원문이 비교한 상대로 쓴다

    def test_vlm_topic(self):
        """2026-12-09 추가 주제 — 제조 검사·도면 같은 특화 VLM 은 잡고, 범용 VLM·의료 VLM 은 거른다."""
        vlm = next(t for t in CFG["topics"] if t["id"] == "vlm")
        iad = dict(aid="2612.60001", pub="2026-12-07T10:00:00Z", cat="cs.CV",
                   title="Adapting Small Vision-Language Models for Industrial Defect Inspection",
                   abstract="We fine-tune a small vision-language model (VLM) for industrial anomaly detection and defect "
                            "classification on display panel images, with results on MVTec AD and VisA.")
        med = dict(aid="2612.60002", pub="2026-12-07T11:00:00Z", cat="cs.CV",
                   title="A Domain-Specific Vision-Language Model for Radiology",
                   abstract="We adapt a VLM to clinical radiology reports of patients with domain-specific instruction tuning.")
        ids = [i.id for i in radar.arxiv_items(vlm, radar.parse_arxiv(feed(iad, med, GENERIC_VLM)))]
        self.assertEqual(ids, ["arxiv:2612.60001"])
        self.assertEqual(vlm["short"], "특화 VLM")
        self.assertNotIn("reference", vlm)

    def test_swarm_topic(self):
        """2026-12-09 추가 주제 — LLM 멀티에이전트 오케스트레이션은 잡고, MARL·드론 군집·모델 라우팅은 거른다."""
        sw = next(t for t in CFG["topics"] if t["id"] == "swarm")
        mas = dict(aid="2612.60003", pub="2026-12-07T10:00:00Z", cat="cs.MA",
                   title="Hierarchical Orchestration of LLM Agent Swarms",
                   abstract="An orchestrator agent decomposes each task and hands subtasks to a swarm of agents through "
                            "handoff; the multi-agent framework cuts token cost while raising task success on GAIA.")
        marl = dict(aid="2612.60004", pub="2026-12-07T11:00:00Z", cat="cs.MA",
                    title="Multi-Agent Reinforcement Learning for UAV Swarm Coordination",
                    abstract="We study multi-agent reinforcement learning (MARL) for drone swarm coordination.")
        ids = [i.id for i in radar.arxiv_items(sw, radar.parse_arxiv(feed(mas, marl, SEM_ROUTER)))]
        self.assertEqual(ids, ["arxiv:2612.60003"])
        self.assertEqual(sw["short"], "스웜 에이전트")
        self.assertNotIn("reference", sw)

    def test_tools_topic(self):
        """2026-12-09 추가 주제 — 툴 콜링·MCP·사무/연구개발 툴은 잡고, 로봇의 도구 사용·모델 라우팅은 거른다. 기준표는 BFCL."""
        tl = next(t for t in CFG["topics"] if t["id"] == "tools")
        fc = dict(aid="2612.70001", pub="2026-12-07T10:00:00Z", cat="cs.CL",
                  title="Small Function-Calling Models for Enterprise Spreadsheet Tools",
                  abstract="We fine-tune a small model for function calling over MCP servers that edit Excel spreadsheets, "
                           "and report BFCL accuracy and tool selection success rate.")
        robot = dict(aid="2612.70002", pub="2026-12-07T11:00:00Z", cat="cs.RO",
                     title="Learning Tool Use for Robotic Manipulation",
                     abstract="A robot learns tool use and grasp strategies with an LLM planner in embodied settings.")
        ids = [i.id for i in radar.arxiv_items(tl, radar.parse_arxiv(feed(fc, robot, GENERIC_VLM, SEM_ROUTER)))]
        self.assertEqual(ids, ["arxiv:2612.70001"])
        self.assertEqual(tl["short"], "특화 툴")
        self.assertEqual(tl["reference"]["kind"], "bfcl")

    def test_embed_topic(self):
        """2026-12-15 추가 주제 — 임베딩·리랭커 모델 논문은 잡고, 추천 시스템 재순위·모델 라우팅·범용 VLM 은 거른다. 기준표 없음."""
        em = next(t for t in CFG["topics"] if t["id"] == "embed")
        emb = dict(aid="2612.80001", pub="2026-12-10T10:00:00Z", cat="cs.CL",
                   title="A Multilingual Text Embedding Model and Reranker for Technical Documents",
                   abstract="We train a text embedding model with hard negative mining and a cross-encoder reranker, and report "
                            "MTEB and BEIR retrieval nDCG@10 with Matryoshka dimensions on Korean and English documents.")
        rec = dict(aid="2612.80002", pub="2026-12-10T11:00:00Z", cat="cs.IR",
                   title="Reranking for Sequential Recommendation",
                   abstract="A reranker for recommender systems improves click-through rate with user embedding features.")
        ids = [i.id for i in radar.arxiv_items(em, radar.parse_arxiv(feed(emb, rec, SEM_ROUTER, GENERIC_VLM)))]
        self.assertEqual(ids, ["arxiv:2612.80001"])
        self.assertEqual(em["short"], "임베딩")
        self.assertNotIn("reference", em)          # MTEB 는 기계로 읽을 정적 표가 없어 원문 수치(자체 발표)로 쓴다
        self.assertGreaterEqual(em["reserve_non_paper"], 1)

    def test_embed_hf_watch(self):
        """지켜보는 조직의 임베딩·리랭커만 잡는다 — 같은 조직의 OCR·LLM 은 빼고, 양자화본만 새로 올라온 계열도 뺀다."""
        em = next(t for t in CFG["topics"] if t["id"] == "embed")
        now = datetime(2026, 12, 15, 9, 0, tzinfo=KST)
        nv = [hf_row("nvidia/Nemotron-3.5-Embed-8B-BF16", "2026-12-08T00:00:00Z", "2026-12-09T09:37:00Z", 49,
                     ["license:other", "vllm"], "visual-document-retrieval"),
              hf_row("nvidia/Nemotron-3.5-Embed-8B-NVFP4", "2026-12-08T00:00:00Z", "2026-12-09T09:40:00Z", 9,
                     pipeline="visual-document-retrieval"),
              hf_row("nvidia/NVIDIA-Nemotron-3.5-Bolt-E4B-BF16", "2026-12-04T00:00:00Z", likes=98, pipeline="text-generation")]
        ai2 = [hf_row("allenai/specter3-large", "2026-12-09T00:00:00Z", likes=8, tags=["license:apache-2.0"],
                      pipeline="feature-extraction")]
        jina = [hf_row("jinaai/jina-ocr-v1", "2026-12-01T00:00:00Z", likes=212),
                hf_row("jinaai/jina-reranker-v4-GGUF", "2026-12-02T00:00:00Z", likes=5, pipeline="text-ranking")]
        items = radar.hf_items(em, {"nvidia": nv, "allenai": ai2, "jinaai": jina}, {}, now, CFG, 30)
        got = {i.id: i for i in items}
        self.assertEqual(set(got), {"hf:nvidia/Nemotron-3.5-Embed-8B-BF16", "hf:allenai/specter3-large"})
        self.assertIn("+변형 1", got["hf:nvidia/Nemotron-3.5-Embed-8B-BF16"].facts)   # NVFP4 는 같은 계열로 묶인다
        self.assertIn("vLLM", got["hf:nvidia/Nemotron-3.5-Embed-8B-BF16"].facts)

    def test_embed_groups_sizes(self):
        """임베딩 주제(group_sizes)는 크기만 다른 같은 계열을 한 항목으로 묶는다. 다른 주제는 예전처럼 크기별로 둔다."""
        em = next(t for t in CFG["topics"] if t["id"] == "embed")
        now = datetime(2026, 12, 15, 9, 0, tzinfo=KST)
        tc = [hf_row("tencent/WeMM-Embedding-Omni-0.9B", "2026-12-07T00:00:00Z", likes=41),
              hf_row("tencent/WeMM-Embedding-Omni-9B", "2026-12-07T00:00:00Z", likes=20),
              hf_row("tencent/WeMM-Embedding-Omni-35B-A3B", "2026-12-07T00:00:00Z", likes=17)]
        qw = [hf_row("Qwen/Qwen3-Embedding-0.6B", "2026-12-10T00:00:00Z", likes=300),
              hf_row("Qwen/Qwen3-Embedding-8B", "2026-12-10T00:00:00Z", likes=200),
              hf_row("Qwen/Qwen3-Reranker-0.6B", "2026-12-10T00:00:00Z", likes=90)]
        ai2 = [hf_row("allenai/specter3-base", "2026-12-04T00:00:00Z", likes=9),
               hf_row("allenai/specter3-large", "2026-12-04T00:00:00Z", likes=8),
               hf_row("allenai/specter3-late", "2026-12-04T00:00:00Z", likes=6)]
        items = radar.hf_items(em, {"tencent": tc, "Qwen": qw, "allenai": ai2}, {}, now, CFG, 30)
        got = {i.id: i.facts for i in items}
        self.assertEqual(set(got), {"hf:tencent/WeMM-Embedding-Omni-0.9B", "hf:Qwen/Qwen3-Embedding-0.6B",
                                    "hf:Qwen/Qwen3-Reranker-0.6B", "hf:allenai/specter3-base"})
        self.assertIn("+변형 2", got["hf:tencent/WeMM-Embedding-Omni-0.9B"])    # 대표는 좋아요가 가장 많은 크기
        self.assertIn("+변형 1", got["hf:Qwen/Qwen3-Embedding-0.6B"])            # 임베딩·리랭커는 다른 계열
        self.assertEqual(radar.size_family("WeMM-Embedding-Omni-35B-A3B"), "WeMM-Embedding-Omni")
        self.assertEqual(radar.size_family("KURE-Sparse-nano"), "KURE-Sparse")
        self.assertEqual(radar.size_family("bge-m3"), "bge-m3")                   # m3 는 크기가 아니다
        self.assertEqual(radar.size_family("multilingual-e5-large-instruct"), "multilingual-e5-large-instruct")
        ocr_rows = [hf_row("ibm-granite/granite-docling-v2-2b", "2026-12-10T00:00:00Z", likes=50),
                    hf_row("ibm-granite/granite-docling-v2-500m", "2026-12-10T00:00:00Z", likes=40)]
        self.assertEqual(len(radar.hf_items(OCR, {"ibm-granite": ocr_rows}, {}, now, CFG, 30)), 2)   # OCR 은 크기별 그대로

    def test_full_precision_is_base_model(self):
        """본 모델을 '-BF16' 으로 올리는 곳(NVIDIA) — BF16·FP16 표기만 붙은 이름은 변형이 아니다. 양자화 표기가 섞이면 변형."""
        d = radar.re.compile(CFG["derivative_re"], radar.re.I)
        self.assertFalse(radar.is_variant("Nemotron-3.5-Embed-8B-BF16", d))
        self.assertFalse(radar.is_variant("Some-Model-7B-fp16", d))
        self.assertTrue(radar.is_variant("NVIDIA-Nemotron-3.5-Bolt-E4B-BF16-DFlash-NVFP4", d))
        self.assertTrue(radar.is_variant("Qwen3-Embedding-0.6B-GGUF", d))
        self.assertTrue(radar.is_variant("granite-docling-v2-2b-mlx", d))
        self.assertFalse(radar.is_variant("granite-embedding-311m-multilingual-r2", d))

    def test_topics_well_formed(self):
        """주제마다 id·제목·짧은 이름(메일 제목·생존 신고)·우리 과제가 있고, id 는 겹치지 않는다."""
        ids = [t["id"] for t in CFG["topics"]]
        self.assertEqual(ids, ["ocr", "l2", "domain", "vlm", "swarm", "tools", "embed"])  # 겹치는 항목은 앞 주제에 둔다(collect)
        for t in CFG["topics"]:
            self.assertTrue(t["title"] and t["short"] and t["focus"], t["id"])
            self.assertGreaterEqual(t["arxiv"]["min_strong"], 1, t["id"])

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
        self.assertEqual(g.extra["published"], "2026-11-30T16:53:44+00:00")     # 발표일: 지켜보는 조직은 수정 시각(11/23 비공개 생성 아님)

    def test_hf_published_other_org_uses_created(self):
        now = datetime(2026, 12, 1, 7, 45, tzinfo=KST)
        rows = [hf_row("someone/ocr-parser-1b", "2026-11-28T00:00:00Z", "2026-11-30T12:00:00Z", 40)]
        items = radar.hf_items(OCR, {}, {"ocr": rows}, now, CFG, 30)
        self.assertEqual([i.extra["published"] for i in items], ["2026-11-28T00:00:00+00:00"])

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

    def test_select_new(self):
        now = datetime(2026, 12, 1, 7, 45, tzinfo=KST)
        fresh = radar.Item("a", "ocr", "paper", "t", "u", now - timedelta(days=2))
        stale = radar.Item("b", "ocr", "paper", "t", "u", now - timedelta(days=9))
        seen = radar.Item("c", "ocr", "paper", "t", "u", now - timedelta(days=1))
        got = radar.select_new([fresh, stale, seen], {"c": "2026-11-30"}, now, CFG["lookback_days"])
        self.assertEqual([i.id for i in got], ["a"])
        # 주제별 창: domain 논문은 30일(새 주제 첫날 최근 4주 치), 다른 주제는 기본 7일 그대로
        dom = radar.Item("d", "domain", "paper", "t", "u", now - timedelta(days=20))
        tw = radar.topic_windows_for(CFG, CFG["lookback_days"])
        got = radar.select_new([fresh, stale, dom], {}, now, CFG["lookback_days"], tw)
        self.assertEqual([i.id for i in got], ["a", "d"])
        self.assertEqual(tw["ocr"], CFG["lookback_days"])

    def test_send_error_redacts_token(self):
        h = FakeHttp([], send_fail=(401, {"description": "Unauthorized for SECRET123"}))
        with self.assertRaises(radar.SendError) as cm:
            radar.send_telegram(h, "SECRET123", "1", "hi")
        self.assertNotIn("SECRET123", str(cm.exception))
        h = FakeHttp([], send_fail=(403, {"description": "Forbidden: bot can't initiate conversation with a user"}))
        with self.assertRaises(radar.SendError) as cm:
            radar.send_telegram(h, "T", "1", "hi")
        self.assertIn("시작", str(cm.exception))


class SendRetryTest(unittest.TestCase):
    """2026-12-23 — 7건 중 6번째에서 연결이 한 번 끊겨 뒤의 2건이 빠진 일. 재시도하되 같은 메시지를 두 번 보내지 않는다."""

    def test_retries_until_connected(self):
        h, log = FakeHttp([], send_script=[DOWN, (502, {}), None]), []
        self.assertEqual(radar.send_telegram(h, "SECRET123", "1", "hi", log.append), 101)
        self.assertEqual((h.sent, h.waits), (["hi"], list(radar.RETRY_WAITS[:2])))
        self.assertIn("Connection reset by peer", log[0])                       # 끊긴 이유가 로그에 남는다
        self.assertNotIn("SECRET123", "\n".join(log))

    def test_rate_limit_waits_as_told(self):
        h = FakeHttp([], send_script=[(429, {"description": "Too Many Requests", "parameters": {"retry_after": 7}}), None])
        self.assertEqual(radar.send_telegram(h, "T", "1", "hi"), 101)
        self.assertEqual(h.waits, [7])

    def test_gives_up_after_all_retries(self):
        h = FakeHttp([], send_fail=DOWN)
        with self.assertRaises(radar.SendError) as cm:
            radar.send_telegram(h, "T", "1", "hi")
        self.assertTrue(cm.exception.outage)
        self.assertEqual((h.calls, h.waits), (len(radar.RETRY_WAITS) + 1, list(radar.RETRY_WAITS)))

    def test_no_retry_when_it_may_have_arrived_or_content_is_wrong(self):
        for fail in (NO_REPLY, (400, {"description": "Bad Request: can't parse entities"}), (401, {"description": "Unauthorized"})):
            h = FakeHttp([], send_fail=fail)
            with self.assertRaises(radar.SendError) as cm:
                radar.send_telegram(h, "T", "1", "hi")
            self.assertFalse(cm.exception.outage)
            self.assertEqual((h.calls, h.waits), (1, []))

    def test_post_form_tells_unsent_from_no_reply(self):
        """실제 소켓(127.0.0.1)으로 — 연결 거부는 unsent, 받고 나서 끊으면 전달 여부 모름."""
        srv = socket.create_server(("127.0.0.1", 0))
        url = f"http://127.0.0.1:{srv.getsockname()[1]}/"

        def take_then_hang_up():
            c, _ = srv.accept()
            with c:
                while b"text=hi" not in c.recv(65536):
                    pass
        with mock.patch.dict(os.environ, {"no_proxy": "*"}):
            t = threading.Thread(target=take_then_hang_up, daemon=True)
            t.start()
            code, body = radar.Http().post_form(url, {"text": "hi"}, timeout=5)
            t.join(5)
            self.assertEqual((code, body.get("unsent")), (0, None))
            self.assertTrue(body["description"].startswith("응답 없음"))
            srv.close()
            code, body = radar.Http().post_form(url, {"text": "hi"}, timeout=5)
        self.assertEqual((code, body.get("unsent")), (0, True))
        self.assertTrue(body["description"].startswith("연결 실패"))


class RunTest(unittest.TestCase):
    ENV = {"WORK_BOT_TOKEN": "T", "TELEGRAM_CHAT_ID": "1"}

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.state = os.path.join(self.tmp, "state.json")
        self.latest = os.path.join(self.tmp, "latest.json")
        self.inbox = os.path.join(self.tmp, "inbox.json")
        self.briefs = os.path.join(self.tmp, "briefs.json")
        self.log = []

    def go(self, mode, http, now, env=None):
        return radar.run(mode, http, env if env is not None else self.ENV, now, CFG, self.state, self.latest,
                         out=self.log.append, inbox_path=self.inbox, briefs_path=self.briefs)

    def summarize(self, table=BRIEFS_DAY, skip=()):
        radar.save_json(self.briefs, make_briefs(radar.load_json(self.inbox), table, skip))

    def day(self, now, routes=None, table=BRIEFS_DAY, skip=()):
        """하루 흐름: 수집(normal) → 요약 → 발송(send). 발송 단계의 FakeHttp 를 돌려준다."""
        self.assertEqual(self.go("normal", FakeHttp(routes or routes_day1()), now), 0)
        self.summarize(table, skip)
        h = FakeHttp([])
        self.go("send", h, now + timedelta(minutes=15))
        return h

    def test_bootstrap_then_daily(self):
        d1 = datetime(2026, 12, 1, 11, 40, tzinfo=KST)
        h = FakeHttp(routes_day1())
        self.assertEqual(self.go("normal", h, d1), 0)                 # 상태 없음 → bootstrap 수집
        self.assertEqual(h.sent, [])                                   # 수집 단계는 소식을 보내지 않는다
        inbox = radar.load_json(self.inbox)
        self.assertEqual([t["id"] for t in inbox["topics"]], ["ocr", "l2", "embed"])
        # OCR 이 이름이 안 맞아 뺀 IBM 임베딩 모델은 임베딩 주제(2026-12-15)가 가져간다(막 공개된 지켜보는 조직 모델)
        self.assertEqual([e["item"]["id"] for e in inbox["topics"][2]["items"]],
                         ["hf:ibm-granite/granite-embedding-748m-vision-r2"])
        ocr_ids = [e["item"]["id"] for e in inbox["topics"][0]["items"]]
        self.assertEqual(ocr_ids, ["hf:ibm-granite/granite-docling-v2-2b", "hf:davanstrien/ocr-decision-0.8b",
                                   "arxiv:2611.37727"])                # 모델 → 논문 순, 좋아요 순
        self.assertIn("[모델 카드 발췌]", inbox["topics"][0]["items"][0]["evidence"])
        self.assertTrue(inbox["first"])
        self.assertEqual(self.go("send", FakeHttp([]), d1), 1)          # 요약 전에는 발송 안 함
        self.summarize()
        hs = FakeHttp([])
        self.assertEqual(self.go("send", hs, d1 + timedelta(minutes=12)), 0)
        self.assertEqual(len(hs.sent), 2)                              # OCR·L2 주제별 별도 메시지
        ocr, l2 = hs.sent
        self.assertIn("첫 알림", ocr)
        self.assertIn("후보 3건 중 2건 선별", ocr)
        self.assertIn("<b>1. [주목] ibm-granite/granite-docling-v2-2b</b>", ocr)   # 중요도 순, 5 는 '주목'
        self.assertIn("2.68B", ocr)
        self.assertIn("무엇 — IBM 의 2B 문서 변환 VLM", ocr)
        self.assertIn("SOTA 대비 — 공개 벤치 수치 없음", ocr)
        self.assertIn("Granite Docling V2: Technical Report", ocr)
        self.assertIn("제외 1건: ocr-decision-0.8b(소규모 변경)", ocr)   # 중요도 2 는 사유와 함께 한 줄
        self.assertNotIn("One Vision-Language Model", ocr)          # OCRBench 언급만 한 범용 VLM 제외
        self.assertNotIn("GGUF", ocr)                                  # 커뮤니티 양자화본 제외
        self.assertNotIn("fresh-ocr-test", ocr)                        # 좋아요 부족
        self.assertNotIn("granite-docling-258M", ocr)                  # 오래된 모델
        self.assertIn("Semantic Routing", l2)
        self.assertNotIn("Expert Routing", l2)                         # MoE 라우팅 제외
        self.assertIn("v0.4.0", l2)
        self.assertIn("성능 변화 — 공개 벤치 수치 없음", l2)            # 릴리스는 '이전 대비 변화' 이름표
        self.assertNotIn("v0.3.0", l2)                                 # 창 밖 릴리스
        st = radar.load_json(self.state)
        self.assertEqual(st["processed_date"], "2026-12-01")
        self.assertEqual(st["sent_inbox_date"], "2026-12-01")
        self.assertIn("hf:ibm-granite/granite-docling-v2-2b", st["seen"])
        self.assertIn("arxiv:2611.37727", st["seen"])
        self.assertIn("hf:davanstrien/ocr-decision-0.8b", st["seen"])       # 제외한 것도 다시 안 본다
        latest = radar.load_json(self.latest)
        self.assertEqual([x["message_id"] for x in latest["sent"]], [101, 102])  # 발송 확인용 message_id 기록
        self.assertEqual(latest["brief"]["ocr"]["dropped"], [["hf:davanstrien/ocr-decision-0.8b", "소규모 변경"]])
        self.assertEqual(latest["brief"]["embed"]["kept"], [])            # 선별된 항목이 없는 주제는 메시지를 안 보낸다
        self.assertIn("hf:ibm-granite/granite-embedding-748m-vision-r2", st["seen"])
        # 같은 날 다시 → 수집도 발송도 안 함
        h2 = FakeHttp(routes_day1())
        self.assertEqual(self.go("normal", h2, d1 + timedelta(hours=1)), 0)
        self.assertEqual(h2.calls, 0)
        h2 = FakeHttp([])
        self.assertEqual(self.go("send", h2, d1 + timedelta(hours=1)), 0)
        self.assertEqual(h2.sent, [])
        # 다음 날 07:45 — 새 모델 1개만
        r2 = routes_day1()
        r2.insert(0, ("author=datalab-to", [hf_row("datalab-to/indra-ocr-2", "2026-12-01T20:00:00Z", likes=40,
                                                    tags=["license:openrail", "vllm"])]))
        h3 = self.day(datetime(2026, 12, 2, 7, 45, tzinfo=KST), r2)
        self.assertEqual(len(h3.sent), 1)
        self.assertIn("indra-ocr-2", h3.sent[0])
        self.assertIn("후보 1건 중 1건 선별", h3.sent[0])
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
        self.assertFalse(os.path.exists(self.inbox))
        self.assertTrue(any(x.startswith("   - hf:ibm-granite") for x in self.log))   # 미리보기는 요약 대상 목록

    def test_missing_secret_keeps_items(self):
        d = datetime(2026, 12, 1, 7, 45, tzinfo=KST)
        self.go("normal", FakeHttp(routes_day1()), d, env={})
        self.summarize()
        h = FakeHttp([])
        self.assertEqual(self.go("send", h, d, env={}), 0)
        self.assertEqual(h.sent, [])
        self.assertNotIn("sent_inbox_date", radar.load_json(self.state))   # 시크릿이 생기면 send 로 다시
        self.assertTrue(any("WORK_BOT_TOKEN" in x for x in self.log))

    def test_send_failure_not_marked_processed(self):
        d = datetime(2026, 12, 1, 7, 45, tzinfo=KST)
        self.go("normal", FakeHttp(routes_day1()), d)
        self.summarize()
        h = FakeHttp([], send_fail=(403, {"description": "Forbidden: bot can't initiate conversation"}))
        self.assertEqual(self.go("send", h, d), 1)
        st = radar.load_json(self.state)
        self.assertNotIn("sent_inbox_date", st)
        # 발송이 실패한 OCR·L2 항목은 본 것으로 남기지 않는다(다음 send 에서 통째로 다시). 메시지가 없던(전부 제외된)
        # 임베딩 주제의 판정만 남는다.
        self.assertEqual(st["seen"], {"hf:ibm-granite/granite-embedding-748m-vision-r2": "2026-12-01"})

    def test_resend_sends_only_missing_topics(self):
        """OCR 은 나가고 L2 에서 장애가 이어짐 → 다시 send 하면 L2 만 간다."""
        d = datetime(2026, 12, 1, 7, 45, tzinfo=KST)
        self.go("normal", FakeHttp(routes_day1()), d)
        # OCR 항목 하나와 임베딩 항목은 요약이 빠짐 → '보류' 횟수가 다시 보낼 때 두 번 세이지 않는지 본다
        self.summarize(skip=("ocr-decision-0.8b", "granite-embedding"))
        h = FakeHttp([], send_script=[None], send_fail=DOWN)
        self.assertEqual(self.go("send", h, d + timedelta(minutes=15)), 1)
        self.assertEqual(len(h.sent), 1)
        st = radar.load_json(self.state)
        self.assertNotIn("sent_inbox_date", st)
        self.assertNotIn("arxiv:2611.40002", st["seen"])
        once = dict(st["retry"])
        self.assertEqual(once, {"hf:davanstrien/ocr-decision-0.8b": 1, "hf:ibm-granite/granite-embedding-748m-vision-r2": 1})
        first = h.sent[0]

        h = FakeHttp([])
        self.assertEqual(self.go("send", h, d + timedelta(hours=3)), 0)
        self.assertEqual(len(h.sent), 1)
        self.assertIn("Semantic Routing", h.sent[0])                            # 빠진 L2 만
        self.assertNotEqual(h.sent[0], first)
        st = radar.load_json(self.state)
        self.assertEqual(st["sent_inbox_date"], "2026-12-01")
        self.assertEqual(st["retry"], once)
        self.assertIn("arxiv:2611.40002", st["seen"])
        self.assertEqual([x["topic"] for x in st["sent_log"]], ["ocr", "l2"])
        latest = radar.load_json(self.latest)
        self.assertEqual([x["topic"] for x in latest["sent"]], ["ocr", "l2"])     # 앞선 발송 기록도 남긴다
        self.assertEqual(latest["messages"], [first, h.sent[0]])
        arch = radar.load_json(radar.weekly_paths(self.state)[0])["items"]
        self.assertEqual({e["topic"] for e in arch}, {"ocr", "l2"})
        h = FakeHttp([])                                                         # 다 나간 뒤에는 다시 안 보냄
        self.assertEqual(self.go("send", h, d + timedelta(hours=4)), 0)
        self.assertEqual(h.sent, [])

    def test_one_bad_message_does_not_block_the_rest(self):
        d = datetime(2026, 12, 1, 7, 45, tzinfo=KST)
        self.go("normal", FakeHttp(routes_day1()), d)
        self.summarize()
        h = FakeHttp([], send_script=[(400, {"description": "Bad Request: can't parse entities"}), None])
        self.assertEqual(self.go("send", h, d), 1)                               # 실패는 실패로 남기되
        self.assertEqual([x["topic"] for x in radar.load_json(self.latest)["sent"]], ["l2"])   # 다음 주제는 보낸다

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
        self.assertEqual(radar.load_json(self.inbox)["topics"], [])     # 빈 inbox — 요약 작업은 할 일 없음
        h = FakeHttp(quiet)
        self.go("normal", h, datetime(2026, 12, 8, 7, 45, tzinfo=KST))
        self.assertEqual(h.sent, [])                                   # 화요일·평일엔 조용히

    def test_missing_summary_two_days_alerts_once(self):
        radar.save_json(self.state, {"version": 1, "seen": {}, "sent_log": [], "consecutive_fail": 0})
        for d in (1, 2):                                               # 요약 작업이 이틀 안 옴
            h = FakeHttp(routes_day1())
            self.go("normal", h, datetime(2026, 12, d, 7, 45, tzinfo=KST))
            self.assertEqual(h.sent, [])
        self.assertEqual(radar.load_json(self.state)["brief_fail_days"], 1)
        h = FakeHttp(routes_day1())
        self.go("normal", h, datetime(2026, 12, 3, 7, 45, tzinfo=KST))
        self.assertEqual(len(h.sent), 1)
        self.assertIn("선별·요약 단계 2일 연속 비어 있음", h.sent[0])
        self.summarize()                                               # 회복 — 밀린 항목을 골라 보낸다
        hs = FakeHttp([])
        self.assertEqual(self.go("send", hs, datetime(2026, 12, 3, 8, 0, tzinfo=KST)), 0)
        self.assertEqual(len(hs.sent), 2)
        h = FakeHttp(routes_day1())
        self.go("normal", h, datetime(2026, 12, 4, 7, 45, tzinfo=KST))
        self.assertEqual(h.sent, [])
        self.assertEqual(radar.load_json(self.state)["brief_fail_days"], 0)

    def test_partial_summary_retries_then_gives_up(self):
        radar.save_json(self.state, {"version": 1, "seen": {}, "sent_log": [], "consecutive_fail": 0})
        h = self.day(datetime(2026, 12, 1, 7, 45, tzinfo=KST), skip=["Granite Docling V2: Technical Report"])
        self.assertIn("요약 보류 1건", h.sent[0])
        st = radar.load_json(self.state)
        self.assertNotIn("arxiv:2611.37727", st["seen"])
        self.assertEqual(st["retry"], {"arxiv:2611.37727": 1})
        r2 = routes_day1()
        r2.insert(0, ("author=datalab-to", [hf_row("datalab-to/indra-ocr-2", "2026-12-01T20:00:00Z", likes=40)]))
        h = self.day(datetime(2026, 12, 2, 7, 45, tzinfo=KST), r2, skip=["Granite Docling V2"])
        self.assertIn("indra-ocr-2", h.sent[0])
        st = radar.load_json(self.state)
        self.assertIn("arxiv:2611.37727", st["seen"])                  # 이틀 요약이 없으면 접는다
        self.assertEqual(st["retry"], {})

    def test_redo_rebuilds_today_and_allows_resend(self):
        radar.save_json(self.state, {"version": 1, "seen": {}, "sent_log": [], "consecutive_fail": 0})
        d1 = datetime(2026, 12, 1, 7, 45, tzinfo=KST)
        self.assertEqual(len(self.day(d1).sent), 2)
        self.assertEqual(self.go("redo", FakeHttp(routes_day1()), datetime(2026, 12, 1, 15, 0, tzinfo=KST)), 0)  # 창 밖이어도
        ids = [e["item"]["id"] for t in radar.load_json(self.inbox)["topics"] for e in t["items"]]
        self.assertIn("hf:ibm-granite/granite-docling-v2-2b", ids)      # 오늘 본 것도 다시 모은다
        self.summarize()
        h = FakeHttp([])
        self.assertEqual(self.go("send", h, datetime(2026, 12, 1, 15, 10, tzinfo=KST)), 0)
        self.assertEqual(len(h.sent), 2)
        h = FakeHttp(routes_day1())
        self.assertEqual(self.go("redo_dry", h, datetime(2026, 12, 1, 15, 20, tzinfo=KST)), 0)
        self.assertEqual(h.sent, [])

    def test_check_mode(self):
        d = datetime(2026, 12, 1, 7, 45, tzinfo=KST)
        self.go("normal", FakeHttp(routes_day1()), d)
        inbox = radar.load_json(self.inbox)
        b = make_briefs(inbox)
        self.assertEqual(self.go("check", FakeHttp([]), d), 1)          # briefs.json 없음
        radar.save_json(self.briefs, b)
        self.assertEqual(self.go("check", FakeHttp([]), d), 0)
        self.assertTrue(any("문제 0개" in x for x in self.log))
        gid = "hf:ibm-granite/granite-docling-v2-2b"
        b["items"][gid]["perf"] = "OmniDocBench 99.9 로 1위"           # 근거에 없는 숫자
        b["items"]["hf:davanstrien/ocr-decision-0.8b"]["drop_reason"] = ""
        b["items"]["hf:nope/ghost"] = brief(3, "x")
        del b["items"]["arxiv:2611.37727"]
        b["items"]["arxiv:2611.40002"]["what"] = "가" * 130
        radar.save_json(self.briefs, b)
        self.log.clear()
        self.assertEqual(self.go("check", FakeHttp([]), d), 1)
        joined = "\n".join(self.log)
        for frag in ("99.9", "drop_reason 없음", "hf:nope/ghost: inbox 에 없는 항목", "arxiv:2611.37727: 요약 없음", "130자"):
            self.assertIn(frag, joined)

    def test_arxiv_blocked_uses_hf_papers(self):
        radar.save_json(self.state, {"version": 1, "seen": {}, "sent_log": [], "consecutive_fail": 0})
        hfp = [{"paper": {"id": "2611.40002", "title": SEM_ROUTER["title"], "summary": SEM_ROUTER["abstract"],
                          "publishedAt": "2026-11-29T09:00:00.000Z", "upvotes": 3}},
               {"paper": {"id": "2508.21141", "title": "Adaptive LLM Routing under Budget Constraints",
                          "summary": "LLM routing with a learned router.", "publishedAt": "2025-08-28T18:18:19.000Z"}}]
        r = [("export.arxiv.org", RuntimeError("HTTP 403")), ("api/papers/search?q=LLM", hfp)] + routes_day1()
        h = self.day(datetime(2026, 12, 1, 7, 45, tzinfo=KST), r)
        l2 = h.sent[-1]
        self.assertIn("Semantic Routing", l2)                          # 막힌 arXiv 대신 HF 논문 검색으로
        self.assertNotIn("Budget Constraints", l2)                     # 창 밖(2025) 논문은 안 나옴
        n_arxiv = sum(1 for t in CFG["topics"] if t.get("arxiv"))     # 주제마다 arXiv 1회 — 막히면 주제 수만큼 실패
        self.assertIn(f"arXiv {n_arxiv}건(HF 논문 검색으로 보완)", l2)

    def test_bad_mode(self):
        self.assertEqual(self.go("rm -rf", FakeHttp([]), datetime(2026, 12, 1, 7, 45, tzinfo=KST)), 2)

    def test_send_archives_sent_items_for_weekly(self):
        """일일 발송분(중요도 3 이상)만 검증된 요약과 함께 보관되고, 다음 월요일 주간 요약의 재료가 된다."""
        self.day(datetime(2026, 12, 1, 7, 45, tzinfo=KST))
        arc = radar.load_json(radar.weekly_paths(self.state)[0])
        ids = {e["item"]["id"]: e for e in arc["items"]}
        self.assertIn("hf:ibm-granite/granite-docling-v2-2b", ids)
        self.assertIn("arxiv:2611.40002", ids)
        self.assertNotIn("hf:davanstrien/ocr-decision-0.8b", ids)             # 제외(중요도 2)는 보관 안 함
        g = ids["hf:ibm-granite/granite-docling-v2-2b"]
        self.assertEqual((g["date"], g["topic"], g["s"]["importance"]), ("2026-12-01", "ocr", 5))
        self.assertEqual(g["s"]["what"], "IBM 의 2B 문서 변환 VLM")
        self.assertNotIn("tags", g["item"]["extra"])                            # 메시지에 안 쓰는 태그는 뺀다
        self.assertEqual(g["item"]["extra"].get("arxiv"), ["2611.37727"])       # 논문 링크용은 남긴다
        h = FakeHttp([])
        self.assertEqual(self.go("weekly", h, datetime(2026, 12, 7, 8, 45, tzinfo=KST)), 0)
        self.assertEqual(len(h.sent), 1)
        self.assertIn("기술 레이더 주간 요약</b> · 11/30(월)~12/06(일)", h.sent[0])
        self.assertIn("지난주 발송 4건(OCR 2 · L2 2) 중 핵심 3건", h.sent[0])      # weekly.json 없음 → 중요도 4 이상
        self.assertIn("<b>1. [주목] ibm-granite/granite-docling-v2-2b</b>", h.sent[0])
        self.assertIn('<a href="https://arxiv.org/abs/2611.37727">논문</a>', h.sent[0])
        self.assertNotIn("semantic-router v0.4.0", h.sent[0])                   # 중요도 3 은 기본 선별에서 빠짐

    def test_send_failure_does_not_archive(self):
        d = datetime(2026, 12, 1, 7, 45, tzinfo=KST)
        self.go("normal", FakeHttp(routes_day1()), d)
        self.summarize()
        self.go("send", FakeHttp([], send_fail=(500, {"description": "boom"})), d)
        self.assertIsNone(radar.load_json(radar.weekly_paths(self.state)[0], None))


def arc(day, topic, iid, imp, kind="paper", title=None, what="무엇", perf="공개 벤치 수치 없음", diff="", for_us="",
        facts=()):
    return {"date": day, "topic": topic,
            "item": {"id": iid, "topic": topic, "kind": kind, "title": title or iid, "url": f"https://example.com/{iid}",
                     "when": f"{day}T01:00:00+00:00", "score": 0, "facts": list(facts), "extra": {}},
            "s": {"importance": imp, "what": what, "perf": perf, "diff": diff, "for_us": for_us}}


class WeeklyTest(unittest.TestCase):
    """주간 요약(2026-12-14 요청) — 지난주 일일 발송분에서 핵심만 다시 보낸다."""
    ENV = {"WORK_BOT_TOKEN": "T", "TELEGRAM_CHAT_ID": "1"}
    MON = datetime(2026, 12, 14, 8, 45, tzinfo=KST)

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.state = os.path.join(self.tmp, "state.json")
        self.archive, self.weekly, self.wlatest = radar.weekly_paths(self.state)
        self.log = []

    def go(self, mode, http, now=None, env=None):
        return radar.run(mode, http, env if env is not None else self.ENV, now or self.MON, CFG, self.state,
                         os.path.join(self.tmp, "latest.json"), out=self.log.append,
                         inbox_path=os.path.join(self.tmp, "inbox.json"), briefs_path=os.path.join(self.tmp, "briefs.json"))

    def seed(self, rows=None):
        rows = rows if rows is not None else [
            arc("2026-12-06", "ocr", "arxiv:old", 5, title="Older week paper"),          # 지지난주 — 후보 아님
            arc("2026-12-08", "ocr", "hf:org/ocr-a", 5, kind="model", what="OCR A 0.9B 모델",
                perf="OmniDocBench Overall 97.43 vs PaddleOCR-VL-1.6 96.34 (공식 리더보드)", facts=["0.9B"]),
            arc("2026-12-09", "ocr", "arxiv:ocr-b", 4, what="OCR B 논문"),
            arc("2026-12-10", "ocr", "arxiv:ocr-c", 4, what="OCR C 논문"),
            arc("2026-12-11", "ocr", "arxiv:ocr-d", 4, what="OCR D 논문"),
            arc("2026-12-11", "ocr", "arxiv:ocr-e", 3, what="OCR E 논문"),
            arc("2026-12-12", "swarm", "gh-rel:org/fw@v2", 4, kind="release", title="org/fw v2", what="프레임워크 v2"),
            arc("2026-12-13", "tools", "arxiv:tool-a", 3, what="툴 논문"),
            arc("2026-12-14", "l2", "arxiv:this-week", 5, title="This week paper"),       # 이번 주 — 후보 아님
        ]
        radar.save_json(self.archive, {"version": 1, "items": rows})

    def write_weekly(self, **kw):
        w = {"week": "2026-12-07", "by": "claude-scheduled",
             "picks": ["gh-rel:org/fw@v2", "hf:org/ocr-a", "arxiv:ocr-c"],
             "summary": {"ocr": "OmniDocBench 97.43 급 0.9B 모델이 나온 한 주", "swarm": "프레임워크 메이저 갱신"}}
        w.update(kw)
        radar.save_json(self.weekly, w)
        return w

    def test_last_week(self):
        lw = radar.curate.last_week
        self.assertEqual(lw(self.MON), ("2026-12-07", "2026-12-13"))
        self.assertEqual(lw(datetime(2026, 12, 15, 9, 0, tzinfo=KST)), ("2026-12-07", "2026-12-13"))   # 화요일에 다시 돌아도
        self.assertEqual(lw(datetime(2026, 12, 20, 23, 0, tzinfo=KST)), ("2026-12-07", "2026-12-13"))
        self.assertEqual(lw(datetime(2026, 12, 21, 0, 5, tzinfo=KST)), ("2026-12-14", "2026-12-20"))

    def test_weekly_with_claude_picks(self):
        self.seed()
        self.write_weekly()
        h = FakeHttp([])
        self.assertEqual(self.go("weekly", h), 0)
        self.assertEqual(len(h.sent), 1)
        m = h.sent[0]
        self.assertTrue(m.startswith("<b>기술 레이더 주간 요약</b> · 12/07(월)~12/13(일)\n"))
        self.assertIn("지난주 발송 7건(OCR 5 · 스웜 에이전트 1 · 특화 툴 1) 중 핵심 3건", m)
        self.assertNotIn("Older week", m)
        self.assertNotIn("This week paper", m)
        self.assertNotIn("중요도 순으로 골랐어요", m)
        # 주제 순서(OCR → 스웜)로 묶고 주제 안에서는 picks 순서, 번호는 이어서
        self.assertLess(m.index("<b>■ OCR·문서 파싱</b>"), m.index("<b>■ 스웜 에이전트 오케스트레이션</b>"))
        self.assertIn("<b>1. [주목] hf:org/ocr-a</b>", m)
        self.assertIn("<b>2. arxiv:ocr-c</b>", m)
        self.assertIn("<b>3. fw v2</b>", m)                                  # 릴리스는 저장소 소유자 생략
        self.assertIn("이번 주 — OmniDocBench 97.43 급 0.9B 모델이 나온 한 주", m)
        self.assertIn("SOTA 대비 — OmniDocBench Overall 97.43 vs PaddleOCR-VL-1.6 96.34 (공식 리더보드)", m)
        self.assertIn("성능 변화 — 공개 벤치 수치 없음", m)                       # 릴리스 이름표
        self.assertIn("발표 12/08", m)
        wl = radar.load_json(self.wlatest)
        self.assertEqual((wl["stage"], wl["week_start"], wl["week_end"], wl["ok"], wl["by"]),
                         ("weekly", "2026-12-07", "2026-12-13", True, "claude-scheduled"))
        self.assertEqual([p[0] for p in wl["picks"]], ["hf:org/ocr-a", "arxiv:ocr-c", "gh-rel:org/fw@v2"])
        self.assertEqual([s["message_id"] for s in wl["sent"]], [101])
        self.assertEqual(wl["messages"], h.sent)
        self.assertIsNone(radar.load_json(self.state, None))                    # 일일 상태 파일은 건드리지 않는다
        h2 = FakeHttp([])                                                        # 같은 주 다시 → 안 보냄
        self.assertEqual(self.go("weekly", h2, self.MON + timedelta(days=1)), 0)
        self.assertEqual(h2.sent, [])

    def test_weekly_default_when_missing_or_stale(self):
        self.seed()
        for stale in (None, {"week": "2026-11-30", "picks": ["arxiv:old"]}):
            if stale:
                radar.save_json(self.weekly, stale)
            if os.path.exists(self.wlatest):
                os.remove(self.wlatest)
            h = FakeHttp([])
            self.assertEqual(self.go("weekly", h), 0)
            m = h.sent[0]
            self.assertIn("중요도 순으로 골랐어요", m)
            self.assertIn("핵심 4건", m)                                          # 중요도 4 이상 · OCR 은 3건까지
            for frag in ("hf:org/ocr-a", "arxiv:ocr-b", "arxiv:ocr-c", "fw v2"):
                self.assertIn(frag, m)
            for frag in ("arxiv:ocr-d", "arxiv:ocr-e", "arxiv:tool-a"):
                self.assertNotIn(frag, m)
            self.assertEqual(radar.load_json(self.wlatest)["by"], "auto")

    def test_weekly_drops_unknown_picks_and_unsupported_numbers(self):
        self.seed()
        self.write_weekly(picks=["arxiv:old", "hf:org/ocr-a", "arxiv:ocr-b", "arxiv:ocr-c", "arxiv:ocr-d"],
                          summary={"ocr": "OmniDocBench 99.9 로 1위", "tools": "툴 소식"})
        h = FakeHttp([])
        self.assertEqual(self.go("weekly", h), 0)
        m = h.sent[0]
        self.assertNotIn("Older week", m)                                        # 지난주 발송분이 아닌 항목
        self.assertNotIn("arxiv:ocr-d", m)                                       # 주제당 3건 상한
        self.assertNotIn("99.9", m)                                              # 근거 없는 숫자가 든 한 줄은 지움
        self.assertNotIn("툴 소식", m)                                            # picks 에 없는 주제의 한 줄
        self.assertIn("핵심 3건", m)
        joined = "\n".join(self.log)
        self.assertIn("근거 없는 수치 ['99.9']", joined)

    def test_weekly_check_mode(self):
        self.seed()
        self.assertEqual(self.go("weekly_check", FakeHttp([])), 1)              # weekly.json 없음
        joined = "\n".join(self.log)
        self.assertIn("[후보] 2026-12-07~2026-12-13 일일 발송분 7건", joined)
        self.assertIn("weekly.json 없음", joined)
        self.assertIn("SOTA 대비 — OmniDocBench Overall 97.43", joined)        # 후보마다 요약을 보여 준다
        self.write_weekly()
        self.log.clear()
        self.assertEqual(self.go("weekly_check", FakeHttp([])), 0)
        joined = "\n".join(self.log)
        self.assertIn("문제 0개", joined)
        self.assertIn("----- 미리보기 -----", joined)
        self.write_weekly(week="2026-12-14", picks=["arxiv:old", "hf:org/ocr-a", "hf:org/ocr-a", "arxiv:ocr-b",
                                                     "arxiv:ocr-c", "arxiv:ocr-d"],
                          summary={"ocr": "가" * 120 + " 99.9", "l2": "라우팅"})
        self.log.clear()
        self.assertEqual(self.go("weekly_check", FakeHttp([])), 1)
        joined = "\n".join(self.log)
        for frag in ("week(2026-12-14)", "arxiv:old: 지난주 발송분에 없는 항목", "두 번", "ocr: 4건", "summary.ocr 1",
                     "['99.9']", "summary.l2: picks 에 이 주제 항목이 없음"):
            self.assertIn(frag, joined)

    def test_weekly_nothing_last_week(self):
        self.seed([arc("2026-12-14", "ocr", "arxiv:this-week", 5)])
        h = FakeHttp([])
        self.assertEqual(self.go("weekly", h), 0)
        self.assertEqual(h.sent, [])
        wl = radar.load_json(self.wlatest)
        self.assertEqual((wl["ok"], wl["messages"], wl["n_candidates"]), (True, [], 0))
        self.log.clear()
        self.assertEqual(self.go("weekly_check", FakeHttp([])), 0)
        self.assertIn("지난주 발송분 없음", "\n".join(self.log))

    def test_weekly_splits_long_digest(self):
        long = "가나다라마바사아자차카타파하 " * 6
        rows = [arc(f"2026-12-{8 + i % 5:02d}", t, f"arxiv:{t}-{i}", 5, what=long, perf=long, diff=long, for_us=long)
                for i, t in enumerate(["ocr", "l2", "domain", "vlm", "swarm", "tools"] * 2)]
        self.seed(rows)
        self.write_weekly(picks=[r["item"]["id"] for r in rows], summary={})
        h = FakeHttp([])
        self.assertEqual(self.go("weekly", h), 0)
        self.assertGreater(len(h.sent), 1)
        for i, m in enumerate(h.sent, 1):
            self.assertIn(f"({i}/{len(h.sent)})", m.split("\n", 1)[0])
            self.assertLessEqual(len(radar.re.sub(r"<[^>]+>", "", m)), radar.MSG_LIMIT)
        body = "\n".join(h.sent)
        for n in range(1, 11):
            self.assertIn(f"<b>{n}. [주목] ", body)                               # 번호는 메시지를 넘어 이어진다
        self.assertEqual(body.count("[주목]"), 10)                                # 상한 10건

    def test_weekly_send_failure_retries(self):
        self.seed()
        self.write_weekly()
        self.assertEqual(self.go("weekly", FakeHttp([], send_fail=(500, {"description": "boom"}))), 1)
        self.assertFalse(radar.load_json(self.wlatest)["ok"])
        h = FakeHttp([])
        self.assertEqual(self.go("weekly", h), 0)                                # 실패한 주는 다시 보낼 수 있다
        self.assertEqual(len(h.sent), 1)

    def test_weekly_resumes_after_first_part(self):
        long = "가나다라마바사아자차카타파하 " * 6
        rows = [arc(f"2026-12-{8 + i % 5:02d}", t, f"arxiv:{t}-{i}", 5, what=long, perf=long, diff=long, for_us=long)
                for i, t in enumerate(["ocr", "l2", "domain", "vlm", "swarm", "tools"] * 2)]
        self.seed(rows)
        self.write_weekly(picks=[r["item"]["id"] for r in rows], summary={})
        h = FakeHttp([], send_script=[None], send_fail=DOWN)
        self.assertEqual(self.go("weekly", h), 1)
        self.assertEqual(len(h.sent), 1)
        h2 = FakeHttp([])
        self.assertEqual(self.go("weekly", h2), 0)
        wl = radar.load_json(self.wlatest)
        self.assertEqual(h.sent + h2.sent, wl["messages"])                       # 첫 통은 다시 가지 않는다
        self.assertEqual((wl["ok"], len(wl["sent"])), (True, len(wl["messages"])))

    def test_archive_skips_items_trimmed_from_message(self):
        """일일 메시지에서 길이 때문에 '생략'된 항목(링크 없음)은 보관하지 않는다."""
        from types import SimpleNamespace
        a = radar.curate.item_from_dict(arc("2026-12-08", "ocr", "arxiv:shown", 4)["item"])
        b = radar.curate.item_from_dict(arc("2026-12-08", "ocr", "arxiv:trimmed", 3)["item"])
        s = {"importance": 4, "what": "x", "perf": "공개 벤치 수치 없음", "diff": "", "for_us": ""}
        br = SimpleNamespace(kept=[(a, s), (b, dict(s, importance=3))])
        text = f'<a href="{a.url}">논문</a>\n제외 1건: arxiv:trimmed(중요도 낮아 생략)'
        radar.archive_sent([({}, {"id": "ocr"}, br)], {"ocr": text}, "2026-12-08", self.MON, CFG, self.state,
                           self.log.append)
        ids = [e["item"]["id"] for e in radar.load_json(self.archive)["items"]]
        self.assertEqual(ids, ["arxiv:shown"])

    def test_weekly_missing_secret(self):
        self.seed()
        self.assertEqual(self.go("weekly", FakeHttp([]), env={}), 0)
        self.assertIsNone(radar.load_json(self.wlatest, None))                  # 다음에 다시 보낼 수 있게 기록 안 함


if __name__ == "__main__":
    unittest.main(verbosity=1)
