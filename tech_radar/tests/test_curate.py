"""tech_radar 선별·정제 단계 테스트 — 원문 발췌·기준표 파싱·수치 검증·모델 호출 대체·메시지 형식 (네트워크 없음)."""
import os
import re
import sys
import unittest
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import curate  # noqa: E402
import radar  # noqa: E402
from test_radar import FakeHttp, brief  # noqa: E402

KST = radar.KST
CFG = radar.load_json(radar.SETTINGS)
OCR = next(t for t in CFG["topics"] if t["id"] == "ocr")
L2 = next(t for t in CFG["topics"] if t["id"] == "l2")
NOW = datetime(2026, 12, 2, 7, 45, tzinfo=KST)

CARD = """---
license: other
base_model: Qwen/Qwen3.5-4B
---
<p align="center"><img src="logo.png"/> <a href="https://x">Blog</a></p>

OCRia-1 is a 4B vision-language model for document parsing. It reads a page image and writes Markdown.

## Installation
pip install something-long

## Benchmarks
| Model | olmOCR-bench | PulseBench-Tab |
|---|---:|---:|
| Infinity-Parser2-Pro (35B) | 90.2 | 82 |
| **OCRia-1 (4B)** | **90.5** | **84** |

## Citation
@article{x}
"""

ODB = """## Updates

[2026/11/26] Added Sangfor-OCR leaderboard results.

[2026/11/23] Added OvisOCR3 leaderboard results.

- [End-to-End Evaluation](#end-to-end-evaluation)

### End-to-End Evaluation

<table>
<caption>Comprehensive evaluation of document parsing on OmniDocBench (v1.6_full)</caption>
<thead><tr><th>Model Name</th><th>Methods</th><th>Size</th><th>Overall&#x2191;</th><th>Text<sup>Edit</sup>&#x2193;</th>
<th>Formula<sup>CDM</sup>&#x2191;</th><th>Table<sup>TEDS</sup>&#x2191;</th><th>Table<sup>TEDS-S</sup>&#x2191;</th>
<th>Read Order<sup>Edit</sup>&#x2193;</th></tr></thead>
<tbody>
<tr><td>Youtu-Parsing-Omni</td><td>Omni-modal Parser</td><td>5B</td><td><ins>97.11</ins></td><td>0.026</td><td>96.84</td><td><strong>97.13</strong></td><td>98.55</td><td>0.11</td></tr>
<tr><td>Sangfor-OCR</td><td>Specialized VLMs</td><td>1.2B</td><td><strong>97.12</strong></td><td>0.0288</td><td>98.5932</td><td>95.6527</td><td>97.5051</td><td>0.1174</td></tr>
""" + "".join(f"<tr><td>Filler-{i}</td><td>Specialized VLMs</td><td>1B</td><td>{90 - i}.00</td><td>0.05</td><td>90</td><td>90</td><td>90</td><td>0.2</td></tr>\n"
              for i in range(10)) + """<tr><td>MinerU2.5-Pro</td><td>Specialized VLMs</td><td>1.2B</td><td>75.75</td><td>0.036</td><td>97.45</td><td>93.42</td><td>95.92</td><td>0.120</td></tr>
<tr><td>Broken row</td><td>x</td><td>1B</td><td>-</td><td></td><td></td><td></td><td></td><td></td></tr>
</tbody>
</table>
"""

ARENA = """# Current Leaderboard

| Rank | Router | Affiliation | Acc-Cost Arena | Accuracy | Cost/1K Queries | Optimal Selection | Optimal Cost | Optimal Accuracy | Latency | Robustness |
|------|--------------------|-----------------------------|--------|----------|---------|-----------------|--------------|----------------|---------|------------|
| 🥇 | [Divyam](https://divyam.ai) | 👤&nbsp;[@samikd](https://github.com/samikd) | 77.19 | 80.83 | $0.66 | 17.06 | 19.96 | 93.29 | — | 75.71 |
| 🥈 | [BizRouter](https://bizrouter.ai) | 💼&nbsp;BizRouter | 77.08 | 81.66 | $1.00 | — | — | — | — | 97.38 |
| 10 | [vLLM‑SR](https://vllm-semantic-router.com/)&nbsp;[[Code]](https://github.com/vllm-project/semantic-router)&nbsp;[[HF]](https://huggingface.co/llm-semantic-router) | 🎓&nbsp;vLLM SR Team | 74.24 | 77.30 | $0.67 | 20.40 | 29.18 | 89.37 | — | 67.62 |
| 4 | [R\\*\\*2: Reasonometry Router]() | 👤&nbsp;[@sashakolpakov](https://github.com/sashakolpakov) | 76.16 | 78.97 | $0.48 | — | — | — | — | 99.76 |

> **Under review:** something
"""


def model_item(mid="llamaindex/OCRia-1", likes=286, arx="2611.00092"):
    return radar.Item(f"hf:{mid}", "ocr", "model", mid, f"https://huggingface.co/{mid}", NOW - timedelta(days=2), likes,
                      ["라이선스 별도 확인", "5.17B", f"좋아요 {likes}", f"논문 {arx}"],
                      {"tags": ["base_model:Qwen/Qwen3.5-4B", "license:other", f"arxiv:{arx}"], "arxiv": [arx],
                       "pipeline": "image-text-to-text"})


def release_item(repo, tag, days, body="Bug fixes."):
    return radar.Item(f"gh-rel:{repo}@{tag}", "ocr", "release", f"{repo} {tag}", f"https://github.com/{repo}/releases/tag/{tag}",
                      NOW - timedelta(days=days), 0, [(NOW - timedelta(days=days)).strftime("%m/%d")],
                      {"repo": repo, "body": body})


class TextTest(unittest.TestCase):
    def test_focus_card_keeps_intro_and_benchmarks(self):
        txt = curate.focus_card(CARD, 9000)
        self.assertIn("OCRia-1 is a 4B vision-language model", txt)
        self.assertIn("OCRia-1 (4B) | 90.5 | 84", txt)          # 표는 셀 단위로 남는다
        self.assertNotIn("pip install", txt)                       # 설치·인용 절은 뺀다
        self.assertNotIn("@article", txt)
        self.assertNotIn("license: other", txt)                    # 앞머리(태그로 이미 앎)
        self.assertNotIn("<img", txt)
        self.assertLessEqual(len(curate.focus_card(CARD * 30, 2000)), 2400)

    def test_md_to_text_html_table(self):
        self.assertEqual(curate.md_to_text("<tr><td>A</td><td>1.5</td></tr><tr><td>B</td><td>2</td></tr>"), "A | 1.5\nB | 2")

    def test_parse_json_obj(self):
        self.assertEqual(curate.parse_json_obj('```json\n{"importance": 4}\n```')["importance"], 4)
        with self.assertRaises(ValueError):
            curate.parse_json_obj("no json here")


class ReferenceTest(unittest.TestCase):
    def test_omnidocbench(self):
        ref = curate.parse_omnidocbench(ODB)
        self.assertEqual(ref["version"], "v1.6_full")
        self.assertEqual(ref["updated"], "2026-11-26")
        self.assertEqual([r["name"] for r in ref["rows"][:2]], ["Sangfor-OCR", "Youtu-Parsing-Omni"])   # Overall 순으로 다시 정렬
        self.assertEqual(ref["rows"][0]["rank"], 1)
        self.assertEqual(ref["rows"][0]["table_teds"], "95.6527")                                     # TEDS-S 와 섞이지 않음
        self.assertNotIn("Broken row", [r["name"] for r in ref["rows"]])
        self.assertEqual(curate.ref_headline(ref), "기준표: OmniDocBench v1.6_full 1위 Sangfor-OCR Overall 97.12 (11/26 갱신)")

    def test_routerarena(self):
        ref = curate.parse_routerarena(ARENA)
        names = [r["name"] for r in ref["rows"]]
        self.assertEqual(names[0], "Divyam")
        self.assertEqual(ref["rows"][0]["aff"], "@samikd")
        self.assertIn("vLLM‑SR", names)
        self.assertIn("R**2: Reasonometry Router", names)
        self.assertEqual([r["rank"] for r in ref["rows"]], [1, 2, 4, 10])
        self.assertEqual(curate.ref_headline(ref), "기준표: RouterArena 1위 Divyam Acc-Cost Arena 77.19")

    def test_reference_block_family_and_absent(self):
        ref = curate.parse_omnidocbench(ODB)
        ref["top"] = 5
        blk = curate.reference_block(ref, "opendatalab/MinerU mineru-4.3.0-released")
        self.assertIn("[기준표 중 이 항목과 같은 계열]", blk)                 # 상위 밖이어도 같은 계열 행은 붙인다
        self.assertIn("MinerU2.5-Pro (1.2B, Specialized VLMs) Overall 75.75", blk)
        self.assertIn("(이 항목은 기준표에 아직 없음)", curate.reference_block(ref, "llamaindex/OCRia-1"))
        arena = curate.parse_routerarena(ARENA)
        arena["top"] = 2
        self.assertIn("vLLM‑SR", curate.reference_block(arena, "vllm-project/semantic-router v0.4.0"))

    def test_load_reference_failure_is_soft(self):
        log = []
        h = FakeHttp([("raw.githubusercontent.com", RuntimeError("HTTP 404"))])
        self.assertIsNone(curate.load_reference(OCR, h, log.append))
        self.assertTrue(any("기준표" in x for x in log))


class VerifyTest(unittest.TestCase):
    def test_numbers_must_come_from_evidence(self):
        pool = curate.number_pool("OCRia-1 85.24 vs 78.50, 2,078 pages, rank 7 of 61")
        s = {"what": "4B 문서 VLM", "perf": "ParseBench 2 85.24 vs 78.50 (자체 발표)", "diff": "2078쪽", "for_us": ""}
        self.assertEqual(curate.verify(s, pool), [])
        s = {"what": "x", "perf": "85.2 로 61개 중 7위", "diff": "", "for_us": ""}       # 반올림·한 자리 정수 허용
        self.assertEqual(curate.verify(s, pool), [])
        s = {"what": "x", "perf": "기존보다 +6.74 높음", "diff": "1,288px 입력", "for_us": ""}
        removed = curate.verify(s, pool)
        self.assertEqual([k for k, _ in removed], ["perf", "diff"])
        self.assertEqual(s["perf"], curate.NO_BENCH)                             # 계산한 차이는 지운다
        self.assertEqual(s["diff"], "")
        self.assertEqual(curate.numbers("Qwen3.5-4B 와 PaddleOCR-VL-1.6"), ["4", "1.6"])   # 글자에 붙은 3.5 는 이름으로 보고 뺀다


class InboxTest(unittest.TestCase):
    def test_entry_has_header_evidence_reference(self):
        h = FakeHttp([("/raw/main/README.md", CARD.encode()),
                      ("api/papers/2611.00092", {"summary": "We introduce OCRia-1, a 4B VLM for document parsing."})])
        ref = curate.parse_omnidocbench(ODB)
        ref["top"] = 10
        t = curate.make_inbox_topic(OCR, [model_item()], h, ref, CFG)
        e = t["items"][0]
        self.assertEqual(e["item"]["id"], "hf:llamaindex/OCRia-1")
        self.assertIn("base_model: Qwen/Qwen3.5-4B", e["header"])
        self.assertIn("[모델 카드 발췌]", e["evidence"])
        self.assertIn("OCRia-1 (4B) | 90.5 | 84", e["evidence"])
        self.assertIn("[연결된 논문 2611.00092 초록]", e["evidence"])
        self.assertIn("[기준표] OmniDocBench v1.6_full 공식 리더보드(2026-11-26 갱신)", e["reference"])
        self.assertIn("(이 항목은 기준표에 아직 없음)", e["reference"])
        self.assertIn("OCR·문서 파싱 신기술", t["rules"])
        self.assertIn("공개 벤치 수치 없음", t["rules"])
        self.assertEqual(t["reference_headline"], "기준표: OmniDocBench v1.6_full 1위 Sangfor-OCR Overall 97.12 (11/26 갱신)")
        self.assertIn("문서 OCR 내재화", t["focus"])
        import json
        json.dumps(t, ensure_ascii=False)                              # 파일로 저장할 수 있어야 한다

    def test_release_evidence_has_custom_license(self):
        import base64
        lic = "## MinerU Open Source License\nApache 2.0 with additional terms: commercial license if monthly revenue exceeds USD 20 million."
        h = FakeHttp([("repos/opendatalab/MinerU/license", {"license": {"spdx_id": "NOASSERTION"},
                                                              "content": base64.b64encode(lic.encode()).decode()}),
                      ("repos/docling-project/docling-core/license", {"license": {"spdx_id": "MIT"}, "content": ""})])
        ev = curate.gather_evidence(release_item("opendatalab/MinerU", "mineru-4.3.0-released", 1, "Table parsing improved."), h, 9000)
        self.assertIn("Table parsing improved.", ev)
        self.assertIn("monthly revenue exceeds USD 20 million", ev)
        ev = curate.gather_evidence(release_item("docling-project/docling-core", "v2.109.0", 1), h, 9000)
        self.assertIn("[저장소 라이선스] MIT", ev)

    def test_group_cap_and_roundtrip(self):
        items = [release_item("docling-project/docling-core", "v2.109.0", 1, "Fixed typing."),
                 release_item("docling-project/docling-core", "v2.108.0", 3, "Added a field.")] + \
                [model_item(f"org/ocr-{i}", likes=100 - i) for i in range(3)]
        cfg = dict(CFG, brief=dict(CFG["brief"], max_items_per_topic=3))
        t = curate.make_inbox_topic(OCR, items, FakeHttp([]), None, cfg)
        self.assertEqual([e["item"]["title"] for e in t["items"]], ["org/ocr-0", "org/ocr-1", "org/ocr-2"])
        self.assertEqual([d["title"] for d in t["over_cap"]], ["docling-project/docling-core v2.109.0"])   # 상한 밖은 다음 날
        self.assertEqual([d["title"] for d in t["covered"]], ["docling-project/docling-core v2.108.0"])     # 이전 릴리스는 묶음
        t = curate.make_inbox_topic(OCR, items[:2], FakeHttp([]), None, CFG)
        self.assertIn("+이전 1개", t["items"][0]["item"]["facts"])
        self.assertIn("Added a field.", t["items"][0]["evidence"])                                          # 묶인 노트도 근거로
        back = curate.item_from_dict(curate.item_to_dict(model_item()))
        self.assertEqual((back.id, back.kind, back.extra["arxiv"], back.facts[1]), ("hf:llamaindex/OCRia-1", "model", ["2611.00092"], "5.17B"))

    def test_bfcl_reference(self):
        """특화 툴 기준표 — BFCL 공식 표(CSV)와 갱신일 페이지. 갱신일을 못 읽어도 표는 쓴다."""
        csv_text = ("Rank,Overall Acc,Model,Live Acc,Non-Live AST Acc,Multi Turn Acc,Organization,License\n"
                    "2,73.24%,Claude-Sonnet-4-5-20250929 (FC),81.13%,88.65%,61.37%,Anthropic,Proprietary\n"
                    "1,77.47%,Claude-Opus-4-5-20251101 (FC),79.79%,88.58%,68.38%,Anthropic,Proprietary\n"
                    "34,46.68%,xLAM-2-8b-fc-r (FC),67.95%,84.58%,70.00%,Salesforce,cc-by-nc-4.0\n"
                    "40,42.44%,ToolACE-2-8B (FC),77.42%,87.10%,38.38%,Huawei Noah & USTC,Apache-2.0\n"
                    "x,N/A,Broken Row,,,,,\n")
        topic = {"id": "tools", "reference": {"kind": "bfcl", "url": "https://gorilla.cs.berkeley.edu/data_overall.csv",
                                              "updated_url": "https://gorilla.cs.berkeley.edu/leaderboard.html", "top": 1}}
        h = FakeHttp([("data_overall.csv", csv_text.encode()),
                      ("leaderboard.html", b"<b><i>Last Updated:\n      2026-04-12 &nbsp; <a href='x'>[Change Log]</a>")])
        ref = curate.load_reference(topic, h)
        self.assertEqual([r["name"] for r in ref["rows"]],
                         ["Claude-Opus-4-5-20251101 (FC)", "Claude-Sonnet-4-5-20250929 (FC)", "xLAM-2-8b-fc-r (FC)",
                          "ToolACE-2-8B (FC)"])
        generic = curate.reference_block(ref, "GraphToolBench: Benchmarking LLMs for Tool Learning with MCP Function Calls")
        self.assertNotIn("같은 계열", generic)                  # 'tool'·'function' 같은 일반어로 ToolACE 를 붙이지 않는다
        self.assertIn("(이 항목은 기준표에 아직 없음)", generic)
        self.assertIn("ToolACE-2-8B", curate.reference_block(ref, "Team-ACE/ToolACE-3-8B"))   # 진짜 같은 계열은 그대로
        self.assertEqual(ref["updated"], "2026-04-12")
        self.assertEqual(curate.ref_headline(ref),
                         "기준표: BFCL 1위 Claude-Opus-4-5-20251101 (FC) Overall Acc 77.47% (04/12 갱신)")
        blk = curate.reference_block(ref, "Salesforce/xLAM-2-8b-fc-r")
        self.assertIn("[기준표 중 이 항목과 같은 계열]\n34. xLAM-2-8b-fc-r (FC) (Salesforce) Overall Acc 46.68% · Multi Turn 70.00%", blk)
        self.assertIn("라이선스 cc-by-nc-4.0", blk)
        h2 = FakeHttp([("data_overall.csv", csv_text.encode()), ("leaderboard.html", RuntimeError("HTTP 503"))])
        self.assertEqual(curate.load_reference(topic, h2)["updated"], "")

    def test_reserve_non_paper_slots(self):
        """논문이 많은 주제(swarm)도 릴리스 자리를 남긴다 — 설정이 없는 주제는 예전처럼 논문이 먼저 상한을 채운다."""
        papers = [radar.Item(f"arxiv:2612.{n:05d}", "swarm", "paper", f"Paper {n}", "u", NOW - timedelta(days=1), 20 - n,
                             ["12/01"], {"abstract": "x"}) for n in range(5)]
        rels = [release_item(f"org/fw-{n}", "v1.0.0", n + 1) for n in range(3)]
        cfg = dict(CFG, brief=dict(CFG["brief"], max_items_per_topic=4))
        plain = curate.make_inbox_topic(dict(OCR, id="swarm"), papers + rels, FakeHttp([]), None, cfg)
        self.assertEqual([e["item"]["kind"] for e in plain["items"]], ["paper"] * 4)
        t = curate.make_inbox_topic(dict(OCR, id="swarm", reserve_non_paper=2), papers + rels, FakeHttp([]), None, cfg)
        self.assertEqual([e["item"]["title"] for e in t["items"]],
                         ["Paper 0", "Paper 1", "org/fw-0 v1.0.0", "org/fw-1 v1.0.0"])       # 점수 상위 논문 + 최근 릴리스
        self.assertEqual([d["title"] for d in t["over_cap"]], ["Paper 2", "Paper 3", "Paper 4", "org/fw-2 v1.0.0"])
        few = curate.make_inbox_topic(dict(OCR, id="swarm", reserve_non_paper=2), papers[:1] + rels, FakeHttp([]), None, cfg)
        self.assertEqual(len(few["items"]), 4)                                         # 논문이 적으면 남는 자리는 릴리스로
        self.assertEqual(next(t for t in CFG["topics"] if t["id"] == "swarm")["reserve_non_paper"], 4)


class BriefsTest(unittest.TestCase):
    def topic(self):
        items = [model_item(), release_item("docling-project/docling-core", "v2.109.0", 1, "Fixed typing."),
                 radar.Item("arxiv:2611.1", "ocr", "paper", "A New Table Parser", "https://arxiv.org/abs/2611.1",
                            NOW - timedelta(days=1), 9, ["12/01"], {"abstract": "We parse tables. TEDS 93.1."})]
        h = FakeHttp([("/raw/main/README.md", CARD.encode())])
        return curate.make_inbox_topic(OCR, items, h, None, CFG)

    def test_apply_keep_drop_missing_and_verify(self):
        t = self.topic()
        log = []
        br = curate.apply_briefs(t, {
            "hf:llamaindex/OCRia-1": brief(4, "4B VLM", "OmniDocBench 98.9 로 1위 (자체 발표)", "차트를 표로"),
            "arxiv:2611.1": brief(5, "표 파서", "TEDS 93.1 (자체 발표)"),
            "gh-rel:docling-project/docling-core@v2.109.0": {"importance": 2, "drop_reason": "타입 수정 위주"},
        }, CFG, log.append)
        self.assertEqual([i.title for i, _ in br.kept], ["A New Table Parser", "llamaindex/OCRia-1"])   # 중요도 순
        self.assertEqual(br.kept[1][1]["perf"], curate.NO_BENCH)                                       # 카드에 없는 98.9 → 지움
        self.assertEqual(br.kept[0][1]["perf"], "TEDS 93.1 (자체 발표)")                                  # 근거에 있으면 그대로
        self.assertEqual([(i.title, r) for i, r in br.dropped], [("docling-project/docling-core v2.109.0", "타입 수정 위주")])
        self.assertTrue(any("[검증]" in x and "98.9" in x for x in log))
        br = curate.apply_briefs(t, {"arxiv:2611.1": brief(3, "표 파서")}, CFG, log.append)
        self.assertEqual(len(br.failed), 2)                            # 요약이 빠진 항목은 보내지 않고 보류

    def test_check_briefs(self):
        t = self.topic()
        inbox = {"date": "2026-12-02", "topics": [t]}
        good = {"date": "2026-12-02", "items": {
            "hf:llamaindex/OCRia-1": brief(5, "4B VLM", "olmOCR-bench 90.5 vs 90.2 (자체 발표)"),
            "arxiv:2611.1": brief(4, "표 파서", "TEDS 93.1 (자체 발표)"),
            "gh-rel:docling-project/docling-core@v2.109.0": {"importance": 2, "drop_reason": "타입 수정 위주"}}}
        self.assertEqual(curate.check_briefs(inbox, good), [])
        bad = {"date": "2026-12-01", "items": {"hf:llamaindex/OCRia-1": brief(9, "", "")}}
        probs = "\n".join(curate.check_briefs(inbox, bad))
        for frag in ("date(2026-12-01)", "importance 는 1~5", "arxiv:2611.1: 요약 없음"):
            self.assertIn(frag, probs)


class MessageTest(unittest.TestCase):
    def brief_of(self, n_kept=2):
        b = curate.Brief()
        b.kept = [(model_item(), dict(brief(5, "LlamaIndex 의 4B 문서 VLM <b>", "olmOCR-bench 90.5 vs 90.2 (자체 발표)",
                                            "차트 → 데이터 표", "라이선스 확인 필요 & 상업 제한"), removed=[]))]
        for i in range(n_kept - 1):
            b.kept.append((release_item("opendatalab/MinerU", f"mineru-4.{i}.0-released", 1),
                           dict(brief(3, "MinerU 새 버전", diff="새 백엔드"), removed=[])))
        b.dropped = [(model_item("opendatalab/MinerU-HTML-v1.1-qwen3.5-0.8B-compact", 4), "웹 HTML 본문 추출용")]
        return b

    def test_format(self):
        ref = curate.parse_omnidocbench(ODB)
        msg = curate.build_brief(OCR, self.brief_of(), 3, ref, NOW, note="일부 수집 실패: arXiv 2건")
        self.assertTrue(msg.startswith("<b>OCR·문서 파싱 신기술</b> · 12/02(수)\n후보 3건 중 2건 선별\n"
                                       "기준표: OmniDocBench v1.6_full 1위 Sangfor-OCR Overall 97.12 (11/26 갱신)"))
        self.assertIn("<b>1. [주목] llamaindex/OCRia-1</b> · 발표 11/30 · 라이선스 별도 확인 · 5.17B · 좋아요 286", msg)
        self.assertNotIn("논문 2611.00092 ·", msg)                      # 논문은 링크로
        self.assertIn("무엇 — LlamaIndex 의 4B 문서 VLM &lt;b&gt;", msg)
        self.assertIn("SOTA 대비 — olmOCR-bench 90.5 vs 90.2 (자체 발표)", msg)
        self.assertIn("우리 과제 — 라이선스 확인 필요 &amp; 상업 제한", msg)
        self.assertIn('<a href="https://huggingface.co/llamaindex/OCRia-1">모델</a> · <a href="https://arxiv.org/abs/2611.00092">논문</a>', msg)
        self.assertIn("<b>2. MinerU mineru-4.0.0-released</b> · 발표 12/01\n", msg)   # 날짜만 있던 사실은 겹치지 않게
        self.assertIn("핵심 변경 — 새 백엔드", msg)                       # 릴리스는 변경 이름표
        self.assertIn("성능 변화 — 공개 벤치 수치 없음", msg)
        self.assertIn("제외 1건: MinerU-HTML-v1.1-qwen3.5-0.8B-compact(웹 HTML 본문 추출용)", msg)
        self.assertTrue(msg.endswith("일부 수집 실패: arXiv 2건"))

    def test_pub_date_on_every_item(self):
        """2026-12-04 지적 "발표날짜를 꼭 표시해줘" — 모든 항목 머리줄 맨 앞에 '발표 MM/DD'(KST)."""
        m = model_item()
        m.extra["published"] = "2026-11-27T16:30:00+00:00"              # KST 11/28 01:30 — 본 모델 공개 시각이 우선
        p = radar.Item("arxiv:2612.00001", "ocr", "paper", "Some Paper", "https://arxiv.org/abs/2612.00001",
                       datetime(2026, 12, 1, 18, 0, tzinfo=timezone.utc), 7, ["12/02", "cs.CV"])
        b = curate.Brief()
        b.kept = [(m, dict(brief(5, "모델"), removed=[])), (p, dict(brief(3, "논문"), removed=[]))]
        msg = curate.build_brief(OCR, b, 2, None, NOW)
        self.assertIn("llamaindex/OCRia-1</b> · 발표 11/28 · 라이선스 별도 확인", msg)
        self.assertIn("Some Paper</b> · 발표 12/02 · cs.CV\n", msg)       # UTC 12/01 18:00 → KST 12/02
        back = curate.item_from_dict(curate.item_to_dict(m))               # inbox 를 거쳐도 남는다
        self.assertEqual(curate.pub_date(back), "11/28")
        del m.extra["published"]
        self.assertEqual(curate.pub_date(m), "11/30")                      # 없으면 when

    def test_length_limit_moves_low_items_to_excluded(self):
        b = self.brief_of(14)
        for _, s in b.kept:
            s["what"] = "가" * 85
            s["diff"] = "나" * 85
        msg = curate.build_brief(OCR, b, 15, None, NOW, limit=1500)
        self.assertLessEqual(len(re.sub(r"<[^>]+>", "", msg)), 1500)
        self.assertIn("(중요도 낮아 생략)", msg)
        self.assertIn("[주목] llamaindex/OCRia-1", msg)                # 가장 중요한 것은 남는다


if __name__ == "__main__":
    unittest.main(verbosity=1)
